# 18: Read-only report, --prune with the cleanup, and the new pairing

Status: resolved

**Blocked by:** 15, 16.

## What to build

"Report" of [`recording-redesign.md`](../recording-redesign.md) (comment 3, decisions 6, 7, 13 and 14). `bake deploy-report` writes nothing without `--prune`. `--prune` deletes, in one commit and only under `deploys/`, events older than `deploy_events_keep_days`, files not at the canonical path of their own content (the old `deploys/<env>/` layout included, whose read path goes), and files that cannot become an event; a file whose `schema` is higher than this bake knows is skipped with a warning. The report lists every deleted path. `deploy-report.yml` passes `--prune`. Pair a check with the latest deploy of its (unit, Env, version) at or before the check's time, dropping `run_id` from the match (decision 24); a deploy is failed when any paired check run failed, and its recovery ends at the next passing check run that covers the failed checks, or at the next deploy of that unit and Env (decision 18). Show deploy counts by source (decision 20). Dirty deploys count in deployment frequency and are left out of lead time, counted in the "Left out of lead time" notes.

## Acceptance criteria

- [x] `bake deploy-report` with no flag pushes nothing, whatever the branch holds.
- [x] `bake deploy-report --prune` deletes an old event, a bad JSON file, a file missing a field, a file at a wrong unit, Env or name, and a file in `deploys/<env>/`, lists each, and leaves a `schema: 99` file in place with a warning, and every file outside `deploys/` untouched.
- [x] `deploy-report.yml` passes `--prune`; the snapshot shows it.
- [x] A `check-failed` from another run, of the same unit, Env and version, fails the deploy; one of another unit or Env does not.
- [x] A deploy with one passing and one failing check run is failed.
- [x] With two deploys of one version, unit and Env, a check pairs with the later one at or before its time.
- [x] Recovery ends at the next passing run covering the failed checks, or at the next deploy of the unit and Env, whichever comes first.
- [x] The report shows deploy counts by source (`github-actions`, `ci`, `local`).
- [x] A dirty deploy counts in frequency, not in lead time, and the notes count it.

## Tests

- Unit, `test_report.py`: pairing, any-failed, recovery, counts by source, dirty deploys, the cleanup set and the schema guard.
- Integration, against a local bare remote: `--prune` deletes only under `deploys/` in one commit.

## Comments

- 2026-12-21, implement: built on `wislertt/dora-t18-report`. Departures and details are in the spec's Further Notes ("Ticket 18 as built"). The integration tests in `tests/integration/fixtures/bakelib/test_deploy_report.py` push to a local bare repo: one non-force commit whose parent is the previous tip, a `schema: 99` file and `notes/` files left in place.
