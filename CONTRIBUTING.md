# Contributing to Unrenewed

Thank you for helping make old music easier to use.

## Without writing code

- **Proofread.** Open the *Proofread* page of any Unrenewed site, compare the machine-read text
  with the scan and fix what OCR got wrong. A reviewer checks each correction.
- **Report a misread entry** in a published dataset with the
  [OCR error form](https://github.com/lobojoel2003/Unrenewed/issues/new?template=ocr-error.yml).
- **Map a volume.** If a catalog volume's renewal section is not detected, tell us its page
  range (or send a pull request to `catalog/volumes.toml`).

## Development setup

Requirements: Python 3.11+, [uv](https://docs.astral.sh/uv/), PostgreSQL 14+ and Tesseract.

```bash
uv sync
```

```bash
export UNRENEWED_TEST_DATABASE_URL=postgresql://unrenewed:unrenewed@localhost:5432/unrenewed_test
```

```bash
uv run pytest
```

Before opening a pull request:

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
```

## Guidelines

- **Keep verdicts explainable.** Every rule in `verdict.py` produces a reason a reader can
  check, and has a test in `test_verdict.py`. Cite the law or catalog convention behind a new
  rule in the pull request.
- **Never guess silently.** If the parser cannot read a field it records an `issue` and the
  entry goes to the proofreading queue.
- **Parser changes need examples.** Add the entry text (as printed) to `test_parse.py`, and run
  `unrenewed demo` to check end-to-end accuracy does not drop.
- **Demo data stays invented and labelled.** Do not add real catalog records to the demo
  generator; real data comes only from scans through the pipeline.
- **Licences:** code in `pipeline/` is Apache-2.0, code in `web/` is AGPL-3.0-or-later, data
  is CC0. By contributing you agree to license your contribution under the licence of the part
  you change.
- Update `CHANGELOG.md` under *Unreleased*.

## Commit and pull request style

Small, focused commits with a short imperative subject ("Parse two-digit day ranges"). Explain
*why* in the body when it is not obvious. Pull requests run CI on Python 3.11–3.13, build the
container and smoke-test it.
