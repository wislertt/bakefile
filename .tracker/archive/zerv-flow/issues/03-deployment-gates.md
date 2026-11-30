# 03: Gates in the ci deployment sections

Status: resolved

Blocked by: 02

Spec: [zerv flow jobs and sections](../spec.md).

**What to build:** a deployment section in ci starts with its gate, so a deploy job only `needs` it and runs on the right labels.

- [x] ci Deployment with environment starts with `check-deploy-env-labels` (zerv's labels-with-prefix workflow, prefix `deploy-`); ci Deployment without environment starts with `check-deploy-label` (zerv's label-and-branch workflow, label `deploy`); both inside the section's editable block
- [x] cd has no gates
- [x] The clash error covers gate job names
- [x] Tests through the sync seam and updated expected files; pedantic jactionlint passes
- [x] bakefile's ci test-PyPI job `needs` `check-deploy-label` and runs on the `deploy` label instead of `pre-release`
- [x] Docs describe the gates and their labels

## Comments

- The gates are Python strings in `zerv_flow.py` (`ZERV_GATES`), so `bake update`'s pin bump covers them (it scans `.py` templates as well as `.yml`). Each asks for `pull-requests: read`, as the pre-release check does, since zerv's label workflows live-fetch the labels.
- A gate renders whenever its section renders, including a `shown` section with no jobs. The clash error names a gate's place as `<section> (gate)`; a gate name is free in cd.
- bakefile's ci `deploy` block was already edited, so the gate was added to it by hand; `publish-test-pypi` now uses `has_label` of `check-deploy-label`.
- Reverted later: bakefile's test-PyPI job is back on the `pre-release` label through `check-pre-release`, and its ci has no `check-deploy-label` job.
- The template suite adds `ZervFlowGatesSpace` (both ci deployment sections shown) for the gates' expected file and pedantic jactionlint.
