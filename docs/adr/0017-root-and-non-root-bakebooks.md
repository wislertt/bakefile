---
status: accepted, amends ADR-0015 and ADR-0016
---

# Root and non-root bakebooks: a non-root bakebook leaves repo-level content to the root

ADR 0015 lets a company Space turn managed content on once for every repo built on it. A repo that also has a `bakefile.py` in a service directory, built on the same company Space, would then write a second `.gitignore`, `oxfmt.config.ts` and `bake.lock` there, and a non-root bakebook listing `PreCommitSpace`, zerv flow, security, Renovate or `DvcSpace` would install hook scripts or write workflows and repo config from a directory where git and GitHub do not read them.

A bakebook is a **root bakebook** when its `bakefile.py` directory holds a `.git` entry (a directory in a normal checkout, a file in a worktree or submodule) or is in no git repo at all; otherwise it is a **non-root bakebook**. Bake already runs from the `bakefile.py` directory, so the check reads the current directory and walks up to the nearest `.git` for the git root, with no subprocess and nothing to mark by hand. In a non-root bakebook:

- `bake_manage_content` keeps its meaning (it is not forced off), so a company Space can set it once.
- Each managed file declares where it belongs, `location=REPO_ROOT` (the default, so every file declared before keeps its meaning) or `location=BAKEBOOK_DIR`. A non-root bakebook leaves out every repo-root file, so sync, drift, lock and refresh see only the files of its own directory. With none left, the managed-content steps (ADR 0013) are not added and no `bake.lock` is written. `bake setup-dev` and `bake update` print one line saying repo-level managed content is left to the root bakebook, naming the git root. oxfmt finds the root `oxfmt.config.ts` from a subdirectory, so `bake lint` still formats the same way.
- A Space made only for the repo root sets the class marker `repo_root_only = True`: `PreCommitSpace`, `ZervFlowGitHubActionsSpace`, `SecurityGitHubActionsSpace`, `RenovateSpace` and `DvcSpace`. Listing one fails when `bakefile.py` creates the bakebook, next to the files-only and git-hook checks and before them, since moving the Space to the root bakebook is the first fix. The marker is read through every base, so a subclass fails too and a bakebook cannot set it back to `False`; a base that sets `hook_tool` counts as marked, so a hook tool that forgets the marker still fails. The error names every marked Space and the git root. `SubmodulesSpace` and `GitHubActionsSpace` are not marked.

This amends ADR 0015 (the switch reaches only the files that belong in the bakebook's directory) and ADR 0016 (a non-root bakebook cannot list a hook tool, so the hook-tool checks need no change: `lint` needs no hook tool, and any other declared hook already fails without one). A company Space that mixes general and repo-root-only Spaces cannot be a base for non-root bakebooks; it splits into a root Space and a service Space.

## Considered Options

- **Force the switch off in a non-root bakebook.** Rejected: a non-root bakebook could then never manage a file of its own directory, and the company Space could not tell its non-root bakebooks from its roots.
- **Mark non-root bakebooks by hand (a class attribute).** Rejected: the `.git` entry already says it, and a forgotten mark writes a stray `.gitignore`.
- **Ask git (`git rev-parse --show-toplevel`).** Rejected: a subprocess at every load for what one directory check answers.
- **Skip repo-root-only Spaces silently in a non-root bakebook.** Rejected: a Space listed and doing nothing hides a misplaced Space, the same reason files-only Spaces fail with the switch off.
