# Unrenewed dataset

Machine-read entries from the US Copyright Office's *Catalog of Copyright Entries* (music):
registrations of works published 1931–1949 and the renewals filed for them from 1958 to 1977,
with each renewal linked to the registration it renews.

The catalog is a work of the US government. This dataset is dedicated to the public domain
under [CC0 1.0](LICENSE): use it for anything, no permission or attribution needed (a link back
is appreciated).

## Where to get it

- **Releases:** `dataset-YYYYMMDD-N` releases on GitHub carry `dataset.zip`.
- **Any running site:** `/data/entries.csv` and `/data/links.csv`.
- **Yourself:** `unrenewed export --out DIR` from a loaded database.

## Files

| File | Contents |
| --- | --- |
| `entries.csv` | One row per entry: kind, volume, page, title, authors, claimants, numbers, dates, flags, text |
| `entries.jsonl` | The same plus page boxes (`boxes`), parsed `credits` and `claimants` |
| `links.csv` | `registration_id`, `renewal_id`, `method` (`number`, `title+date`, `title`), `score` (0.85+ counts as renewed) |
| `datapackage.json` | [Frictionless](https://specs.frictionlessdata.io/data-package/) descriptor with field types |
| `volumes.toml` | The volumes processed, with their Internet Archive identifiers |

For a **registration**, `reg_number` and `reg_date` are its own number and publication date
(registration date for `EU`). For a **renewal**, they are the original registration it cites,
and `renewal_number`/`renewal_date` are the renewal's own.

## Caveats

Entries are read by OCR. `verified` marks entries a proofreader has checked; `ocr_conf` and
`parse_conf` show how sure the machine was. Check the scan (volume + page) before relying on
any single entry.
