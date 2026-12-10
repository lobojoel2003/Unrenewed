# Changelog

All notable changes to Unrenewed are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/). Both packages (`unrenewed` and
`unrenewed-web`) always share one version; every CI run also has a build number,
shown as `v0.1.0 · build 42` in the site footer, `unrenewed --version` and `/healthz`.

## [Unreleased]

## [0.1.0] - 2026-12-10

First public release: the complete pipeline and website, tested end to end on
synthetic catalog pages. Real Catalog of Copyright Entries volumes are processed
by the "Ingest catalog volumes" workflow; the first dataset release will follow.

### Added

- **Pipeline** (`unrenewed`, Apache-2.0)
  - Volume catalog in TOML, filled from the Internet Archive's `copyrightrecords`
    collection by `unrenewed discover`; IIIF v2/v3 manifests and local image folders
    are also supported.
  - OCR with Tesseract (TSV word boxes) or existing hOCR, cached per page.
  - Layout analysis: running heads and page numbers, columns found from blank gutters,
    hanging or first-line indents, headings that switch between registration and renewal
    sections, and entries that continue across columns and pages.
  - Entry parser for New Series and Third Series styles: titles, words/music/arranger
    credits, claimants with renewal basis codes (A, W, C, E, NK, PWH, PCW, …), dates
    (`15Nov38`, `Nov. 15, 1938`) and registration numbers (`E pub. 89964` = `EP89964`,
    `EU`, `EF`, `R`, `RE`), with repairs for common OCR confusions.
  - Linking of renewals to registrations by the number they cite, falling back to title
    and date; mismatched titles produce weak links that never decide a verdict.
  - Verdict engine with plain-language reasons: likely public domain, in copyright until
    the end of the 95th year, probably restored (foreign works, URAA 1996), needs a closer
    look (unprocessed volumes, similar renewed titles, uncertain OCR), or outside this
    catalog. Warnings cover later arrangements, sound recordings (Music Modernization
    Act), films and shows, and collections.
  - PostgreSQL schema with weighted full-text search and trigram matching for OCR-damaged
    titles; reloading a volume keeps its accepted corrections.
  - CC0 export (CSV, JSONL and a Frictionless data package) and the yearly list of renewed
    songs entering the public domain, from the database or from an exported dataset.
  - Synthetic, clearly labelled demo volumes rendered in the catalog's typography and run
    through the real OCR pipeline (`unrenewed demo`).
  - Command line: `migrate`, `discover`, `volumes`, `ingest`, `load`, `link`, `demo`,
    `lookup`, `export`, `newly-free`.
- **Website** (`unrenewed-web`, AGPL-3.0-or-later)
  - Search by title, name or registration number, with filters and verdict badges.
  - Record pages: verdict with reasons, parsed fields, the renewal search year by year,
    linked renewals and possible matches, each beside a crop of the scan and a deep-zoom
    IIIF viewer (OpenSeadragon) with the entry highlighted.
  - Proofreading queue with field preview, and a reviewer flow that accepts corrections,
    re-parses the entry and updates verdicts immediately.
  - Public Domain Day pages for 2027–2046, coverage, about and CC0 data downloads.
  - JSON API with OpenAPI docs, a IIIF Image API 3.0 server for local scans, `/healthz`
    with version, build number and commit.
  - Content Security Policy and security headers, CSRF tokens, a honeypot and rate limits;
    light and dark themes; no external fonts, scripts or trackers.
- **Delivery**
  - Docker image (website and pipeline, Tesseract included) and Docker Compose stack.
  - CI: Ruff, strict mypy, tests on Python 3.11–3.13 with PostgreSQL and Tesseract,
    package builds, a Compose smoke test of the image, and `edge`/`build-N` images on
    every push to `main`.
  - Tag-driven releases: version check, wheels and sdists with SHA256 sums, build
    provenance attestations, a multi-tag GHCR image and GitHub release notes from this
    changelog.
  - Manual ingest workflow for real volumes, a 1 January Public Domain Day workflow,
    CodeQL and Dependabot.

[Unreleased]: https://github.com/lobojoel2003/Unrenewed/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/lobojoel2003/Unrenewed/releases/tag/v0.1.0
