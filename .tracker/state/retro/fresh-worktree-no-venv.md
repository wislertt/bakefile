# A fresh worktree has no `.venv`

Label: Automated checks
Seen: 2026-12-20 (`dora/debriefs/2026-12-20-08-implement.md`)

In a worktree made by `orca worktree create`, `uv run pytest` paths fail until `uv sync --frozen` runs.
