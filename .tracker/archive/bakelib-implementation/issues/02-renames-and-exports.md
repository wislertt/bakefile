# 02: Renames, GitHubActionsTools split, new exports

Status: resolved

Blocked by: 01

Spec: [bakelib restructure](../spec.md). Decided in: [Split GitHubActionsTools](../../bakelib-restructure/issues/03-split-github-actions.md), [Library and service Space names](../../bakelib-restructure/issues/04-role-space-names.md), [Baseline](../../bakelib-restructure/issues/01-baseline-decisions.md), [Package layout](../../bakelib-restructure/issues/09-package-layout.md).

**What to build:** every reusable Bakebook in bakelib carries the name of its kind (ADR 0010), and a repo takes workflow linting, Renovate and the security workflow separately. Renames break immediately: old names are gone with no aliases.

- [x] `GitHubActionsTools` splits into `GitHubActionsSpace` (on `BaseSpace` and `CiVars`: jactionlint and shellcheck lint, `actions-up` in `update`, `jactionlint_profile`, the `remove-actionlint` Migration, no managed files), `RenovateSpace` (`.github/renovate.json5`) and `SecurityGitHubActionsSpace` (on `GitHubActionsSpace`, owns `security.yml`); no bundle class
- [x] `ZervGitHubActionsTools` is renamed `ZervFlowGitHubActionsSpace`, built on `GitHubActionsSpace` only, with the files it manages today (its new behaviour is ticket 09)
- [x] `GitHubActionsEnvVars` becomes `CiVars` in `bakebooks/misc`; `SubmodulesUtils` becomes `SubmodulesSpace`; `DevEnvMixin`, `StagingEnvMixin`, `ProdEnvMixin` become `DevEnvBakebook`, `StagingEnvBakebook`, `ProdEnvBakebook`
- [x] `CleanUtils` and `SecretUtils` keep their names and move to `bakebooks` if ticket 01 left them elsewhere
- [x] bakelib no longer uses `BakebookMixin` (it stays in bake core); a fields-only Bakebook composed with `PythonSpace` resolves `CI=true` in both base orders
- [x] `bakelib` exports every public reusable Bakebook plus `params`, `__version__`, `Migration`, `ManagedFile`, `suppress`; `BaseLibSpace`, `DvcSpace` and `CleanUtils` join; old names are absent (init test)
- [x] Template expected files exist per new owner (`@<Space>` variants renamed); block-name snapshots unchanged
- [x] bakefile's own `bakefile.py` uses the new names and `bake mc sync` leaves its managed files unchanged apart from `bake.lock` provenance
- [x] Every existing mention in the glossary, ADRs, docs site, READMEs and examples uses the new names; the glossary's Avoid line on **Utils** allows the lowercase `utils` package
- [x] `bake lint` and `bake test` pass

## Comments

- 2026-11-28: Ticket 01 left `src/bakelib/spaces/lib/__init__.py` uncommitted: the Python gitignore template ignores `lib/`, so `bakelib.spaces.lib` was a namespace package and `from bakelib.spaces.lib import BaseLibSpace` failed on a fresh checkout. Added the file and `!src/bakelib/spaces/lib/` (plus the tests folder) to the `.gitignore` editable block.
- 2026-11-28: Module homes: `GitHubActionsSpace` and `RemoveActionlint` in `spaces/github_actions/space.py`, `SecurityGitHubActionsSpace` in `security.py`, `ZervFlowGitHubActionsSpace` in `zerv_flow.py` (ticket 09 rewrites it there), `RenovateSpace` in `spaces/misc/renovate.py`, `CiVars` in `bakebooks/misc/ci.py`. `GitHubActionsSpace` bases are `(BaseSpace, CiVars)`. Lock keys are unchanged (`bakelib.spaces.misc:renovate.json5` etc.), so no `@<Space>` expected files were needed.
- 2026-11-28: `ServiceSpaceMixin` now subclasses `Bakebook` instead of `BakebookMixin` so bakelib has no `BakebookMixin` use; ticket 03 still replaces it and `BaseServiceSpace` (still exported until then).
- 2026-11-28: Top-level exports kept `BaseEnv`, `GcpLandingZoneEnv` and `get_bakebook` (already public, not Bakebooks) and added `MediaDvcSpace`; drop them only if the export list is meant to be strict.
- 2026-11-28: `jactionlint_profile` still defaults to `"default"`; the flip to `"pedantic"` is ticket 08. Verified with `uv run pytest tests/unit` and `bake lint`; integration tests not run here.
