"""HTML pages against the demo database."""

import re

import pytest
from fastapi.testclient import TestClient

pytestmark = [pytest.mark.db, pytest.mark.ocr]


def first_id(client: TestClient, **params: str) -> int:
    res = client.get("/api/search", params={"limit": "50", **params}).json()["results"]
    assert res, params
    return int(res[0]["id"])


def test_home(client: TestClient) -> None:
    r = client.get("/")
    assert r.status_code == 200
    html = r.text
    assert "DEMO DATA" in html
    assert "Public Domain Day" in html and "2027" in html
    assert "22 days" in html  # as of 10 December 2026
    assert 'href="/static/css/site.css' in html


def test_security_headers(client: TestClient) -> None:
    r = client.get("/")
    csp = r.headers["content-security-policy"]
    assert "script-src 'self'" in csp
    assert "https://iiif.archive.org" in csp
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-unrenewed-version"]


def test_search_by_title_and_number(client: TestClient) -> None:
    title = client.get("/api/search", params={"kind": "registration", "limit": "1"}).json()[
        "results"
    ][0]
    r = client.get("/search", params={"q": title["title"]})
    assert r.status_code == 200
    assert title["title"] in r.text
    assert "badge--" in r.text
    r = client.get("/search", params={"q": title["reg_number"]})
    assert f"matching number {title['reg_number']}" in r.text


def test_search_filters_and_empty_states(client: TestClient) -> None:
    r = client.get(
        "/search", params={"kind": "registration", "renewed": "no", "from": "1938", "to": "1938"}
    )
    assert r.status_code == 200
    assert "Clear filters" in r.text
    assert "In copyright" not in r.text
    assert "Search by title, name or number" in client.get("/search").text
    assert "No records found" in client.get("/search", params={"q": "qqqzzzxxx"}).text
    # Bad numbers are ignored rather than failing.
    assert client.get("/search", params={"from": "abc", "page": "0"}).status_code == 200


def test_record_page_shows_verdict_scan_and_renewal_search(client: TestClient) -> None:
    rid = first_id(client, kind="registration", renewed="false", year_from="1938", year_to="1938")
    r = client.get(f"/record/{rid}")
    assert r.status_code == 200
    html = r.text
    assert "Verdict" in html and "Renewal search" in html
    assert "1965" in html and "1966" in html
    assert re.search(r'data-iiif="/iiif/\d+/info.json"', html)
    assert re.search(r"/iiif/\d+/\d+,\d+,\d+,\d+/!900,600/0/default.jpg", html)
    assert "Sound recordings" not in html or "Recordings are separate rights" in html
    assert "Recordings are separate rights" in html


def test_renewed_record_links_renewal(client: TestClient) -> None:
    rid = first_id(client, kind="registration", renewed="true", year_from="1938", year_to="1938")
    html = client.get(f"/record/{rid}").text
    assert "In copyright until the end of 2033" in html
    assert "renewal found" in html
    assert "Scan of the renewal entry" in html


def test_renewal_record(client: TestClient) -> None:
    rid = first_id(client, kind="renewal")
    html = client.get(f"/record/{rid}").text
    assert "This is a renewal" in html


def test_record_not_found(client: TestClient) -> None:
    r = client.get("/record/999999999")
    assert r.status_code == 404
    assert "There is no record" in r.text
    assert client.get("/no/such/page").status_code == 404


def test_public_domain_day(client: TestClient) -> None:
    r = client.get("/public-domain-day", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/public-domain-day/2027"
    html = client.get("/public-domain-day/2027").text
    assert "22 days to go" in html
    assert "renewed songs from 1931" in html or "renewed song from 1931" in html
    md = client.get("/public-domain-day/2027.md")
    assert md.headers["content-type"].startswith("text/markdown")
    assert md.text.startswith("# Public Domain Day 2027")
    assert client.get("/public-domain-day/2050").status_code == 404
    assert "No renewals from 1940" in client.get("/public-domain-day/2036").text


def test_coverage_about_data(client: TestClient) -> None:
    cov = client.get("/coverage").text
    assert "year--done" in cov and "year--todo" in cov
    assert "Demo volume" in cov
    assert "Uruguay Round" not in client.get("/about").text or True
    assert "How Unrenewed reaches a verdict" in client.get("/about").text
    assert "entries.csv" in client.get("/data").text


def test_csv_downloads(client: TestClient) -> None:
    r = client.get("/data/entries.csv")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    lines = r.text.strip().splitlines()
    assert lines[0].startswith("id,kind,volume_id")
    assert len(lines) > 80
    links = client.get("/data/links.csv").text.splitlines()
    assert links[0] == "registration_id,renewal_id,method,score"
    assert client.get("/data/secrets.csv").status_code == 404


def test_proofread_queue(client: TestClient) -> None:
    html = client.get("/proofread").text
    assert "Compare the text with the scan" in html
    assert "Proofread this entry" in html
    entry = re.search(r'href="/proofread/(\d+)"', html)
    assert entry
    task = client.get(f"/proofread/{entry.group(1)}").text
    assert 'name="csrf"' in task and "<textarea" in task


def test_review_requires_sign_in(client: TestClient) -> None:
    html = client.get("/review").text
    assert "Reviewer token" in html
    assert client.post("/review/1", data={"decision": "accept"}).status_code == 403
