# 02: Files-only Spaces fail at load when managed content is off

**What to build:** A Space whose only job is writing files carries a marker, and a bakebook that lists one while managed content is off fails when bake loads `bakefile.py`, so a Space can never silently write nothing (spec: Load checks, user stories 15, 16, 21; ADR 0015).

**Blocked by:** 01

**Status:** resolved

- [x] A files-only marker (class attribute) is set on the zerv flow, security and Renovate Spaces; `GitHubActionsSpace` and `DvcSpace` do not carry it
- [x] With the switch off, defining a bakebook that lists a marked Space raises at class definition, naming the Space and both fixes (turn the switch on, or remove the Space); for zerv flow it says `GitHubActionsSpace` keeps actionlint and pin bumps
- [x] With the switch on, the same bakebooks load
- [x] A new Space only needs the marker to be covered; the check lives in `BaseSpace`'s subclass-init hook

## Comments

- 2026-12-04: Done.
    - The marker is `files_only: ClassVar[bool]` on `BaseSpace` (default `False`), set to `True` on `ZervFlowGitHubActionsSpace`, `SecurityGitHubActionsSpace` and `RenovateSpace`. The check is `_check_files_only(cls)` in `space.py`, called from `BaseSpace.__pydantic_init_subclass__` after the switch is read; it raises `TypeError` like the old leftover-flag error.
    - A class that sets `files_only = True` in its own body declares a files-only Space and is not checked; that is how bakelib defines the three Spaces with the switch off, and how a shared Space built on zerv flow (a company Space) stays loadable without turning the switch on. Bakebooks built on it are still checked.
    - The second-fix hint is derived, not hard-coded: the nearest public Space a marked Space builds on that is not itself marked (other than `BaseSpace`). Zerv flow and security both get "list `GitHubActionsSpace` instead to keep its lint and update steps"; Renovate gets none. It says "lint and update steps" rather than "actionlint and pin bumps" so the wording holds for any Space.
    - Test stand-ins of a Space (`_concrete` in `bakelib.managed_content.testing`, `_bakebook_of` in `test_migration.py`) copy the Space's `files_only`, since they are the Space, not a bakebook listing it. The zerv flow Spaces in `test_templates.py` build on a switch-on `ManagedFlow`.
    - Tests: `tests/unit/bakelib/spaces/base/test_files_only.py`.
