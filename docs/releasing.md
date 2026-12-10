# Versions, builds and releases

## Versioning

- One [semantic version](https://semver.org/) covers both packages (`unrenewed`,
  `unrenewed-web`) and the container image. It lives in `pipeline/pyproject.toml`,
  `web/pyproject.toml` (including its exact `unrenewed==X.Y.Z` pin) and the root
  `pyproject.toml`.
- `python scripts/release.py check` fails if they disagree or `CHANGELOG.md` has no section for
  the version. CI runs it on every push.
- Patch releases fix bugs, minor releases add features or change parsing in a compatible way,
  major releases change the database schema incompatibly or the CLI/API contracts.

## Build numbers

Every CI run has a build number (`github.run_number`). `scripts/release.py stamp` writes it,
with the commit and time, to `pipeline/src/unrenewed/_build.json` before packaging, and the
Dockerfile receives it as `BUILD_NUMBER`. It appears in:

- `unrenewed --version` → `unrenewed 0.1.0 (build 42, 1a2b3c4)`
- the website footer and the `X-Unrenewed-Version` response header
- `/healthz` → `{"version": "0.1.0", "build_number": "42", "commit": "…"}`
- image tags `build-42` and the OCI label `io.github.lobojoel2003.unrenewed.build-number`

At run time `UNRENEWED_BUILD_NUMBER`, `UNRENEWED_GIT_SHA` and `UNRENEWED_BUILD_DATE` override
the stamped values.

## Container tags

| Tag | Published by |
| --- | --- |
| `X.Y.Z`, `X.Y`, `latest` | release workflow (no `latest` for pre-releases) |
| `build-N` | every release and every push to `main` |
| `edge`, `sha-abc1234` | every push to `main` |

## Cutting a release

1. Make sure `main` is green.
2. Move the notes from `## [Unreleased]` and bump the version:

   ```bash
   python scripts/release.py bump 0.2.0
   ```

   This edits the three `pyproject.toml` files, opens a `## [0.2.0] - <date>` section in the
   changelog with compare links, and refreshes `uv.lock`. Edit the changelog section.
3. Commit and tag:

   ```bash
   git commit -am "Release 0.2.0" && git tag -a v0.2.0 -m "Unrenewed 0.2.0" && git push origin main v0.2.0
   ```

4. The **Release** workflow verifies the tag, runs the full CI, builds wheels and sdists with
   `SHA256SUMS` and provenance attestations, pushes the image to
   `ghcr.io/lobojoel2003/unrenewed`, and creates the GitHub release with the changelog section
   as notes. Versions with a suffix (`0.2.0-rc.1`) become pre-releases.

   Publishing the release from GitHub's *Draft a new release* page works too: the workflow
   finds the existing release, attaches the files and fills in its title and notes.

## Other scheduled outputs

- **Dataset releases** (`dataset-YYYYMMDD-N`) come from the manual *Ingest catalog volumes*
  workflow with *publish* ticked. They are never marked as the latest release.
- **Public Domain Day releases** (`public-domain-day-YYYY`) are created on 1 January by the
  *Public Domain Day* workflow from the newest dataset release. Set the repository variable
  `UNRENEWED_SITE_URL` to link entries to a live site.
