# Run the full CI matrix on a branch before its pull request

Status: needs-triage

Raised by the 2026-12-15 retro, on the second sighting of a Windows-only failure.

## Problem

The managed `ci.yml` runs only on `pull_request`, so the `windows-latest` jobs in `test.yml` first run when a PR opens, and local `bake test` runs on one OS only.

- 2026-12-14: the Windows branch of `src/bakelib/bakebooks/misc/clean.py` runs for real only on that job.
- 2026-12-15: PR 212 failed 7 tests in `tests/unit/bakelib/spaces/node/test_npm_deploy.py` on Windows, because a fake `docker run` split the `--volume` value on every `:` and cut `C:/...` to `C`.

## Proposal

Add a `workflow_dispatch` trigger to the managed `ci.yml` (the triggers are an editable block, so check whether the default or a setting fits), so `gh workflow run ci.yml --ref <branch>` runs the full OS matrix before a PR.
