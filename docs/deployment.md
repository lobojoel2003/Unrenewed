# Deployment

## Docker Compose

```bash
cp .env.example .env    # then edit the secrets
```

```bash
docker compose up -d
```

```bash
docker compose run --rm pipeline unrenewed ingest --all --load
```

The stack has PostgreSQL 16, the website on port 8000, and a `pipeline` service for one-off
commands. Volumes: `pgdata` (database) and `work` (downloaded scans, OCR caches, local page
images). The website migrates the schema on start (`UNRENEWED_MIGRATE=0` turns that off).

## Settings

| Variable | Notes |
| --- | --- |
| `DATABASE_URL` | Required in production |
| `UNRENEWED_SECRET_KEY` | Long random string. Without it sessions reset on restart |
| `UNRENEWED_REVIEW_TOKEN` | Enables reviewing. Share it only with reviewers; rotate by changing it |
| `UNRENEWED_SITE_URL` | `https://…` makes session cookies secure and fixes links in Markdown exports |
| `UNRENEWED_IMAGE_ROOT` | Folder holding local page images (`/data/work` in the image) |
| `UNRENEWED_IIIF_ORIGINS` | Space-separated image servers the CSP allows (default: the Internet Archive) |
| `UNRENEWED_POOL_MAX` | Database connections per process (default 10) |
| `WEB_CONCURRENCY`, `HOST`, `PORT` | Uvicorn workers and bind address |
| `FORWARDED_ALLOW_IPS` | Proxies trusted for `X-Forwarded-*` (set to your proxy's address) |

## Behind a reverse proxy

Terminate TLS at the proxy and forward to port 8000. Scans of Internet Archive volumes are
loaded by the browser straight from the Internet Archive's IIIF server; local scans and demo
pages are served by the site under `/iiif/` with a one-day cache header, which a proxy cache
can honour.

## Health and monitoring

`GET /healthz` returns 200 with the version, build number and commit when the database is
reachable, 503 otherwise. The container's `HEALTHCHECK` uses it.

## Backups

Back up the `pgdata` volume (or `pg_dump`). The `correction` table holds volunteers' work and
cannot be regenerated; everything else can be rebuilt from the scans with the pipeline.
