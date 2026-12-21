# 15: Split into RootDeployEventsSpace and UnitDeployEventsSpace

Status: resolved

**Blocked by:** None (can start immediately). Blocks 16, 17 and 18.

## What to build

Comment 2 and "The two Spaces" of [`recording-redesign.md`](../recording-redesign.md). `RootDeployEventsSpace` (no deployable base) holds `_get_deploy_units()`, `check-regressed-in`, `deploy-report`, `record-deploy-events` until ticket 16 removes it, `deploy_events_keep_days`, `deploy_events_fix_window_days`, `_records_deploy_events()` and `SubDeployUnitsHook`. `UnitDeployEventsSpace` (deployable) holds the capture and `check-deploy-units`, which checks the bakebook's own units. Both read `bake_data_branch`. Recording behaviour is unchanged in this ticket. Move every doc and zerv flow line that says "when the bakebook lists `DeployEventsSpace`" to `RootDeployEventsSpace`, and switch bakefile's own `bakefile.py` to list both. `DeployEventsSpace` goes, with no alias (decision 16).

Answer comment 2's open point (decision 25) in the spec's Further Notes: does a stray `bake deploy` at a root with no deploy steps write a `deployed` event in CI today?

## Acceptance criteria

- [x] A bakebook listing only `RootDeployEventsSpace` has `deploy-report` and `check-regressed-in`, and no `deploy`, `check-deploy` (ticket 17 adds a stepped one), `destroy`, build command or `check-deploy-units`.
- [x] A SubBakebook listing only `UnitDeployEventsSpace` records `deployed` and check events as today, and `bake foreach check-deploy-units` from a `MetaBakebook` root passes and fails as today.
- [x] A standalone bakebook listing both has every command and records as today; the zerv flow renders the same workflows as with `DeployEventsSpace` (snapshots unchanged apart from names).
- [x] `_get_deploy_units()` on a `MetaBakebook` root listing `RootDeployEventsSpace` still includes each SubBakebook's units, whatever the base order.
- [x] `docs/site/bakelib/spaces.mdx`, `docs/site/bakelib/meta-bakebook.mdx` and `docs/site/bakelib/managed-content.mdx` name the two Spaces and no longer `DeployEventsSpace`; the stray-deploy question is answered in the spec's Further Notes.

## Tests

- Unit, `tests/unit/bakelib/spaces/deploy_events/`: the commands each class exposes; units at a root and in a SubBakebook; both base orders with `MetaBakebook`.
- Unit, `test_zerv_flow.py`: the opt-in hook read from `RootDeployEventsSpace`.

## Comments

- 2026-12-21, implement run: built as specified. `check-deploy-units` checks the bakebook's own units only, a root with no deployable base takes `service_name` or `default` as its own unit, `deploy_failure_reaches_users` waits for ticket 16, and the stray-deploy answer (yes with a stepped deployable base, no otherwise) is in the spec's Further Notes.
