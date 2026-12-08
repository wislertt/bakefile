# 04: GitHub-on-request tracker variant, and bakefile adopts the Factory

Status: resolved
Blocked by: 02

Spec: [../spec.md](../spec.md), "Local markdown with GitHub Issues on request" and "bakefile adoption".

## What to build

`LocalMarkdownWithGitHubTrackerFactory`, a subclass of `LocalMarkdownTrackerFactory` only, with a `github_issues_repo` bakefile value. Its steering files and Agent skills paragraph add "GitHub Issues on `<repo>` only when I ask" and the `gh` commands, so agents default to local tickets and know how to file on GitHub. bakefile's own bakebook then lists `BaseFactory` and this variant, and `bake mc sync --force` takes over its hand-written steering files.

## Acceptance criteria

- [x] Main seam: the variant fills the ticket tracker slot once; its files carry the GitHub text with the configured repo; the plain local variant's files do not.
- [x] Template suite: expected files for the variant's templates.
- [x] Live 1: on bakefile, `bake mc sync --force`, then `git diff docs/agents AGENTS.md`; only managed header lines and block markers added, no other `-` lines. Diff in Comments.
- [x] Live 2: a second `bake mc sync` reports up to date; `git status` shows only the intended files; `bake lint` passes.
- [x] Factories docs page covers the variant.

## Comments

### Implementation (factory-04)

- `LocalMarkdownWithGitHubTrackerFactory` in `src/bakelib/factories/tracker/local_markdown.py`, subclass of `LocalMarkdownTrackerFactory` only (inherits its `factory_slot`, so the slot counts once). Setting `github_issues_repo: ClassVar[str] = ""`; an empty value fails at load (`BakebookError: <Bakebook>: set github_issues_repo ...`), since an empty bakefile value would drop its lines from the files. Fed to templates as the bakefile value `github_issues_repo`.
- Its own template `tracker/managed/local-markdown-with-github-issue-tracker.md` replaces the `docs/agents/issue-tracker.md` entry: the local text with the "GitHub on request" title and intro sentence, plus the `## GitHub (only when the user asks)` section from bakefile's hand file. Blocks `conventions`, `prs_as_requests` (inline, `no`, marker on its own line above so a hand file without it still reads) and `repo`. `triage-labels.md` is inherited.
- Agent skills Issue tracker paragraph: "Local markdown under `.tracker/` (committed), never `.scratch/`; GitHub Issues on `{{ bakefile.github_issues_repo }}` only when I ask for it. See `docs/agents/issue-tracker.md`."
- Exported from `bakelib` (lazy table) and `bakelib.factories`.
- Tests: `tests/unit/bakelib/factories/test_factory.py::TestGitHubOnRequest` (AGENTS.md paragraph once with the repo, issue-tracker.md GitHub text and `gh` commands, hand file without header or markers taken over keeping `prs_as_requests`, triage labels same as local), `test_slots.py` (GitHub variant fills the slot once; missing repo fails at load); the plain variant's no-GitHub test already existed. Template suite: `LocalMarkdownWithGitHubFactory` test Space and `space_attrs` for the repo; new expected files `local-markdown-with-github-issue-tracker.md{,.blocks}.expected` and `agents.md@LocalMarkdownWithGitHubFactory{,.blocks}.expected`.
- bakefile's bakebook lists `LocalMarkdownWithGitHubTrackerFactory, BaseFactory` last in its bases, `github_issues_repo = "wislertt/bakefile"`. Glossary untouched (ticket 05).

### Live 1: `bake mc sync --force` on bakefile

```
! AGENTS.md: taken over, its editable blocks kept
! docs/agents/domain.md: taken over, its editable blocks kept
! docs/agents/issue-tracker.md: taken over, its editable blocks kept
! docs/agents/triage-labels.md: taken over, its editable blocks kept
✓ AGENTS.md: written
✓ docs/agents/domain.md: written
✓ docs/agents/issue-tracker.md: written
✓ docs/agents/triage-labels.md: written
```

All four files read under their templates, so they were taken over with their blocks kept (a plain `bake mc sync --dry-run` reported the same; `--force` was not needed). `git diff --stat docs/agents AGENTS.md`: 4 files changed, 24 insertions(+), no deletions. The `.claude/CLAUDE.md` link already pointed at `../AGENTS.md` and was left alone.

```diff
diff --git a/AGENTS.md b/AGENTS.md
index 7906b2ad..72b57235 100644
--- a/AGENTS.md
+++ b/AGENTS.md
@@ -1,3 +1,7 @@
+<!-- managed by bakefile; edit only the parts marked "editable" -->
+
+<!-- (editable) this repo's own instructions, down to "Agent skills" -->
+
 # AGENTS.md

 **bakefile** is a Python task runner (Make/Justfile alternative) that uses OOP for task reuse, and manages tasks for any project type. Two CLIs: `bake` runs tasks from `bakefile.py`; `bakefile` manages bakefile.py files and their environments.
diff --git a/docs/agents/domain.md b/docs/agents/domain.md
index 52e211c5..0dafcbf4 100644
--- a/docs/agents/domain.md
+++ b/docs/agents/domain.md
@@ -1,9 +1,13 @@
+<!-- managed by bakefile; edit only the parts marked "editable" -->
+
 # Domain Docs

 How the engineering skills should consume this repo's domain documentation when exploring the codebase.

 ## Before exploring, read these

+<!-- (editable) read first -->
+
 - **`GLOSSARY.md`** at the repo root.
 - **`docs/adr/`**: read ADRs that touch the area you're about to work in.

@@ -48,3 +52,5 @@ If the concept you need isn't in the glossary yet, that's a signal: either you'r
 If your output contradicts an existing ADR, surface it explicitly rather than silently overriding:

 > _Contradicts ADR-0007 (event-sourced orders), but worth reopening because…_
+
+<!-- (editable) this repo's own notes below -->
diff --git a/docs/agents/issue-tracker.md b/docs/agents/issue-tracker.md
index 7bcd9a38..e38d1f17 100644
--- a/docs/agents/issue-tracker.md
+++ b/docs/agents/issue-tracker.md
@@ -1,3 +1,5 @@
+<!-- managed by bakefile; edit only the parts marked "editable" -->
+
 # Issue tracker: local markdown in `.tracker/`, GitHub on request

 Specs and tickets live as markdown files in `.tracker/`, committed to git. Use GitHub Issues on `wislertt/bakefile` only when the user explicitly asks for a GitHub issue.
@@ -8,6 +10,8 @@ Specs and tickets live as markdown files in `.tracker/`, committed to git. Use G

 ## Local conventions (default)

+<!-- (editable) conventions -->
+
 - One feature per directory: `.tracker/<feature-slug>/`, slug matching the branch name where there is one
 - The spec is `.tracker/<feature-slug>/spec.md`
 - Tickets are one file per ticket at `.tracker/<feature-slug>/issues/<NN>-<slug>.md`, numbered from `01`, never a single combined file
@@ -56,6 +60,8 @@ File issues only into the user's own repo. Never file into `mattpocock/skills` (

 ### Pull requests as a triage surface

+<!-- (editable) PRs as a request surface -->
+
 **PRs as a request surface: no.** _(Set to `yes` if this repo treats external PRs as feature requests; `/triage` reads this flag.)_

 ### When a skill says "publish" or "fetch" on GitHub
@@ -70,3 +76,5 @@ Create a GitHub issue; read it as in **Read an issue** above.
 - **Frontier query**: list the map's open children (`gh issue list --state open`, scoped to the map's sub-issues / task list), drop any with an open blocker (see **Count open blockers**, or an open issue in the `Blocked by` line) or an assignee; first in map order wins.
 - **Claim**: `gh issue edit <n> --add-assignee @me`, the session's first write.
 - **Resolve**: `gh issue comment <n> --body "<answer>"`, then `gh issue close <n>`, then append a context pointer (gist + link) to the map's Decisions-so-far.
+
+<!-- (editable) this repo's own notes below -->
diff --git a/docs/agents/triage-labels.md b/docs/agents/triage-labels.md
index ab6449ff..fba4ce06 100644
--- a/docs/agents/triage-labels.md
+++ b/docs/agents/triage-labels.md
@@ -1,7 +1,11 @@
+<!-- managed by bakefile; edit only the parts marked "editable" -->
+
 # Triage Labels

 The skills speak in terms of five canonical triage roles. This file maps those roles to the actual label strings used in this repo's issue tracker.

+<!-- (editable) labels -->
+
 | Label in mattpocock/skills | Label in our tracker | Meaning                                  |
 | -------------------------- | -------------------- | ---------------------------------------- |
 | `needs-triage`             | `needs-triage`       | Maintainer needs to evaluate this issue  |
@@ -15,3 +19,5 @@ When a skill mentions a role (e.g. "apply the AFK-ready triage label"), use the
 On the local tracker these are `Status:` values; `resolved` is the terminal state.

 Edit the "Label in our tracker" column to match whatever vocabulary you actually use.
+
+<!-- (editable) this repo's own notes below -->
```

### Live 2

- Second `bake mc sync`: `✓ managed content up to date`.
- `git status`: `AGENTS.md`, `bake.lock` (four new entries; `AGENTS.md` stores `editable.body`, the 39 hand lines), `bakefile.py`, `docs/agents/*.md`, plus the source, test, expected and docs files of this ticket. Nothing else.
- `bake lint`: `✓ lint  11 passed, 3 not run`.
- `bake test` (unit, `-n auto`): 4809 passed, 1 skipped, 3 xfailed.

### Perf

`bake bench-startup -s help -a ref:factory -b checkout -n 15`: median total 546 ms (factory) vs 421 ms (checkout); no regression (the help fixture never imports `bakelib.factories`). No new lint step.
