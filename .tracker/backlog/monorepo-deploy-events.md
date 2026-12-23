# Deploy events in a monorepo: open gaps

Status: needs-triage

Raised in the `dora` spec's follow-ups; filed by the 2026-12-22 retro.

- **A Registry job takes the root's Deploy unit.** `_deploy_job_unit` in `src/bakelib/spaces/github_actions/zerv_flow.py` gives every Registry job the Root bakebook's unit, so a package a SubBakebook owns is recorded under the root.
- **The workflows are generated once per repo, from the root.** `deploy-report.yml` comes from the Root bakebook alone, so a monorepo whose SubBakebooks record events must opt in at the root too. `RootDeployEventsSpace` may already settle this: check first.
- **Lead time is not filtered by path.** `src/bakelib/spaces/deploy_events/changes.py` lists a range's commits with no path, so one change counts in every unit's lead time. A SubBakebook's folder is a natural path list, but shared code outside every folder needs the maintainer's rule.
