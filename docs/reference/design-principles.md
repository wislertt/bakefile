<!-- managed by bakefile; run `bake mc view <path>` to see what you may edit -->

# Design principles

The design rules that hold in more than one area of this repo. They shape a change before it is written. How to write the code is in `CODING_STANDARDS.md`.

- A rule enters once two areas need it. A rule for one area stays in the Principles section of that area's README, and `AGENTS.md` points to each.
- Each rule gives the rule, its reason and the areas it holds in.
- A rule a check can enforce becomes a lint step or a test instead.

## Rules

### Library scope

`src/` holds only general-purpose code. A piece may be opinionated, but any repo can opt into it as it is, and nothing in it names or assumes a specific project. A need specific to particular projects, teams or organisations belongs outside `src/`, in code that subclasses and overrides ours (`docs/site/concepts/sharing-tasks.mdx`). A part that differs between downstream repos or stacks is a named seam, so extending bakefile there never means copying its code or using a private name. Add a seam only when the need looks general, so that other repos can have it too. A need of one repo is solved in that repo, even when it has to copy code there. A managed template or its `.expected` file holds only text that fits any user's repo; a fact about this repo goes in this repo's editable blocks.

Areas: all of `src/`.

### A Space declares, one Space writes

A Space states what it needs as data, and the one Space that owns the file or tool renders it, so swapping the tool changes one class. Areas:

- Git hooks: `_get_git_hooks()`, written by the hook-tool Space (`docs/adr/0016-git-hooks-declared-hook-tool-is-a-space.md`).
- Deploy jobs: `PythonLibSpace` declares them in `_get_deploy_jobs()`, and the zerv flow Space writes them.
- GitHub labels: the zerv flow declares them in `_get_github_labels()`, and `GitHubSettingsSpace` writes them.

### When two declarations clash, fail and name both sides

Picking one silently hides the loser. This is for declarations collected in a list. In a seam that returns a dict by id, a later class replaces an entry on purpose. Areas:

- GitHub labels, settings and rulesets: `_check_clashes`.
- zerv flow jobs and their labels.
- Factory slots: `_check_slots`.
- Hook tools: `check_one_hook_tool`.

### An opinion is opt-in, in a class named for it

A plain `<Tool>Space` holds what nearly every repo wants, and one way of working gets its own class, so a repo takes the tool without the opinion. Areas:

- GitHub settings: `ZervFlowGitHubSettingsSpace` on top of `GitHubSettingsSpace`.
- Git hook tools: `PreCommitSpace`, not `BaseSpace`.
- The Factory: `ZervFlowFactory`, not `BaseFactory`.

### A Dry run is for the person reading it

`bake -n` shows what the real run would do, as exactly as it can.

- It may run anything that makes the preview true, the task's own commands included: syncing dependencies so the bakefile loads, listing files, fetching, or a tool's own dry mode.
- It never does what the person is previewing: the delete, write, push or deploy is printed, not done.
- `ctx.run` only prints by default. A task passes `dry_run=False` for a command the preview needs.
- When it cannot show the real thing, it fails with the reason, and never shows a guess.

Areas:

- Loading the bakefile: a missing import still runs `uv sync` under `-n`.
- `bake clean`: lists the ignored files for real, then prints each path it would remove.
- `DvcSpace`: its gc fetches for real and passes `--dry` to `dvc gc`.

### A person skips the release wait, never bake

No bake option or command takes one release before the wait (`release_age_days`) is over, a release of bakefile included. Such a skip is decided case by case, so the person makes it with the tool itself, such as `uv` or `mise` ("Taking one update early" in `docs/site/bakelib/spaces.mdx`). A repo can still set another wait, or none, for all its tools. Areas:

- `bake update`, for each tool that has the wait.
- Any command that moves a repo to a named release.

### Wrapped tools

Do not reinvent what a wrapped tool already does: use the tool's own command by default, such as `uv sync --frozen` rather than bake tracking a lock hash (wislertt/bakefile#222). A copy of the tool's state drifts from the tool.

Areas:

- Python environments: `uv sync --frozen`.
- Tool versions: `mise lock` and `mise upgrade`.
- Package versions: `zerv.render()`.
