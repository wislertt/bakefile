# Checking a downstream repo or an upgrade against local bakefile is done by hand

Label: Repeated work
Seen: 2026-12-15
Seen: 2026-12-21 (`dora/debriefs/2026-12-21-16-follow-up.md`)

The zerv check copied zerv to `/tmp` with `rsync --exclude target --exclude node_modules --exclude .venv`, then pointed its `pyproject.toml` `[tool.uv.sources]` at this worktree and edited its mixin and test file by hand.

Reproducing an upgrade from an older settings layout took `git archive <old commit> src` and `PYTHONPATH`, synced once before and once after; no test helper swaps a package template between two syncs.
