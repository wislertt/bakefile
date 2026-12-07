# 07: Prefactor: move the stdlib-only resolution code into `_bake_launcher`

Status: resolved
Blocked by: 02

Spec: [../spec.md](../spec.md), phase 4, "Launcher"; [ADR 0018](../../../../docs/adr/0018-launcher-outside-the-bake-package.md).

## What to build

Make the launcher change easy before making it. Add the private top-level module `_bake_launcher`, shipped in the same wheel as `bake` and `bakelib`, and move into it, with stdlib imports only: walking up to `bakefile.py`, global `bakefile.py` lookup, reading PEP 723 inline metadata with `tomllib`, finding the project root and lock, and choosing the target Python through `uv python find` including the script-env check. `bake`'s resolution and Python-finding code imports these from the new module, so there is one copy. Entry points do not change yet: users see no difference.

Pieces that need `bake` (console output, environment creation and re-sync) stay in `bake`; the moved functions report what happened (return values or exceptions) rather than printing, and `bake` prints as today.

## Acceptance criteria

- [x] The built wheel contains the new module (checked by a test or the existing wheel-content check).
- [x] Importing the module in a fresh isolated interpreter loads only modules in `sys.stdlib_module_names` plus itself (fast test).
- [x] Existing unit and integration tests pass unchanged, apart from retargeting mocks at the moved functions.
- [x] No duplicated resolution or PEP 723 parsing logic remains in `bake`.

## Comments

- 2026-12-06: `_bake_launcher` now has `resolution.py` (walk-up, `-C`, global lookup, `BakefileResolution`, `global_bake_dir`), `inline.py` (PEP 723 `read_inline`, `is_standalone_bakefile`) and `target_python.py` (project root and locks, `uv python find` for script and project envs with the pyvenv.cfg check, the import probes, and `find_target_python`, which returns a `TargetPythonLookup` instead of creating envs or printing). `bake.bakebook.get`, `bake.manage.find_python` and `bake.utils.settings` import from it; env creation, re-sync and warnings stay in `bake`. The launcher does not import the `uv` package, so `uv python find` runs through an injected `UvRunner`; bake passes its own `run_uv`. Launcher logs use the logger `bake.launcher`, so `BAKE_LOG`'s `bake=` level still covers them. New tests: `tests/unit/startup/test_launcher_import_budget.py` (stdlib allowlist per module) and `tests/integration/fixtures/test_launcher_in_wheel.py`.
