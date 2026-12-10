# 13: Before/after report

Status: resolved
Blocked by: 08, 09, 10, 11, 12

Spec: [../spec.md](../spec.md), "Benchmark task and baseline" and Further Notes.

## What to build

Rerun `bake bench-startup` on every baseline scenario, the installed last release against the finished branch, interleaved, and update the baseline report with before, after and the gain per scenario and per phase. Update the spec's Further Notes with the measured numbers, and propose per-scenario time targets for a follow-up (targets are not gated in CI). Name the largest remaining costs.

## Acceptance criteria

- [x] The report shows before and after for every scenario in the baseline, with median, p10 and p90 and the machine and load conditions.
- [x] Spec Further Notes updated with the measured gains.
- [x] Proposed targets written down, marked as proposals.
- [x] The largest remaining costs named, with pydantic_settings' measured share (kept per [ADR 0019](../../../../docs/adr/0019-bakebook-stays-on-basesettings.md)).

## Comments

- 2026-12-06: Report in [../research/baseline.md](../research/baseline.md), new "Before and after" section on top of ticket 03's baseline. Run A: `bake bench-startup -a ref:1fd56cb6 -b checkout -s all -n 20 --importtime` (before is the code of 0.0.96, totals only since it predates the trace). Run B: `-a ref:b9c7190e -b checkout -s all -n 15` for the per-phase before (tickets 01 to 07, trace on, no cut). Load average 2.3 to 6.6 and 3.2 to 5.1. Every `bake` run and `bakefile export`/`env` are 40 to 53% faster (0.6 to 0.9s); the in-process `bakefile` commands gain 100 to 240ms in the import phase, inside run A's noise. pydantic_settings is 20 to 26% of `import bake` (median 92 of 469ms over 21 `-X importtime` runs). The `repo-help` scenario's re-invoked process is the main checkout's `.venv`, so that row measures the launcher only. Follow-ups named in the report: a lazy `bake.__version__` (its `importlib.metadata.version()` at import loads `email`, 20 to 48ms), `bakefile which`'s version probe (about 740ms), bakelib's remaining load (`spaces.base`, `github_actions.zerv_flow`, `managed_content`), and `logging` in the launcher (13ms).
