# A fresh worktree has no `.venv`

Label: Automated checks
Seen: 2026-12-20

In a worktree made by `orca worktree create`, `uv run pytest` paths fail until `uv sync --frozen` runs.
