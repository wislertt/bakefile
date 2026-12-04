# 03: Hook-tool protocol and PreCommitSpace

**What to build:** `BaseSpace` offers the hook-tool protocol (declared git hooks, the `hook_tool` marker, the hook tool's CI command), and pre-commit moves out of `BaseSpace` into `PreCommitSpace`, the first hook tool, which a project lists itself. A bare `BaseSpace` repo has no git hooks (spec: Hook-tool protocol, `PreCommitSpace`, Load checks; user stories 22 to 24, 27 to 34, 36 to 40, 43, 44; ADR 0016).

**Blocked by:** 01

**Status:** resolved

- [x] `BaseSpace` declares the `lint` git hook (command `bake lint`, stage pre-commit) through a declaring method Spaces extend with `super()`; a git hook is an id, a command and one or more git stages, and runs once on the whole repo
- [x] `BaseSpace` has `hook_tool` (`None`) and a hook-tool CI command method (`None`)
- [x] `PreCommitSpace`, in a new git-hooks topic package and exported from `bakelib`, sets `hook_tool` to `"pre-commit"` and returns `SKIP=lint pre-commit run --all-files` as its CI command
- [x] It owns the pre-commit mise tool and required CLI, a setup-dev step installing a hook script for every stage the declared git hooks use, and the `pre-commit autoupdate` update step; all of these leave `BaseSpace`
- [x] With managed content on, it manages `.pre-commit-config.yaml`: shared file checks and gitleaks as before, and each declared git hook as fixed text plus one editable options block named after its id
- [x] With managed content off, it still installs hooks and updates pins, and the project owns its config
- [x] Listing two hook tools fails at load; a subclass of `PreCommitSpace` counts once
- [x] A bare `BaseSpace` bakebook loads, lint works, and no hook-tool step runs
- [x] The template's `bake.lock` key change is confirmed to need only a relock, or a migration is added
- [x] This repo's `bakefile.py` lists `PreCommitSpace`; `bake mc sync` reports up to date and `bake setup-dev` installs the hooks

## Comments

- 2026-12-04: For tickets 04 and 05:
    - The protocol lives in `src/bakelib/spaces/base/_git_hooks.py`, a layer between `_ManagedContentSpace` and `BaseSpace`: `GitHook(command, stages)` (frozen; `stages` a non-empty tuple of `GitStage`), `_get_git_hooks() -> dict[str, GitHook]` (`BaseSpace` declares `LINT_GIT_HOOK` = `"lint"`, `bake lint` at `pre-commit`), `hook_tool: ClassVar[str | None]` and `_get_hook_tool_ci_command() -> str | None`. `GitHook`, `GitStage` and `LINT_GIT_HOOK` are exported from `bakelib.spaces.base`; `GitHook` and `PreCommitSpace` from `bakelib`.
    - `BaseSpace.__pydantic_init_subclass__` (in `space.py`) calls `check_one_hook_tool(cls)` after `super()`, so the switch is already settled. Ticket 04: add `check_git_hooks_have_a_hook_tool(cls)` (and the switch-off check) next to it in `_git_hooks.py`, reading declared hooks from a bare instance (`cls.__new__(cls)._get_git_hooks()`), and raise `TypeError` like the two-tools check. A project has a hook tool when `cls.hook_tool is not None`.
    - Ticket 04: DvcSpace still uses the raw interim path. `_get_pre_commit_hooks()` (empty) stays on `_ManagedContentSpace` only so `DvcSpace` keeps rendering its raw `hook_dvc_push` block, and `PreCommitSpace._pre_commit_config()` inserts those raw hooks after the declared ones. When `DvcSpace` declares `dvc-push` (`GitHook("bake dvc push", ("pre-push",))`), delete `_get_pre_commit_hooks()` from `_ManagedContentSpace` and `DvcSpace`, the raw loop in `_pre_commit_config()`, and DVC's `pre-commit-install-pre-push` step. `PreCommitSpace`'s `pre-commit-install` step already runs `pre-commit install --hook-type pre-commit --hook-type pre-push` once any declared hook uses pre-push. A declared hook renders as `- id`, `name` (the id), `entry`, `language: system`, `pass_filenames: false`, `stages: [...]`, then the options block `<id>_options` (dashes to underscores), so DVC's block moves from `hook_dvc_push` to `dvc_push_options` and its name from `bake dvc push` to `dvc-push`. The expected files are `pre-commit-config.yaml@DvcPreCommitSpace.*` (`DvcPreCommitSpace` in `test_templates.py`); the DVC config test is in `tests/unit/bakelib/spaces/git_hooks/test_pre_commit_config.py`.
    - Ticket 05: read the hook-tool CI command with `space._get_hook_tool_ci_command()`; `PreCommitSpace` returns `SKIP=lint pre-commit run --all-files`, `BaseSpace` `None`. Zerv flow can read it from a bare instance as the managed files already are.
    - Template key move: `.pre-commit-config.yaml`'s lock key moved from `bakelib.spaces.base:pre-commit-config.yaml` to `bakelib.spaces.git_hooks:pre-commit-config.yaml`. A plain sync handles it: an unchanged file matches its lock entry by hash, so its locked edits carry over and the entry is rewritten with the new key. No migration needed (`TestTemplateMove` in `test_pre_commit_config.py`; this repo's `bake mc sync` did the same). The only text change for existing repos is `stages: [pre-commit]` on `lint`.
    - `bake setup-dev` here was checked by plan and dry run (`pre-commit install --hook-type pre-commit`), not run against the shared `.git`.
    - Docs: the bakebook README hook table and example now use `_get_git_hooks()`; `docs/site/bakelib/managed-content.mdx` still describes `_get_pre_commit_hooks()` and pre-commit on `BaseSpace`, left for ticket 06.
