# 08: Deploy unit and SemVer version in every event

Status: resolved

**Blocked by:** None (can start immediately). Builds on `beta/2/dora`.

## What to build

Every deploy event names its Deploy unit and stores its version in SemVer, from capture to the storage branch, as the spec's decisions 12, 14 and 18, its writer decisions, "Opt-in", "Event capture", "Fixes and lead time", "Storage branch" and "Workflow wiring" say. A single-unit repo records `unit: default` (or `env` for a deploy with an Env, or its `service_name` when set) and needs no change. The report and the PR check are ticket 09.

## Files

- `src/bakelib/spaces/deploy_events/event.py`: `unit` on `DeployEvent` (an event without it is of an older format and is not read); `fixes` accepts `vX.Y.Z` and `<unit>@vX.Y.Z`; `is_pre_release` reads SemVer only, and `_PEP440_PRE` goes.
- `src/bakelib/spaces/base/deployable.py`: `_get_deploy_unit()` on `_DeployableSpace`: the `service_name` when set, else `default` with no Env, else `env` (Q7).
- `src/bakelib/spaces/deploy_events/space.py`: `_get_deploy_units()` on `DeployEventsSpace`, default `{self._get_deploy_unit()}` plus `_get_flow_deploy_units()`, the units of the deploy sections the zerv flow shows (Q8); the record step sets `unit`, renders the version with `_semver_normalize`, decides `production` from the SemVer form, and names the workspace file `<time>-<unit>-<env>-<version>-<kind>.json`.
- `src/bakelib/spaces/base/ci_context.py` and `src/bakelib/spaces/github_actions/ci_context.py`: the commit a pull request run deployed under its version, the PR head (`pull_request.head.sha` from `GITHUB_EVENT_PATH` on GitHub Actions); none elsewhere, so the event falls back to `git rev-parse HEAD`.
- `src/bakelib/spaces/deploy_events/record.py`: `storage_path` is `deploys/<unit>/<env>/...`.
- `src/bakelib/spaces/deploy_events/changes.py`: range start per unit and Env, matched on the parsed event's fields; `fixes` keeps `<unit>@vX.Y.Z` values.
- `src/bakelib/spaces/github_actions/_deploy_jobs.py`: artifact `deploy-event-<unit>-${{ env.REGISTRY }}-${{ github.run_attempt }}`, the unit from the Root bakebook's `_get_deploy_unit()`; `.expected` snapshots.
- `docs/site/bakelib/spaces.mdx` ("Deploy events"): the unit, both hooks, the storage path, the artifact name for hand-written jobs, SemVer versions, the PR head commit.
- `docs/reference/GLOSSARY.md`: the term Deploy unit, as the spec's decisions section defines it.

## Acceptance criteria

- [x] A `deploy` and its `check-deploy` write events with the same `unit`; its `service_name` when set, else `default` with no Env and `env` with one, and a bakebook's `_get_deploy_unit()` override wins in any base order.
- [x] Two units deploying the same Env, version and kind in the same run and second write two files and reach two storage paths; `bake record-deploy-events` records both.
- [x] An event JSON without `unit` (as stored before) is of an older format and is not read; one with `unit` holding `@`, `/` or `..` is refused.
- [x] A Python Library deploy with PEP 440 version `0.0.131b2.post19` stores `0.0.131-beta.2.post.19`, `production: false`; `1.2.3` to `pypi` stores `1.2.3`, `production: true`. A version zerv cannot render writes no event and warns.
- [x] No PEP 440 pattern remains in `event.py`.
- [x] On a pull request run the event's `sha` is the PR head commit and `ref` stays `refs/pull/<n>/merge`; on a push run `sha` is HEAD; with no head commit readable, HEAD.
- [x] Range start takes the newest production `deployed` event of the same unit and Env; a later deploy of another unit in that Env is passed over; an event stored at `deploys/<env>/` before the unit is of an older format and is not read.
- [x] `fixes` keeps `api@v1.2.3` and `v1.2.3` as written, and drops `api@1.2.3` and `a@b@v1.2.3` with a warning.
- [x] Rendered deploy jobs upload `deploy-event-default~<registry>~<attempt>` (joined by `-` until the review fix).

## Tests

- Unit, `tests/unit/bakelib/spaces/deploy_events/test_capture.py`: unit default, Env, override in both base orders; SemVer conversion and production; PR head sha from a fake event payload; file names of two units.
- Unit, `test_event.py`: JSON round trip with and without `unit`; refusals; `fixes` forms.
- Unit, `test_record.py` and `test_changes.py`: storage path; range start per unit with a legacy-path event.
- Unit: `.expected` snapshots of the rendered deploy jobs.
- Integration: two units' events from one run recorded to a local bare remote in one commit.

## Comments

- 2026-12-20, review fix: resolved; every box is ticked from its unit or integration test. The artifact is now `deploy-event-default~<registry>~<attempt>` and the workspace file joins its fields with `~` (spec "Storage branch" and "Workflow wiring"), since `-` let two (unit, Env) pairs share a name.
