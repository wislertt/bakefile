# 09: Deploy units in the report and the Regressed-in check

Status: ready-for-agent

**Blocked by:** 08 (the `unit` field, `_get_deploy_units()` and the `fixes` forms).

## What to build

`bake deploy-report` matches every deploy, check, fix, rework and rollback per Deploy unit and Env, prints one DORA table per unit plus a repo total when the month has several units, and renames the per-Env table; `bake check-regressed-in` takes `<unit>@vX.Y.Z` and knows the repo's units. As the spec's decisions 12, 13 and 16, its writer decisions, "The `Regressed-in` PR check" and "Report" say.

## Files

- `src/bakelib/spaces/deploy_events/report.py`: `DeployKey` gains `unit`; `_check_times`, `_first_of_version`, `_later`, `failure`, `late_regressions` and `is_rework` match on (unit, Env); fixes resolve a bare tag to the carrying deploy's unit; versions normalized once per distinct value on read; per-unit tables and "Repo total"; "Deploys per Env" with a unit column when several units; unit in "Not recovered yet" and "Late regressions".
- `src/bakelib/spaces/deploy_events/regressed_in.py` and `space.py` (`check_regressed_in`): `<unit>@vX.Y.Z`, the bare-value and unknown-unit refusals against `_get_deploy_units()`.
- `src/bakelib/spaces/github_actions/managed/regressed-in.yml` only if its help text names the form; `docs/site/bakelib/spaces.mdx` ("Deploy events": the trailer forms and the report layout).

## Acceptance criteria

- [ ] Ten units deployed to `p` in one run with one version count as ten deploys; one unit's `check-failed` fails only that unit's deploy.
- [ ] `Regressed-in: api@v1.2.3` carried by an `api` deploy within the window fails only `api`'s first deploy of `1.2.3` in that Env; the same commit carried by a `web` deploy counts nothing for `web`.
- [ ] A bare `v1.2.3` carried by a deploy counts for that deploy's unit; in a single-unit repo the figures equal today's for the same events.
- [ ] Rollback and rework after a failed check compare with the previous production deploy of the same unit and Env only.
- [ ] One version that broke two units is two failed deploys in the repo total; the total's deployment frequency, change fail rate and rework rate are the sums over units.
- [ ] A month with one unit prints one DORA table and no "Repo total"; with two, a table per unit sorted by name, then "Repo total".
- [ ] An older event with PEP 440 `1.2.3rc1` and a new one with `1.2.3-rc.1` of the same run are one deploy; old events without `unit` report as `default`.
- [ ] The per-Env table is headed "Deploys per Env" and counts a deploy whose check failed.
- [ ] The check, with one unit `default`: `v1.2.3` and `default@v1.2.3` pass, `api@v1.2.3` fails naming `default`. With units `api` and `web`: `v1.2.3` fails asking for a unit and listing `api, web`; `db@v1.2.3` fails listing them; `api@v1.2.3` passes when the tag is on origin; `api@1.2.3` fails as not a release tag.

## Tests

- Unit, `tests/unit/bakelib/spaces/deploy_events/test_report.py`: hand-built event lists for each criterion above, the window edge per unit, a legacy event mixed with new ones, and the rendered Markdown for one and for several units.
- Unit, `test_regressed_in.py`: each trailer form against one and several known units.
- Integration, `tests/integration/fixtures/bakelib/test_deploy_report.py`: a storage branch holding events at both layouts, reported from a local bare remote.
