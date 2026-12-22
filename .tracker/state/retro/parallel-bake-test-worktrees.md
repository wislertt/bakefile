# Nothing stops two worktrees running `bake test` at once

Label: Automated checks
Seen: 2026-12-21 (`2026-12-21-sign-data-branch.md`)

`bake test` caps its own workers (`--maxprocesses 2` in `src/bakelib/spaces/python/space.py`), but starts beside another worktree's pytest run on the same machine.
