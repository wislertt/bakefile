# 04: `DeployJob.dry_run` renders a check-only deploy

Status: resolved

**What to build:** A Library maintainer lists `DeployJob("ci", "crates", when="pre-release-label", dry_run=True)` and a pull request checks the Registry upload without uploading. `dry_run` defaults to false.

**Blocked by:** 02

- [x] An inline dry-run job runs `bake deploy --dry-run`, with no auth step, no token and no write grant
- [x] A dry-run caller of a reusable deploy passes `dry_run: true` and is granted no write permission
- [x] `contents: read` is still present
- [x] Tests at the rendered-file seam for an inline and a reusable dry run
- [x] Docs describe `dry_run`
