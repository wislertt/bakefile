# Pick the project's Python when `VIRTUAL_ENV` belongs to another checkout

Status: needs-triage

Raised on 2026-12-11 in the stepped-commands retro (Automated checks, eight debriefs across three specs).

In a git worktree, the shell inherits the main checkout's `VIRTUAL_ENV`. The launcher finds the project's Python with `uv python find -v` (`src/_bake_launcher/target_python.py`), which prefers an active `VIRTUAL_ENV` over the project's `.venv`, so bake re-invokes under the main checkout's Python and runs its code and templates: `bake lint`, by hand or from the pre-commit hook, reports false `managed-content-drift` or lints another branch. `uv run` ignores a `VIRTUAL_ENV` that does not match the project's `.venv`, with a warning, and picks the right one.

Make the launcher do the same: drop or ignore a `VIRTUAL_ENV` outside the project root when it runs `uv python find`, as `src/bake/ui/run/batch.py` already drops it for the commands bake runs. Then remove the workaround from `CONTRIBUTING.md` (the line telling worktree users to run `env -u VIRTUAL_ENV uv run bake lint`).

To settle: whether bake warns when it ignores `VIRTUAL_ENV`, as `uv run` does, and the bakefile-level case (`uv python find --script`).
