# Architecture

Unrenewed has three parts with three licences:

- **Pipeline** (`pipeline/`, package `unrenewed`, Apache-2.0): turns scans into records,
  links them and decides verdicts. Usable as a library and a CLI.
- **Website** (`web/`, package `unrenewed-web`, AGPL-3.0-or-later): FastAPI + Jinja templates
  over the same PostgreSQL database. It imports the pipeline for queries and verdicts.
- **Data** (`data/`, `catalog/`, exports, CC0): the volume catalog and the exported dataset.

## Pipeline stages

| Stage | Module | Input → output |
| --- | --- | --- |
| Catalog | `catalog.py` | `catalog/volumes.toml` (or `unrenewed discover`) → `Volume` objects |
| Fetch | `iiif.py` | IIIF v2/v3 manifest → page images (≤ 2600 px), canvas sizes and image services |
| OCR | `ocr.py` | image → `PageOcr` (words with boxes and confidence), cached as JSON per page |
| Layout | `layout.py` | words → running head, page label, columns, lines, entry blocks, headings |
| Assembly | `assemble.py` | page layouts → entries in reading order, tagged registration/renewal, continuations merged |
| Parsing | `parse.py`, `regnum.py`, `dates.py` | entry text → title, credits, claimants, numbers, dates, issues |
| Ingest | `ingest.py` | writes `work/<volume>/pages.jsonl`, `entries.jsonl`, `summary.json` |
| Load | `db/load.py` | JSONL → PostgreSQL, re-applying accepted corrections by position key |
| Link | `linking.py`, `db/load.py` | renewals ↔ registrations with method and score |
| Verdict | `verdict.py` | `WorkFacts` → `Verdict` (status, headline, summary, reasons, warnings) |
| Export | `export.py` | database → CSV/JSONL/`datapackage.json`; yearly Public Domain Day lists |

Ingest writes plain files and does not touch the database, so runs are reproducible, cacheable
in CI and reviewable before loading.

### Coordinates

OCR may run on a downsized copy of a page. Word boxes are scaled back to the IIIF canvas size
before layout, so every stored box addresses the same pixels the IIIF image service serves.
Crops on the website are plain IIIF region requests (`/x,y,w,h/!900,600/0/default.jpg`).

### Layout heuristics

- **Columns** come from blank vertical strips in the horizontal coverage of all body words.
  Slivers narrower than 18% of the page are merged into a neighbour; printed column rules are
  dropped as noise.
- **Lines** group words by vertical centre within half a median word height.
- **Indent style** (hanging or first-line) is decided per column by which lines more often
  follow a line ending in a full stop. Indentation then marks entry starts, and a vertical gap
  larger than ~0.9 line heights always starts a new entry. A line ending in a registration
  number is *not* treated as an entry end on its own, because renewal entries cite the
  original number mid-entry.
- **Continuations**: a column whose first block does not start an entry is merged into the
  previous block (also across pages), unless that block already ended with a number.
- **Sections**: page ranges in the catalog override everything; otherwise running heads and
  centred all-capital headings containing "RENEWAL" or "INDEX" switch the section.

### Entry keys

Each entry gets a key `seq:column:y/25` from its position on the scan. Corrections store this
key, so re-running OCR on a volume keeps accepted corrections attached to the same entry.

## Data model

```mermaid
erDiagram
  volume ||--o{ page : has
  volume ||--o{ entry : has
  page ||--o{ entry : "first box on"
  entry ||--o{ link : "registration"
  entry ||--o{ link : "renewal"
  entry ||--o{ correction : "proofread by"
  volume {
    text id PK
    int year
    smallint half
    text source
    text archive_id
    bool is_demo
  }
  page {
    bigint id PK
    int seq
    text section
    text image_service
    text image_path
  }
  entry {
    bigint id PK
    text kind
    jsonb boxes
    text text
    text title
    text reg_number
    date reg_date
    text renewal_number
    date renewal_date
    bool needs_review
    bool verified
    tsvector search
  }
  link {
    bigint registration_id
    bigint renewal_id
    text method
    real score
  }
  correction {
    bigint id PK
    text entry_key
    text new_text
    text status
  }
```

Search text is normalised in Python (lower case, no accents or punctuation) into
`title_norm`, `authors_norm` and `claimant_norm`; a generated, weighted `tsvector` (title A,
credits and numbers B, claimant C) backs prefix full-text search, and a trigram index on
`title_norm` catches OCR-damaged titles. Queries that look like registration numbers are
normalised and matched exactly.

## Website

- `pages.py`: home, search, records, coverage, Public Domain Day, about, data downloads.
- `proofread.py`: queue, correction form with preview, reviewer sign-in and decisions.
- `api.py`: JSON API (`/api/search`, `/api/record/{id}`, `/api/stats`,
  `/api/public-domain-day/{year}`), the IIIF Image API 3.0 level 1 server under `/iiif/`, and
  `/healthz`.
- `scans.py`: builds IIIF URLs for local pages (`/iiif/<page>`) or external services
  (Internet Archive).
- `static/js/viewer.js`: OpenSeadragon on the page's IIIF service with the entry highlighted.

Security: a strict Content Security Policy (scripts from self only; image origins limited to
the site and configured IIIF servers), session cookies signed with `UNRENEWED_SECRET_KEY`,
CSRF tokens on every form, a honeypot and per-address rate limits on corrections and
reviewer sign-in, constant-time token comparison, and path checks on local image files.

## Demo data

`unrenewed.demo` renders invented entries (titles, people and publishers are made up) in the
catalog's typography, two columns with hanging indents, a running head, mild noise and skew,
and a "synthetic demo page" notice on every page. It then runs the real OCR, layout, parsing
and linking. The ground truth is stored next to the pages and the test suite requires 90% of
entries to parse exactly. Demo volumes are flagged and labelled on every page of the site.
