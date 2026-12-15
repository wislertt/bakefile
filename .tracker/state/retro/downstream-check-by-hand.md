# Checking a downstream repo against local bakefile is done by hand

Label: Repeated work
Seen: 2026-12-15
Missed: 0

The zerv check copied zerv to `/tmp` with `rsync --exclude target --exclude node_modules --exclude .venv`, then pointed its `pyproject.toml` `[tool.uv.sources]` at this worktree and edited its mixin and test file by hand.
