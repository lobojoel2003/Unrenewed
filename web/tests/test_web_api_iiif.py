"""JSON API, IIIF image server and health check."""

from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from unrenewed_web import iiif
from unrenewed_web.app import create_app
from unrenewed_web.config import Settings
from unrenewed_web.scans import Scan, scans_for

# ------------------------------------------------------------------ pure IIIF parsing


@pytest.mark.parametrize(
    ("region", "size", "expected_region", "expected_size"),
    [
        ("full", "max", (0, 0, 1000, 2000), (750, 1500)),
        ("square", "100,", (0, 500, 1000, 1000), (100, 100)),
        ("10,20,300,400", "!150,150", (10, 20, 300, 400), (112, 150)),
        ("pct:10,10,50,50", ",100", (100, 200, 500, 1000), (50, 100)),
        ("900,1900,500,500", "max", (900, 1900, 100, 100), (100, 100)),
        ("0,0,100,100", "pct:50", (0, 0, 100, 100), (50, 50)),
        ("0,0,100,100", "400,400", (0, 0, 100, 100), (100, 100)),  # no upscaling
        ("0,0,100,100", "^200,200", (0, 0, 100, 100), (200, 200)),
    ],
)
def test_parse_request(
    region: str, size: str, expected_region: tuple[int, ...], expected_size: tuple[int, int]
) -> None:
    req = iiif.parse_request(region, size, "0", "default.jpg", 1000, 2000, 1500)
    assert req.region == expected_region
    assert req.size == expected_size


@pytest.mark.parametrize(
    ("region", "size", "rotation", "qf"),
    [
        ("bogus", "max", "0", "default.jpg"),
        ("5000,5000,10,10", "max", "0", "default.jpg"),
        ("full", "abc", "0", "default.jpg"),
        ("full", ",", "0", "default.jpg"),
        ("full", "!100,", "0", "default.jpg"),
        ("full", "^9000,", "0", "default.jpg"),
        ("full", "max", "90", "default.jpg"),
        ("full", "max", "0", "bitonal.jpg"),
        ("full", "max", "0", "default.gif"),
    ],
)
def test_parse_request_rejects(region: str, size: str, rotation: str, qf: str) -> None:
    with pytest.raises(iiif.IiifError):
        iiif.parse_request(region, size, rotation, qf, 1000, 2000, 1500)


def test_info_document() -> None:
    doc = iiif.info("http://x/iiif/1", 1700, 2200, 3000)
    assert doc["type"] == "ImageService3"
    assert doc["profile"] == "level1"
    assert doc["tiles"] == [{"width": 512, "scaleFactors": [1, 2, 4, 8]}]


def test_render_and_safe_path(tmp_path: Path) -> None:
    Image.new("RGB", (200, 100), "white").save(tmp_path / "p.png")
    req = iiif.parse_request("0,0,100,100", "50,", "0", "gray.png", 200, 100, 1000)
    data, media = iiif.render(tmp_path / "p.png", req)
    assert media == "image/png" and data.startswith(b"\x89PNG")
    assert iiif.safe_path(tmp_path, "p.png") == (tmp_path / "p.png").resolve()
    with pytest.raises(iiif.IiifError):
        iiif.safe_path(tmp_path, "../etc/passwd")


def test_scans_math() -> None:
    entry = {
        "boxes": [
            {"seq": 2, "x": 100, "y": 200, "w": 300, "h": 50},
            {"seq": 3, "x": 10, "y": 5, "w": 20, "h": 20},
        ]
    }
    pages = {
        2: {"id": 7, "label": "109", "width": 1700, "height": 2200, "image_service": None},
        3: {
            "id": 8,
            "label": None,
            "width": 1700,
            "height": 2200,
            "image_service": "https://iiif.example.org/iiif/3/x/",
        },
    }
    first, second = scans_for(entry, pages)
    assert first.crop_url() == "/iiif/7/90,190,320,70/!900,600/0/default.jpg"
    assert first.page_name == "page 109" and not first.external
    assert second.base == "https://iiif.example.org/iiif/3/x" and second.external
    assert second.crop_url().startswith("https://iiif.example.org/iiif/3/x/0,0,")
    assert second.page_name == "image 3"
    whole = Scan(1, 1, None, 10, 10, "/iiif/1", (), False)
    assert whole.crop_url().startswith("/iiif/1/full/")
    assert scans_for({"boxes": [{"seq": 9, "x": 0, "y": 0, "w": 1, "h": 1}]}, pages) == []


# ------------------------------------------------------------------ HTTP


@pytest.mark.db
@pytest.mark.ocr
def test_api_search_and_record(client: TestClient) -> None:
    data = client.get("/api/search", params={"q": "", "kind": "registration", "limit": "5"}).json()
    assert data["total"] >= 5 and len(data["results"]) == 5
    first = data["results"][0]
    assert {"status", "headline", "summary", "warnings"} <= set(first["verdict"])
    assert first["scan"]["crop"].startswith("/iiif/")
    rec = client.get(f"/api/record/{first['id']}").json()
    assert rec["renewal_search"]["expected_years"]
    assert rec["scans"] and rec["ocr_text"]
    assert client.get("/api/record/999999999").status_code == 404
    assert client.get("/api/search", params={"limit": "1000"}).status_code == 422
    stats = client.get("/api/stats").json()
    assert stats["has_demo"] is True
    pd = client.get("/api/public-domain-day/2027").json()
    assert pd["published"] == 1931 and pd["works"]
    assert client.get("/api/public-domain-day").json() == {"year": 2027}
    assert client.get("/api/openapi.json").json()["info"]["title"] == "Unrenewed"


@pytest.mark.db
@pytest.mark.ocr
def test_healthz_reports_build(client: TestClient) -> None:
    body = client.get("/healthz").json()
    assert body["status"] == "ok" and body["database"] == "ok"
    assert body["version"]
    assert "build_number" in body and "commit" in body


@pytest.mark.db
@pytest.mark.ocr
def test_iiif_endpoints(client: TestClient) -> None:
    rec = client.get("/api/search", params={"limit": "1"}).json()["results"][0]
    page_base = rec["scan"]["iiif"]
    info = client.get(f"{page_base}/info.json")
    assert info.status_code == 200
    assert info.headers["access-control-allow-origin"] == "*"
    body = info.json()
    assert body["id"].endswith(page_base) and body["width"] == 1700
    img = client.get(f"{page_base}/full/!300,300/0/default.jpg")
    assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg"
    assert img.headers["cache-control"].startswith("public")
    crop = client.get(rec["scan"]["crop"])
    assert crop.status_code == 200
    assert client.get(f"{page_base}/full/max/90/default.jpg").status_code == 400
    assert client.get("/iiif/999999999/info.json").status_code == 404
    assert client.get(page_base, follow_redirects=False).status_code == 303


def test_unreachable_database_health(
    tmp_path: Path, settings_factory: Callable[..., Settings]
) -> None:
    app = create_app(
        settings_factory("postgresql://nobody@127.0.0.1:1/none", tmp_path, migrate_on_start=False)
    )
    with TestClient(app) as c:
        r = c.get("/healthz")
        assert r.status_code == 503
        assert r.json()["status"] == "error"
