# Test constants copy text the templates or snapshots hold

Status: needs-triage

Raised by the 2026-12-22 retro.

## Problem

One change to a template needs the same edit by hand in test literals.

## Evidence

Three sightings from 2026-12-19 to 2026-12-21:

- `SPACE_LINES` in `tests/unit/bakelib/spaces/base/test_managed_content.py` copies the lines of `_get_gitignore_lines`.
- Changing one generated `if:` took about 15 edits of literal job texts in `tests/unit/bakelib/spaces/github_actions/test_zerv_flow.py`, which the snapshots already pin.

## Proposal

Build `SPACE_LINES` from `_get_gitignore_lines`, and drop the literals in `test_zerv_flow.py` that a snapshot pins. Keep the literals that test a condition, and `DEPLOY_NPM`: the rendered `deploy-npm.yml` has no snapshot, so that literal is its only pin.
