# 08: Commented-out-code rule in the Python Space

Status: resolved
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), Checks and folders (story 62).

## What to build

The Python Space's ruff config turns on `ERA001`, so commented-out code fails lint in every Python repo, with or without a Factory. Any hit in bakefile itself is fixed by deleting the dead code, or by rewording a comment the rule misreads.

## Acceptance criteria

- [x] A Python project synced with the Python Space fails `bake lint` on a line of commented-out code.
- [x] bakefile passes `bake lint` with the rule on.
- [x] The doc's "(planned)" mark on the commented-out code line is removed.

## Comments

- `PythonSpace` ships no ruff config file, so the rule is on through `--extend-select ERA001` on the `ruff-check` lint step. It reaches every repo on a Python Space without a sync.
- bakefile had one hit, a dead line in `tests/unit/bake/cli/bakefile/test_export.py`, now deleted.
- In a git worktree `bake lint` still fails its `steering` step on `.git/info/exclude` (named in `tests/README.md`), with or without this change. Every other step passes.
