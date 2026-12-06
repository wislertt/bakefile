# 07: Prefactor: move the stdlib-only resolution code into `_bake_launcher`

Status: ready-for-agent
Blocked by: 02

Spec: [../spec.md](../spec.md), phase 4, "Launcher"; [ADR 0018](../../../docs/adr/0018-launcher-outside-the-bake-package.md).

## What to build

Make the launcher change easy before making it. Add the private top-level module `_bake_launcher`, shipped in the same wheel as `bake` and `bakelib`, and move into it, with stdlib imports only: walking up to `bakefile.py`, global `bakefile.py` lookup, reading PEP 723 inline metadata with `tomllib`, finding the project root and lock, and choosing the target Python through `uv python find` including the script-env check. `bake`'s resolution and Python-finding code imports these from the new module, so there is one copy. Entry points do not change yet: users see no difference.

Pieces that need `bake` (console output, environment creation and re-sync) stay in `bake`; the moved functions report what happened (return values or exceptions) rather than printing, and `bake` prints as today.

## Acceptance criteria

- [ ] The built wheel contains the new module (checked by a test or the existing wheel-content check).
- [ ] Importing the module in a fresh isolated interpreter loads only modules in `sys.stdlib_module_names` plus itself (fast test).
- [ ] Existing unit and integration tests pass unchanged, apart from retargeting mocks at the moved functions.
- [ ] No duplicated resolution or PEP 723 parsing logic remains in `bake`.
