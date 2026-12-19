# 05: Zerv flow wiring and the record command

Status: ready-for-agent

**Blocked by:** 01 (storage helper), 02 (event and opt-in hook).

## What to build

An opted-in repo's `bake mc sync` renders everything that moves events from deploy jobs to the storage branch, and the PR check workflow, as the spec's "Workflow wiring" section says: the upload step in each deploy job, one `record-event` job per workflow that deploys, `fetch-depth: 0` with `filter: blob:none` on deploy job checkouts, and `regressed-in.yml`. `bake record-deploy-events` validates the downloaded event files and commits them through ticket 01's helper in one commit. A repo that does not opt in renders exactly what it does today.

## Files

- `src/bakelib/spaces/github_actions/_deploy_jobs.py`: the upload step after `deploy` and `check-deploy`, in inline jobs and reusable deploy workflows; the `record-event` job; the checkout options. All only when `_records_deploy_events()` is true.
- `src/bakelib/spaces/github_actions/zerv_flow.py`: read the hook, add `record-event` to each workflow with deploy jobs, add `regressed-in.yml` to the managed files.
- `src/bakelib/spaces/github_actions/managed/regressed-in.yml` (new): `pull_request` `opened, edited, synchronize, reopened`, `contents: read`, checkout, setup, `bake check-regressed-in` with the body in `env:`.
- `src/bakelib/spaces/deploy_events/space.py`: `record-deploy-events`, using ticket 02's validation and ticket 01's helper.
- `docs/reference/GLOSSARY.md`: terms for the deploy event and the storage branch.
- `docs/adr/` (next free number): the storage branch, orphan and data-only, written by plumbing from one job holding `contents: write`.
- `docs/site/bakelib/managed-content.mdx` (zerv flow section) or a new page: how to opt in, the settings, the `Regressed-in` line, and the takeover of `record-event` for hand-written deploy jobs.
- `.expected` snapshots (`bake update-expected`); `tests/unit/bakelib/spaces/github_actions/test_zerv_flow.py`; `tests/unit/bakelib/spaces/deploy_events/test_record.py` (new); `tests/integration/fixtures/bakelib/test_record_deploy_events.py` (new).

## Acceptance criteria

- [ ] Opted in, each deploy job ends with `upload-artifact` named `deploy-event-<registry>`, path `deploy-events/`, `if-no-files-found: ignore`, `if: ${{ !cancelled() }}`; the dry-run deploy jobs get it too and upload nothing.
- [ ] `record-event` `needs` every deploy job of its workflow, runs `if: ${{ !cancelled() }}`, grants `contents: write` and no other scope, downloads with `pattern: deploy-event-*` and `merge-multiple: true`, and runs `bake record-deploy-events`; no deploy job holds `contents: write`.
- [ ] Opted-in deploy jobs check out with `fetch-depth: 0` and `filter: blob:none`.
- [ ] `regressed-in.yml` is rendered only when opted in, and never inlines the PR body into `run:`.
- [ ] Not opted in, every rendered file is byte-identical to today's snapshots.
- [ ] `security.yml` has no exclusion for the storage branch.
- [ ] `record-deploy-events` with no files exits 0 without fetching or pushing.
- [ ] It commits every valid file to `deploys/<env>/<UTC time>-<version>-<kind>-<run id>.json`, the path rebuilt from the event's fields, in one commit; running it again on the same files commits nothing.
- [ ] It refuses a file that is not valid JSON, fails the schema, exceeds the size cap, is a symlink, or holds a field that would escape `deploys/`, naming the file, and commits none of the run's files.
- [ ] `arbitre` and the lint suite pass on the rendered workflows.

## Tests

- Unit: rendered workflow text against `.expected` snapshots, opted in and not, for a Python Library with ci and cd deploy jobs and one with a reusable deploy workflow.
- Unit: the record command's validation, with the helper mocked.
- Integration: `bake record-deploy-events` in a temp repo with a local bare `origin` and a `deploy-events/` folder, real push through the helper.
