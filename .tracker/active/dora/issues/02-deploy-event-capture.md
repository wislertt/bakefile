# 02: Deploy event capture

Status: needs-triage

**Blocked by:** None (can start immediately).

## What to build

A repo lists `DeployEventsSpace` in its bakebook, and in CI `bake deploy` and `bake check-deploy` write a `deployed`, `check-passed` or `check-failed` event to `deploy-events/`, as the spec's "Opt-in" and "Event capture" sections say. This ticket fills every field except `range_start`, `fixes` and `changes`, which it writes empty with `lead_time_source: none` (ticket 04 fills them).

## Files

- `src/bakelib/spaces/deploy_events/__init__.py`, `space.py`, `event.py` (new): `DeployEventsSpace`, a child class of `_DeployableSpace` with the three settings ClassVars; the event's fields, its JSON form and its validation (ticket 05's record command reuses the validation).
- `src/bakelib/spaces/base/deployable.py`: `_DeployableSpace._with_deploy_event()` as a no-op; `BaseDeployableSpace` and `BaseVersionedDeployableSpace` pass `deploy` and `check-deploy` steps through it, after `_or_no_checks`.
- `src/bakelib/spaces/lib/space.py`: `BaseLibSpace` does the same, with the Registry as Env.
- `src/bakelib/spaces/base/_tools.py`: the opt-in hook `_records_deploy_events()`, `False` by default, beside `_get_deploy_jobs()`; `DeployEventsSpace` returns `True`.
- `_get_production_envs()`: base default `{"default", "prod"}` on `DeployEventsSpace`; `pypi` in `src/bakelib/spaces/python/lib.py`, `npm` in `src/bakelib/spaces/node/lib.py`, `crates` in `src/bakelib/spaces/rust/lib.py`.
- The public exports of `bakelib` and `bakelib.spaces`.
- `tests/unit/bakelib/spaces/deploy_events/test_capture.py` (new).

## Acceptance criteria

- [ ] With `DeployEventsSpace` listed before or after a stack Space, `deploy` and `check-deploy` both carry the record step (tested both orders, for a plain, a versioned and a Library deployable).
- [ ] Without it, the steps, `--plan` output and files written are unchanged from today.
- [ ] A passing `deploy` writes one `deployed` file; a `deploy` with a failing step writes none.
- [ ] A `check-deploy` with one failing parallel check writes `check-failed`, still exits non-zero, and its tally still shows the failure; all checks passing writes `check-passed`.
- [ ] A `check-deploy` with no checks shows the `no-checks` stand-in and writes no event.
- [ ] Off GitHub Actions, under `bake -n`, and under a Registry `--dry-run`, the record step skips and writes nothing.
- [ ] Env is the Registry for a Library, `str(self.env)` for an Env Bakebook, else `default`.
- [ ] `production` is true for `pypi` with `1.2.3` and false for `pypi` with `1.2.3rc1` or `1.2.3b2.post3`, false for `test-pypi`; npm and crates use semver pre-release rules; a bakebook override of `_get_production_envs()` wins.
- [ ] `event_name`, `ref`, `run_id`, `run_attempt`, `run_url` and `repo` come from the `GITHUB_*` variables and are validated against strict patterns; `sha` is the checked-out HEAD.
- [ ] A failure inside the record step writes the event with `lead_time_source: none` and returns Warn; the command's exit code is unchanged.

## Tests

- Unit, through the commands' Steps (prior art `tests/unit/bakelib/spaces/base/test_deployable.py`, `test_steps.py`): run the stepped commands with steps that pass and fail, with `GITHUB_ACTIONS` set and unset, and read the files written in `tmp_path`.
- Unit: the event's JSON round trip and every validation refusal.
