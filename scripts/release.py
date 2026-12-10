#!/usr/bin/env python3
"""Release helper: one version across both packages, a changelog, build stamps.

    python scripts/release.py version                 # print the current version
    python scripts/release.py check [--tag v0.2.0]    # versions agree (and match the tag)
    python scripts/release.py bump 0.2.0              # set the version everywhere
    python scripts/release.py notes [0.2.0]           # changelog section, for release notes
    python scripts/release.py stamp --build-number 42 --commit abc123

Versions follow Semantic Versioning. Tags are ``v<version>``. The build number
is the CI run number; it is stamped into the packages and the container image
but is not part of the version string.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYPROJECTS = [
    ROOT / "pyproject.toml",
    ROOT / "pipeline/pyproject.toml",
    ROOT / "web/pyproject.toml",
]
CHANGELOG = ROOT / "CHANGELOG.md"
BUILD_JSON = ROOT / "pipeline/src/unrenewed/_build.json"
REPO_URL = "https://github.com/lobojoel2003/Unrenewed"
SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-([0-9A-Za-z.-]+))?$")
PIN = re.compile(r'"unrenewed==([^"]+)"')


def versions() -> dict[str, str]:
    found = {
        str(p.relative_to(ROOT)): tomllib.loads(p.read_text())["project"]["version"]
        for p in PYPROJECTS
    }
    pin = PIN.search((ROOT / "web/pyproject.toml").read_text())
    found["web/pyproject.toml (unrenewed pin)"] = pin.group(1) if pin else "missing"
    return found


def current() -> str:
    return tomllib.loads((ROOT / "pipeline/pyproject.toml").read_text())["project"]["version"]


def changelog_section(version: str) -> str | None:
    text = CHANGELOG.read_text()
    m = re.search(
        rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|^\[[^\]]+\]: |\Z)", text, re.S | re.M
    )
    return m.group(1).strip() if m else None


def cmd_version(_: argparse.Namespace) -> int:
    print(current())
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    found = versions()
    problems = []
    if len(set(found.values())) != 1:
        problems.append("versions differ: " + ", ".join(f"{k}={v}" for k, v in found.items()))
    version = current()
    if not SEMVER.match(version):
        problems.append(f"{version} is not a semantic version")
    if changelog_section(version) is None:
        problems.append(f"CHANGELOG.md has no '## [{version}]' section")
    if args.tag and args.tag != f"v{version}":
        problems.append(f"tag {args.tag} does not match version v{version}")
    for p in problems:
        print(f"error: {p}", file=sys.stderr)
    if not problems:
        print(f"ok: version {version}" + (f", tag {args.tag}" if args.tag else ""))
    return 1 if problems else 0


def cmd_bump(args: argparse.Namespace) -> int:
    new = args.version.removeprefix("v")
    if not SEMVER.match(new):
        print(f"error: {new} is not a semantic version", file=sys.stderr)
        return 1
    old = current()
    for path in PYPROJECTS:
        text = path.read_text()
        text = re.sub(r'(?m)^version = "[^"]+"', f'version = "{new}"', text, count=1)
        text = PIN.sub(f'"unrenewed=={new}"', text)
        path.write_text(text)
    log = CHANGELOG.read_text()
    if f"## [{new}]" not in log:
        today = dt.date.today().isoformat()
        log = log.replace("## [Unreleased]", f"## [Unreleased]\n\n## [{new}] - {today}", 1)
        log = re.sub(
            r"(?m)^\[Unreleased\]: .*$",
            f"[Unreleased]: {REPO_URL}/compare/v{new}...HEAD\n"
            f"[{new}]: {REPO_URL}/compare/v{old}...v{new}",
            log,
            count=1,
        )
        CHANGELOG.write_text(log)
    subprocess.run(["uv", "lock"], cwd=ROOT, check=False)
    print(f"bumped {old} -> {new}. Review CHANGELOG.md, commit, then tag v{new}.")
    return 0


def cmd_notes(args: argparse.Namespace) -> int:
    version = (args.version or current()).removeprefix("v")
    section = changelog_section(version)
    if section is None:
        print(f"error: no changelog section for {version}", file=sys.stderr)
        return 1
    print(section)
    return 0


def cmd_stamp(args: argparse.Namespace) -> int:
    data = {
        "build_number": args.build_number,
        "commit": args.commit,
        "built_at": args.built_at or dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    BUILD_JSON.write_text(json.dumps(data) + "\n")
    print(f"wrote {BUILD_JSON.relative_to(ROOT)}: {data}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("version").set_defaults(func=cmd_version)
    c = sub.add_parser("check")
    c.add_argument("--tag")
    c.set_defaults(func=cmd_check)
    b = sub.add_parser("bump")
    b.add_argument("version")
    b.set_defaults(func=cmd_bump)
    n = sub.add_parser("notes")
    n.add_argument("version", nargs="?")
    n.set_defaults(func=cmd_notes)
    s = sub.add_parser("stamp")
    s.add_argument("--build-number", required=True)
    s.add_argument("--commit", required=True)
    s.add_argument("--built-at")
    s.set_defaults(func=cmd_stamp)
    args = p.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
