# 03: Split GitHubActionsTools

Type: grilling

Status: open

Blocked by: None

## Question

`GitHubActionsTools` bundles three unrelated things: workflow linting (jactionlint, actions-up, shellcheck), Renovate (`.github/renovate.json5`, not specific to GitHub Actions) and an inline trivy `security.yml`. How does it split so a repo takes only what it wants?

Proposal to grill: `GitHubActionsSpace` (linting tools and the `ci`/`github_actions` fields, no managed files), `RenovateSpace`, and a security workflow Space on top of `GitHubActionsSpace`.

Evidence ([repo survey](../research/repo-survey.md)):

- Both dotfiles repos detach `security.yml`.
- Company repos have a hand-written `security.yaml` calling org reusable workflows (trivy, gitleaks); a managed `security.yml` would add a second one. Should the template offer an editable block or template hook for a reusable-workflow call?
- A company layer has its own Trivy Space (trivy CLI plus a `trivy` command): does the security workflow Space relate to a Trivy Space (see [New Spaces](05-new-spaces-in-bakelib.md))?
- `GitHubActionsEnvVars` lives in `bakelib.utils` and folds into `GitHubActionsSpace`?
