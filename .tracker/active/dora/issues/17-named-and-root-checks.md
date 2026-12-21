# 17: Named checks, separate check runs and root checks

Status: resolved

**Blocked by:** 15, 16.

## What to build

"Check events" of [`recording-redesign.md`](../recording-redesign.md) (decisions 13 and 15). A `check-deploy` run records one event naming the checks that ran and those that failed (proposed fields `checks` and `failed_checks`), `check-failed` when any failed (decision 18). `bake check-deploy -n --include <check>` keeps its record step and records that run. `RootDeployEventsSpace` gets a stepped `check-deploy`: each step declares `units: set[str] | None` (`None`, the default, is every unit), and the Env comes from `ENV` (decision 19). A root run records one `check-passed` or `check-failed` per covered unit, each with that unit's latest `deployed` version in the Env, read from the storage branch, naming the steps that cover it, pushed in one commit. The canonical file name is unchanged.

## Acceptance criteria

- [x] `bake check-deploy -n --include smoke` runs only `smoke` and the record step, and pushes one event whose checks are `smoke`.
- [x] A run of two checks with one failing records one `check-failed` event naming both checks and the failed one, and the command fails.
- [x] At the root, `ENV=prod bake check-deploy` with a failing step of `units=None` records one `check-failed` per unit `_get_deploy_units()` lists, each at that unit's latest deployed version in `prod`; a step with `units={"a"}` covers only unit `a`; a pass records `check-passed` for each.
- [x] A covered unit with no `deployed` event in the Env records nothing and warns.
- [x] Events with no check names still read.

## Tests

- Unit, `test_capture.py`: the record step under `--no-tiers --include`; the check-name fields; the root's stepped `check-deploy`.
- Integration, against a local bare remote with stored `deployed` events: a root check over all units and over a named set.

## Comments

- 2026-12-21, implement: built on `wislertt/dora-t17-checks`. Departures and details are in the spec's Further Notes ("Ticket 17 as built"). The root's reader takes unit and Env names only from `_get_deploy_units()` and the bakebook, reads only `deploys/<unit>/<env>/` on the fetched storage tip through `run_git`, and trusts a `deployed` event only when it validates under the 64 KiB cap and sits at its own canonical path; any other file is skipped with a warning. It reads a blob whole before the cap, as the lead-time reader does.
