# 06: Monthly deploy report and retention

Status: resolved

**Blocked by:** 01 (storage helper), 02 (event schema). Uses ticket 04's fields when present; without them lead time shows as unknown.

## What to build

`bake deploy-report` reads every event on the storage branch and writes the five DORA metrics (rework rate included) for production deploys and a non-DORA table of successful deploys per Env, from PRs and from `main`, to the run summary (stdout off GitHub), then deletes events older than `deploy_events_keep_days`, as the spec's "Report" section says. An opted-in repo gets `deploy-report.yml`, run monthly and by hand.

## Files

- `src/bakelib/spaces/deploy_events/report.py` (new): read events from the fetched tip with `git ls-tree` and `git cat-file`, compute, render Markdown.
- `src/bakelib/spaces/deploy_events/space.py`: the `deploy-report` command, with options for the period (default: the previous calendar month, UTC).
- `src/bakelib/spaces/github_actions/managed/deploy-report.yml` (new) and `src/bakelib/spaces/github_actions/zerv_flow.py`: rendered only when `_records_deploy_events()` is true; `schedule` monthly and `workflow_dispatch`; `contents: write` and nothing else; checkout, setup, `bake deploy-report`.
- `.expected` snapshots; `tests/unit/bakelib/spaces/deploy_events/test_report.py` (new); `tests/integration/fixtures/bakelib/test_deploy_report.py` (new).

## Acceptance criteria

- [x] Deployment frequency counts the first `deployed` production event per deploy, identified by its Env, version and workflow run (`run_id`); a re-run attempt of the same run (PyPI's `ALREADY_EXISTS`) adds nothing, and a new workflow run counts again, even of the same version.
- [x] Lead time is the median over the changes of those deploys, each ending at its `deployed` event's time; changes with `lead_time_source: none` are left out and counted in a note.
- [x] A release is failed once when a production `check-failed`, from `settle` or `check-deploy`, follows its `deployed`, or a production deploy within `deploy_events_fix_window_days` of it carries a fix naming its tag, or both.
- [x] A fix deployed after the window does not mark the release failed.
- [x] Recovery runs from the failed release's production deploy to the later of its last fix's production deploy and the next production deploy whose `check-deploy` passed.
- [x] Rework rate is rework deploys over production deploys in the report month, each deploy (Env, version, workflow run) counted once. A rework deploy is a production deploy whose `fixes` is non-empty, or the first production deploy after a release that had a production `check-failed`, even without a `Regressed-in` trailer.
- [x] A month with no production deploys shows no rework rate ("n/a"), never a division by zero.
- [x] Non-production events and pre-releases appear only in the per-Env table, split by `event_name` into from PRs and from `main`.
- [x] With `GITHUB_STEP_SUMMARY` set the report goes there, else to stdout.
- [x] Events older than `deploy_events_keep_days` are deleted in one commit through the helper, after the report is written; `bake -n` deletes nothing; an absent branch reports no deploys and pushes nothing.
- [x] `deploy-report.yml` is rendered only when opted in.

## Tests

- Unit: the metrics over hand-built event lists, covering each rule above, the window edge, and a release with both a failed check and a fix.
- Unit: rework rate over hand-built event lists: a deploy with non-empty `fixes` counts as rework; the first production deploy after a release with a production `check-failed` counts as rework without a trailer, and the second one after it does not; a re-run attempt of the same workflow run counts once in numerator and denominator, and a new workflow run counts again; a month with no production deploys shows no rate and raises nothing.
- Unit: rendered workflow text against `.expected` snapshots.
- Integration: a temp repo with a local bare `origin` whose storage branch holds events, real read and real prune push.
