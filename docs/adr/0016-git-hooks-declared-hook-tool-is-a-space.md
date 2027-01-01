# Git hooks are declared as data, one hook-tool Space runs them

Pre-commit was wired into `BaseSpace`, and Spaces added git hooks as raw pre-commit YAML, so replacing pre-commit with prek or hk meant editing `BaseSpace`, DVC and the zerv flow CI.

Spaces declare git hooks through `_get_git_hooks()` as an id, a command and the git stages it runs at, always on the whole repo. One hook-tool Space, marked `hook_tool`, renders them into its own config, installs their stages and runs the hook tool as a lint step. `PreCommitSpace` is the first; no Space builds on it, so a project lists it and swapping tools is one line. A bakebook may list one hook tool, and a git hook other than `lint` needs one with managed content on (ADR 0006): DVC's `dvc-push` is what keeps `bake dvc gc --cloud` safe, so a bakebook listing `DvcSpace` cannot turn either off.

## The hook tool runs inside `bake lint`

The hook-tool Space adds a lint step that runs the hook tool on all files, and CI runs only `bake lint --all-tiers`. With a CI step of its own for the hook tool, a local `--all-tiers` run could pass while CI failed, on trailing whitespace for one.

- **Tier: `slow`**, so a plain `bake lint` leaves it out: a commit already runs the hooks, and a first run downloads them.
- **Added in `_get_lint_steps()`**, as every Space adds a lint step, so a bakebook with no hook tool has no such step and no Space declares a command for CI.
- **Named after the tool**, `pre-commit` for `PreCommitSpace`, as the other lint steps are.
- **Alone in the `format` phase**, since hooks write files. It comes after `uv-lock`, because a hook that calls `uv run` would update a stale `uv.lock` before that step could report it.
- **A hook that changes a file fails the run**, locally and in CI, as a built-in `format` step does.
- **It never calls itself.** The config's `lint` hook runs `bake lint`, so the step skips that hook, and inside a hook the step itself is skipped.
- **Hooks do not inherit `GITHUB_TOKEN`.** CI gives the token to `bake lint`, and the step removes it from the hook tool's environment. A hostile hook can still read it from the environment of the running `bake` process.

## Considered Options

- **Keep pre-commit in `BaseSpace`.** Rejected: a bare `BaseSpace` repo carries a tool it may not want, and every Space keeps writing pre-commit YAML.
- **An abstract `BaseHookToolSpace`.** Rejected for now: with one hook tool it adds a layer and catches nothing the load checks do not.
- **Git hooks as raw text per tool.** Rejected: each Space would need one text per hook tool, which is what made the switch costly.
- **Checking git hooks when a class is defined.** Rejected: only the bakebook `bakefile.py` creates is known to be a bakebook, and a class that overrode `_get_git_hooks()` escaped the check.
- **A lint tier of its own above `slow`.** Rejected: it adds a public tier to keep one step out of `--slow`.
- **Keeping the CI command beside the lint step, or a step `BaseSpace` builds from it.** Rejected: a second way to add a lint step, for one Space.
- **The step in `pre-format`, before everything that writes.** Rejected: it would run before `uv-lock`.
- **A warning about a workflow that still runs the hook tool itself.** Rejected: a managed `lint.yml` is reported as drift, and in a hand-kept one the hooks only run twice.
