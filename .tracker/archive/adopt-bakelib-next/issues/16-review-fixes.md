# 16: Review fixes

**What to build:** The findings of the code review of `feat/adopt-bakelib-next` against `main` are fixed, with the user's decisions on the open ones (spec: Rules for templates, The seam rule, user stories 23 and 6).

**Blocked by:** 01 to 15

**Status:** resolved

- [x] 1. Every multi-line editable block in a shipped template has a labelled marker (`# (editable) <what>`); this repo re-synced and the expected outputs updated
- [x] 2. Node's `stray-lockfiles` lint step runs after the base steps
- [x] 3. ADR 0012 says a type checker catches only an override that calls `super()._get_managed_files()` or `super()._get_pre_commit_hooks()`
- [x] 4. Docs say a shared workflow (`test.yml`, `pre-commit.yml`, `publish.yml`) is replaced through `ZervFlowJobs.workflows`, not `_get_managed_files()`
- [x] 5. Release notes: a leftover `BAKE_MANAGE_CONTENT` is ignored silently (Upgrading)
- [x] 6. `--ignore-scripts` for Bun and npm only in the CI install; `bake setup-dev` runs without it
- [x] 7. The ci/cd `jobs` exception stays as is (no change)
- [x] 8. The `LintStep` default tier stays `"slow"` (no change)
- [x] 9. Setup-dev cleaning, `pre-commit install`, `bakefile sync --frozen` and the install commands are named steps in `_get_setup_dev_steps()`
- [x] 10. Cleanups: a NamedTuple for shared workflow entries, one managed sync step method, one command lint step helper, what-not-why comments removed
- [x] 11. Shared CI filling lives in `github_actions/shared_ci.py`, without the `if workflow == "test":` special case; rendered output unchanged

## Comments

- 1: Labels are the block name with spaces (`events`, `permissions`, `concurrency`), except the `.gitignore` and `renovate.json5` catch-alls (`more entries below`) and `oxfmt.config.ts`'s `ignore patterns`. The `.gitignore` stack section is found by its marker line, so `stack_section()` also accepts the old bare marker: a repo upgrading keeps its github/gitignore commit instead of fetching main. Docs examples in `managed-content.mdx` updated. Test fixtures that are not shipped templates keep bare markers.
- 6: New `BaseSpace._get_ci_install_commands()`, by default `_get_install_commands()`; `BunSpace` and `NpmSpace` add `--ignore-scripts` to their own command there, so it composes with other stacks and a changed install command reaches both. The CI output is unchanged.
- 9: `bakefile-sync` is always in the mapping and checks for a standalone bakefile when it runs, like `bakefile-lint`. `install-dependencies` runs `_get_install_commands()`. `FnoxSpace` and `DvcSpace` still extend `_setup_project()` with `super()` (out of this list).
- 10, 11: the pin-block and indent helpers moved to `github_actions/_job_text.py` so `shared_ci.py` and `zerv_flow.py` both use them without a cycle. `shared_ci.fill_shared_workflows()` fills the files from a `StackCi` value and returns the secrets per workflow; the zerv flow keeps only the caller jobs (`SHARED_CI_CALLERS`). `SharedWorkflow.takes_test_matrix` replaces the `"test"` check. Snapshots unchanged.
