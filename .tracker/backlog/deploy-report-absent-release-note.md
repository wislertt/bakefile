# A report note for a fix or check that names an absent release

Status: needs-triage

Raised on 2026-12-22 in the review of reading only the current deploy event format.

`bake deploy-report` skips events of an older format, and `--prune` deletes events. A fix (`Regressed-in`) or a check left in the report may then name a release with no stored deploy. That changes the rework and recovery figures, and the report says nothing about it (`src/bakelib/spaces/deploy_events/report.py`). The report should note how many fixes and checks name such a release.
