# Steering files: build what the Factory design doc plans

Status: ready-for-agent

Decisions: grilling on 2026-12-08, written into the Factory design doc (`src/bakelib/factories/README.md`). The doc is the standard: this spec builds every item it marks "(planned)" and removes each mark as its code lands. Where this spec and the doc differ, the doc wins and the spec is corrected.

Research: `research/best-practice.md`, `research/contributing-and-coding-standards.md`, `research/agents-md.md`. Seed note: `notes.md`.

Integration branch: `steering-files`, branched from `factory`. Stories 81 and later are built on `factory` itself.

## Problem Statement

A maintainer of a Factory repo still keeps the Steering files good by hand, because the Managed files bake writes are behind the design:

- `AGENTS.md` is one Editable block followed by bake's text. Bake's pointers sit at the end, three of five name no case, and the file gives no commands, so an agent reads `bake --help` (longer than the whole budget) or guesses. The budget counts lines, which do not track tokens.
- `CODING_STANDARDS.md` has no budget and says nothing about comments or prose. The Automated review reads this file and finds no rule, so the maintainer fixes comments and AI-sounding prose after most runs.
- `CONTRIBUTING.md` is hand-written in every repo. The setup and check commands, the pointers and the branch flow are restated each time, and in bakefile the file is mostly maintainer procedures that no contributor needs.
- The retro only adds text. No step looks for a line nobody needs, for a rule that was written and still broken, or for steps a run repeats by hand.
- A required folder that starts empty is missing after a clone.
- Nothing fails when the design doc and the code disagree, so the doc cannot stay the standard.
- After the first build, comments still get through. The Comments lines are advice to the writer: nothing tells a review to check each comment a diff adds, and nothing fails a run. The maintainer's fuller rules for comments and prose are in two skills on their own machine, which no review reads.
- The Commands part names a quick check and a slow check, and does not say when to run each. The slow check uses `--slow`, which is not what CI runs.

## Solution

One spec builds every planned item of the design doc:

- **`AGENTS.md`** gets its planned layout: an `intro` Editable block, fixed Commands, fixed pointers, the `body` Editable block, and a rewritten Agent skills part. Its budget becomes 6,000 characters.
- **`CODING_STANDARDS.md`** gets a fixed opening line, fixed Comments and Prose lines, and a budget of 12,000 characters.
- **`CONTRIBUTING.md`** becomes a Managed file of five parts. Its Workflow part is an optional seam, which a new `ZervFlowFactory` class fills from the flow's settings.
- **The retro** gets a prune step, a `Read` line in Retro notes, a Repeated work label, a check for a rule already written, size and detach reports, and a Route step that uses the content table.
- **Checks and folders:** a test that compares the design doc with the code, a `.gitkeep` in every required folder that can start empty, and the commented-out-code rule in the Python Space.
- **bakefile** adopts all of it, and its own three files are cleaned up.
- **The docs site** page for Factories is trimmed and gains a "what goes where" guide.
- **After the line-by-line review** (stories 81 and later): the title of `AGENTS.md` becomes bake's text, the check lines say when each runs, two new Managed files hold the comment rules and the prose rules so every review applies them, a lint step fails on a comment longer than one line, and the Steering files section leaves `CODING_STANDARDS.md`.

## User Stories

### `AGENTS.md` layout

1. As a repo maintainer, I want an `intro` Editable block at the top of `AGENTS.md` for the title and one to three sentences on what the repo is, so that every run meets the repo's identity first.
2. As a repo maintainer, I want the `body` Editable block to sit below bake's pointers and hold my own pointers and rules, so that bake's fixed text is in the same place in every Factory repo.
3. As a repo maintainer upgrading from the one-block layout, I want `body` to keep its content, so that an upgrade loses nothing.
4. As a repo maintainer upgrading, I want sync to tell me to move my title lines from `body` to `intro`, so that I know the one manual step.
5. As a repo maintainer starting a new repo, I want the placeholder text of `intro` and `body` to show the expected content and the form of a pointer and of a rule, so that the file starts in the right form.
6. As an agent, I want a Commands part naming the quick check (`bake lint`) and the slow check (`bake lint --slow`, then `bake test`), so that I know what to run without reading `bake --help`.
7. As an agent, I want the Commands part to point to `CONTRIBUTING.md` for the other commands, so that the pushed file stays short.
8. As a repo maintainer, I want the Commands part to be the same in every Factory repo, so that no repo restates it.
9. As a repo maintainer, I want a command only my repo has (such as how to run one test) to be a line in my own rules, so that bake's Commands stay generic.
10. As an agent, I want a "Read before" part with bake's pointers to `CODING_STANDARDS.md` (before writing code or reviewing a diff) and `docs/agents/steering.md` (before editing a Steering file), so that I meet them where pointers are read.
11. As an agent, I want every pointer bake writes to read "Read `path` before case", so that I know when each file applies.
12. As an agent, I want the Agent skills part as one line per fact (Issue tracker, Triage labels, Domain docs, Retro notes, Retro), so that each fact is easy to find.
13. As an agent finishing an Implement, Automated review or review-fix run, I want the Retro notes duty on its own line, so that it is not buried in a paragraph about retros.
14. As a repo maintainer, I want the Issue tracker and Triage labels lines to come from the ticket tracker variant as today, so that the base Factory still names no tracker.
15. As a repo maintainer, I want bake's text in `AGENTS.md` to be no longer than today's, so that the rewrite does not eat the budget.

### `AGENTS.md` budget

16. As a repo maintainer, I want the budget of `AGENTS.md` in characters (6,000, bake's text included), so that the budget tracks tokens.
17. As a repo maintainer, I want `bake lint` to fail with the file, its size and the limit when the file is over budget, so that I know what to cut.
18. As a repo maintainer, I want to change the limit from my bakebook class, so that a repo with a real need is not blocked.
19. As a repo maintainer, I want one measure for the pushed file, so that the line limit and the character limit cannot disagree.

### `CODING_STANDARDS.md`

20. As an agent writing code, I want an opening line that says mechanical rules live in the lint command, so that I run the command and do not look for those rules here.
21. As an agent reviewing a diff, I want fixed Comments lines (why and not what, the comments worth keeping, rename before commenting, no story of the change), so that the Automated review applies them in every Factory repo.
22. As an agent reviewing a diff, I want fixed Prose lines (one name per thing, name the mechanism or the number, one idea per sentence, write for a reader who has not seen the session), so that docs, commit messages, PR bodies and tickets are reviewed too.
23. As a repo maintainer, I want my own judgement calls and house rules to stay in my Editable block, so that bake ships only what style guides agree on.
24. As a repo maintainer, I want to change or drop a fixed line through my bakebook class, so that I am not held to a line I disagree with.
25. As a repo maintainer, I want a budget for `CODING_STANDARDS.md` (12,000 characters) that `bake lint` enforces, so that the file stays cheap to read before every code change.
26. As a repo maintainer, I want to change that limit from my bakebook class, so that it fits my repo.
27. As a repo maintainer upgrading, I want my existing block to keep its content when the fixed parts arrive, so that an upgrade loses nothing.

### `CONTRIBUTING.md`

28. As a repo maintainer, I want `bake mc sync` to write `CONTRIBUTING.md`, so that every Factory repo has the same route for contributors.
29. As a contributor, I want a "Read first" part pointing to `CODING_STANDARDS.md`, `GLOSSARY-MAP.md` and `docs/adr/`, so that I find the standards, the vocabulary and the decisions.
30. As a contributor, I want a "Setup and checks" part with the three check commands plus how to install `bake` globally (uv or mise), `bake setup-dev`, `bake update` and `bake --help`, so that I can set up and verify my work.
31. As a contributor, I want a Tickets part that says where work is tracked, so that I know where to file and find work.
32. As a repo maintainer, I want the Tickets part filled by the ticket tracker variant, so that the base Factory names no tracker.
33. As a repo maintainer, I want a "More to read" Editable block for my architecture, test and maintainer docs, so that the file routes to what only my repo has.
34. As a repo maintainer with a hand-written `CONTRIBUTING.md`, I want sync to take it over into the Editable block, so that my text is kept.
35. As a repo maintainer, I want `CONTRIBUTING.md` on the Steering map as a bake row, so that a retro can route findings to it.
36. As a repo maintainer, I want no budget on `CONTRIBUTING.md`, so that a pointed file read on demand is not policed like the pushed one.

### Workflow seam

37. As a repo maintainer using ZervFlow, I want to list `ZervFlowFactory` in place of `ZervFlowGitHubActionsSpace`, so that one class gives me the flow and its Workflow text.
38. As a contributor, I want the Workflow part to state the release branch, the checks CI runs and how a version and a release come about, so that I know how my change reaches a release.
39. As a repo maintainer, I want that text derived from the flow's settings, so that changing a setting changes the text and it cannot go stale.
40. As a repo maintainer with another flow, I want to fill the Workflow part from my own bakebook class, so that I am not tied to ZervFlow.
41. As a bakelib developer, I want any class to be able to fill the Workflow part the way a ticket tracker variant fills its parts, so that a future flow needs no new mechanism.
42. As a repo maintainer with no flow class, I want no Workflow section and no error, so that the file carries no empty heading.
43. As a repo maintainer using plain `ZervFlowGitHubActionsSpace` with a Factory, I want sync to work unchanged with no Workflow section, so that adopting the new class is my choice.
44. As a repo maintainer using ZervFlow without a Factory, I want nothing to change, so that the Space stays independent of the Factory.

### The retro

45. As a run, I want a `Read` line in Retro notes listing the pointed files I opened, so that the retro can see which pointers work.
46. As a maintainer, I want the `Read` line to be accepted by the steering check and routed nowhere, so that it is evidence and not a finding.
47. As a maintainer, I want a prune step in the retro that reads `AGENTS.md`, every Steering file an approved edit touches and the docs of the code the spec changed, so that unused text is looked for.
48. As a maintainer, I want the prune step to propose lines to cut (stale, said elsewhere, enforced by a lint step, or followed by default), each approved by me and named in the retro commit, so that Steering files shrink as well as grow.
49. As a run, I want a Repeated work label for steps I did by hand that a command could do, so that the retro sees them across notes files.
50. As a maintainer, I want Repeated work routed to a bake command first, then a skill, then a doc behind a pointer, so that the fix adds the least text.
51. As a maintainer, I want the retro to check whether a rule is already written before a Coding standards finding adds a line, so that a broken rule becomes a lint step or a reworded line and never a second line.
52. As a maintainer, I want the retro to report the size of each budgeted file before and after its edits, so that a retro that only adds text shows in its own commit.
53. As a maintainer, I want the retro to list every Factory file the bakebook detaches, so that a short detach does not become permanent.
54. Dropped. The retro does not list "(planned)" marks whose code has landed. Commit ed69a1c6 added the step to `src/bakelib/factories/managed/steering.md`, and commit 070751c6 removed it.
55. As a maintainer, I want the Route step to use the content table ("Which home for which content"), so that a finding that belongs in an ADR or a reference doc has a route.
56. As a maintainer, I want the maintenance rules to give the order of fixes when bake's own text is wrong (bakebook class, then bakelib, then a short detach with a TODO), so that the retro knows what to do with a Stale steering line it cannot edit.

### Checks and folders

57. As a bakelib developer, I want a test that fails when the files, Editable blocks and Template hooks named in the design doc differ from the code, so that the doc stays the standard.
58. As a bakelib developer, I want that test to skip items the doc marks "(planned)", so that the doc can lead the code.
59. As a repo maintainer, I want bake to write a `.gitkeep` in `docs/adr/`, so that the folder exists after a clone.
60. As a repo maintainer using the local markdown tracker, I want a `.gitkeep` in each of the tracker's three folders, so that the tracker check passes on a fresh clone.
61. As an agent, I want `docs/agents/domain.md` to stop telling me to create `docs/adr/` on first use, so that the text matches the repo.
62. As a Python repo maintainer, I want the commented-out-code rule on in the Python Space's ruff config, so that commented-out code fails lint in every Python repo, Factory or not.

### bakefile adoption and docs

63. As the bakefile maintainer, I want this repo's `AGENTS.md` cleaned up: the vocabulary line removed, topic pointers reworded as cases, the `bake --help` line replaced by the managed Commands, and the `bakebook2` procedure moved to the tests README behind one pointer.
64. As the bakefile maintainer, I want the cache key guide and the release steps moved from `CONTRIBUTING.md` to `docs/reference/`, so that the file holds only what every contributor needs.
65. As a bake user, I want the "trying a pre-release" instructions on the docs site, so that I find them where users look.
66. As the bakefile maintainer, I want the "Reference" pointer list removed from this repo's `CODING_STANDARDS.md` and its house rules (the dash rule) written in its own block, so that the file holds judgement calls only.
67. As the bakefile maintainer, I want `MyBakebook` to list `ZervFlowFactory`, so that bakefile is the first repo to prove the Workflow part.
68. As a bake user, I want the Factories page of the docs site trimmed to what a user needs, with a "what goes where" guide, so that the site does not repeat the design doc.
69. As the bakefile maintainer, I want each ticket to remove the "(planned)" marks of what it built, so that the doc says what exists.

### `AGENTS.md` sections and seams

Added after the review of tickets 01 to 12. Where these differ from stories 2, 3, 5 and 14, these replace them.

70. As a repo maintainer, I want `## Rules` as a heading bake writes, with my pointers in a `pointers` Editable block and my rules in a `rules` Editable block, so that every Factory repo has the same four sections.
71. As a repo maintainer upgrading from the `body` block, I want its content kept in `pointers` and sync to tell me to move my rules under `## Rules`, so that an upgrade loses nothing and I know the one manual step.
72. As a repo maintainer, I want `bake lint` to fail on a `##` heading inside my blocks, and to allow a `###` heading inside `rules`, so that a procedure or a layout goes in a pointed doc and many rules can still be grouped.
73. As the author of a slot variant or of a base class my organisation shares, I want one seam each for Read before, Rules and Agent skills, so that my class adds a line or drops an inherited one without a repo copying text.
74. As a repo maintainer, I want bake's own lines to stay out of reach of the seams, so that the pointers to the Steering files are the same in every Factory repo.
75. As an agent, I want `AGENTS.md` without `(editable)` comments and with a first line that points to `docs/agents/steering.md`, which lists where a repo may edit, so that every run loads fewer characters.
76. As the bakefile maintainer, I want a PoC of managed files with no `(editable)` comment at all, so that I know whether to drop them everywhere and how to reword the first line.

### Where a managed file may be edited

Added after the PoC of ticket 16. Where these differ from story 75, these replace it: the first line is one sentence for every managed file, and no template sets its own.

Stories 78 and 79 no longer hold as written. The mc-blocks and mc-view efforts on `main` (`.tracker/archive/mc-blocks/spec.md`, `.tracker/archive/mc-view/spec.md`) renamed the command to `bake mc view`, made its first line ``managed by bakefile; run `bake mc view <path>` to see what you may edit``, and removed the fallback for an earlier first line. Commit 070751c6 brought this branch in line. Tickets 18 and 19 record the revert.

77. As a template author, I want a template to fail at load when only blank text separates two Editable blocks or bakefile values, so that an edit is never read into the neighbouring block.
78. As a repo maintainer, I want `bake mc blocks` to list where a managed file may be edited, and the error for an edit outside a block to name the nearest blocks, so that I do not depend on comments in the file.
79. As a repo maintainer, I want one first line in every managed file that points to `bake mc blocks`, and a file with the previous first line still read, so that the line is true for every file and an upgrade loses no edit.
80. As an agent, I want the `(editable)` comments that are only labels removed, so that every run loads fewer characters and a comment is left only where bake needs it to read the file.

### After the line-by-line review

Added after the maintainer's review of `AGENTS.md` and `CODING_STANDARDS.md` (`review-checklist.md`, section 11, notes 1 to 6). Where these differ from stories 1, 4, 5, 6, 10, 20 to 23, 30 and 66, these replace them. Stories 70 to 75 are unchanged and still held.

81. As a repo maintainer, I want the title `# AGENTS.md` written by bake above the `intro` Editable block, so that every Factory repo has the same title and `intro` holds only what the repo is.
82. As a repo maintainer upgrading, I want sync to tell me to delete my own title from `intro`, so that I know the one manual step.
83. As a repo maintainer starting a new repo, I want the placeholder of `intro` to ask only for one to three sentences on what the repo is, so that I do not write a second title.
84. As an agent, I want the Commands part to say when each check runs: quick automated checks before I commit (`bake lint`), and automated checks before I open a pull request (`bake lint --all-tiers`, then `bake test`), so that I know which to run and when.
85. As a repo maintainer, I want the full check to use `--all-tiers`, so that it runs every tier, as CI does, whatever tiers my repo has.
86. As a contributor, I want the same two check lines in the "Setup and checks" part of `CONTRIBUTING.md`, so that the two files do not disagree.
87. As an agent writing code, I want the opening line of `CODING_STANDARDS.md` to name the automated checks (`bake lint --all-tiers`), so that I know the mechanical rules live in the full command and not only in the quick tier.
88. As an agent reviewing a diff, I want the Comments section to leave out the one-line rule, so that a mechanical rule lives only in the automated checks: the `one-line-comments` lint step (story 95) enforces it. Commit 070751c6 removed the line.
89. As a repo maintainer, I want the Comments section to tell a review to check every comment the diff adds against `docs/agents/comments.md` and report each one that fails, so that the keep-list is a review step and not advice.
90. As a repo maintainer, I want `docs/agents/comments.md` as a Managed file, the same in every Factory repo, holding the comments worth keeping and the rules for removing the rest, so that the rules reach every contributor and every agent.
91. As an agent reviewing a diff, I want the Prose section to give three lines and tell a review to check the prose the diff adds (docs, commit messages, PR bodies, tickets) against `docs/agents/prose.md`, so that prose is reviewed against one full list.
92. As a repo maintainer, I want `docs/agents/prose.md` as a Managed file holding the prose rules, with no rule on dashes or on parentheses, so that bake ships no house rule.
93. As a repo maintainer, I want a review that reads `CODING_STANDARDS.md` to apply both rule sets with no extra command, so that I do not run a cleanup skill by hand after every build.
94. As a repo maintainer, I want the two new files on the Steering map as bake rows, so that a retro can route a finding to them.
95. As a Python repo maintainer, I want a lint step that fails on a comment longer than one line, with a message that states the rule, so that the one-line rule fails a run.
96. As a Python repo maintainer, I want that lint step to be a named step, so that my bakebook class can replace or remove it.
97. As an agent reviewing a diff to a Steering file, I want bake's pointer in `AGENTS.md` to read "before editing a Steering file or reviewing a diff to one", so that I reach `docs/agents/steering.md` without a section in `CODING_STANDARDS.md`.
98. As a repo maintainer, I want `CODING_STANDARDS.md` to end after Prose, so that the file holds standards and no routing line.
99. As the bakefile maintainer, I want this repo's eight pointers in `AGENTS.md` sorted by path, so that a pointer is easy to find and a new one has an obvious place.
100.    As the bakefile maintainer, I want this repo's block of `CODING_STANDARDS.md` cut to the seam rule in two sentences and its review line, so that every run stops reading rules that apply to one kind of change or that the code already shows.
101.    As the bakefile maintainer, I want the `mock_ctx` rule in the tests README, so that it is read when tests are written.
102.    As the bakefile maintainer, I want this repo's rule on who runs `bake test` reworded, so that it agrees with story 84.
103.    As the bakefile maintainer, I want this repo's code to pass the one-line comment step, so that the step is on from its first run.

### Shipped without a story

Added on 2026-12-10. These are in the code, but no story above asks for them. Each cites where it is recorded.

104.    As an agent reviewing a diff, I want a constraint-comment line in the Comments section of `CODING_STANDARDS.md`, and `TODO`, `WAITING` and `SOMEDAY` lines that keep those comments and fix the form of each marker. Commit 070751c6; the factories README (`src/bakelib/factories/README.md`), "Comments".
105.    As a maintainer, I want the maintenance rules in `docs/agents/steering.md` to say when to write, rewrite, fold and delete an ADR. Commit 6de9e773; `src/bakelib/factories/managed/steering.md`.
106.    As a repo maintainer, I want bake to write a `.gitkeep` in `docs/reference/`, as it does for `docs/adr/` (story 59). Commit 070751c6; the factories README, "`docs/reference/.gitkeep`".
107.    As a maintainer, I want the Read step of the retro to report a spec folder with debriefs but no Automated review debrief as an Automated checks finding. Commit d8c05b55, worded then for Retro notes; `src/bakelib/factories/tracker/retro-read-steps.md`.

## Implementation Decisions

- **The design doc holds the design.** This spec does not restate part tables, forms or reasons. A ticket cites the doc section it builds.
- **Fixed texts are drafts.** Each ticket writes its text from the doc and the research notes; the maintainer refines wording at PR review. The Agent skills draft is in the `AGENTS.md` research note, and the Comments and Prose lines are in the doc.
- **`AGENTS.md` template:** two Editable blocks, `intro` and `body`. Commands and bake's pointers are fixed text. The ticket tracker hook stays as it is.
- **Budgets are class settings on `BaseFactory`,** the way the line limit is today: `pushed_char_limit` (6,000) and `standards_char_limit` (12,000). The line limit is removed, because the doc makes characters the measure. Both are checked by the existing steering lint step.
- **`CONTRIBUTING.md`** is declared by `BaseFactory` and takes over a hand-written file into its Editable block. Its Tickets part is a new seam on the shared seam base, which the ticket tracker variant fills.
- **Workflow seam:** a method on the shared seam base that returns text or nothing; nothing writes no section. `ZervFlowFactory` lives with the Factory classes and inherits `ZervFlowGitHubActionsSpace` and the shared seam base. It is not a Factory slot, and the slot check does not count it.
- **Workflow text** holds only facts derived from the flow's settings: the release branch, the checks CI runs, how a version and a release come about. Not the commit message convention or the merge method.
- **A repo changes a fixed line** through its bakebook class, by the means managed content already gives (principle 4 of the doc). No new mechanism.
- **Retro changes are template text** in `docs/agents/steering.md`, plus one new label and the `Read` line in the Retro notes format, which the steering check must accept.
- **`.gitkeep`** is a Managed file with a header, because bake does not adopt a file with no header (ADR 0009). `BaseFactory` declares the one for `docs/adr/`, the local markdown tracker variant declares its three.
- **The doc-versus-code test** parses the design doc's part tables and compares file paths, Editable block names and Template hook names with what a composed Factory bakebook declares.
- **The commented-out-code rule** goes in the Python Space, not the Factory, which does not know the stack.
- **No check of Markdown prose** for dashes or banned words.
- **The `.claude/CLAUDE.md` link stays.** The doc carries a dated TODO to remove it.
- **Stories 81 and later change the design doc in the ticket that changes the code.** The doc is still the standard, and the doc-versus-code test must pass after each ticket.
- **Tickets 13, 14 and 15 stay held.** Story 81 is built on the two-block layout of today, and `AGENTS.md` keeps its two `(editable)` comments until ticket 15.
- **The `AGENTS.md` title** is fixed text above `intro`. A managed sync step tells an upgraded repo to delete its own title while `intro` opens with one, the way `coding-standards-title` does.
- **The two check lines,** the same in `AGENTS.md` and `CONTRIBUTING.md`:

    ```markdown
    - Quick automated checks (before you commit): `bake lint`.
    - Automated checks (before you open a pull request): `bake lint --all-tiers`, then `bake test`.
    ```

- **`docs/agents/comments.md` and `docs/agents/prose.md`** are declared by `BaseFactory` as fixed text with no Editable block. A repo adds its own rules in its block of `CODING_STANDARDS.md` and changes a fixed line through its bakebook class (principle 4). Neither file has a budget: both are pointed.
- **`comments.md` copies the pstack agent `comment-sicko` as written, and `prose.md` copies the `unslop` rules as written**; the design doc names both sources.
- **The Prose section** becomes a summary and a review line. The draft is in note 5 of the review checklist. **The Comments section** has a review line and the lines of story 104, and no summary line (story 88).
- **A review reports and does not delete.** The review-fix run removes what the review reports.
- **The one-line comment step** is a named lint step of the Python Space, for `#` comments in Python files: two comment lines in a row fail. The Factory does not know the stack, so it ships no such step. The ticket counts what the step reports on this repo before it changes any comment, and sets the exceptions (such as a licence header) from that count.
- **The Steering files section** is removed from `CODING_STANDARDS.md`, and bake's pointer in `AGENTS.md` is widened. If a review subagent does not get `AGENTS.md` in its context, the line goes under "Read first" in `CONTRIBUTING.md`.
- **Glossary:** no new term is needed. "Factory slot" keeps its meaning, and the Workflow seam is described in the doc as an optional seam.

## Testing Decisions

- A good test drives public behaviour and checks what a user sees: files on disk, the lock file, exit codes and messages. It does not reach into private methods or the rendering engine.
- **One seam: a composed Factory bakebook driven through the `bake` CLI in a temp project.** This is the seam the existing Factory tests use, and every story above that has code is tested through it.
    - Sync cases: each new or changed file is written with its parts in order; a second sync changes nothing; an edited Editable block survives a resync.
    - Upgrade cases: a repo with today's one-block `AGENTS.md` keeps its `body`; a hand-written `CONTRIBUTING.md` is taken over.
    - Workflow cases: three bakebooks (with `ZervFlowFactory`, with a bakebook override, with neither) give the derived text, the override text, and no section. A changed flow setting changes the text.
    - Budget cases: a file over its limit fails lint with a message naming the file, the size and the limit; a bakebook that raises the limit passes.
    - Retro notes cases: the steering check accepts a `Read` line and the Repeated work label.
- **Template suite:** every new or changed template gets its expected file and block names in the existing managed-content template suite.
- **The doc-versus-code test** is itself a test of the design doc, and is the only test that reads a file of the repo.
- **Prior art:** the Factory sync and take-over tests, the slot tests, and the ZervFlow tests.
- **Stories 81 and later use the same seam.**
    - Sync cases: the two new files are written; `AGENTS.md` has its title above `intro`; `CODING_STANDARDS.md` ends after Prose.
    - Upgrade case: a repo whose `intro` opens with a title keeps its text and gets the sync note; the note stops once the title is deleted.
    - Lint case: a Python file with a comment of two lines fails the step with a message that states the rule, a file with one-line comments passes, and a bakebook that removes the step passes. Prior art: the tests of the commented-out-code rule.
    - The doc-versus-code test covers the two new files through the design doc's tables.
- A review applying the two rule sets is prose, not code. It is verified by the `/code-review` run on this build.
- The retro's steps are prose, not code. They are verified by running one retro on this spec when it completes.
- bakefile's adoption is verified live: `bake mc sync` up to date and `bake lint` passing on the repo.
- Developers run targeted tests; the full `bake test` runs before commit.

## Out of Scope

- The factory runtime: orchestrator, triggers, runners.
- A lint check of prose in Markdown.
- Managing `CODE_OF_CONDUCT.md`, `SECURITY.md` or PR templates.
- Nested `AGENTS.md` files.
- Removing the `.claude/CLAUDE.md` link.
- A fixed line on the commit message convention or the merge method.
- An optional Editable block for the Workflow part.
- GitHub ticket trackers.
- Rollout to other repos.
- Shipping the two skills themselves with a repo, so that a rule has one source.
- A one-line comment step for a language other than Python.
- A rule on dashes: this repo's own line is removed for now, and bake ships none.
- Tickets 13, 14 and 15, which stay held.

## Further Notes

- ruff's docstring convention setting cannot replace the NumPy line in this repo's `CODING_STANDARDS.md` (ticket 11's Comments). The maintainer decided to keep the line in the block.
- Not verified: whether a review subagent gets `AGENTS.md` in its context, whether a Factory repo can be without the `lint` pre-commit hook, and how many comments the one-line step reports on this repo.
- The design doc's research links point into this folder. The retro that archives this spec updates them.
- No study measures whether agents follow pointers. The `Read` line is this repo's own measure.
- The exact Workflow text is refined after the structure is built.
