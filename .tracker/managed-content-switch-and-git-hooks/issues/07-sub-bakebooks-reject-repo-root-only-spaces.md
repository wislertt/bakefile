# 07: Non-root bakebooks reject Spaces made only for the repo root

**What to build:** Bake tells a root bakebook from a non-root bakebook, and a non-root bakebook that lists a Space made only for the repo root fails when `bakefile.py` creates the bakebook, so a hook tool, workflows or DVC are never set up from a subdirectory (spec: Root and non-root bakebooks, user stories 55 to 57, 66 to 71).

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] A bakebook is a root bakebook when a `.git` entry (directory or file) sits in its `bakefile.py` directory, or when that directory is in no git repo; otherwise it is a non-root bakebook. The check reads the current directory and runs no subprocess
- [x] A repo-root-only marker (class attribute, like `files_only`) is set on `PreCommitSpace`, `ZervFlowGitHubActionsSpace`, `SecurityGitHubActionsSpace`, `RenovateSpace` and `DvcSpace`; `SubmodulesUtils` and `GitHubActionsSpace` do not carry it
- [x] Creating a non-root bakebook that lists a marked Space, or a subclass of one, raises `BakebookError` naming every marked Space, saying it belongs in the root bakebook, and naming the git root found by walking up to the nearest `.git`
- [x] The same bakebooks load as root bakebooks: in a folder with a `.git` directory, with a `.git` file (worktree or submodule), and outside any git repo
- [x] A bare `BaseSpace` non-root bakebook and one listing `SubmodulesUtils` load, with the switch on or off
- [x] The check runs when the bakebook is created, next to the files-only and git-hook checks; a new Space only needs the marker to be covered
- [x] Tests run from temporary project folders with and without `.git`, and from a subfolder of one (prior art: the files-only load error tests)
