# 03: Split GitHubActionsTools

Type: grilling

Status: resolved

Blocked by: None

## Question

`GitHubActionsTools` bundles three unrelated things: workflow linting (jactionlint, actions-up, shellcheck), Renovate (`.github/renovate.json5`, not specific to GitHub Actions) and an inline trivy `security.yml`. How does it split so a repo takes only what it wants?

Proposal to grill: `GitHubActionsSpace` (linting tools and the `ci`/`github_actions` fields, no managed files), `RenovateSpace`, and a security workflow Space on top of `GitHubActionsSpace`.

Evidence ([repo survey](../research/repo-survey.md)):

- Both dotfiles repos detach `security.yml`.
- Company repos have a hand-written `security.yaml` calling org reusable workflows (trivy, gitleaks); a managed `security.yml` would add a second one. Should the template offer an editable block or template hook for a reusable-workflow call?
- A company layer has its own Trivy Space (trivy CLI plus a `trivy` command): does the security workflow Space relate to a Trivy Space (see [New Spaces](05-new-spaces-in-bakelib.md))?
- `GitHubActionsEnvVars` lives in `bakelib.utils` and folds into `GitHubActionsSpace`?

## Answer

Resolved in a grilling session (2026-11-28). The split also settled what "Space" means and named the other kinds of reusable Bakebook.

**The split.** No bakelib preset bundles these; a repo lists the bases it wants.

| Old                             | New                                         | Built on                  | Owns                                                                                                                                  |
| ------------------------------- | ------------------------------------------- | ------------------------- | ------------------------------------------------------------------------------------------------------------------------------------- |
| `GitHubActionsTools` (lint)     | `GitHubActionsSpace`                        | `BaseSpace`, `CiVars`     | jactionlint and shellcheck lint, `actions-up` in `update`, `jactionlint_profile`, the `remove-actionlint` Migration; no managed files |
| `GitHubActionsTools` (Renovate) | `RenovateSpace`                             | `BaseSpace`               | `.github/renovate.json5`                                                                                                              |
| `GitHubActionsTools` (security) | `SecurityGitHubActionsSpace`                | `GitHubActionsSpace`      | `.github/workflows/security.yml` (trivy and gitleaks jobs)                                                                            |
| `ZervGitHubActionsTools`        | `ZervFlowGitHubActionsSpace` (working name) | `GitHubActionsSpace` only | decided in [Zerv flow Space](08-zerv-flow-space.md)                                                                                   |
| `GitHubActionsEnvVars`          | `CiVars`                                    | `Bakebook`                | `ci`, `github_actions` fields                                                                                                         |

- **Naming rule.** A Space that manages GitHub Actions workflows ends in `GitHubActionsSpace`. Renovate is not GitHub Actions (it runs as a hosted app or self-hosted and reads its own config), so `RenovateSpace` has no host in its name.
- **Security and zerv flow stay separate.** Company repos take the zerv flow but run org reusable security workflows and self-hosted Renovate; dotfiles detaches `security.yml` and has no zerv flow. Bundling would make the company case detach. So the template gets no hook for a reusable-workflow call: a company repo simply does not take `SecurityGitHubActionsSpace`.
- **Workflow and tool stay separate.** `SecurityGitHubActionsSpace` (trivy-action in CI) and a Trivy Space (local CLI, see [New Spaces](05-new-spaces-in-bakelib.md)) do not depend on each other.
- **`jactionlint_profile` defaults to `"pedantic"`**, as dotfiles uses. Its own implementation slice: first every bakelib workflow template passes pedantic (67 findings across the 7 templates today: `require-shell`, `mutable-runner-label`, `undocumented-permissions`, `template-injection`, `self-repository`, `secrets-outside-env` and others). Runner labels become fixed (`ubuntu-24.04`) inside the existing editable `runs-on` blocks, for Renovate to bump; no managed `jactionlint.yaml`.

**Four kinds of reusable Bakebook** (glossary updated, [ADR 0010](../../../../docs/adr/0010-four-kinds-of-reusable-bakebook.md)). This replaces two baseline rules from [Baseline](01-baseline-decisions.md): "every Bakebook mixin is a Space" and "Utils means plain functions only".

| Kind         | Suffix        | Built on    | What it is                                                                 |
| ------------ | ------------- | ----------- | -------------------------------------------------------------------------- |
| Space        | `Space`       | `BaseSpace` | one concern or project type, with the lifecycle commands                   |
| Utils        | `Utils`       | `Bakebook`  | adds one capability to any Bakebook                                        |
| Vars         | `Vars`        | `Bakebook`  | variables only, no commands or hooks                                       |
| Env Bakebook | `EnvBakebook` | `Bakebook`  | bound to one Env (deployment environment); `EnvBakebooks` picks which runs |

Anything that fits none of these ends in `Bakebook`. "Env" in a name means deployment environment only.

| Old                                              | New                                                                                                                                                    |
| ------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `CleanUtils`, `SecretUtils[T]`                   | unchanged (Utils)                                                                                                                                      |
| `SubmodulesUtils`                                | `SubmodulesSpace` (on `BaseSpace`, as the baseline decided)                                                                                            |
| `ServiceSpaceMixin`                              | `ServiceUtils` proposed; the company Terraform book uses it on bare `Bakebook`. Confirmed in [Library and service Space names](04-role-space-names.md) |
| `EnvBakebook[E]`, `EnvBakebooks[B]`              | unchanged                                                                                                                                              |
| `DevEnvMixin`, `StagingEnvMixin`, `ProdEnvMixin` | `DevEnvBakebook`, `StagingEnvBakebook`, `ProdEnvBakebook`                                                                                              |

**bakelib stops using `BakebookMixin`.** It was a workaround for [pydantic/pydantic#11700](https://github.com/pydantic/pydantic/issues/11700), which `Bakebook.__init_subclass__` now patches (`_remerge_private_attributes_mro`); a fields-only `Bakebook` subclass composed with `PythonSpace` resolved `CI=true` in both base orders. `BakebookMixin` stays in bake core for users. Plain functions now in `bakelib.utils` need a package name that does not say Utils; [Package layout](09-package-layout.md) picks it.

## Comments

- 2026-11-28: [Library and service Space names](04-role-space-names.md) named the service Utils `BaseServiceUtils` (not `ServiceUtils`) and added `BaseVersionedServiceSpace` for services with a versioned artifact.
