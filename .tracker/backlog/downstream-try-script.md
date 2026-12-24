# A script to try this checkout in a downstream repo

Status: needs-triage

Label: Repeated work. Sightings: 2026-12-15, 2026-12-21, 2026-12-24.

Trying local bakefile in another repo is still done by hand:

- 2026-12-15: zerv was copied to `/tmp` with `rsync`, its `[tool.uv.sources]` pointed at the worktree, and its mixin and test file edited.
- 2026-12-21: an upgrade from an older settings layout took `git archive <old commit> src` and `PYTHONPATH`, synced once before and once after. No test helper swaps a package template between two syncs.
- 2026-12-24: a MetaBakebook needed a `.venv` with this checkout in the root and in each SubBakebook.

`tests/_docs/try-a-space.md`, "In a scratch or downstream repo", already documents the steps (added by the 2026-12-14 retro), and the work is still repeated. So the fix needs a stronger enforcer than text: a script that sets up the downstream copy.
