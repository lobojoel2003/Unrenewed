import json
from collections.abc import Callable
from pathlib import Path

import pytest

from unrenewed import __version__
from unrenewed.cli import as_of_date, build_parser, main


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["--version"])
    assert __version__ in capsys.readouterr().out


def test_parser_has_all_commands() -> None:
    parser = build_parser()
    for cmd in (
        "migrate",
        "volumes",
        "ingest",
        "load",
        "link",
        "demo",
        "lookup",
        "export",
        "newly-free",
        "discover",
    ):
        assert parser.parse_args([cmd, *(["x"] if cmd == "lookup" else [])]).command == cmd


def test_as_of_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UNRENEWED_AS_OF", "2027-01-01")
    assert as_of_date().year == 2027


def test_volumes_and_selection(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cat = tmp_path / "v.toml"
    cat.write_text(
        '[[volume]]\nid = "a"\ntitle = "t"\nyear = 1938\nsource = "local"\nimage_dir = "imgs"\n'
    )
    assert main(["--catalog", str(cat), "volumes"]) == 0
    assert "a" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="not in"):
        main(["--catalog", str(cat), "--workdir", str(tmp_path), "ingest", "nope"])
    with pytest.raises(SystemExit, match="--all"):
        main(["--catalog", str(cat), "--workdir", str(tmp_path), "ingest"])


@pytest.mark.db
@pytest.mark.ocr
def test_lookup_and_newly_free(
    demo_db: str, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("UNRENEWED_AS_OF", "2026-12-10")
    assert main(["--database-url", demo_db, "lookup", "a", "--json", "--limit", "3"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["results"] and "verdict" in data["results"][0]
    assert main(["--database-url", demo_db, "lookup", "a", "--limit", "2"]) == 0
    assert "match" in capsys.readouterr().out
    assert main(["--database-url", demo_db, "lookup", "zzzzzzqqq"]) == 1
    capsys.readouterr()
    assert (
        main(["--database-url", demo_db, "newly-free", "--year", "2027", "--format", "json"]) == 0
    )
    assert json.loads(capsys.readouterr().out)["published"] == 1931
    assert main(["--database-url", demo_db, "newly-free", "--year", "2027", "--format", "csv"]) == 0
    assert capsys.readouterr().out.startswith("title,")
    assert main(["--database-url", demo_db, "migrate"]) == 0
    assert main(["--database-url", demo_db, "link"]) == 0


@pytest.mark.db
@pytest.mark.ocr
def test_demo_command(fresh_db: Callable[[str], str], tesseract: None, tmp_path: Path) -> None:
    db_url = fresh_db("cli_demo")
    work = tmp_path / "work"
    assert main(["--database-url", db_url, "--workdir", str(work), "demo"]) == 0
    assert (work / "demo" / "volumes.toml").exists()
    assert main(["--database-url", db_url, "export", "--out", str(tmp_path / "ds")]) == 0
    assert (tmp_path / "ds" / "datapackage.json").exists()
    assert main(["newly-free", "--year", "2027", "--dataset", str(tmp_path / "ds")]) == 0
    assert (
        main(
            [
                "--database-url",
                db_url,
                "--workdir",
                str(work),
                "--catalog",
                str(work / "demo" / "volumes.toml"),
                "load",
                "demo-1938-registrations",
            ]
        )
        == 0
    )
