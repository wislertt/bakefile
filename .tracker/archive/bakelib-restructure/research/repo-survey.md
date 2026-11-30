# How repos use bakelib (survey, 2026-11-28)

Read-only survey of the `bakefile.py` in 12 personal repos, plus generic patterns from company repos whose details stay private (company code is not public and is never copied into bakelib).

## Personal repos

| Repo                   | Bakebook bases (as written)                                                   | Notable overrides and commands                                                                                                                                  | Stack, deploy                                        | GitHub Actions                                          |
| ---------------------- | ----------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------- | ------------------------------------------------------- |
| example-zerv-flow      | `GitHubActionsTools, RustSpace`                                               | `test` (tarpaulin), `run`, `open_coverage`                                                                                                                      | Cargo                                                | zerv flow by hand; `bake_manage_content` off            |
| zerv                   | `RustSpace, PythonSpace, GitHubActionsTools, BaseLibSpace`                    | maturin `PyPIPublisher`; PyPI and crates; `_get_version` reconciles Rust and Python; `test_rust`, `test_python`, `docs` (mintlify), `build`                     | Cargo + pyproject, PyPI + crates                     | security and renovate managed; ci and cd by hand        |
| dotfiles               | 9 local mixins, `GitHubActionsTools, SubmodulesUtils, FnoxSpace, PythonSpace` | Brewfile platform tools and `_setup_tools` without `super()`; stricter `_assert_tools`; guarded `_sync_submodules`; `apply`, `tidy`, shell and Brewfile linters | pyproject, submodule                                 | renovate managed, `security.yml` detached; rest by hand |
| dotfiles/private       | `GitHubActionsTools, PythonSpace`                                             | security detach, shell lint, coverage off                                                                                                                       | pyproject                                            | as dotfiles                                             |
| ai-coding-crash-course | `BaseSpace`                                                                   | `_setup_project` without `super()` (npm ci, db migrate, seed); `dev`                                                                                            | Vite, React, sqlite                                  | none relevant                                           |
| xbrain                 | `PythonSpace`                                                                 | empty `test`, test commands excluded; frontmatter lint                                                                                                          | pyproject                                            | none                                                    |
| resume-as-code         | `GitHubActionsTools, BaseSpace`                                               | Node gitignore; bun install, update, lint; `build`, `test`, `perf` (Lighthouse), `serve`, `browsers`                                                            | Vite, React; Vercel                                  | security and renovate managed; rest by hand             |
| portfolio              | `GitHubActionsTools, BaseSpace`                                               | about 90% the same as resume-as-code                                                                                                                            | Astro; Vercel                                        | as resume-as-code                                       |
| content-factory        | `MediaDvcSpace, PythonSpace`                                                  | `NullFetchFn` secrets; `tidy-*`; tests                                                                                                                          | pyproject, DVC on R2 (own old copy of the DVC Space) | none                                                    |
| agent-home             | `DvcSpace, FnoxSpace`                                                         | empty `test`, excluded; markdown link and catalog lint                                                                                                          | DVC on R2, fnox                                      | none                                                    |
| leetcode-py            | `GitHubActionsTools, PythonLibSpace`                                          | generation before lint; `p-*`, `docs`                                                                                                                           | pyproject, PyPI                                      | security and renovate managed                           |
| bakefile               | `ZervGitHubActionsTools, PythonLibSpace, FnoxSpace`                           | adds `test.yml`, `pre-commit.yml`, `publish.yml` by hand; locked pins; `docs`                                                                                   | pyproject, PyPI                                      | all managed                                             |

## The zerv flow

`ci.yml` (on PR): pre-release check, zerv versioning, pre-release tag, then the `space_jobs` block runs `test.yml`, `pre-commit.yml`, `publish.yml` (test-pypi) with zerv's version. `cd.yml` (push to main): semantic-release tags `vX.Y.Z` and creates the release, zerv adds `vMAJOR` and `vMAJOR.MINOR` tags, publish runs. `.releaserc.mjs`: every conventional type is a patch, `[MAJOR]`/`[MINOR]` in the subject bump. `semantic-pull-request.yml` enforces conventional PR titles. Orchestration is GitHub-only (reusable `shared-*.yml` in `wislertt/zerv`); the version maths is the zerv CLI.

## Company repos (generic patterns only)

- All are on GitHub with hand-written workflows; none has adopted managed GitHub files yet (pinned before managed content).
- They call org reusable security workflows (trivy, gitleaks) from a `security.yaml`, so a managed inline `security.yml` would duplicate or replace them.
- A private Space layer covers: Terraform and Terragrunt, Docker image build and push, Trivy, a cloud provider's auth and private package registry, container deploy, Helm, scheduled-DAG sync.
- A monorepo root book runs commands across about 10 child bakefiles (parallel or sequential, per-environment variable, glob filter): the multi-project orchestrator use case.
- Terraform repos inherit `PythonSpace` only to get a base, then exclude `test` and `version`.

## Patterns bakelib does not cover yet

1. A Node site Space (bun, Vite): resume-as-code and portfolio near-identical.
2. Hand-written zerv flow in 7 repos although `ZervGitHubActionsTools` exists.
3. "No tests" repos: xbrain, agent-home, Terraform roots stub `test` and copy the same `__exclude_command_methods__` list.
4. Markdown or notes lint (xbrain, agent-home); shell lint (dotfiles); mintlify docs (zerv, leetcode-py, bakefile).
5. DVC on R2 with AWS keys (agent-home, content-factory); fnox `FNOX_BWS_ACCESS_TOKEN` bootstrap (dotfiles, agent-home, bakefile).
6. Terraform, Terragrunt, Docker, Trivy, multi-project orchestrator (company repos).

## Where a Space forces something unwanted

- `BaseSpace._setup_project` always runs `pre-commit install`.
- Platform tools run a blanket `brew upgrade`; `_setup_tools` upgrades; `_assert_tools` only prints.
- `test`, `test_all`, `test_integration`, `version` always present.
- `GitHubActionsTools` always manages `security.yml` and Renovate, and bundles them with workflow linting.
- `PythonSpace._test` defaults to coverage on `src`.

## Naming confusions

`Space`, `Tools`, `Utils`, `Mixin` used for the same kind of class; `GitHubActionsTools` also manages Renovate; `ZervGitHubActionsTools` adds a semantic-release file; `GitHubActionsEnvVars` sits in `bakelib.utils`; `ServiceSpaceMixin` beside `BaseServiceSpace`; `BaseLibSpace` not public but imported by zerv; `EnvBakebook` vs `EnvBakebooks`.
