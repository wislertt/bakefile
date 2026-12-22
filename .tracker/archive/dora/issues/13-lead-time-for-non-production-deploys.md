# 13: Lead time for non-production deploys

Status: resolved

**Blocked by:** None (can start immediately). Builds on 09.

## What to build

Every (unit, Env) table of `bake deploy-report` shows all five DORA metrics. Ticket 09 found that lead time is recorded for production deploys only, so a non-production table reads n/a. A `deployed` event of a non-production deploy from `main` now records `range_start`, `fixes` and `changes` too, keyed on its unit and Env, and the non-production table shows its lead time, as the spec's decision 23 and its writer decisions say. The event schema is unchanged.

## Files

- `src/bakelib/spaces/deploy_events/space.py` (`_with_lead_time`): every `deployed` event not from a pull request.
- `src/bakelib/spaces/deploy_events/changes.py`: range start from the newest `deployed` event of the same unit, Env and production flag that is not from a pull request.
- `src/bakelib/spaces/deploy_events/report.py`: lead time and its "Left out of lead time" notes in non-production tables, over deploys not from a pull request.
- `docs/site/bakelib/spaces.mdx` ("Deploy events").

## Acceptance criteria

- [x] A `deploy` to `test-pypi` from `main` records `range_start`, `changes` and `lead_time_source: git`; a pull request's deploy records none and reads nothing.
- [x] Its range starts at the newest non-production `deployed` event of the same unit and Env not from a pull request, never at a production one or a pull request's.
- [x] A non-production table shows the median lead time over its deploys from `main`, and the "Left out of lead time" notes for its deploys from `main` with none; a deploy from a pull request counts in deployment frequency only.
- [x] Events recorded before, with no lead time on a non-production deploy, still read; the production tables and the repo total are unchanged.

## Tests

- Unit, `test_capture.py`: a non-production deploy reads its changes; a pull request's deploy does not.
- Unit, `test_changes.py`: range start passes over production and pull request deploys.
- Unit, `test_report.py`: a non-production table with lead time, a PR deploy left out of it, and the notes.

## Comments
