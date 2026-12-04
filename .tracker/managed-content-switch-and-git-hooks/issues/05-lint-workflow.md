# 05: zerv flow pre-commit workflow becomes lint

**What to build:** The shared `pre-commit` CI workflow becomes `lint`: it always runs `bake lint --slow`, and runs the hook tool's checks with the command the hook tool gives only when one is listed, so zerv flow never hard-codes pre-commit (spec: CI; user stories 45 to 48, 50).

**Blocked by:** 03

**Status:** resolved

- [x] The workflow is `lint` everywhere: its file, job and check name, the CI workflow value stack Spaces target, the default workflows of a CI step, and zerv flow's check job
- [x] With a hook tool, the workflow has the hook-run step and its cache, running the hook tool's CI command; without one, neither appears
- [x] Both renders pass `jactionlint` and match their expected files
- [x] Sync removes the old `pre-commit` workflow file as a managed file bake stopped producing (confirmed, or handled)
- [x] Existing CI steps that targeted `pre-commit` (Python's) target `lint`
- [x] This repo's workflows re-synced; `bake mc sync` reports up to date

## Comments

- 2026-12-04: Done.
    - The template is `bakelib.spaces.github_actions:lint.yml` (`.github/workflows/lint.yml`); job and check `lint`; `CiWorkflow` is `Literal["test", "lint"]` and a `CiStep`'s default workflows are `{"test", "lint"}`; the zerv flow job export `ZERV_PRE_COMMIT` is now `ZERV_LINT` (job `lint`, calling `lint.yml`). Python's CI steps target the workflows by default or `test` only, so none named `pre-commit`.
    - The hook-run step comes from `_get_hook_tool_ci_command()`: zerv flow inserts `run-<hook_tool>` at the new `hook_tool_run` template hook, before `run-lint-slow`, only when the command is not `None`.
    - The hook tool's cache: the protocol has no cache member, so `PreCommitSpace` adds it as a `CiStep` (`cache-pre-commit`, `after_install`, workflows `{"lint"}`), its own `actions/cache` step on `~/.cache/pre-commit` keyed on `.pre-commit-config.yaml`; its pin block is `pin_lint_actions_cache_2`. The shared `cache-deps` step no longer caches `~/.cache/pre-commit` or hashes `.pre-commit-config.yaml`, so it matches `test.yml`'s. Without a hook tool, `lint.yml` has neither step.
    - Sync deletion confirmed: this repo's `bake mc sync` printed `.github/workflows/pre-commit.yml: deleted, no Space produces it` and rewrote ci and cd. A repo that edited `pre-commit.yml` keeps it as a hand file (sync notes it), so CI would run both until they delete it.
    - Block renames for the release notes: `pre_commit_runs_on`, `pre_commit_timeout`, `pre_commit_steps`, `pin_pre_commit_*` become `lint_runs_on`, `lint_timeout`, `lint_steps`, `pin_lint_*` (a new file, so edits to the old blocks do not carry over).
    - Ticket 06 release notes: change the required branch-protection check from `pre-commit` to `lint` (the reusable workflow is called from the ci job `lint`, so the check name GitHub shows is `lint / lint`, was `pre-commit / pre-commit`); `ZERV_PRE_COMMIT` renamed `ZERV_LINT`; a `CiStep` with `workflows=frozenset({"pre-commit"})` must say `"lint"`; a company Space that indexes the `pre-commit` job (`section.index("pre-commit")`) must use `"lint"`.
    - Docs still naming the old workflow, left for ticket 06: `src/bake/bakebook/README.md` (the `_get_zerv_flow_jobs()` row), `docs/site/bakelib/managed-content.mdx` (shared workflows, `ZERV_PRE_COMMIT` table and examples), `docs/site/bakelib/spaces.mdx`, ADR 0011.
