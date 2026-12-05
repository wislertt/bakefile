# Spec: managed content switch and git hooks

Status: ready-for-agent

Branch: `feat/managed-content-switch-and-git-hooks`. Builds on #176 (adopt bakelib_next), which is on `develop` but not in any release (`v0.0.94` does not contain it). Decisions: ADR 0015 (managed content is a switch on `BaseSpace`), ADR 0016 (git hooks declared as data, one hook-tool Space runs them), ADR 0013 (stepped commands, rewritten to its final state for the tier and checkpoint changes).

## Problem Statement

#176 made managed content its own Space, `ManagedContentSpace`, on only when a bakebook lists it, and built every Space that declares managed files on it. Most Spaces a project lists are such Spaces (GitHub Actions, and so security and zerv flow, Renovate, DVC), so managed content is on in nearly every repo and a project cannot turn it off for the whole repo. Detaching every file is the only escape, and it still leaves the `mc` commands and the managed-content steps running.

The split also costs structure: the gitignore hooks sit half on `BaseSpace` and half on `ManagedContentSpace`, a project must list `ManagedContentSpace` after the Spaces built on it, and a Space that declares managed files without building on it is silently never read.

Separately, pre-commit is wired into `BaseSpace`: its tool install, `pre-commit install`, `pre-commit autoupdate` and the managed pre-commit config. Spaces add hooks as raw pre-commit YAML, and `DvcSpace` installs its own `pre-push` stage. Moving to a better hook tool (prek, hk) would mean editing `BaseSpace`, DVC and the zerv flow CI. DVC's pre-push hook is load-bearing: `bake dvc gc --cloud` is safe only because the hook pushes data to the remote before the commit that points to it.

A repo can hold more than one bakebook: a **root bakebook** in the `bakefile.py` at the git root, and **non-root bakebooks** in subdirectories (the run-abc services build on `BaseSpace` through a company Space). `BaseSpace` is meant for both, but some managed content only means something at the git root: one `.gitignore` and one `oxfmt.config.ts` cover the whole tree, git hooks live in the repo's single `.git/hooks`, and GitHub reads workflows, Renovate config and release config only from the root. Once a company Space turns managed content on, every non-root bakebook built on it would write its own `.gitignore`, `oxfmt.config.ts` and `bake.lock` into its directory, and a non-root bakebook listing a hook tool or zerv flow would write repo-level files where nothing reads them.

A **stepped command**'s **tiers** are fixed by the Space that declares them. A child can move a step to another tier and change the **default tier**, but cannot add a tier (a `medium` lint tier between fast and slow) or a **checkpoint** before an existing one, and a lint, setup-dev or update step accepts only the parent's tier names. The `--tier`, `-s` and `-f` help texts name the parent's tiers, so a child's tier would make them wrong. The managed `lint` workflow runs `bake lint --slow`, one tier above the default, so a tier a child adds above the default would be silently skipped in CI.

## Solution

- Managed content returns to `BaseSpace`, turned on by `bake_manage_content`, set in `bakefile.py` only, off by default. `ManagedContentSpace` goes away.
- While it is off, bake leaves managed files and `bake.lock` alone, hides the `mc` group and runs no managed-content steps. A Space whose only job is writing files fails at load.
- `BaseSpace` offers a hook-tool protocol: Spaces declare **git hooks** as tool-neutral data, and one **hook tool** Space installs and runs them. `PreCommitSpace` is the first hook tool; a later prek or hk Space replaces it without touching any other Space.
- Bake checks at load that declared git hooks have a hook tool that can deliver them, and that there is only one hook tool.
- The zerv flow `pre-commit` CI workflow becomes `lint`: `bake lint --all-tiers`, plus the hook tool's checks when one is listed.
- A bakebook whose `bakefile.py` is not at the git root is a non-root bakebook. `BaseSpace` never fails there: it skips the managed files that belong at the repo root and says so once. Spaces made only for the repo root (`PreCommitSpace`, zerv flow, security, Renovate, DVC) fail at load in a non-root bakebook.
- A child adds a tier or a checkpoint before or after an existing one. Removing, renaming or reordering them means rebuilding the stepped command's collection of steps. A stepped command takes `--all-tiers` (`-a`), which CI uses, and its tier help points to `--plan` instead of naming tiers.

## User Stories

### Turning managed content on and off

1. As a project, I want managed content off unless my `bakefile.py` turns it on, so that upgrading bakelib never starts writing files into my repo.
2. As a project, I want to turn managed content on with one class attribute on my bakebook, so that the choice is visible in review.
3. As a project, I want the switch set only in code, with no environment variable, so that CI and my machine cannot disagree on whether managed content is on.
4. As a project upgrading from `v0.0.94`, I want my existing `bake_manage_content = True` to keep working, so that the upgrade needs no change in `bakefile.py`.
5. As a project that tried #176 from `develop`, I want a plain import error for `ManagedContentSpace`, so that I know to set the switch instead.
6. As a project, I want to turn managed content off for the whole repo while still listing GitHub Actions or DVC, so that I keep their commands and own my files.
7. As a project with managed content off, I want bake to leave my managed files as they are, so that turning it off never deletes or rewrites anything.
8. As a project with managed content off, I want bake to leave `bake.lock` as it is, so that turning it back on later picks up where it stopped.
9. As a project turning managed content back on, I want the normal sync to compare my files with their templates and ask for `--force` where they differ, so that hand changes made while it was off are never silently overwritten.
10. As a project with managed content off, I want no `mc` group in `bake --help`, so that help lists only commands that work.
11. As a project with managed content off, I want `bake mc sync` and `bake mc lock` to fail with a message telling me how to turn it on, so that a typed command explains itself.
12. As a project with managed content off, I want `bake lint` to run no drift check, so that files I own are never reported as drift.
13. As a project with managed content off, I want `bake setup-dev` and `bake update` to run no sync, lock or refresh, so that they never touch my files.
14. As a project with managed content on, I want the drift check before any formatter, the sync at the start of setup-dev, and lock and refresh around update's upgrades, as today, so that the move back into `BaseSpace` changes no behaviour.
15. As a project with managed content off, I want a load error if I list zerv flow, security or Renovate, so that I never keep a Space that silently does nothing.
16. As a project hitting that error, I want it to name the Space and both fixes (turn the switch on, or remove the Space), and for zerv flow to say `GitHubActionsSpace` keeps actionlint and pin bumps, so that I can fix it without reading docs.
17. As a project with managed content on, I want to keep detaching single files, so that I can own one file without turning everything off.

### Space authors and managed content

18. As a Space author, I want every Space to have the managed-file, managed-value and gitignore methods, so that `super()` always works and a type checker sees my overrides.
19. As a Space author, I want a stack Space's gitignore templates and lines to reach the managed `.gitignore` whenever managed content is on, so that I need no extra base to make them count.
20. As a Space author, I want no rule about where a Space sits in a bakebook's bases for managed content to work, so that base order is not a trap.
21. As a Space author writing a Space that only writes files, I want to mark it once, so that the load check covers it with no other change.

### Declaring git hooks

22. As a Space author, I want to declare a git hook as an id, a command and the git stages it runs at, so that my Space works with any hook tool.
23. As a Space author, I want to extend the declared git hooks with `super()`, like other Space hooks, so that hooks from several Spaces combine.
24. As a project, I want `bake lint` declared as a git hook at the pre-commit stage by `BaseSpace`, so that every hook tool runs lint on commit.
25. As a project using DVC, I want `dvc-push` declared at the pre-push stage, so that any hook tool I list installs it.
26. As a project using DVC, I want DVC to stop installing its own pre-push stage, so that the hook tool owns every hook script.
27. As a project, I want every declared git hook to run once on the whole repo, without a file list, so that its behaviour does not depend on the hook tool.

### The hook tool

28. As a project, I want to list my hook tool (`PreCommitSpace`) in my bakebook myself, so that swapping to another tool is a one-line change.
29. As a project, I want no Space I list to bring in a hook tool for me, so that the hook tool is always my explicit choice.
30. As a project, I want `PreCommitSpace` to install pre-commit through mise and require its CLI, as `BaseSpace` does today, so that `setup-dev` leaves a working tool.
31. As a project, I want `PreCommitSpace` to install a hook script for every git stage my declared hooks use, so that a pre-push hook is never declared but not installed.
32. As a project, I want `bake update` to update pre-commit's pins, as today, so that hook versions stay current.
33. As a project with managed content on, I want `PreCommitSpace` to manage `.pre-commit-config.yaml` with the shared file checks, gitleaks and every declared git hook, so that my config matches my Spaces.
34. As a project, I want each declared git hook rendered with an editable options block, so that I can tune it (for example its `always_run` or `verbose`) without detaching the config.
35. As a project that edited DVC's hook block before this change, I want the release notes to tell me to move my edit into the options block or sync with `--force`, so that the drift on upgrade is expected.
36. As a project with managed content off and `PreCommitSpace` listed, I want it to install hooks and update pins while I own `.pre-commit-config.yaml`, so that I can keep my own pre-commit setup.
37. As a project with a bare `BaseSpace` and no hook tool, I want my bakebook to load, lint to work, and no git hooks installed, so that a hook tool is optional.
38. As a project, I want the pre-commit tool, install and autoupdate gone from bare `BaseSpace`, so that a repo without git hooks carries no pre-commit.

### Load checks

39. As a project, I want a load error if I list two hook tools, so that they never overwrite each other's hook scripts.
40. As a project, I want a subclass of `PreCommitSpace` to count as one hook tool, so that customising it does not trip the two-tools check.
41. As a project using DVC without a hook tool, I want a load error naming `dvc-push` and telling me to list `PreCommitSpace`, so that the pre-push protection cannot silently disappear.
42. As a project with a hook tool and managed content off, I want a load error if a Space declares a git hook other than `lint`, so that a hook the tool cannot write into my config is never silently dropped.
43. As a project, I want every load error raised when bake loads `bakefile.py`, not at the first command, so that a misconfigured bakebook fails before it runs anything.
44. As a hook-tool author (a future prek or hk Space), I want to set one marker and implement the hook tool's own parts, so that every load check covers my Space with no change to `BaseSpace`.

### CI

45. As a project on zerv flow, I want one `lint` workflow that runs `bake lint --all-tiers`, so that its name says what it checks whatever hook tool I use, and CI runs every tier even one my bakebook added.
46. As a project on zerv flow with a hook tool, I want the `lint` workflow to also run the hook tool's checks with the command the hook tool gives, so that zerv flow never hard-codes pre-commit.
47. As a project on zerv flow without a hook tool, I want the `lint` workflow to skip the hook step and its cache, so that the workflow still works and lint still runs in CI.
48. As a project on zerv flow, I want the old `pre-commit` workflow file removed on sync, so that CI does not run both.
49. As a project upgrading, I want the release notes to tell me to change the required branch-protection check from `pre-commit` to `lint`, so that PRs do not wait on a check that never reports.
50. As a stack Space author, I want to target CI steps at the `lint` workflow by name, as I did with `pre-commit`, so that existing CI steps keep working.

### Docs and this repo

51. As a reader of the docs, I want the managed content and Spaces pages to describe the switch, the hook-tool protocol and `PreCommitSpace`, so that the docs match the code.
52. As a maintainer, I want this repo's own `bakefile.py` to turn managed content on and list `PreCommitSpace`, so that it dogfoods the new setup and `bake mc sync` reports up to date.

### Root and non-root bakebooks

53. As a company Space author, I want to turn managed content on once in my company Space, so that every repo root built on it gets managed content without each `bakefile.py` setting it.
54. As a project with non-root bakebooks built on that company Space, I want them to load and run as before, so that turning managed content on at the company layer never breaks a service directory.
55. As a project, I want bake to treat a bakebook as a non-root bakebook when its `bakefile.py` directory is not the git root, so that I mark nothing by hand.
56. As a project, I want a bakebook outside any git repo treated as a root bakebook, so that a fresh directory or a test folder behaves as today.
57. As a project, I want a bakebook at the root of a git worktree or a submodule treated as a root bakebook, so that worktrees and submodules manage their own content.
58. As a project, I want a non-root bakebook never to write a `.gitignore`, so that the root `.gitignore` stays the one place for the repo's ignore rules.
59. As a project with a sub-project in another stack, I want the root bakebook to add that stack's gitignore templates, so that the root `.gitignore` covers it.
60. As a project, I want a non-root bakebook never to write `oxfmt.config.ts`, so that one formatting style covers the whole repo.
61. As a project, I want `bake lint` in a non-root bakebook to keep running oxfmt and pick up the root `oxfmt.config.ts`, so that a non-root bakebook formats its files the same way the root does.
62. As a project, I want a non-root bakebook to write a `bake.lock` only when it manages at least one file in its own directory, so that a non-root bakebook with nothing to manage leaves no lock behind.
63. As a project with managed content on in a non-root bakebook, I want `bake setup-dev` and `bake update` to print one line saying repo-level content is left to the root bakebook, so that I know why no files appeared.
64. As a project, I want `bake mc sync` and the drift check in a non-root bakebook to cover only the files that belong in its directory, so that they never report or touch repo-level files.
65. As a project, I want a non-root bakebook's declared `lint` git hook to need no hook tool, so that a bare `BaseSpace` non-root bakebook loads as today.
66. As a project, I want a load error if a non-root bakebook lists `PreCommitSpace`, so that a hook tool never installs repo hook scripts or writes a hook config from a subdirectory.
67. As a project, I want a load error if a non-root bakebook lists zerv flow, security or Renovate, so that workflows and repo config are never written where GitHub does not read them.
68. As a project, I want a load error if a non-root bakebook lists `DvcSpace`, so that DVC and its `dvc-push` hook live only at the repo root.
69. As a project hitting that error, I want it to name the Space, say it belongs in the root bakebook, and name the directory bake found as the git root, so that I can fix it without reading docs.
70. As a project, I want `SubmodulesUtils` to keep working in a non-root bakebook, so that syncing submodules from a subdirectory, which breaks nothing, is not blocked.
71. As a Space author writing a Space made only for the repo root, I want to mark it once, so that the non-root bakebook load check covers it with no other change.
72. As a Space author, I want to say whether each managed file I declare belongs at the repo root or in the bakebook's directory, so that a non-root bakebook skips only the files that belong at the root.

### Shaping stepped commands

73. As a project, I want to add a tier to a stepped command after an existing one (a `medium` lint tier after `fast`), so that I can split checks by cost without restating the parent's tiers.
74. As a project, I want to add a tier before an existing one, including before the first, so that I can add a tier cheaper than any the parent has.
75. As a project, I want an error when I give both `before=` and `after=`, or neither, so that a tier's place is never ambiguous.
76. As a project, I want an error that suggests the closest name when I add a tier next to one that does not exist, or add one that already exists, so that a typo fails on the line that wrote it.
77. As a project, I want a parent that adds a tier in a later release to keep it in my bakebook, so that adding my own tier never silently drops one of the parent's.
78. As a project, I want to give a lint, setup-dev or update step a tier I added, with no type checker error, so that my own tier is usable.
79. As a project, I want to change the default tier to one I added, so that a plain run selects it.
80. As a project, I want to add a checkpoint before an existing one, as well as after, so that I can place a phase ahead of a parent's first checkpoint.
81. As a project that needs to remove, rename or reorder tiers or checkpoints, I want to rebuild the command's collection from the parent's steps with my own tiers and checkpoints, so that a wholesale reshape is possible without an operation for each change.
82. As a project rebuilding that collection, I want a parent step whose tier or checkpoint I dropped to fail with its name, so that a rebuild never silently loses a step.
83. As a project, I want to run every tier of a stepped command with `--all-tiers` or `-a`, so that I need not know how many tiers there are.
84. As a project, I want an error when I combine `--all-tiers` with `-s`, `-f` or `--tier`, so that a run selects tiers one way only.
85. As a project, I want a step named by `--include` to run whatever its tier, with or without `--all-tiers`, so that `--include` keeps its meaning.
86. As a project, I want `--tier`, `-s` and `-f` in `--help` to describe tiers without naming them and to point to `--plan`, so that help is never wrong for a bakebook that added a tier.
87. As a project, I want `--plan` to show every tier, mine included, so that I can see what a run selects.
88. As a project, I want the docs to show how to run more work around a parent's step, preferably as a new step that waits for it, so that I need not replace the parent's step to extend it.

## Implementation Decisions

### Managed content switch

- `bake_manage_content` is a boolean class variable on `BaseSpace`, default off, not a pydantic field, so no settings source or environment variable can set it.
- `ManagedContentSpace`'s parts fold back into `BaseSpace`'s layers: the `mc` group and its `lock` and `sync` commands, assembling and syncing managed content, the three base managed files (`.gitignore`, `oxfmt.config.ts`; the pre-commit config moves to `PreCommitSpace`), managed values, and the gitignore templates, upstream and lines with the shared entries.
- The named fixed-point steps from ADR 0013 stay (`managed-content-drift` at lint pre-format, `managed-content-sync` at setup-dev pre, `managed-content-lock` and `managed-content-refresh` at update pre and post) and are added only when the switch is on.
- Off: the group kwargs mark the `mc` group hidden; its commands exit with the "managed content is off" error; nothing reads, writes, checks or deletes managed files or `bake.lock`.
- `ManagedContentSpace`, its export and the load error for the leftover flag are deleted. `GitHubActionsSpace`, `RenovateSpace` and `DvcSpace` build on `BaseSpace` again.
- A files-only marker (a class attribute, name settled in implementation) is set on `ZervFlowGitHubActionsSpace`, `SecurityGitHubActionsSpace` and `RenovateSpace`.
- The hook for the final set of managed files that zerv flow overrides stays as it is.

### Hook-tool protocol on `BaseSpace`

Three members:

1. A declaring method returning the git hooks by id. `BaseSpace` declares `lint` (command `bake lint`, stage pre-commit); Spaces extend it with `super()`.
2. A `hook_tool` class variable, `None` on `BaseSpace`; a hook-tool Space sets its name.
3. A method returning the hook tool's CI command, `None` on `BaseSpace`.

A git hook is a small immutable value: an id (the mapping key), a command and one or more git stages. It always runs once on the whole repo.

Rendering the hook tool's config and installing its stages stay inside the hook-tool Space; nothing else calls them. No abstract hook-tool base class.

### Load checks

Read only the protocol, the switch and the files-only marker. The two-tools check runs in `BaseSpace`'s subclass-init hook, at class definition; the others run when the bakebook is created (`bakebook = MyBakebook()` in `bakefile.py`, still at load), since only that instance is known to be a bakebook and not a Space:

- More than one class in the bases sets `hook_tool` in its own namespace: error. Subclasses that inherit it do not count again.
- A declared git hook other than `lint` and no hook tool: error, naming the hook.
- A hook tool, managed content off, and a declared git hook other than `lint`: error.
- Managed content off and a Space with the files-only marker: error.

Declared git hooks are read from the bakebook being created, so a bakebook's own override of `_get_git_hooks()` is checked like any Space's, and no command runs.

### `PreCommitSpace`

- A new Space in a git-hooks topic package among the Spaces (room for prek and hk later), exported from `bakelib`. Builds on `BaseSpace`, sets `hook_tool` to `"pre-commit"`, returns `SKIP=lint pre-commit run --all-files` as its CI command.
- Owns the pre-commit mise tool and required CLI, a setup-dev step that installs a hook script for every stage the declared git hooks use, the update step that runs `pre-commit autoupdate`, and the managed `.pre-commit-config.yaml`.
- Its template keeps the shared file checks and gitleaks as tool-specific content. Each declared git hook renders as fixed text (id, name, entry, system language, no file list, stages) plus one editable options block named after the hook id.
- The pre-commit tool, CLI requirement, install step and autoupdate step leave `BaseSpace`.
- The template's package changes, so its `bake.lock` key changes. #173 moved keys with a relock only; confirm the engine handles the move, and add a migration only if it does not.

### DVC

- `DvcSpace` declares `dvc-push` (command `bake dvc push`, stage pre-push) through the protocol, and drops its raw YAML hook and its own pre-push install step.

### CI

- The shared `pre-commit` workflow becomes `lint` everywhere: its file, job and check name, the CI workflow literal stack Spaces target, the default workflows of a CI step, and zerv flow's check job.
- The workflow always runs `bake lint --all-tiers`; the hook-run step and its cache appear only when the hook-tool CI command is not `None`, and run that command.
- The `pre-commit` workflow file is no longer produced, so sync deletes it as a managed file bake stopped producing.

### Root and non-root bakebooks

- A bakebook is a root bakebook when a `.git` entry (a directory in a normal checkout, a file in a worktree or submodule) sits in its `bakefile.py` directory, or when that directory is in no git repo at all; otherwise it is a non-root bakebook. Bake already runs from the `bakefile.py` directory, so the check reads the current directory and runs no subprocess. The git root named in errors is found by walking up to the nearest `.git`.
- Each managed file declares where it belongs: the repo root or the bakebook's directory. The declaration lives on the managed file, defaulting to the repo root, so every file declared today keeps its meaning. `.gitignore`, `oxfmt.config.ts`, `.pre-commit-config.yaml`, `.releaserc.mjs`, `.github/renovate.json5` and every `.github/workflows/` file belong at the repo root.
- In a non-root bakebook the assembled managed files leave out every repo-root file, so sync, drift, lock and refresh see only the files that belong in its directory. With none left, the managed-content steps add nothing and no `bake.lock` is written; one line in `setup-dev` and `update` says repo-level content is left to the root bakebook.
- `bake_manage_content` keeps its meaning in a non-root bakebook; the switch is not forced off, so a company Space can set it once.
- A repo-root-only marker (a class attribute like `files_only`, name settled in implementation) is set on `PreCommitSpace`, `ZervFlowGitHubActionsSpace`, `SecurityGitHubActionsSpace`, `RenovateSpace` and `DvcSpace`. The check runs when the bakebook is created, next to the files-only and git-hook checks, reads the marker through the bases, and fails in a non-root bakebook naming every marked Space and the git root.
- `SubmodulesUtils` and `GitHubActionsSpace` are not marked.
- oxfmt finds the nearest `oxfmt.config.ts` in a parent directory (checked with oxfmt 0.81.0 run from a subdirectory), so a non-root bakebook's oxfmt step needs no change.
- The git-hook checks stay as they are: a non-root bakebook cannot list a hook tool, and `lint` needs none.
- An ADR records the root and non-root bakebook rule, amending ADR 0015 and ADR 0016. The glossary gains Root bakebook and Non-root bakebook.

### Shaping stepped commands

- The steps collection gains `add_tier(name, *, before=None, after=None)`, and `add_checkpoint` gains `before=`. Each takes exactly one of `before=` or `after=`; both or neither is an error. Either may place the new name first. An unknown neighbour or a repeated name is an error that suggests the closest name and lists the existing ones, as the other collection errors do.
- No other new operations: no `remove_tier`, no `remove_checkpoint`, no rename or reorder. A child that needs those rebuilds the collection from the parent's steps with its own tiers, checkpoints and default tier. A parent step left with a tier or checkpoint the rebuild dropped fails at placement with its name.
- `before=` is fine for tiers and checkpoints, unlike for steps (ADR 0013 rejects it there): they are positions in an ordered list, not waits between steps.
- Lint, setup-dev and update step types type `tier` as a plain string; the collection checks the name at runtime. The tier literals stay for bakelib's own constants.
- Every stepped command takes `--all-tiers` (`-a`), a shared option in the bakelib params. It selects every tier and is an error with `-s`, `-f` or `--tier`; `--include` still runs a step whatever its tier.
- `assert_setup_dev` runs `lint(all_tiers=True)`, so it never misses a tier a project adds.
- The `--tier` help no longer lists tier names; it says to run `--plan` to see them. `-s` and `-f` help (lint's "-s runs every check", setup-dev and update's "-f skips the platform tier, -ff also skips tools") becomes tier-neutral and points to `--plan` too.
- Extending a parent step's work needs no new method. The docs show a new step that waits for it as the way to prefer (its own line, time and `--exclude`), and wrapping its `run` with `replace(name, run=...)` as the fallback, noting that the wrapper must return the wrapped run's `Skip` or `Warn` itself.

### Docs and release notes

- ADR 0013 is rewritten to describe the final model (adding tiers, `before=` on tiers and checkpoints, `--all-tiers` in CI), with no amendment section. Its Considered Options add: replacing the whole tier tuple, remove, rename and reorder operations, a reserved `--tier all`, keeping `--slow` in CI, and tier names in `--help` read from the steps hook.
- The stepped commands docs cover `add_tier`, `before=`, `--all-tiers`, the rebuild, and the two ways to extend a parent's step. The glossary's Lint step entry is checked against tiers a project adds.
- ADR 0015 and ADR 0016 written; ADR 0012 superseded; ADR 0006 status and rollout amended. Glossary updated (Managed content, Git hook, Hook tool, Hook script, CI step).
- Docs: managed content and Spaces pages, the bakebook README example that builds on `ManagedContentSpace`, and this repo's `bakefile.py`.
- Release notes cover: the switch is off by default and how to turn it on; files-only Spaces need it on; list `PreCommitSpace` to keep git hooks; the DVC hook block change; the `pre-commit` to `lint` workflow and the branch-protection update; CI running `bake lint --all-tiers`; `add_tier`, `before=` and `-a`; and the tier-neutral `-s`, `-f` and `--tier` help.

## Testing Decisions

Good tests here exercise behaviour a project sees: a bakebook class that loads or fails, the steps and commands a stepped command runs, the files a sync writes, and the CLI. They do not call private helpers or assert on how the protocol is assembled. Four existing seams cover everything; no new seam is needed. Root and non-root bakebooks reuse them from a different project folder.

1. **Defining a bakebook class** (the same moment `bake` loads `bakefile.py`): each load error (two hook tools, declared hook without hook tool, hook tool with switch off and a declared hook, files-only Space with switch off) and each passing case (bare `BaseSpace`, `PreCommitSpace` alone with switch off, a subclass of `PreCommitSpace`, DVC with `PreCommitSpace` and switch on). Prior art: the leftover-flag load error tests in the managed content tests.
2. **Stepped commands with tool calls faked** (`lint`, `setup-dev`, `update`): switch off runs no managed-content step; switch on keeps today's order; `PreCommitSpace` installs the pre-commit and pre-push stages with DVC; no hook-tool step on a bare `BaseSpace`; DVC issues no install of its own. Prior art: the stepped and fixed-point step tests.
3. **Rendered managed files** (`TemplateSuite`, expected files, `jactionlint`): `.pre-commit-config.yaml` with `lint` and `dvc-push` from declarations; zerv flow `lint.yml` with and without a hook tool. `TemplateSuite` moves from `ManagedContentSpace` to `BaseSpace` with the switch on. Prior art: the pre-commit config tests and the shared CI template suites.
4. **The bakebook's CLI app**: `mc` hidden from `--help` when off, and `bake mc sync` failing with the "managed content is off" error.

5. **Root and non-root bakebooks**, through seams 1 to 3 run from a project folder with and without a `.git` entry (and a sub folder of it): a non-root bakebook built on `BaseSpace` with the switch on loads, writes no `.gitignore`, `oxfmt.config.ts` or `bake.lock`, and prints the skip line; each repo-root-only Space fails at load with the git root in the error, a subclass of one fails too, and `SubmodulesUtils` loads; a folder outside any git repo and a folder with a `.git` file both behave as a root bakebook. Prior art: the files-only load error tests and the sync tests that run in a temporary project folder.

Untouched files with the switch off: run seams 2 and 4 against a project folder that already has managed files and a `bake.lock`, and compare before and after.

6. **Shaping stepped commands**, through the steps collection and seam 2: `add_tier` and `add_checkpoint` with `before=` and `after=` (including before the first), the both-or-neither and unknown or repeated name errors, a step on an added tier selected by `-s`, `--tier` and `--all-tiers`, a changed default to an added tier, a rebuild that drops a tier or checkpoint a step uses failing with the step's name, and `--all-tiers` with `-s`, `-f` or `--tier` failing. `--all-tiers` and the tier-neutral help through seam 4 for lint, setup-dev and update; zerv flow `lint.yml` with `bake lint --all-tiers` through seam 3. Prior art: the checkpoint, steps and own-stepped-command tests, and the lint, setup-dev and update stepped tests.

The lint tests that opted out of drift through the existing fixture switch to the switch where that now covers it.

## Out of Scope

- A prek or hk Space: only the protocol that lets them exist.
- Declared git hooks that take a file list or file filters.
- A managed-content switch per file: detaching covers it (ADR 0006).
- Renaming the final-managed-files hook zerv flow overrides.
- Changing what the shared file checks and gitleaks check.
- A non-root bakebook writing its own nested `.gitignore` or `oxfmt.config.ts`: the root files cover the tree. A sub-project that wants its own style overrides it by hand.
- Checking from a non-root bakebook that the root bakebook lists the Spaces it relies on.
- Removing, renaming or reordering tiers or checkpoints by an operation: a child rebuilds the collection.
- A method that extends a parent step's function: a new step that waits for it covers it.
- Tier names in `--help` for a bakebook's actual tiers: `--plan` shows them.
- Bakebooks not built on `BaseSpace` (the glz-projects Terraform bakebooks build on `Bakebook`): nothing here reaches them.

## Further Notes

- `ManagedContentSpace` and the leftover-flag error were never released, so removing them breaks no released user; `bake_manage_content` users of `v0.0.94` keep working.
- If #176 and this change ship in one release, fold these release notes into #176's so downstream repos see one upgrade path.
- Company Spaces that mix general and repo-root-only Spaces cannot be a base for non-root bakebooks; they split into a root Space and a service Space. run-abc's `GLZTools` (`TrivyTools`, `BaseSpace`, `CiVars`) has no repo-root-only Space; `TrivyTools` and the other data-kit Spaces were not checked.
- Watch the template key move for the pre-commit config and the deletion of the old workflow file: both are assumed to work through the normal relock and sync, and are the two places a migration might turn out to be needed.
