# 08: Fixed-point steps in BaseSpace

**What to build:** `BaseSpace` offers named steps at fixed points that a Space fills, so work like the managed-content drift check and sync runs at the right moment wherever the Space sits in the class line. Prefactor for 09; no user-visible behaviour change (spec: Named steps in BaseSpace, user stories 13 to 15).

**Blocked by:** 06

**Status:** resolved

- [x] Lint has a named spot before formatting; setup-dev has one before cleaning; update has a sync-with-refresh spot
- [x] Today's managed-content work (drift check, sync, refresh sync) moves into those spots
- [x] Dry-run tests show the drift check before `oxfmt` and the sync before cleaning, also with the contributing Space listed after a stack Space
- [x] All existing tests pass unchanged in behaviour

## Comments

- Four spots, each a method returning an ordered mapping of step name to what it runs: `_get_lint_steps_before_format()` (`LintStep`, spliced into `_get_lint_steps()` before `oxfmt`), `_get_setup_dev_steps_before_clean()`, `_get_update_steps_before_upgrade()` and `_get_update_steps_after_upgrade()` (callables). Update has two spots, not one: managed content also locks before upgrades, so 09 needs that spot too.
- The managed-content layer now sits above `_ToolsSpace` (`BaseSpace(_ManagedContentSpace(_ToolsSpace(_LintSpace(...))))`) and fills the spots as `managed-content-drift`, `managed-content-sync`, `managed-content-lock`, `managed-content-refresh`, each a no-op while the flag is off, so 09 can lift it out as `ManagedContentSpace(BaseSpace)` unchanged.
- Tests (`tests/unit/bakelib/spaces/base/test_fixed_point_steps.py`) use a marker Space filling every spot, listed both before and after `PythonSpace`.
