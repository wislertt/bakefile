---
status: accepted, amended by ADR-0017 (a non-root bakebook cannot list a hook tool)
---

# Git hooks are declared as data, one hook-tool Space runs them

Pre-commit was wired into `BaseSpace` (tool install, `pre-commit install`, autoupdate, the managed `.pre-commit-config.yaml`), and Spaces added hooks as raw pre-commit YAML: `DvcSpace` wrote its `dvc-push` hook in that format and installed the `pre-push` stage itself. Replacing pre-commit with prek or hk would have meant editing `BaseSpace`, DVC and the zerv flow CI.

`BaseSpace` defines a hook-tool protocol. Spaces declare git hooks through `_get_git_hooks()` as an id, a command and the git stages it runs at, always on the whole repo; `BaseSpace` declares `lint`. A hook-tool Space sets the `hook_tool` marker, renders the declared hooks into its own config, installs a hook script for every stage they use, and returns the command CI runs from `_get_hook_tool_ci_command()`, which the zerv flow `lint` workflow reads without importing it. `PreCommitSpace` is the first hook tool; no Space builds on it, so a project lists it and swapping tools is one line. Tool-specific checks (pre-commit's file checks, gitleaks) stay in the hook tool's own template.

Load checks in `BaseSpace` read only the protocol: two hook tools fail (they would overwrite each other's hook scripts); a declared git hook other than `lint` with no hook tool fails, because DVC's pre-push `dvc push` is what keeps `bake dvc gc --cloud` safe; and a hook tool with managed content off fails when a Space declares a git hook it could not write into the config the repo owns. Together the last two mean a project listing `DvcSpace` needs a hook tool and managed content on (ADR 0015). The two-tools check runs when a class is defined, since it reads only the bases. The other two run when `bakefile.py` creates the bakebook (`bakebook = MyBakebook()`), still at load: only that instance is known to be a bakebook rather than a Space, and it reads every hook the bakebook declares, its own included. An earlier version ran them at class definition and skipped any class that declared `_get_git_hooks()` itself, which let a bakebook that overrode it (even with a plain `super()` call) escape the check.

## Considered Options

- **Keep pre-commit in `BaseSpace`.** Rejected: a bare `BaseSpace` repo carries a tool it may not want, and every Space keeps writing pre-commit YAML.
- **An abstract `BaseHookToolSpace`.** Rejected for now: with one hook tool it adds a layer and catches nothing the load checks do not.
- **Hooks as raw text per tool.** Rejected: each Space would need one text per hook tool, which is what made the switch costly.
