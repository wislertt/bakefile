# 02: Renames, GitHubActionsTools split, new exports

Status: ready-for-agent

Blocked by: 01

Spec: [bakelib restructure](../spec.md). Decided in: [Split GitHubActionsTools](../../bakelib-restructure/issues/03-split-github-actions.md), [Library and service Space names](../../bakelib-restructure/issues/04-role-space-names.md), [Baseline](../../bakelib-restructure/issues/01-baseline-decisions.md), [Package layout](../../bakelib-restructure/issues/09-package-layout.md).

**What to build:** every reusable Bakebook in bakelib carries the name of its kind (ADR 0010), and a repo takes workflow linting, Renovate and the security workflow separately. Renames break immediately: old names are gone with no aliases.

- [ ] `GitHubActionsTools` splits into `GitHubActionsSpace` (on `BaseSpace` and `CiVars`: jactionlint and shellcheck lint, `actions-up` in `update`, `jactionlint_profile`, the `remove-actionlint` Migration, no managed files), `RenovateSpace` (`.github/renovate.json5`) and `SecurityGitHubActionsSpace` (on `GitHubActionsSpace`, owns `security.yml`); no bundle class
- [ ] `ZervGitHubActionsTools` is renamed `ZervFlowGitHubActionsSpace`, built on `GitHubActionsSpace` only, with the files it manages today (its new behaviour is ticket 09)
- [ ] `GitHubActionsEnvVars` becomes `CiVars` in `bakebooks/misc`; `SubmodulesUtils` becomes `SubmodulesSpace`; `DevEnvMixin`, `StagingEnvMixin`, `ProdEnvMixin` become `DevEnvBakebook`, `StagingEnvBakebook`, `ProdEnvBakebook`
- [ ] `CleanUtils` and `SecretUtils` keep their names and move to `bakebooks` if ticket 01 left them elsewhere
- [ ] bakelib no longer uses `BakebookMixin` (it stays in bake core); a fields-only Bakebook composed with `PythonSpace` resolves `CI=true` in both base orders
- [ ] `bakelib` exports every public reusable Bakebook plus `params`, `__version__`, `Migration`, `ManagedFile`, `suppress`; `BaseLibSpace`, `DvcSpace` and `CleanUtils` join; old names are absent (init test)
- [ ] Template expected files exist per new owner (`@<Space>` variants renamed); block-name snapshots unchanged
- [ ] bakefile's own `bakefile.py` uses the new names and `bake mc sync` leaves its managed files unchanged apart from `bake.lock` provenance
- [ ] Every existing mention in the glossary, ADRs, docs site, READMEs and examples uses the new names; the glossary's Avoid line on **Utils** allows the lowercase `utils` package
- [ ] `bake lint` and `bake test` pass
