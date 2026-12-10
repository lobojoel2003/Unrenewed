<p align="center">
  <img src="docs/images/logo.svg" width="440" alt="Unrenewed">
</p>

<p align="center">
  <strong>Find 1931–1949 US songs whose copyright was never renewed.</strong><br>
  Search the US Copyright Office's music catalogs, see every parsed record beside its scanned page,<br>
  and get a plain verdict with the reasons behind it.
</p>

<p align="center">
  <a href="https://github.com/lobojoel2003/Unrenewed/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/lobojoel2003/Unrenewed/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://github.com/lobojoel2003/Unrenewed/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/lobojoel2003/Unrenewed?sort=semver&amp;display_name=tag"></a>
  <a href="https://github.com/lobojoel2003/Unrenewed/pkgs/container/unrenewed"><img alt="Container image" src="https://img.shields.io/badge/ghcr.io-unrenewed-2f5d8a?logo=docker&amp;logoColor=white"></a>
  <img alt="Python 3.11 to 3.13" src="https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-1d6648">
  <br>
  <a href="pipeline/LICENSE"><img alt="Pipeline: Apache-2.0" src="https://img.shields.io/badge/pipeline-Apache--2.0-8b3a12"></a>
  <a href="LICENSE"><img alt="Website: AGPL-3.0" src="https://img.shields.io/badge/website-AGPL--3.0-8b3a12"></a>
  <a href="data/LICENSE"><img alt="Data: CC0" src="https://img.shields.io/badge/data-CC0-8b3a12"></a>
</p>

<p align="center">
  <a href="#why-this-exists">Why</a> ·
  <a href="#what-you-get">What you get</a> ·
  <a href="#how-a-verdict-is-reached">Verdicts</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#releases-versions-and-builds">Releases</a> ·
  <a href="docs/">Docs</a>
</p>

<p align="center">
  <img src="docs/images/screenshot-record.png" width="900" alt="A record page: the verdict 'Likely public domain' with its reasons, the parsed registration, and the scanned catalog page with the entry highlighted">
</p>

> [!NOTE]
> The screenshots show the built-in **demo**: invented records printed on synthetic catalog
> pages and read back by the real OCR pipeline. The site labels demo data everywhere. Real
> volumes are processed by the [ingest workflow](#process-real-catalog-volumes).

## Why this exists

US works published from 1931 to 1963 kept their copyright only if someone filed a renewal 28
years later. A song published in 1938 with no renewal is in the public domain today, which
matters to community choirs, school bands, arrangers, teachers and filmmakers.

Most were never renewed: a 1961 Copyright Office study found that fewer than 15% of registered
copyrights had been ([Wikipedia](https://en.wikipedia.org/wiki/Copyright_renewal_in_the_United_States)).
Checking is the hard part. Renewals filed from 1958 to 1977, which cover music published 1931 to
1949, exist only as scanned pages of the *Catalog of Copyright Entries*.

| Existing tool | What it covers |
| --- | --- |
| [NYPL catalog search](https://cce-search.nypl.org/about) | Book registrations and renewals; music only in all-class renewals from 1978 on |
| [The Online Books Page](https://onlinebooks.library.upenn.edu/cce/) | Links to the volumes as page scans; notes that Stanford's renewal database is books only |
| [cce-python](https://github.com/leonardr/cce-python), [cce-renewals](https://github.com/tfmorris/cce-renewals) | Books only |

Nothing free and searchable covered music renewals before 1978. Unrenewed does, and every
answer can be checked against the page it came from. Each 1 January, more songs join the
public domain: on **1 January 2027**, renewed songs from 1931 become free.

## What you get

<table>
  <tr>
    <td width="50%"><img src="docs/images/screenshot-search-unrenewed.png" alt="Search results for unrenewed 1938-1939 registrations, each with a scan crop and a verdict badge"></td>
    <td width="50%"><img src="docs/images/screenshot-record-renewed.png" alt="A renewed song: in copyright until the end of 2033, with the renewal entry's scan"></td>
  </tr>
  <tr>
    <td><b>Search</b> titles, composers, lyricists, claimants or numbers (<code>EP89964</code>, <code>E pub. 89964</code>, <code>R374512</code>). Trigram matching finds OCR-damaged titles. Filter to unrenewed works only.</td>
    <td><b>Records</b> show the original registration, the renewal search year by year, linked renewals and look-alike titles, each with a crop of the scan and a deep-zoom IIIF viewer.</td>
  </tr>
  <tr>
    <td><img src="docs/images/screenshot-proofread.png" alt="The proofreading queue: scan crops next to machine-read text"></td>
    <td><img src="docs/images/screenshot-public-domain-day.png" alt="Public Domain Day 2027: renewed songs from 1931"></td>
  </tr>
  <tr>
    <td><b>Proofreading.</b> Entries that OCR found hard wait in a queue. Volunteers fix the text against the scan (no account needed); reviewers accept, and the verdict updates at once.</td>
    <td><b>Public Domain Day.</b> Each 1 January the site lists the renewed songs whose 95 years just ended, and a scheduled workflow publishes the list as a release.</td>
  </tr>
  <tr>
    <td><img src="docs/images/screenshot-record-dark.png" alt="Record page in dark mode"></td>
    <td><img src="docs/images/screenshot-home.png" alt="Home page with search and the Public Domain Day countdown"></td>
  </tr>
  <tr>
    <td><b>Dark mode, mobile, keyboard and screen reader friendly.</b> No external fonts, scripts or trackers.</td>
    <td><b>Open data and API.</b> CC0 CSV/JSONL with a Frictionless data package, a JSON API with OpenAPI docs, and a IIIF Image API for local scans.</td>
  </tr>
</table>

## How a verdict is reached

Every verdict comes with its reasons, so you can see exactly why. For a typical entry:

> **Likely public domain.** Published 1938 in the US, registered, no renewal found in the 1965
> and 1966 volumes: likely public domain.

| Situation | Verdict |
| --- | --- |
| Published 95+ calendar years ago | **Public domain**, renewed or not |
| Published in the US 1931–1949, no renewal in the 27th–28th year volumes | **Likely public domain**, free since the 28th year |
| A renewal cites the registration | **In copyright** until 31 December of the 95th year |
| Registered as published abroad (`EF`, `E for.`), no renewal | **Probably restored** on 1 January 1996 (URAA) |
| Renewal volumes not processed, a similar title renewed, or uncertain OCR | **Needs a closer look** |
| Published 1950–1963 / 1964–1977 | **Outside this catalog** / **In copyright** (automatic renewal) |

Warnings travel with every verdict: **later arrangements** and editions can have their own
copyright; **sound recordings** are separate rights (Music Modernization Act terms); songs from
**films, shows and collections** may be covered by the larger work's renewal. Verdicts explain
the catalog record; they are not legal advice. Details: [docs/verdicts.md](docs/verdicts.md).

## Quick start

### With Docker (website + demo data in two commands)

```bash
docker compose up -d
```

```bash
docker compose run --rm pipeline unrenewed demo
```

Open <http://localhost:8000>. The demo renders synthetic catalog pages, OCRs them with
Tesseract, parses, links and loads them: the whole pipeline in under a minute.

### From source

You need Python 3.11+, [uv](https://docs.astral.sh/uv/), PostgreSQL 14+ and Tesseract 4+
(`apt install tesseract-ocr` or `brew install tesseract`).

```bash
uv sync
```

```bash
export DATABASE_URL=postgresql://unrenewed:unrenewed@localhost:5432/unrenewed
```

```bash
uv run unrenewed demo
```

```bash
uv run unrenewed-web --reload
```

### Process real catalog volumes

```bash
uv run unrenewed discover                  # list CCE music volumes on the Internet Archive
```

```bash
uv run unrenewed ingest cce-1965-music-1 --pages 1-40 --load   # trial run on 40 pages
```

```bash
uv run unrenewed ingest --all --load && uv run unrenewed export --out exports/dataset
```

Or run the **Ingest catalog volumes** workflow from the Actions tab, which does the same on
GitHub's runners and can publish the dataset as a release. See [docs/pipeline.md](docs/pipeline.md).

### Ask from the command line

```bash
uv run unrenewed lookup "lamplighter"
```

```text
1 match(es) for 'lamplighter' (as of 10 December 2026)

#139 When the Lamplighter Sings [DEMO]
   registration: EP183354 24 April 1939
   Silas Quillfeather
   → LIKELY PUBLIC DOMAIN: Published 1939 in the US, registered, no renewal found in the 1966 and 1967 volumes: likely public domain.
```

## How it works

```mermaid
flowchart LR
  F[Fetch page images]
  subgraph Sources
    IA[Internet Archive<br>IIIF manifests]
    LS[Local scans<br>or demo pages]
  end
  IA --> F
  LS --> F
  F --> O[OCR<br>Tesseract / hOCR]
  O --> LA[Layout<br>heads, columns, indents]
  LA --> A[Assemble entries<br>across columns and pages]
  A --> P[Parse fields<br>title, credits, ©, dates, numbers]
  P --> J[(entries.jsonl)]
  J --> DB[(PostgreSQL<br>full-text + trigram)]
  DB --> K[Link renewals<br>to registrations]
  K --> V{Verdict engine}
  V --> W[Website and API]
  W --> Q[Proofreading queue] -->|accepted| DB
  DB --> X[CC0 export] --> R[Releases and<br>Public Domain Day]
```

| Part | Where | Licence |
| --- | --- | --- |
| Pipeline: OCR, layout, parsing, linking, verdicts, export, CLI | [`pipeline/`](pipeline) (`unrenewed`) | Apache-2.0 |
| Website: search, records, IIIF viewer, proofreading, API | [`web/`](web) (`unrenewed-web`) | AGPL-3.0-or-later |
| Dataset and volume catalog | [`data/`](data), [`catalog/`](catalog) | CC0-1.0 |

Design notes, data model and trade-offs: [docs/architecture.md](docs/architecture.md).

### Command line

| Command | What it does |
| --- | --- |
| `unrenewed discover` | Find CCE music volumes on the Internet Archive and write `catalog/volumes.toml` |
| `unrenewed ingest VOL… [--pages A-B] [--load]` | Fetch, OCR, analyse and parse volumes into `work/<vol>/entries.jsonl` |
| `unrenewed load VOL…` / `link` | Load parsed volumes into PostgreSQL / re-link renewals |
| `unrenewed demo` | Build, OCR and load the synthetic demo volumes |
| `unrenewed lookup QUERY [--json]` | Search and print verdicts |
| `unrenewed export --out DIR` | Write the CC0 dataset (CSV, JSONL, `datapackage.json`) |
| `unrenewed newly-free --year 2027 [--dataset DIR]` | Renewed songs entering the public domain that year (Markdown, CSV, JSON) |

### Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | `postgresql://unrenewed:unrenewed@localhost:5432/unrenewed` | PostgreSQL connection |
| `UNRENEWED_SECRET_KEY` | random per process | Signs session cookies (set it in production) |
| `UNRENEWED_REVIEW_TOKEN` | unset (review off) | Token reviewers use to sign in and accept corrections |
| `UNRENEWED_IMAGE_ROOT` | `./work` | Where locally stored page images live |
| `UNRENEWED_SITE_URL` | unset | Public URL, used for links and secure cookies |
| `UNRENEWED_IIIF_ORIGINS` | `https://iiif.archive.org` | Image servers allowed by the Content Security Policy |
| `UNRENEWED_AS_OF` | today | Fix "today" (tests, reproducible screenshots) |

Deployment notes: [docs/deployment.md](docs/deployment.md).

## Releases, versions and builds

- **Versions** follow [Semantic Versioning](https://semver.org/). Both packages always share
  one version, checked in CI by `scripts/release.py check`. Changes are logged in
  [CHANGELOG.md](CHANGELOG.md).
- **Build numbers** are the CI run number. They are stamped into the wheels and the container
  image and shown in the site footer (`v0.1.0 · build 42 · 1a2b3c4`), `unrenewed --version`
  and `/healthz`.
- **Tags** `vX.Y.Z` trigger the release workflow: version check, full CI, wheels and sdists
  with `SHA256SUMS` and provenance attestations, a container image tagged `X.Y.Z`, `X.Y`,
  `latest` and `build-N`, and a GitHub release with notes taken from the changelog.
- **Every push to `main`** publishes `ghcr.io/lobojoel2003/unrenewed:edge` and `:build-N`.

```bash
docker pull ghcr.io/lobojoel2003/unrenewed:latest
```

How to cut a release: [docs/releasing.md](docs/releasing.md).

## Development

```bash
uv sync
```

```bash
export UNRENEWED_TEST_DATABASE_URL=postgresql://unrenewed:unrenewed@localhost:5432/unrenewed_test
```

```bash
uv run pytest --cov
```

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy
```

The test suite covers parsing, layout, linking and verdict rules, OCR on synthetic
pages, PostgreSQL search and loading, the CLI, every page and API route, the IIIF server and
the full proofread → review → verdict loop. Database tests skip without
`UNRENEWED_TEST_DATABASE_URL`; OCR tests skip without Tesseract.

## Status and limitations

- The parser and layout analysis follow the catalogs' documented conventions and are tested on
  synthetic pages in that style. Real volumes vary by era and print quality: expect to set
  section page ranges and to proofread. Uncertain entries are flagged, not guessed.
- A verdict is only as good as the catalog and its reading. Every record shows its scan so
  anyone can check it.
- US copyright only. Not legal advice.

## Contributing

Proofreading needs no code: open any instance's **Proofread** page. For code, see
[CONTRIBUTING.md](CONTRIBUTING.md); for OCR mistakes in a published dataset, open an
[OCR error report](https://github.com/lobojoel2003/Unrenewed/issues/new?template=ocr-error.yml).
Security issues: [SECURITY.md](SECURITY.md).

## Licence

- Pipeline (`pipeline/`): [Apache License 2.0](pipeline/LICENSE)
- Website (`web/`, and this repository as a whole unless stated): [GNU AGPL 3.0 or later](LICENSE)
- Dataset and catalog (`data/`, `catalog/`, exports): [CC0 1.0](data/LICENSE). The *Catalog of
  Copyright Entries* is a US government work.
- Bundled [OpenSeadragon](https://openseadragon.github.io/) 6.1.1: [BSD-3-Clause](web/src/unrenewed_web/static/vendor/openseadragon/LICENSE.txt)
