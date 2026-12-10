# Git hooks are declared as data, one hook-tool Space runs them

Pre-commit was wired into `BaseSpace`, and Spaces added git hooks as raw pre-commit YAML, so replacing pre-commit with prek or hk meant editing `BaseSpace`, DVC and the zerv flow CI.

Spaces declare git hooks through `_get_git_hooks()` as an id, a command and the git stages it runs at, always on the whole repo. One hook-tool Space, marked `hook_tool`, renders them into its own config, installs their stages and gives CI its command. `PreCommitSpace` is the first; no Space builds on it, so a project lists it and swapping tools is one line. A bakebook may list one hook tool, and a git hook other than `lint` needs one with managed content on (ADR 0006): DVC's `dvc-push` is what keeps `bake dvc gc --cloud` safe, so a bakebook listing `DvcSpace` cannot turn either off.

## Considered Options

- **Keep pre-commit in `BaseSpace`.** Rejected: a bare `BaseSpace` repo carries a tool it may not want, and every Space keeps writing pre-commit YAML.
- **An abstract `BaseHookToolSpace`.** Rejected for now: with one hook tool it adds a layer and catches nothing the load checks do not.
- **Git hooks as raw text per tool.** Rejected: each Space would need one text per hook tool, which is what made the switch costly.
- **Checking git hooks when a class is defined.** Rejected: only the bakebook `bakefile.py` creates is known to be a bakebook, and a class that overrode `_get_git_hooks()` escaped the check.
