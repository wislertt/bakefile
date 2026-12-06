# 13: Before/after report

Status: ready-for-agent
Blocked by: 08, 09, 10, 11, 12

Spec: [../spec.md](../spec.md), "Benchmark task and baseline" and Further Notes.

## What to build

Rerun `bake bench-startup` on every baseline scenario, the installed last release against the finished branch, interleaved, and update the baseline report with before, after and the gain per scenario and per phase. Update the spec's Further Notes with the measured numbers, and propose per-scenario time targets for a follow-up (targets are not gated in CI). Name the largest remaining costs.

## Acceptance criteria

- [ ] The report shows before and after for every scenario in the baseline, with median, p10 and p90 and the machine and load conditions.
- [ ] Spec Further Notes updated with the measured gains.
- [ ] Proposed targets written down, marked as proposals.
- [ ] The largest remaining costs named, with pydantic_settings' measured share (kept per [ADR 0019](../../../docs/adr/0019-bakebook-stays-on-basesettings.md)).
