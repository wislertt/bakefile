# Release notes: managed content switch and git hooks

Upgrade path for downstream repos. If this ships in one release with #176 (adopt bakelib_next), fold these notes into #176's, so a repo sees one upgrade path. Docs: `docs/site/bakelib/managed-content.mdx` ("Turning it on", "Git hooks"), `docs/site/bakelib/spaces.mdx` and `docs/site/bakelib/stepped-commands.mdx` ("Adding a tier", "Removing, renaming or reordering tiers and checkpoints", "Extending a parent's step"). Decisions: ADR 0013, ADR 0015, ADR 0016, ADR 0017.

## Upgrade checklist

1. Decide on managed content. It is off unless your bakebook sets `bake_manage_content = True`. A `v0.0.94` bakefile that already sets it needs no change.
2. List `PreCommitSpace` in your bakebook to keep git hooks. Bare `BaseSpace` no longer installs pre-commit.
3. If you list `DvcSpace`, list `PreCommitSpace` and set `bake_manage_content = True`, or `bakefile.py` fails to load.
4. On zerv flow, change the required branch-protection check from `pre-commit / pre-commit` to `lint / lint`.
5. In a repo with a `bakefile.py` below the git root, move `PreCommitSpace`, zerv flow, security, Renovate and `DvcSpace` to the root `bakefile.py`; split a company Space that mixes them with general Spaces into a root Space and a service Space.
6. Run `bake mc sync` (with the switch on) and review the diff.

## Managed content is a switch, off by default

- `bake_manage_content` is a class attribute on your bakebook in `bakefile.py`, off by default. No environment variable reads it (`BAKE_MANAGE_CONTENT` is not read), so CI and your machine always agree.

    ```python
    class MyBakebook(PythonSpace, PreCommitSpace):
        bake_manage_content = True
    ```

- `v0.0.94` bakefiles that set `bake_manage_content = True`, or annotate it (`bake_manage_content: bool = True`), keep working.
- While it is off, bake leaves managed files and `bake.lock` as they are: nothing is written, checked or deleted. `bake --help` hides the `mc` group, and `bake mc sync` and `bake mc lock` exit 2 with "managed content is off: set `bake_manage_content = True` on your bakebook class in bakefile.py". `bake lint` runs no drift check, and `bake setup-dev` and `bake update` run no sync, lock or refresh.
- Turning it back on goes through the normal sync: a change made outside the editable blocks while it was off asks for `--force`.
- To own one file but keep the rest managed, detach it with `.detach()` as before.
- Tried #176 from `develop`? `ManagedContentSpace` is gone: importing it fails. Remove it from your bases and set `bake_manage_content = True` instead. `GitHubActionsSpace`, `RenovateSpace` and `DvcSpace` no longer bring managed content in.

## Files-only Spaces need the switch on

`ZervFlowGitHubActionsSpace`, `SecurityGitHubActionsSpace` and `RenovateSpace` only write files. A bakebook that lists one with the switch off fails when bake loads `bakefile.py` and creates the bakebook (`bakebook = MyBakebook()`). The error names the Space and both fixes: set `bake_manage_content = True`, or remove the Space. For zerv flow and security it adds that `GitHubActionsSpace` keeps jactionlint and pin bumps, so you can list it instead.

## Git hooks: list `PreCommitSpace`

- Pre-commit left `BaseSpace`: its mise tool (`pipx:pre-commit`), its required CLI, the `pre-commit-install` setup-dev step, the `pre-commit-autoupdate` update step and the managed `.pre-commit-config.yaml` now come from `PreCommitSpace`. List it in your bakebook to keep git hooks; no Space brings it in for you.
- Without a hook tool, a bakebook loads, `bake lint` works, and no git hooks are installed. Hook scripts installed before stay in `.git/hooks/` until you remove them (`pre-commit uninstall`). The `pipx:pre-commit` entry stays in your mise config until you remove it.
- A bakebook override that removes or names `pre-commit-install` or `pre-commit-autoupdate` now fails without `PreCommitSpace`, since the step no longer exists there.
- `PreCommitSpace` installs a hook script for every git stage the declared git hooks use: `pre-commit install --hook-type pre-commit`, plus `--hook-type pre-push` with DVC.
- With the switch off, `PreCommitSpace` still installs hooks and runs `pre-commit autoupdate`, and you own `.pre-commit-config.yaml`.
- `.pre-commit-config.yaml` moved template, so its `bake.lock` key changes from `bakelib.spaces.base:pre-commit-config.yaml` to `bakelib.spaces.git_hooks:pre-commit-config.yaml`. A plain `bake mc sync` rewrites the key and keeps your editable blocks; no migration is needed. The only text change is `stages: [pre-commit]` on the `lint` hook.
- Load errors: two hook tools (when the bakebook class is defined); a declared git hook other than `lint` without a hook tool, and a hook tool with the switch off and a declared git hook other than `lint` (when `bakefile.py` creates the bakebook). The last two count the bakebook's own `_get_git_hooks()` too.

## DVC

- `DvcSpace` declares `dvc-push` (`bake dvc push` at pre-push) as a git hook and no longer installs the pre-push stage itself: its `pre-commit-install-pre-push` setup-dev step is gone, and `PreCommitSpace`'s `pre-commit-install` covers it.
- A bakebook that lists `DvcSpace` must list `PreCommitSpace` and set `bake_manage_content = True`, or it fails at load. The pre-push `dvc push` keeps `bake dvc gc --cloud` safe, so bake refuses a setup where the hook could silently go missing. This replaces the earlier plan that DVC keep working with managed content off.
- The hook in `.pre-commit-config.yaml` changes shape. It was one editable block, `hook_dvc_push`, holding the whole hook (`name: bake dvc push`). It is now fixed text (`id: dvc-push`, `name: dvc-push`, `entry: bake dvc push`, `language: system`, `pass_filenames: false`, `stages: [pre-push]`) followed by an editable `dvc_push_options` block, and it sorts before `lint`. If you edited the old block, the upgrade does not keep that edit: move it into `dvc_push_options`, or run `bake mc sync --force` if sync asks for it, and review the diff.

## Zerv flow: the `pre-commit` workflow becomes `lint`

- `.github/workflows/pre-commit.yml` is replaced by `.github/workflows/lint.yml` (workflow, job and check `lint`). Sync deletes the old file. If you edited `pre-commit.yml`, sync keeps it as a hand file with a note, and CI runs both until you delete it.
- Branch protection: change the required check from `pre-commit / pre-commit` to `lint / lint`, or pull requests wait on a check that never reports.
- `lint.yml` always runs `bake lint --all-tiers` (it ran `bake lint --slow` before), so CI runs every lint tier, one your bakebook adds included. With a hook tool listed, a step before it runs the hook tool's checks (`SKIP=lint pre-commit run --all-files` for `PreCommitSpace`), with its own `cache-pre-commit` step; without one, neither step is there.
- `cache-deps` no longer caches `~/.cache/pre-commit` or hashes `.pre-commit-config.yaml`; `cache-pre-commit` does, with its pin block `pin_lint_actions_cache_2`.
- Block renames (a new file, so edits to the old blocks do not carry over; copy them across by hand): `pre_commit_runs_on` to `lint_runs_on`, `pre_commit_timeout` to `lint_timeout`, `pre_commit_steps` to `lint_steps`, `pin_pre_commit_*` to `pin_lint_*`.
- `ZERV_PRE_COMMIT` is renamed `ZERV_LINT` (job `lint`, calling `lint.yml`), and `ZERV_WORKFLOWS` holds `lint.yml`.
- A `CiStep` with `workflows=frozenset({"pre-commit"})` must say `"lint"`; the default workflows are `{"test", "lint"}`.
- A company Space that anchors on the job by name (`section.index("pre-commit")`) must use `"lint"`.

## Shaping stepped commands

- CI runs `bake lint --all-tiers` (see the zerv flow section). Run `bake lint -a` locally to check what CI checks.
- Every stepped command (`bake lint`, `bake setup-dev`, `bake update`) takes `--all-tiers` (`-a`), which runs every tier however many there are. It cannot be combined with `-s`, `-f` or `--tier`; a step named by `--include` still runs whatever its tier.
- `steps.add_tier(name, before=... or after=...)` adds a tier to a stepped command without restating the parent's tiers, so a `medium` lint tier goes after `fast`, or a tier cheaper than any goes before the first. A step's `tier` is a plain string, so a step on your tier type checks. `set_default_tier(name)` takes a tier you added.
- `steps.add_checkpoint(name, before=...)` places a checkpoint before an existing one, the first included; `after=` works as before.
- `add_tier` and `add_checkpoint` take exactly one of `before=` or `after=`. Both, neither, an unknown neighbour or a name that already exists is an error that suggests the closest name.
- To remove, rename or reorder tiers or checkpoints, rebuild the collection from the parent's steps with your own tiers, checkpoints and default tier (`LintSteps(parent, tiers=..., checkpoints=..., default_tier=...)`). A parent step left on a tier or checkpoint you dropped fails with its name.
- `--help` of `-s`, `-f` and `--tier` names no tier any more (lint's said `-s` runs every check; setup-dev's and update's said `-f` skips the platform tier and `-ff` the tools tier). It points to `--plan`, which shows the bakebook's tiers, its own included. The flags behave as before.
- `params.StepsFastOption`, `params.StepsSlowOption`, `params.TierOption` and `params.AllTiersOption` give a bakebook's own stepped command the same tier-neutral flags. `params.tier_option(names)` still lists the names you pass, so an existing command keeps working.
- To run more work around a parent's step, add a step that waits for it (`after=`), or wrap its `run` with `replace(name, run=...)` and return the wrapped run's `Skip` or `Warn` from the wrapper.
- `bake assert-setup-dev` lints with `--all-tiers`.

## Root and non-root bakebooks

- A `bakefile.py` whose directory holds a `.git` entry (a directory, or a file in a worktree or submodule), or that is in no git repo, is a root bakebook. One below the git root is a non-root bakebook. Bake tells them apart from the directory; you mark nothing.
- `PreCommitSpace`, `ZervFlowGitHubActionsSpace`, `SecurityGitHubActionsSpace`, `RenovateSpace` and `DvcSpace` (and subclasses of them) fail at load in a non-root bakebook. The error names each of them and the git root bake found: list them in the root `bakefile.py` instead. `GitHubActionsSpace` and `SubmodulesSpace` keep working there.
- With `bake_manage_content = True`, a non-root bakebook writes no repo-level managed file: no `.gitignore`, `oxfmt.config.ts`, `.pre-commit-config.yaml`, `.releaserc.mjs`, `.github/renovate.json5` or workflow. `bake lint` still runs oxfmt with the root `oxfmt.config.ts`. A non-root bakebook with no file of its own directory runs no managed-content step and writes no `bake.lock`; `bake setup-dev` and `bake update` print `repo-level managed content is left to the root bakebook at <git root>`. `bake mc sync`, `bake mc lock` and `bake lint` print no such line.
- The switch is not forced off in a non-root bakebook, so a company Space can set it once for its roots and its non-root bakebooks.
- A non-root bakebook that wrote `.gitignore` or `oxfmt.config.ts` before this release, and has an old `bake.lock`, sees those lock entries as files no Space produces any more. With no file of its own directory it runs no managed-content step, so `setup-dev`, `update` and `lint` leave them alone; a `bake mc sync` you run there deletes each one that still matches the lock and keeps a changed one as a hand file with a note. A non-root bakebook whose Spaces declare a file of its own directory (`location=BAKEBOOK_DIR`) still syncs in `setup-dev` and `update`, so its next sync does the same. Move any ignore rules you need to the root `.gitignore` first.
- **Company Spaces that mix general and repo-root-only Spaces** cannot be a base for non-root bakebooks. Split one into a root Space (the general Spaces plus zerv flow, `PreCommitSpace` and the rest) and a service Space (the general Spaces only), and build the root `bakefile.py` on the first and each service `bakefile.py` on the second.

## For Space authors

- Every Space has the managed-file, managed-value and gitignore methods (`_get_managed_files()`, `_get_managed_values()`, `_get_gitignore_templates()`, `_get_gitignore_lines()`), so `super()` always works. They reach the files only while the bakebook turns the switch on.
- A Space that only writes files sets `files_only = True`. The check runs on the bakebook `bakefile.py` creates, so a shared Space built on a files-only Space (a company Space on `ZervFlowGitHubActionsSpace`) needs nothing extra.
- Git hooks are declared with `_get_git_hooks()`, a dict from id to `GitHook(command, stages)`, extended with `super()`. `_get_pre_commit_hooks()` and raw pre-commit YAML hooks are gone.
- The git-hook load checks run on the bakebook `bakefile.py` creates, so a Space that declares git hooks, one built on `DvcSpace` included, needs no hook tool or override of its own.
- A hook-tool Space sets `hook_tool` to its name and returns its CI command from `_get_hook_tool_ci_command()`.
- A Space made only for the repo root sets `repo_root_only = True`, so a non-root bakebook that lists it, or a Space built on it, fails at load. A bakebook cannot set it back to `False`. A Space that sets `hook_tool` fails the same way without the marker.
- Each `ManagedFile` has a `location`: `REPO_ROOT` (the default, so every file declared before keeps its meaning) or `BAKEBOOK_DIR`, both from `bakelib.managed_content`. Pass `location=BAKEBOOK_DIR` to `ManagedFile(...)` or `ManagedFile.from_text(...)` for a file a non-root bakebook writes in its own directory.
- `TemplateSuite` sets `bake_manage_content = True` on every Space it renders, and skips the git-hook load checks, since it renders one Space rather than a bakebook.
