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

- [x] Deployment frequency and lead time follow the DORA bullet of the spec's "Report" section, which owns how deploys are counted.
- [x] Change fail rate and recovery time follow the same bullet, which owns when a release is failed and when it recovers.
- [x] Rework rate follows the same bullet, and a month with no production deploys shows "n/a", never a division by zero.
- [x] The per-Env table follows the spec's "Report" section (non-DORA table); non-production events and pre-releases appear only there.
- [x] Every edge the spec's "Ticket 06 as built" note lists holds.
- [x] With `GITHUB_STEP_SUMMARY` set the report goes there, else to stdout.
- [x] Events older than `deploy_events_keep_days` are deleted in one commit through the helper, after the report is written; `bake -n` deletes nothing; an absent branch reports no deploys and pushes nothing.
- [x] `deploy-report.yml` is rendered only when opted in.

## Tests

- Unit: the metrics over hand-built event lists, covering each rule the spec's "Report" section and "Ticket 06 as built" note give, the window edge, a release with both a failed check and a fix, and a rollback redeploy of an earlier version followed by a fix naming that version, which fails only its first deploy.
- Unit: rework rate over hand-built event lists, covering each rework rule of the spec's "Report" section, and a month with no production deploys, which shows no rate and raises nothing.
- Unit: rollback rework: a rollback after a failure found later by a fix counts once, a redeploy of the same version is no rollback, a missing version or one zerv cannot render as SemVer is no rollback and is noted, a rollback after a failed check counts once, versions order by SemVer precedence after zerv normalizes them (a pre-release below its release, build metadata ignored, `v1.2.3` equal to `1.2.3`), and each distinct version renders once per report.
- Unit: late regressions: a fix on day 14 counts as failure and rework, a later fix is listed and counted in neither, a gap just past the window reads as more days than the window, and a deploy with a late and an on-time fix is rework.
- Unit: rendered workflow text against `.expected` snapshots.
- Integration: a temp repo with a local bare `origin` whose storage branch holds events, real read and real prune push.
