# SonarCloud findings show only on the pull request

Label: Automated checks
Seen: 2026-12-16 (`2026-12-16-lint-rerun-and-small-fixes-review-fix.md`)
Seen: 2026-12-16 (`github-settings/debriefs/2026-12-16-follow-up.md`)

SonarCloud reported python:S5655 in `src/bake/steps/runner.py` and python:S1186 (an empty method with no comment) in `src/bakelib/bakebooks/meta/bakebook.py` and `src/bakelib/spaces/github_settings/_declarations.py` only on the PR; `bake lint --all-tiers` has no equivalent check, and the quality gate passes with them open.
