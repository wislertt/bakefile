# Release notes: adopt bakelib_next

Everything the downstream staging packages (`bakelib_next/` in zerv, portfolio and leetcode-py) needed now ships in bakelib. Every repo- or stack-dependent part of a Space is a named seam: lint steps by name, settings as class attributes, editable blocks and template hooks, replaceable templates, and stack methods that fill shared CI workflows.

## Upgrading

1. Bump bakefile. Replace `bake_manage_content = True` with `ManagedContentSpace` in your bakebook's bases, listed after any Space built on it. Remove `BAKE_MANAGE_CONTENT` from CI and your environment: it is now ignored without a warning, so a leftover one does nothing.
2. Move overrides of `_lint_fast()` or `_lint_slow()` into steps in `_get_lint_steps()`. The same release turns lint, setup-dev and update into stepped commands: `docs/site/release-notes/step-model.mdx` lists every change, with a before and after.
3. If you picked `ZERV_FLOW_PYTHON` or `ZERV_PYTHON_WORKFLOWS`, use `ZERV_FLOW` or `ZERV_WORKFLOWS`, and list your stack Space.
4. Run `bake mc sync`. It notes each stored editable block whose name is gone (`editable block '<old>' is no longer in the template, its content is dropped`). Review `git diff`, put dropped content (pin bumps, `--maxkb`, trivy inputs, runners) back in the renamed block, then run `bake mc lock`.
5. A hand-written `test.yml` or `pre-commit.yml` that now becomes managed differs outside its editable blocks, so sync exits 2: run `bake mc sync --force` and restore your settings in the editable blocks (for example `test_os`).
6. Run `bake lint` and `bake lint --slow`, and check a CI run. If branch protection requires the semantic pull request check by its workflow name, update it (`ci` is now `semantic-pull-request`).

## Breaking changes

### Managed content is its own Space

- `ManagedContentSpace` (exported from `bakelib`) replaces the `bake_manage_content` field and `BAKE_MANAGE_CONTENT`, which are removed. List it in your bakebook's bases, after any Space built on it, for example `class MyBakebook(ZervFlowGitHubActionsSpace, PythonSpace, ManagedContentSpace)`. A bakebook that still defines `bake_manage_content` fails at load with a message saying so.
- Bare `BaseSpace` has no managed content: no `mc` group in `bake --help`, no `.gitignore`, `oxfmt.config.ts` or `.pre-commit-config.yaml` management, and no `_get_managed_files()`, `_get_managed_values()`, `_get_gitignore_upstream()` or `_get_pre_commit_hooks()`. `_get_gitignore_templates()` and `_get_gitignore_lines()` stay on `BaseSpace` but return empty sets; `ManagedContentSpace` adds the shared templates and lines. `bake lint` still runs `oxfmt` and `bake setup-dev` still runs `pre-commit install`. A Space that extends one of those methods must build on `ManagedContentSpace`; ty reports one whose override calls `super()`, but not one that returns its own dict without it.
- Managed content is on for any bakebook that lists `GitHubActionsSpace`, `SecurityGitHubActionsSpace`, `ZervFlowGitHubActionsSpace`, `RenovateSpace` or `DvcSpace`, since they build on `ManagedContentSpace`. Stack Spaces (`PythonSpace`, `RustSpace`, `BunSpace`, `NpmSpace`) do not: they add their gitignore templates and lines through the `BaseSpace` hooks, used only when the bakebook lists `ManagedContentSpace`.
- `TemplateSuite` renders every Space built on `ManagedContentSpace` and no longer needs the flag. A company package whose Spaces declare managed files must build them on `ManagedContentSpace`.

### Named lint steps

- `_lint_fast()` and `_lint_slow()` are removed. `bake lint` runs the named steps of `_get_lint_steps()`, a `LintSteps` collection of `LintStep(run, tier=..., at=...)` (both exported from `bakelib`). Each step names its checkpoint with `at=` (`pre-format`, `format` or `check`), and steps run by checkpoint. `bake lint` runs the fast steps, `bake lint --slow` runs all of them. A step is slow unless marked `tier="fast"`.
- To change lint, extend `_get_lint_steps()` with `super()` and call `add`, `replace` or `remove` on the collection by step name, for example `.replace("docs-check", tier="fast")`. The collection is read-only: `del` and item assignment fail.
- `MintlifySpace`: `docs-check` (`mint broken-links`) is now a slow step, so plain `bake lint` and the pre-commit hook no longer run it. If CI relied on plain `bake lint` to catch broken links, run `bake lint --slow` there (the managed `pre-commit.yml` does).
- Node: the private `BaseNodeSpace._lint_script()` is removed; the `lint-script` step runs `_run_script_if_present(self.lint_script)`.

### Shared CI workflows and kinds

- `test.yml` and `pre-commit.yml` are one shared template each for every stack, filled from the stack Spaces a bakebook lists. They replace the Python-only workflows.
- `ZERV_FLOW_PYTHON` is renamed `ZERV_FLOW` (test and pre-commit for any stack) and `ZERV_PYTHON_WORKFLOWS` is renamed `ZERV_WORKFLOWS`. `ZERV_FLOW_PYTHON_LIB` and `ZERV_PYTHON_LIB_WORKFLOWS` keep their names. A bakebook that picks a kind must list its stack Space (for example `PythonSpace`), which fills the workflows.
- The caller `test` job in ci and cd passes exactly the secrets of the selected CI steps, sorted (`CODECOV_TOKEN` now comes before `SONAR_TOKEN`); a Bun, Npm or Rust repo passes none.
- Changed output for Python repos on `bake mc sync`: the test cache step is named `cache-deps` with the key `deps-...-<os>-<python-version>` (one cold cache run), the cache paths are sorted and include `~/.cache/ruff`, `pre-commit.yml` runs `pre-commit` from mise instead of `uv run pre-commit`, its `setup-path` step handles Windows, and its cache no longer lists `~/.bun/install/cache` unless the bakebook lists `BunSpace`.
- Install commands: `PythonSpace`, `BunSpace` and `NpmSpace` no longer run their own install line; the `install-dependencies` setup-dev step runs `_get_install_commands()`. An override that relied on the old line should override `_get_install_commands()`.
- CI installs skip dependency lifecycle scripts: the managed workflows run `bun install --frozen-lockfile --ignore-scripts` for `BunSpace` and `npm ci --ignore-scripts` for `NpmSpace`, from the new `_get_ci_install_commands()` (by default `_get_install_commands()` with the flag added). `bake setup-dev` is unchanged and still runs them. A repo whose packages need their scripts in CI overrides `_get_ci_install_commands()`.
- Space authors: `_get_managed_files()` of `ZervFlowGitHubActionsSpace` returns `ci.yml` and `cd.yml` without the zerv flow sections; they are added in `ManagedContentSpace._assembled_managed_files()`, which `bake mc` and `TemplateSuite` read.

### Templates

- The semantic pull request workflow's `name` is `semantic-pull-request` instead of `ci`.
- In `security.yml`, the `trivy_scan_with` block holds the whole trivy-action `with:` key, defaults included. A stored value from before (extra inputs only) is dropped on sync, since the block was `trivy_with`: put your inputs back below the defaults.
- The comment above each multi-line editable block names it (`# (editable) permissions`, `# (editable) events`, `# (editable) more entries below` in `.gitignore` and `renovate.json5`) instead of a bare `# (editable)`. Sync rewrites these marker lines and keeps every block's content; a `.gitignore` synced with the old marker keeps its github/gitignore commit.
- `.pre-commit-config.yaml` pins are a block on their own line (`# (editable) pin` above `rev:`) instead of a trailing `# (editable)`, and `--maxkb` is part of the multi-line `check_added_large_files_options` block holding the whole `args:` line.
- Editable blocks and template hooks follow one naming convention: workflow-level blocks unprefixed, job-level blocks `<job>_<thing>` with the full job id, pins `pin_<job>_<owner>_<repo>`, catch-alls `jobs`, `<job>_steps` and `repo`, hooks named after what goes in. There is no migration for the renames below: on sync a stored value under an old name is dropped with a note and the block starts from its default.

#### Renamed editable blocks, old -> new

| File                        | Old                            | New                                                             |
| --------------------------- | ------------------------------ | --------------------------------------------------------------- |
| `security.yml`              | `trivy_runs_on`                | `trivy_scan_runs_on`                                            |
|                             | `trivy_timeout`                | `trivy_scan_timeout`                                            |
|                             | `trivy_checkout`               | `pin_trivy_scan_actions_checkout`                               |
|                             | `trivy_action`                 | `pin_trivy_scan_aquasecurity_trivy_action`                      |
|                             | `trivy_with`                   | `trivy_scan_with` (now the whole `with:` key)                   |
|                             | `gitleaks_checkout`            | `pin_gitleaks_actions_checkout`                                 |
|                             | `gitleaks_action`              | `pin_gitleaks_gitleaks_gitleaks_action`                         |
| `pre-commit.yml`            | `pre_commit_checkout`          | `pin_pre_commit_actions_checkout`                               |
|                             | `pre_commit_mise`              | `pin_pre_commit_jdx_mise_action`                                |
|                             | `pre_commit_cache`             | `pin_pre_commit_actions_cache`                                  |
| `publish.yml`               | `publish_checkout`             | `pin_publish_actions_checkout`                                  |
|                             | `publish_mise`                 | `pin_publish_jdx_mise_action`                                   |
| `test.yml`                  | `test_python_versions`         | `python_versions`                                               |
|                             | `test_target_python_version`   | `target_python_version`                                         |
|                             | `test_checkout`                | `pin_test_actions_checkout`                                     |
|                             | `test_mise`                    | `pin_test_jdx_mise_action`                                      |
|                             | `test_cache`                   | `pin_test_actions_cache`                                        |
|                             | `test_codecov`                 | `pin_test_codecov_codecov_action`                               |
|                             | `test_sonarqube`               | `pin_test_sonarsource_sonarqube_scan_action`                    |
| `semantic-pull-request.yml` | `semantic_pull_request_action` | `pin_semantic_pull_request_amannn_action_semantic_pull_request` |
| `renovate.json5`            | `rules`                        | `repo`                                                          |
| `.pre-commit-config.yaml`   | `pre_commit_hooks_rev`         | `pin_pre_commit_pre_commit_hooks`                               |
|                             | `gitleaks_rev`                 | `pin_gitleaks_gitleaks`                                         |
|                             | `check_yaml`                   | `check_yaml_options`                                            |
|                             | `max_kb`                       | `check_added_large_files_options` (the whole `args:` line)      |

Unchanged: `ci.yml` and `cd.yml` (`events`, `concurrency`, the section blocks and their pins), `.gitignore` (`repo`), `oxfmt.config.ts` (`ignore`), `.pre-commit-config.yaml` (`hook_<id>`, `repo`), and the job-level `*_runs_on`, `*_timeout`, `*_steps`, `test_os`, `gitleaks_env` and `jobs` blocks.

#### Renamed template hooks (Space authors), old -> new

| File                      | Old                 | New                |
| ------------------------- | ------------------- | ------------------ |
| `.pre-commit-config.yaml` | `space_hooks`       | `pre_commit_hooks` |
| `security.yml`            | `trivy_inputs`      | `trivy_scan_with`  |
|                           | `gitleaks_env_vars` | `gitleaks_env`     |
|                           | `extra_jobs`        | `jobs`             |

A company Space that calls `insert()` with an old name fails with `there is no template hook '<old>'`. `zerv_flow_sections` in ci and cd is unchanged.

## New

- Node settings: `lint_script` (default `"lint"`) and `typecheck_script` (default `"typecheck"`) on `BunSpace` and `NpmSpace` name the scripts `bake lint` runs as fast steps when `package.json` has them; `None` skips one. A repo with a `typecheck` script now sees it run in lint and pre-commit.
- Trivy setting: `TrivySpace.trivyignore_file` (default `".trivyignore.yaml"`) is passed to `bake scan` as `--ignorefile` when the file exists; `None` never passes it.
- `release_branch` (default `"main"`) on `ZervFlowGitHubActionsSpace` names the release branch once: `.releaserc.mjs` `branches`, the default `push` branch of cd's `events` block and `allowed_workflow_dispatch_branches` of cd's `semantic-release` job.
- Replace a parent template: replace its entry in `_get_managed_files()` with `ManagedFile.from_text(...)`. A replaced zerv flow `ci.yml` or `cd.yml` still gets the flow's sections; keep the `{% hook zerv_flow_sections %}` line in the copy (without it, sync exits 2 and names the file). This replaces staging adapters that imported `_render_sections`, `SECTIONS_HOOK` or `WORKFLOW_PATHS`.
- Stack methods on `BaseSpace`, extended with `super()`: `_get_install_commands()` (ordered, used by setup-dev), `_get_ci_install_commands()` (used by test, pre-commit and publish), `_get_ci_cache_paths()`, `_get_ci_cache_key_files()`, `_get_ci_steps()` (named `CiStep` values, `CiStep` exported from `bakelib`), `_get_ci_test_matrix()` and `_get_ci_test_inputs()`. A Node (`BunSpace`, `NpmSpace`) or Rust repo on the zerv flow gets managed `test.yml` and `pre-commit.yml`.
- Drop SonarQube with `del steps["sonarqube-scan"]` in `_get_ci_steps()`: the step, its `SONAR_TOKEN` in `test.yml`, the secret in both callers and the then unused `target_python_version` input go with it (a repo's own job reading `inputs.target_python_version` then needs it back).
- Setup-dev steps: `bake setup-dev` runs the named steps of `_get_setup_dev_steps()` (at the `project` checkpoint: `clean`, `pre-commit-install`, `pep723-bakefile-sync` for a standalone bakefile, `install-dependencies`), so a repo replaces or drops one by name, for example `steps.remove("pre-commit-install")`.
- Fixed-spot steps (Space authors): a step that must run at a fixed spot names a checkpoint with `at=`, whatever the steps around it. Managed content adds its steps this way (`managed-content-drift`, `managed-content-sync`, `managed-content-lock`, `managed-content-refresh`).
- New editable blocks: `permissions` in every workflow; `concurrency` in every workflow (ci and cd keep the name `concurrency`, default unchanged; empty by default in publish, test and pre-commit); `events` in semantic-pull-request (add `merge_group` for a merge queue); `extends` in `renovate.json5`; a top-level `exclude` and one `<hook id>_options` block per hook in `.pre-commit-config.yaml`; catch-alls `test_steps`, `trivy_scan_steps`, `gitleaks_steps`, `jobs` in semantic-pull-request, and `repo` at the end of `oxfmt.config.ts` and `.releaserc.mjs`.
- Docs: "Rules for templates" in the managed-content docs covers what must be editable, the naming convention and the comment markers, and `CODING_STANDARDS.md` has the seam rule for Space authors.

## Fixes

- `cd.yml`: `create-version-prefix-tags` needs `semantic-release` and `zerv-versioning` and runs only when semantic-release published a release, so the `vX` and `vX.Y` tags no longer move without a release.
- Every CD versioning job has a `name:`, so the Actions UI shows readable job names.
- Takeover keeps editable blocks: `bake mc sync` takes over a headerless file with no `bake.lock` entry without `--force` when it matches the template outside its editable blocks (marker lines included), keeping each block's content (pins, settings). It notes `taken over, its editable blocks kept`. A file that differs outside the blocks still exits 2, and `--force` still writes the defaults.
- `bakefile lint` passes the bakefile's directory to `ty` as an extra search path, so a standalone (PEP 723) `bakefile.py` that imports a local package passes without a `ty: ignore`.
- `TrivySpace`: the YAML ignore form works in `bake scan` (see the Trivy setting above).

## 16 Review fixes

Folded into the sections above: labelled markers on multi-line editable blocks (Templates), `BAKE_MANAGE_CONTENT` ignored silently (Upgrading step 1), `--ignore-scripts` in the CI install only through `_get_ci_install_commands()` so local `bake setup-dev` runs lifecycle scripts again (Shared CI workflows), and named setup-dev steps in `_get_setup_dev_steps()` (New).
