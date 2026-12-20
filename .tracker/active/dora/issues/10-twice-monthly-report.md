# 10: Twice-monthly report with early and final figures

Status: ready-for-agent

**Blocked by:** None (can start immediately). It touches `render_report`'s first line, which ticket 09 also edits: the second to merge takes the other's change.

## What to build

`deploy-report.yml` runs on the 1st and the 15th, both for the previous month, and the report's first line says whether its figures are early or final, as the spec's decision 17, its "Figures" writer decision and "Workflow wiring" say.

## Files

- `src/bakelib/spaces/github_actions/managed/deploy-report.yml`: `cron: "0 6 1,15 * *"`; `.expected` snapshots.
- `src/bakelib/spaces/deploy_events/report.py` and `space.py`: "Early figures" or "Final figures" from the run time, the reported month and `deploy_events_fix_window_days`.
- `docs/site/bakelib/spaces.mdx` and `docs/site/bakelib/managed-content.mdx` where they say the report runs monthly.

## Acceptance criteria

- [ ] The rendered workflow's schedule is `0 6 1,15 * *`; the `month` input and the release-branch gate are unchanged.
- [ ] Reporting 2026-11 on 2026-12-01 says "Early figures"; on 2026-12-15 at 06:00 UTC, "Final figures"; with `deploy_events_fix_window_days = 20`, still "Early figures" on 2026-12-15.
- [ ] A manual run for a month long past says "Final figures".

## Tests

- Unit: the figures line at the window edge, before and after, with the default and a changed window.
- Unit: the rendered workflow against its `.expected` snapshot.
