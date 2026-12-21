# 12: Deploy units in a monorepo of several bakefiles

Status: resolved

**Blocked by:** None (can start immediately). Builds on 08 and 09.

## What to build

A monorepo of services keeps one `bakefile.py` per service below the git root, run by a root `MetaBakebook`. Each Non-root bakebook records its folder as its Deploy unit, and `bake check-regressed-in` at the root knows every unit without running a SubBakebook, as the spec's decisions 20 to 22 and their writer decisions say.

## Files

- `src/bakelib/spaces/base/deployable.py` and `src/bakelib/utils/repo_root.py` (moved from `spaces/base/_repo_root.py`, so `bakelib.bakebooks.meta` can read it): a Non-root bakebook with no `service_name` uses its folder relative to the git root (`services/api`); a Root bakebook keeps Q7's rule. `deploy_unit_in_name()` writes a unit into a file or artifact name, `/` as `~`.
- `src/bakelib/spaces/deploy_events/event.py`: a unit is one or more name segments joined by `/`; `fixes` takes `services/api@vX.Y.Z`.
- `src/bakelib/spaces/deploy_events/space.py`: the workspace file name and `_get_deploy_units()` with the SubBakebooks' units on a `MetaBakebook`; the drift guard, `bake check-deploy-units`.
- `src/bakelib/spaces/github_actions/_deploy_jobs.py`: the artifact name through `deploy_unit_in_name()`.
- `src/bakelib/bakebooks/meta/bakebook.py`: `SubBakebook(..., deploy_units=[...])`, the default unit per matched SubBakebook, and the declared units passed to each SubBakebook run.
- Docs: `docs/site/bakelib/spaces.mdx` ("Deploy events"), `docs/site/bakelib/meta-bakebook.mdx`, `docs/reference/GLOSSARY.md` (Deploy unit).

## Acceptance criteria

- [x] A Non-root bakebook at `services/api` with no `service_name` records unit `services/api`, with an Env or without; with `service_name = "api"` it records `api`; a Root bakebook records `default`, `env` or its `service_name` as before.
- [x] An event with unit `services/api` round-trips, is stored at `deploys/services/api/<env>/...`, its workspace file is `<time>-services~api-<env>-<version>-<kind>.json`, and its range start reads `deploys/services/api/<env>/`; a unit with `..`, `@`, an empty segment or a leading `/` is refused.
- [x] A deploy job rendered for a unit holding `/` uploads `deploy-event-services~api-...`.
- [x] `Regressed-in: services/api@v1.2.0` is kept in `fixes`, passes `bake check-regressed-in` when `services/api` is a unit, and fails only that unit's first deploy of `1.2.0` in the report.
- [x] `_get_deploy_units()` on a Root bakebook listing `MetaBakebook` and `DeployEventsSpace` holds each matched SubBakebook's folder (a glob expanded), or the entry's `deploy_units` when given, without starting a SubBakebook.
- [x] Under `bake foreach check-deploy-units`, a SubBakebook passes when its `_get_deploy_units()` are all declared for it at the root, and fails naming each undeclared unit and the `deploy_units=` fix; run outside foreach it fails saying so.
- [x] Two entries reaching one SubBakebook with different `deploy_units` fail, as different `env_vars` do.

## Tests

- Unit: the unit rules (root, non-root, `service_name`, no git repo), the `Unit` validator and `fixes`, the file and artifact names, the `MetaBakebook` units and env variable, `check-deploy-units` pass, fail and outside foreach.
- Unit, `test_report.py`: a `services/api@vX.Y.Z` fix.
- Integration: a root `MetaBakebook` with two SubBakebooks in a temp git repo runs `bake foreach check-deploy-units`, one passing and one failing.

## Comments
