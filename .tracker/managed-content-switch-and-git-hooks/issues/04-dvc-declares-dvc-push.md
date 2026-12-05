# 04: DVC declares dvc-push through the protocol

**What to build:** `DvcSpace` declares its `dvc-push` git hook at the pre-push stage as data, so any hook tool installs it, and bake refuses at load to drop a declared git hook silently: with no hook tool, or with a hook tool that cannot write it because managed content is off. This keeps `bake dvc gc --cloud` safe (spec: DVC, Load checks; user stories 25, 26, 35, 41, 42; ADR 0016).

**Blocked by:** 03

**Status:** resolved

- [x] `DvcSpace` declares `dvc-push` (command `bake dvc push`, stage pre-push) and no longer carries raw pre-commit YAML or its own pre-push install step
- [x] With `PreCommitSpace` and the switch on, the rendered config has `dvc-push` at pre-push with its options block, and setup-dev installs the pre-commit and pre-push stages
- [x] A declared git hook other than `lint` with no hook tool fails at load, naming the hook and telling the project to list `PreCommitSpace`
- [x] A hook tool, managed content off and a declared git hook other than `lint` fails at load
- [x] `PreCommitSpace` alone with the switch off still loads (only `lint` declared)

## Comments

- 2026-12-04: Done.
    - `DvcSpace._get_git_hooks()` declares `dvc-push` (`GitHook("bake dvc push", ("pre-push",))`). Removed `_get_pre_commit_hooks()` from `_ManagedContentSpace` and `DvcSpace`, the raw loop in `PreCommitSpace._pre_commit_config()`, and DVC's `pre-commit-install-pre-push` step; `pre-commit-install` now runs `pre-commit install --hook-type pre-commit --hook-type pre-push` with DVC.
    - `check_git_hooks_have_a_hook_tool(cls)` in `_git_hooks.py`, called after `check_one_hook_tool` in `BaseSpace.__pydantic_init_subclass__`. It skips a class that declares `_get_git_hooks` in its own namespace or is abstract: that is a Space, not a bakebook listing one (the same idea as `files_only` set on the class itself). So `MediaDvcSpace` re-declares `_get_git_hooks` (a plain `super()` call), and the stand-ins in `managed_content/testing.py` and `test_migration.py` copy `_get_git_hooks` like they copy `files_only`. A Space author building on `DvcSpace` without a hook tool has to do the same.
    - Consequence: `DvcSpace` now loads only with `PreCommitSpace` and `bake_manage_content = True`. User story 6 and ADR 0015 ("`DvcSpace` keeps working" with the switch off) no longer hold for DVC; the files-only test dropped its `DvcSpace` case. Ticket 06 should say so in the docs and release notes.
    - For ticket 06 release notes: DVC's pre-commit hook changed from the editable block `hook_dvc_push` (the whole hook, `name: bake dvc push`) to fixed text (`name: dvc-push`) plus an editable `dvc_push_options` block, and it now sorts before `lint`. A project that edited the old block moves its edit into `dvc_push_options` or syncs with `--force`. A DVC project must list `PreCommitSpace` and set `bake_manage_content = True`, or it fails at load.
    - Docs still describing `_get_pre_commit_hooks()` and `pre-commit-install-pre-push` (`docs/site/bakelib/managed-content.mdx`, `docs/site/bakelib/spaces.mdx`) are left for ticket 06.
