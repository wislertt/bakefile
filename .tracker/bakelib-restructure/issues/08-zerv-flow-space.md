# 08: Zerv flow Space

Type: grilling

Status: resolved

Blocked by: 03

## Question

What does the zerv flow Space own, and what is it called?

The zerv flow: `ci.yml` versions PRs with zerv and runs the `space_jobs` block; `cd.yml` has semantic-release cut `vX.Y.Z` on main and zerv add the `vMAJOR` and `vMAJOR.MINOR` tags; `semantic-pull-request.yml` enforces conventional PR titles; `.releaserc.mjs` configures semantic-release. Today `ZervGitHubActionsTools` holds it. Only bakefile uses it; 7 repos write it by hand ([repo survey](../research/repo-survey.md)).

To grill:

- Name and glossary entry. [Split GitHubActionsTools](03-split-github-actions.md) set the rule (a Space managing GitHub Actions workflows ends in `GitHubActionsSpace`) and the parent (`GitHubActionsSpace` only; Renovate and security are separate Spaces a repo adds itself), so the working name is `ZervFlowGitHubActionsSpace`. `.releaserc.mjs` belongs to semantic-release, not zerv.
- How language and library Spaces plug their jobs (`test.yml`, `pre-commit.yml`, `publish.yml`, today wired by hand in bakefile's `bakefile.py`) into `ci.yml`.
- The same plug-in problem recurs in the factory: each factory task's workflow needs the language Space's setup steps ([Factory bakebook](06-factory.md)). One mechanism for both?
- What blocks the 7 hand-written repos from adopting it.

## Answer

Resolved in a grilling session with a prototype (2026-11-28).

**Name and ownership.** `ZervFlowGitHubActionsSpace`, built on `GitHubActionsSpace` only. It owns all four files of the zerv flow: `ci.yml`, `cd.yml`, `semantic-pull-request.yml` and `.releaserc.mjs`. They depend on each other (PR titles feed semantic-release, which `cd.yml` runs), and no surveyed repo uses one without the others, so no `SemanticReleaseSpace`. Glossary: **Zerv flow**, **Flow job**.

**How stack Spaces plug in jobs: by name, like gitignore templates.**

- A hook `_get_github_actions_jobs() -> set[str]` on `BaseSpace` (empty by default). Stack Spaces add flow job names: `PythonSpace` adds `python-test` and `python-pre-commit`, `PythonLibSpace` adds `pypi-publish`. A repo drops one by subtracting it in an override.
- The flow Space holds a **catalog**: each name maps to its `ci.yml` job, its `cd.yml` job, and the reusable workflow files it needs (`test.yml`, `pre-commit.yml`, `publish.yml`). The flow manages those files only for the names it receives. An unknown name raises in `_get_managed_files`.
- The catalog's jobs are the only place the zerv wiring lives (`needs.zerv-versioning.outputs.versions`, `check-pre-release.outputs.has_label`), so stack Spaces never know the flow exists. Without the flow, the names do nothing.
- `space_jobs` in `ci.yml` and `cd.yml` turns from an editable block into a template hook. The flow inserts the selected jobs there in catalog order with `insert()` (ADR 0007), so the result does not depend on base order. Each inserted job is one whole editable block (`job_python_test`, `job_python_pre_commit`, `job_pypi_publish`), like the existing `versioning` block. The repo's own jobs stay in the editable `jobs` block.
- This is not the generic `_get_managed_inserts()` ADR 0007 rejected: the hook is specific to one domain and the Space that owns the file applies it, so errors surface in that Space's code.
- The hook name says GitHub Actions, so a second CI host gets its own hook later.

**v1 catalog: Python only** (`python-test`, `python-pre-commit`, `pypi-publish`), the jobs bakefile uses. Keep the catalog to what the user's repos use: Rust and Node join when the first such repo moves onto the flow, and until then fill the `jobs` block by hand. bakefile's `bakefile.py` then drops its `_get_managed_files` override; its extra `publish-test-pypi` job on main stays in its own `jobs` block.

**Factory tasks do not share this.** A factory task needs a language's setup _steps_, not whole jobs in a release flow; that question stays with [Factory slots](10-factory-slots.md).

**Adoption blockers.** In scope here: the missing stack jobs (above). Already fixed: the security and Renovate bundle ([Split GitHubActionsTools](03-split-github-actions.md)). Left to the upgrade-path fog: company repos pinned before managed content, and their calls to org reusable workflows (they fit in the `jobs` block).

**Prototype** (throwaway): `.tracker/bakelib-restructure/prototypes/zerv-flow-jobs/prototype.py` on branch `prototype/zerv-flow-jobs`, never merged. It patches the hook onto the real Spaces and syncs 7 scenarios with the real engine: both base orders give identical files, an app gets no `publish.yml`, Rust gets an empty `space_jobs`, a Space without the flow gets no workflow files, and an unknown name fails. The rendered `ci.yml` matches bakefile's hand-written one apart from one blank line.
