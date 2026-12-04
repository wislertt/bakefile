# 03: Hook-tool protocol and PreCommitSpace

**What to build:** `BaseSpace` offers the hook-tool protocol (declared git hooks, the `hook_tool` marker, the hook tool's CI command), and pre-commit moves out of `BaseSpace` into `PreCommitSpace`, the first hook tool, which a project lists itself. A bare `BaseSpace` repo has no git hooks (spec: Hook-tool protocol, `PreCommitSpace`, Load checks; user stories 22 to 24, 27 to 34, 36 to 40, 43, 44; ADR 0016).

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] `BaseSpace` declares the `lint` git hook (command `bake lint`, stage pre-commit) through a declaring method Spaces extend with `super()`; a git hook is an id, a command and one or more git stages, and runs once on the whole repo
- [ ] `BaseSpace` has `hook_tool` (`None`) and a hook-tool CI command method (`None`)
- [ ] `PreCommitSpace`, in a new git-hooks topic package and exported from `bakelib`, sets `hook_tool` to `"pre-commit"` and returns `SKIP=lint pre-commit run --all-files` as its CI command
- [ ] It owns the pre-commit mise tool and required CLI, a setup-dev step installing a hook script for every stage the declared git hooks use, and the `pre-commit autoupdate` update step; all of these leave `BaseSpace`
- [ ] With managed content on, it manages `.pre-commit-config.yaml`: shared file checks and gitleaks as before, and each declared git hook as fixed text plus one editable options block named after its id
- [ ] With managed content off, it still installs hooks and updates pins, and the project owns its config
- [ ] Listing two hook tools fails at load; a subclass of `PreCommitSpace` counts once
- [ ] A bare `BaseSpace` bakebook loads, lint works, and no hook-tool step runs
- [ ] The template's `bake.lock` key change is confirmed to need only a relock, or a migration is added
- [ ] This repo's `bakefile.py` lists `PreCommitSpace`; `bake mc sync` reports up to date and `bake setup-dev` installs the hooks
