# unrenewed (pipeline)

The data pipeline behind [Unrenewed](https://github.com/lobojoel2003/Unrenewed): it reads scanned
volumes of the US Copyright Office's *Catalog of Copyright Entries* (music), runs OCR, finds
the entries on each page, parses registrations and renewals, links each renewal to the
registration it renews and explains, for every work, whether it is likely to be in the public
domain.

```bash
pip install unrenewed           # or: uv tool install unrenewed
unrenewed demo                  # build a synthetic demo database end to end
unrenewed lookup "lamplighter"  # search it from the command line
```

See the [project README](https://github.com/lobojoel2003/Unrenewed#readme) and
[docs/pipeline.md](https://github.com/lobojoel2003/Unrenewed/blob/main/docs/pipeline.md).

Licensed under the Apache License 2.0.
