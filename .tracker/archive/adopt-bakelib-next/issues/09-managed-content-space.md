# 09: ManagedContentSpace

**What to build:** Managed content becomes its own Space that a project lists in its class line. Bare `BaseSpace` has no managed content and no `mc` commands; Spaces that write files inherit it (spec: ManagedContentSpace, user stories 7 to 12, 16; ADR 0010 naming).

**Blocked by:** 08

**Status:** resolved

- [x] `ManagedContentSpace` holds the `mc` group (`lock`, `sync`), assembling and syncing managed content, `BaseSpace`'s three managed files and the methods that only feed them (gitignore and pre-commit hook methods, managed values)
- [x] It fills the fixed-point steps from 08
- [x] `_get_managed_files()` is defined on `ManagedContentSpace`; `GitHubActionsSpace` (so security and zerv flow) and `RenovateSpace` inherit it, and `DvcSpace` does because it adds a pre-commit hook
- [x] `bake_manage_content` and `BAKE_MANAGE_CONTENT` are removed; a bakebook that still defines `bake_manage_content` fails at load with a message to list `ManagedContentSpace`
- [x] Bare `BaseSpace`: `bake --help` shows no `mc` group, and lint and setup-dev still run `oxfmt` and `pre-commit install`
- [x] `TemplateSuite` and other test helpers work without the flag
- [x] A new ADR records managed content as a Space listed in the class line, superseding ADR 0006's toggle
- [x] This repo's own `bakefile.py` and docs (Spaces, managed content) updated; glossary still accurate

## Comments

- `ManagedContentSpace(BaseSpace)` lives in `src/bakelib/spaces/base/managed_content.py`, so template keys stay `bakelib.spaces.base:*` and no `bake.lock` changes. The private `_GitignoreSpace` and `_PreCommitSpace` layers are folded into it.
- `RustSpace` and `BaseNodeSpace` stay on `BaseSpace` (user decision): `_get_gitignore_templates()` and `_get_gitignore_lines()` remain on `BaseSpace` as empty stack hooks they extend with `super()`; `ManagedContentSpace` adds the shared entries and is the only reader, so managed content stays strictly opt-in. Recorded in ADR 0012.
- Leftover `bake_manage_content` raises `TypeError` from `BaseSpace.__pydantic_init_subclass__`, which bake reports as a bakebook load failure. `BAKE_MANAGE_CONTENT` alone is silently ignored (only the field is checked).
- `ManagedContentSpace` must be listed after the Spaces built on it (Python MRO). This repo's `bakefile.py` lists it after `PythonLibSpace`; `bake mc sync` reports up to date.
- The deferred 08 check is in `tests/unit/bakelib/spaces/base/test_fixed_point_steps.py`: with `ManagedContentSpace` before and after `PythonSpace`, lint reports drift before `oxfmt` runs and setup-dev syncs before cleaning.
- Lint tests of Spaces now built on it (GitHub Actions, DVC) use an opt-in `no_managed_content_drift` fixture in `tests/unit/conftest.py`.
- New ADR 0012; ADR 0006 status and rollout amended.
