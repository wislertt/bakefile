# 01: Managed content switch on BaseSpace

**What to build:** Managed content is part of `BaseSpace` again, turned on by `bake_manage_content`, a class variable set in `bakefile.py` and off by default. Everything `ManagedContentSpace` holds folds back into `BaseSpace`; while the switch is off, bake hides the `mc` group, runs no managed-content step and leaves managed files and `bake.lock` alone. This also prepares the ground for every later ticket (spec: Managed content switch, user stories 1 to 14, 17 to 20; ADR 0015).

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] `bake_manage_content` is a class variable on `BaseSpace`, default off; no environment variable or settings source can set it
- [x] The `mc` group and its `lock` and `sync` commands, managed files, managed values and gitignore templates, upstream and lines (with the shared entries) live on `BaseSpace`; the pre-commit config stays on `BaseSpace` for now
- [x] The managed-content drift, sync, lock and refresh steps keep their names and checkpoints and are added only when the switch is on
- [x] Switch off: `mc` hidden from `bake --help`; `bake mc sync` and `bake mc lock` exit with the "managed content is off" error naming how to turn it on
- [x] Switch off: a project folder with managed files and a `bake.lock` is byte-identical after `lint`, `setup-dev` and `update`
- [x] `ManagedContentSpace`, its exports and the leftover-flag load error are deleted; GitHub Actions, Renovate and DVC Spaces build on `BaseSpace`
- [x] `TemplateSuite` and other test helpers work on `BaseSpace` with the switch on; the drift opt-out fixture is replaced by the switch where it now covers it
- [x] This repo's `bakefile.py` sets the switch on and drops `ManagedContentSpace`; `bake mc sync` reports up to date
- [x] Docs examples that build on `ManagedContentSpace` (the bakebook README) updated so they still import

## Comments

- 2026-12-04: For later tickets:
    - The switch and everything `ManagedContentSpace` held now live in `_ManagedContentSpace` (`src/bakelib/spaces/base/_managed_content.py`, renamed from `managed_content.py`), the top private layer: `BaseSpace(_ManagedContentSpace)`, which builds on `_ToolsSpace`. `space.py` holds only `BaseSpace`, so ticket 02 and 03 load checks go in its `__pydantic_init_subclass__`.
    - Read the switch through the classmethod `_manages_content()` (or `cls.bake_manage_content`), never an instance field. A v0.0.94 bakefile that annotates it (`bake_manage_content: bool = True`) makes a pydantic field; `__pydantic_init_subclass__` copies that field's default onto the class, so the class value is right and no settings source can change it. bakelib filters pydantic's "shadows an attribute in parent" warning for that name at import (pytest resets the filter, so a test of the annotated form marks it ignored).
    - The `mc` commands off exit with `EXIT_ERROR` (2) and "managed content is off: set `bake_manage_content = True` on your bakebook class in bakefile.py".
    - The empty gitignore hooks on `_ToolsSpace` are gone; `_get_gitignore_templates()` and `_get_gitignore_lines()` now start on `_ManagedContentSpace` with the shared entries.
    - `_get_pre_commit_hooks()`, `_pre_commit_config()` and `.pre-commit-config.yaml` in `_get_managed_files()` are still on the managed-content layer, for ticket 03 to move to `PreCommitSpace`.
    - `TemplateSuite` sets `bake_manage_content = True` on every offline Space it renders and walks every `BaseSpace` subclass. The `no_managed_content_drift` fixture is deleted. Test helpers: `ManagedSpace` and `ManagedPythonSpace` in `tests/utils/stepped.py` (replacing `ManagedFirst`, `ManagedAfterStack`, `BOTH_MANAGED_ORDERS`); `ManagedFlow` in `test_zerv_flow.py` is the switch-on base of its zerv flow test Spaces.
    - Docs pages under `docs/site/` and `GLOSSARY.md` still name `ManagedContentSpace`; left for ticket 06.
