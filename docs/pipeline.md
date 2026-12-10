# Running the pipeline on real volumes

## 1. Build the volume catalog

```bash
uv run unrenewed discover
```

This queries the Internet Archive's `copyrightrecords` collection for music volumes from
1931–1949 (registrations) and 1958–1977 (renewals) and writes `catalog/volumes.toml`. Review
it:

- remove duplicate scans of the same volume;
- where the renewal section is not marked by running heads, add page ranges:

```toml
[[volume]]
id = "cce-1965-music-1"
# …
sections = [{ kind = "renewals", pages = "1201-1340" }, { kind = "other", pages = "1341-1500" }]
```

Volumes can also come from any IIIF manifest (`source = "iiif"`, `manifest_url = "…"`) or a
folder of page images (`source = "local"`, `image_dir = "…"`).

## 2. Try a few pages first

```bash
uv run unrenewed ingest cce-1965-music-1 --pages 1201-1220
```

Look at `work/cce-1965-music-1/entries.jsonl` and `summary.json`: entries per page, how many
were flagged for review, and the `issues` each flagged entry reports (`no date`, `no renewal
number`, …). Load it and check a few records on the site against their scans:

```bash
uv run unrenewed load cce-1965-music-1 && uv run unrenewed-web
```

## 3. Run everything

```bash
uv run unrenewed ingest --all --load
```

Scans and OCR are cached under `work/`, so re-runs only redo what changed. Re-loading a volume
keeps its accepted proofreading corrections.

On GitHub, the **Ingest catalog volumes** workflow (Actions → Run workflow) runs the same
steps on a runner with PostgreSQL and Tesseract, caches `work/` between runs, uploads the
dataset as an artifact and, with *publish* ticked, creates a `dataset-YYYYMMDD-N` release.

## 4. Export

```bash
uv run unrenewed export --out exports/dataset
```

writes `entries.csv`, `entries.jsonl` (with page boxes, credits and claimants), `links.csv`
and a Frictionless `datapackage.json`, all CC0.

## OCR engines

| Engine | Use |
| --- | --- |
| `tesseract` (default) | Runs Tesseract on each page image. Install `tesseract-ocr` |
| `hocr` | Reads `<page>.hocr` next to each image, e.g. the Internet Archive's own OCR split per page |

Other engines (a vision model, a commercial OCR service) only need to return words with boxes:
implement `OcrEngine.recognize(image_path) -> PageOcr` in `ocr.py`.

## Tuning layout

`LayoutConfig` in `layout.py` holds the thresholds: header and footer bands, minimum gutter
width, minimum column width, the vertical gap that starts an entry, and the indent that counts
as indented. The defaults suit 300 dpi scans of two- and three-column pages.

## Troubleshooting

| Symptom | Likely cause |
| --- | --- |
| Whole pages parsed as one entry | Gutter not found: lower `min_gutter_frac`, or the scan is skewed |
| Every line becomes an entry | Indent style misjudged on a page of one-line entries; check `indent_chars` |
| Renewals loaded as registrations | Section not detected: add a `sections` range to the catalog |
| Many `no date` issues | Unusual date style or heavy OCR damage: compare `ocr_text` with the scan and extend `dates.py` |
