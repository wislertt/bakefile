# Factory steering: maintaining steering files through the Factory lifecycle

Status: ready-for-agent

Decisions: grilling session on 2026-12-07 (this conversation), after Factory v1 (`.tracker/active/factory/spec.md`). Sources: Matt Pocock's `retro` and `writing-for-agents` skills, the `software-factory` skill in `.claude/skills/software-factory/`, and the course "Software Factories for Real Engineers" (Steps to Merge, retro as the loop that turns review into rules).

Integration branch: `factory-steering`, branched from `factory` and merged back into it. Nothing reaches `main` until the release gate (Factory v1 ticket 06, extended below) has run one full loop.

## Problem Statement

Factory v1 makes bake write the steering files every repo shares (`AGENTS.md`, `docs/agents/*`, the glossaries), but nothing keeps them good. The maintainer maintains them by hand after each piece of work: Matt's `/retro` lists the kinds of improvement to look for (navigation, automated checks, coding standards, global `AGENTS.md`, tool economy, no-ops, information access) but does not know which file in this repo each kind belongs to, so the maintainer has to route every finding themselves. Pruning is manual, and sediment builds up.

Retro also depends on local chat history: it reads session logs on the machine. In a factory a runner is disposable, and a run's only memory is the ticket tracker and the git host, so what a run learned is lost unless it is written down where it lasts.

The `.tracker/` layout has drifted too: finished features sit in `archive/` although the rules say to delete them, active features share the top level with reserved folders, and the conventions sit in editable blocks that each repo can change. Several managed steering files end in an empty "this repo's own notes" editable block that invites drift.

## Solution

bake gains a managed `docs/agents/steering.md` holding the rules for maintaining steering files, the Retro notes labels, the steps for running a retro, and the Steering map: one row per Steering file saying when it loads, which task reads it, and which finding means "edit this file". `AGENTS.md` points to it before a retro or a steering edit, so Matt's unchanged `/retro` routes findings through the map. `CODING_STANDARDS.md` becomes managed with an editable body and a one-line pointer to the map, so the Automated review checks diffs that touch Steering files.

Every Implement, Automated review and review-fix run writes Retro notes: a small committed file of facts, labelled with Matt's retro categories, in its spec folder. Notes ride along with the work into `main`. A retro runs once per finished spec: it moves completed specs from `.tracker/active/` to `.tracker/archive/`, reads the unread notes there, routes findings through the map for the maintainer's approval, and deletes the notes it read as its acknowledgement.

The local-markdown ticket tracker variant manages a fixed `.tracker/` layout (`backlog/`, `active/`, `archive/`, `.scratch/`). Two fast `bake lint` checks keep the mechanical part honest: a steering check (size limits, dead paths, map coverage, note format) and a tracker check (layout, ticket names, `Status:` lines). Editable blocks remain only where a repo holds facts nothing parses.

## User Stories

### Steering map and maintenance rules

1. As a repo maintainer, I want `bake mc sync` to write `docs/agents/steering.md`, so that every Factory repo carries the same rules for maintaining its Steering files.
2. As a repo maintainer, I want the rules short (about ten lines) and positively worded, so that the file follows the advice it gives.
3. As a repo maintainer, I want the rules to say `AGENTS.md` holds pointers only, a mechanical rule becomes a check, a judgement call goes in `CODING_STANDARDS.md`, each meaning lives in one place, nothing restates what the repo already shows, and whoever edits a Steering file prunes it, so that maintenance has one standard.
4. As an agent, I want the rules to point to the `writing-for-agents` skill for the reasoning, so that the repo does not copy the skill and repos without it still get the rules.
5. As an agent running a retro, I want a Steering map with columns File, Load, Read by and Edit when, so that I know which Steering file each finding belongs in without asking.
6. As a repo maintainer, I want bake to write the map rows for the files it knows (`AGENTS.md`, `CODING_STANDARDS.md`, `docs/agents/*`, `GLOSSARY-MAP.md` and the glossaries, `docs/adr/`, the repo's lint command), so that a new repo gets a working map.
7. As a repo maintainer, I want an editable block of map rows for my own docs (such as `CONTRIBUTING.md`, architecture and troubleshooting docs, package READMEs), so that retro can route findings to them too.
8. As a repo maintainer, I want the Load column to use the values pushed, pointed, skill and check, so that the map shows which files cost context on every turn.
9. As a repo maintainer, I want the Read by column to name a task (Explore, Implement, Automated review, Retro), so that the map shows when each file matters in the lifecycle.
10. As a repo maintainer, I want the Edit when column to name Retro notes labels, so that routing a finding is a lookup.

### `AGENTS.md` pointers

11. As an agent starting a retro or about to edit a Steering file, I want a pointer to `docs/agents/steering.md` in the bake-written Agent skills section of `AGENTS.md`, so that I find the rules and the map from a file I always have loaded.
12. As an agent finishing an Implement, Automated review or review-fix run, I want a line in that section telling me to write Retro notes before I open a PR or resolve a ticket, so that I do it every run without a skill telling me.

### `CODING_STANDARDS.md`

13. As a repo maintainer, I want `CODING_STANDARDS.md` managed with my content in one editable `body` block, so that bake can add the steering pointer without owning my standards.
14. As a repo maintainer, I want a closing managed section with one line saying a diff that changes a Steering file is reviewed against `docs/agents/steering.md`, so that the Automated review applies the steering rules.
15. As a repo maintainer with an existing `CODING_STANDARDS.md`, I want `mc sync --force` to take it over into the `body` block, so that adopting loses nothing.
16. As a new repo maintainer, I want the `body` block to start with a short stub, so that a fresh repo gets a working file.

### Retro notes

17. As an agent finishing an Implement run, I want to write one Retro notes file in the same commit as my work, so that the notes travel with the code to `main`.
18. As an agent finishing an Automated review, I want to write one Retro notes file for the whole review, so that rules the review wanted and could not find reach retro.
19. As an agent applying the maintainer's PR review fixes, I want to write one Retro notes file with Human correction entries, so that the maintainer's corrections become rules instead of repeated comments.
20. As an agent, I want each note to be one line of fact naming the file or path involved, so that notes stay small and retro does the proposing.
21. As an agent, I want the labels to be Matt's retro categories as he names them (Navigation, Automated checks, Coding standards, Global AGENTS.md, Tool economy, No-ops, Information access) plus two additions (Stale steering, Human correction), so that notes speak the language `/retro` already uses.
22. As an agent, I want Tool economy to cover a Read of an oversized doc as well as an expensive command, so that context cost has a label without a new term.
23. As an agent, I want to leave out labels with nothing to report, so that an empty run writes a short file or none.
24. As the maintainer of a public repo, I want the rules to keep notes to facts about the repo with nothing personal from the session, so that committed notes are safe to publish.
25. As an agent in a spec, I want my notes at `.tracker/active/<slug>/retro/<YYYY-MM-DD>-<NN>-<task>.md`, or `<YYYY-MM-DD>-<task>.md` for a review of the whole spec, so that parallel ticket branches never conflict.
26. As an agent on a small task with no spec folder, I want my notes at `.tracker/archive/<YYYY-MM-DD>-<slug>.md`, so that small fixes still feed retro without an extra folder.
27. As a repo maintainer, I want the notes committed rather than kept in chat history, so that retro works after the session, branch and runner are gone.

### Running a retro

28. As the maintainer running `/retro`, I want `steering.md` to hold a "Running a retro" section that `/retro` reaches through the `AGENTS.md` pointer, so that Matt's skill runs our steps without a fork.
29. As the maintainer, I want retro first to move every completed spec folder from `.tracker/active/` to `.tracker/archive/`, so that archiving happens at one point in the lifecycle.
30. As the maintainer, I want a spec folder to count as completed when every ticket in its `issues/` has `Status: resolved` (every child ticket for a `/wayfinder` map), and a folder with no tickets yet to stay active, so that "completed" is checkable.
31. As the maintainer, I want retro to read Retro notes only from `.tracker/archive/` (`archive/*/retro/` and single notes files in `archive/`), so that an unfinished spec is never retro'd in part and a spec is retro'd once as a whole.
32. As the maintainer, I want retro to read the session log as an extra source when one exists, so that a local run still uses the richest evidence.
33. As the maintainer, I want retro to route each finding through the Steering map and present them for my approval, so that I decide what changes.
34. As the maintainer, I want retro to delete every note it read, accepted or rejected, so that the next retro does not raise a rejected finding again.
35. As the maintainer, I want anything worth keeping from a rejected finding to become an ADR only when it meets the ADR bar, so that the deletion is otherwise the record.
36. As the maintainer, I want retro's archive moves, steering changes and note deletions in one `chore(retro): …` commit naming what it consumed, made when I ask for the commit, so that the commit is the acknowledgement and git history is the archive.

### `.tracker/` layout

37. As a repo maintainer, I want the local-markdown variant to manage the `.tracker/` layout (`backlog/`, `active/`, `archive/`, gitignored `.scratch/`), so that every Factory repo tracks work the same way.
38. As a repo maintainer, I want a backlog item to be `backlog/<slug>.md`, or `backlog/<slug>/notes.md` with `research/` or `poc/` when it is big, so that a big item can carry its evidence.
39. As a repo maintainer, I want active work in `active/<slug>/` holding `spec.md` (or `map.md` for `/wayfinder`), `issues/NN-<slug>.md`, optional `notes.md`, `research/` and `poc/`, and `retro/`, so that everything about one spec lives in one folder.
40. As a repo maintainer, I want `archive/<slug>/` to keep the same shape as `active/<slug>/`, so that archiving is a move.
41. As a repo maintainer, I want a spec that must reach `main` before it finishes to stay in `active/` on `main`, so that large specs are not forced into one merge.
42. As a repo maintainer, I want the skill mapping to say that wherever a skill says `.scratch/`, it means `.tracker/active/`, so that Matt's skills write into the new layout.
43. As a repo maintainer promoting a big backlog item, I want `/grill-with-docs` and then `/to-spec`, with the spec absorbing the seed and only what the spec still needs (research, a PoC, measurements) moving to `active/<slug>/`, so that nothing is kept twice.
44. As a repo maintainer doing a small backlog item, I want to do it and delete the item, so that small work needs no spec folder.
45. As a repo maintainer, I want feature research in `active/<slug>/research/` and one-off research in the repo root's gitignored `.scratch/research/`, so that research lives as long as the work it serves.

### Editable blocks

46. As a repo maintainer, I want a block editable only when it holds facts only my repo knows and no skill, check or bake code reads its structure, so that the steering files cannot drift where the factory depends on them.
47. As a repo maintainer, I want the issue-tracker title and intro and its conventions managed, so that the layout the tracker check enforces is the layout the file describes.
48. As a repo maintainer, I want "PRs as a request surface" to be a boolean bakefile value rendered into the issue-tracker file, so that `/triage` reads a flag bake validates.
    - Note (2026-12-10): this value lived on `LocalMarkdownWithGitHubTrackerFactory` as `prs_as_requests`; the class and the value were removed on 2026-12-08. See `.tracker/backlog/github-tracker-steering.md`.
49. As a repo maintainer, I want the triage labels table and the `domain.md` "read first" list managed, so that the `Status:` values and reading order stay shared.
50. As a repo maintainer, I want the trailing "this repo's own notes" blocks removed from `AGENTS.md`, `issue-tracker.md`, `triage-labels.md` and `domain.md`, so that repo notes go in the `AGENTS.md` body or a doc on the map.
51. As a repo maintainer, I want the `AGENTS.md` body, the `CODING_STANDARDS.md` body, `GLOSSARY-MAP.md`'s own glossaries and the map's repo rows to stay editable, so that I keep control of my repo's facts.

### Checks

52. As a repo maintainer, I want `bake lint` to fail when a pushed Steering file exceeds its line limit, with `AGENTS.md` defaulting to 80 lines and the limit a bakefile value, so that always-loaded context cannot grow unseen.
53. As a repo maintainer, I want `bake lint` to fail when a backticked repo path in a Steering file does not exist, so that dead pointers are caught when they appear.
54. As a repo maintainer, I want `bake lint` to fail when a file `AGENTS.md` points to is missing from the Steering map, so that the map stays complete.
55. As a repo maintainer, I want `bake lint` to fail on a Retro notes file with a bad name, an unknown label, more than ten lines or a line over 200 characters, so that notes stay small and routable.
56. As a repo maintainer, I want `bake lint` to fail on an unknown top-level entry in `.tracker/`, a ticket not named `NN-<slug>.md`, a ticket without a `Status:` line, or a single file in `archive/` that is not a notes file, so that the layout cannot drift.
57. As a repo maintainer, I want every check failure to name the file and the fix, so that I can act on it at once.
58. As a repo maintainer, I want the two checks to add at most 0.2 s to `bake lint` on bakefile, so that linting stays fast.

### Glossary

59. As an agent in any Factory repo, I want Steering file, Steering map and Retro notes in the Shared glossary's Factory topic, so that the words match across repos.
    - Note (2026-12-10): `BaseFactory._get_glossary_topics()` (`src/bakelib/factories/core.py`) now returns no topics by default. bakefile's own `bakefile.py` adds the Bakefile topic with the Factory terms. `src/bakelib/factories/README.md`, "Which terms ship", records the change.

### bakefile adoption and release

60. As the bakefile maintainer, I want bakefile's `.tracker/` migrated (`factory/` to `active/factory/`, `backlog/` and `archive/` checked against the new rules), so that bakefile runs on the layout it ships.
61. As the bakefile maintainer, I want bakefile's existing `CODING_STANDARDS.md` taken over with only managed lines added, so that adoption changes no rule.
62. As the maintainer, I want the release gate to include one real loop on `factory`: this spec's tickets write Retro notes, it gets an Automated review, it merges into `factory`, and one `/retro` archives both `factory` and `factory-steering`, reads their notes, routes at least one finding through the map and deletes the notes, so that the lifecycle is proven before release.
63. As the maintainer, I want the `steering.md` pointer sharpened if the loop shows retro skipping a step, and a wrapper skill considered only if sharpening fails, so that we add an artifact only when evidence demands it.
64. As the maintainer, I want dotfiles and agent-home to adopt this after release through `ready-for-human` tickets in those repos, so that rollout waits for my go.

## Implementation Decisions

### Terms

- New Shared glossary terms in the Factory topic, following the glossary format:
    - **Steering file**: a file that directs an agent's work in a repo, loaded into every context or reached through a pointer. _Avoid_: context file, instructions file.
    - **Steering map**: the table listing each Steering file, when it loads, which task reads it, and which findings mean editing it.
    - **Retro notes**: facts a run records for a later retro, committed with its work. _Avoid_: session log, retro comment.
- Task names used in the map (Explore, Implement, Automated review, Retro) follow the `software-factory` skill; they are not added as glossary terms in this spec.

### `steering.md`

- Owned by `BaseFactory`. Fully managed except one editable block for the repo's own map rows.
- Sections in order: maintenance rules (about ten lines, positive wording, ending with a pointer to `writing-for-agents`), Retro notes (labels table with where each routes, file locations and names, writing rules), Running a retro (the steps below), Steering map (bake rows, then the editable block).
- Labels and routing:

    | Label              | Source   | Routes to                                    |
    | ------------------ | -------- | -------------------------------------------- |
    | Navigation         | Matt     | an `AGENTS.md` pointer or a doc              |
    | Automated checks   | Matt     | the lint command, a hook or CI               |
    | Coding standards   | Matt     | `CODING_STANDARDS.md`                        |
    | Global AGENTS.md   | Matt     | move a line out of `AGENTS.md`               |
    | Tool economy       | Matt     | a quieter command, or a doc behind a pointer |
    | No-ops             | Matt     | delete the line                              |
    | Information access | Matt     | access to logs or a service                  |
    | Stale steering     | addition | fix the wrong or outdated line               |
    | Human correction   | addition | the Matt category it reveals                 |

- Running a retro: (1) move completed spec folders from `active/` to `archive/`; (2) read every notes file in `archive/` and the session log if any; (3) route each finding through the map and present them for approval; (4) apply approved changes, delete every notes file read, and commit as `chore(retro): …` when the maintainer asks.
- The bake-written map rows depend on what the Factory manages; a tracker variant contributes the rows for its own files.

### `AGENTS.md` and `CODING_STANDARDS.md`

- The bake-written Agent skills section gains a Steering files paragraph from `BaseFactory`: the pointer to `steering.md` before a retro or a steering edit, and the Retro notes line before opening a PR or resolving a ticket. Wording kept to the minimum, as it is pushed into every context.
- `CODING_STANDARDS.md` becomes a `BaseFactory` managed file shaped like `AGENTS.md`: header, editable `body` block (short stub by default), closing managed Steering files section with the one review line. Takeover with `--force` follows ADR 0024.

### Retro notes format

- A notes file is a list of `- **<Label>**: <fact>` lines, at most ten, each at most 200 characters. Labels are the nine above.
- Locations: `active/<slug>/retro/<YYYY-MM-DD>-<NN>-<task>.md` or `<YYYY-MM-DD>-<task>.md` inside a spec; `archive/<YYYY-MM-DD>-<slug>.md` for a task with no spec folder. `<task>` is `implement`, `review` or `review-fix`.
- No bake command writes notes: an agent creates the file. The tracker variant decides the location; only the local-markdown variants exist in this spec.

### `.tracker/` layout and tracker variant

- The local-markdown variant's managed issue-tracker text describes the layout, the archive move, backlog promotion and the `.scratch/` mapping to `active/`. The current "delete the feature folder when done" and "seed deleted once a spec takes it" rules are replaced.
- `LocalMarkdownWithGitHubTrackerFactory` keeps what tickets 02 and 04 gave it (the layout, the "PRs as a request surface" value, its map rows) and is frozen: nothing more is added to it in this spec, and its GitHub behaviour is unreviewed until the grilling in `.tracker/backlog/github-tracker-steering.md`.
    - Note (2026-12-10): `LocalMarkdownWithGitHubTrackerFactory`, `github_issues_repo` and `prs_as_requests` were removed on 2026-12-08. See `.tracker/backlog/github-tracker-steering.md`.
- bakefile's own `bakefile.py` uses `LocalMarkdownTrackerFactory` (local tracker only) until then.
- "PRs as a request surface" becomes a boolean bakefile value on the tracker variant, default false.

### Editable blocks

- Rule: a block is editable only if it holds facts only the repo knows and no skill, check or bake code reads its structure; a structured variation becomes a bakefile value validated at load.
- Verdicts: editable: `AGENTS.md` body, `CODING_STANDARDS.md` body, `GLOSSARY-MAP.md` own glossaries, `steering.md` repo map rows. Managed: issue-tracker title and intro, issue-tracker conventions, triage labels table, `domain.md` "read first". Bakefile value: PRs as a request surface. Removed: every trailing "this repo's own notes" block.
- Removing or converting a block that holds content on a later sync must not lose it silently; the sync reports it so the maintainer can move it.

### Checks

- Two lint steps owned by the Factory, registered the way the `claude-md-link` check is, so they run only when the Factory manages content.
- Steering check (`BaseFactory`): pushed-file line limits (`AGENTS.md` 80 by default, a bakefile value); backticked repo paths in Steering files exist; every file `AGENTS.md` points to has a map row; every Retro notes file is valid.
- Tracker check (local-markdown variant): top-level `.tracker/` entries limited to `backlog`, `active`, `archive`, `.scratch` (and any gitignored entry); tickets named `NN-<slug>.md` with a `Status:` line; single files in `archive/` are valid notes files.
- Every failure names the file and the fix. Combined budget: at most 0.2 s added to `bake lint` on bakefile.

### bakefile adoption

- bakefile's `.tracker/` migrates: `factory/` to `active/factory/` (this spec is already at `active/factory-steering/`), `archive/` entries checked against the shape, `backlog/` unchanged, the existing `.tracker/.scratch/` kept.
- bakefile's `CODING_STANDARDS.md` is taken over with `--force`; bakefile's map rows list its own docs.
- Factory v1 ticket 06 (release gate) gains the full-loop condition and runs after this spec's tickets.

## Testing Decisions

- Good tests drive public behaviour and check what a user sees: files on disk, `bake.lock`, exit codes and messages. They do not reach into private methods or the rendering engine.
- **Main seam: a composed Factory bakebook driven through its CLI in a temp project**, as in the existing Factory tests. `mc sync` cases: `steering.md` written with bake rows and an editable repo-rows block that survives re-sync; `CODING_STANDARDS.md` written fresh and taken over with `--force`; the `AGENTS.md` Steering files paragraph; removed trailing blocks; the "PRs as a request surface" value true and false; idempotent re-sync. `lint` cases: each rule of the steering check and the tracker check, passing and failing, against `.tracker/` and notes fixtures laid out in the temp project, asserting the exit code and the named fix. This is the route the `claude-md-link` check is tested through.
- **Template suite**: every new or changed template gets its expected file and block-name snapshot in the existing managed-content template suite.
- Retro's behaviour (archive, read, route, delete) is not code; the release-gate loop verifies it.
- bakefile's migration is verified live: `bake mc sync` up to date and `bake lint` passing on the repo.
- Perf: the two checks are measured against `factory` and fail the ticket above 0.2 s added to `bake lint` on bakefile.
- Developers run targeted tests; the full `bake test` runs before commit and at the release gate.

## Out of Scope

- The factory runtime: orchestrator, automated triggers, runners, throttling ("one PR in ten") and batching retro across PRs.
- A periodic steering audit task or skill.
- A wrapper skill around `/retro`, unless the release-gate loop shows the pointer fails.
- A bake command to write Retro notes, and Retro notes as PR comments.
- Retro notes from Explore runs (grilling, spec writing).
- GitHub trackers (decided 2026-12-07, during implementation): a GitHub-only variant, and any further work on `LocalMarkdownWithGitHubTrackerFactory`. Re-added only after the grilling in `.tracker/backlog/github-tracker-steering.md`.
- Changes to Matt's skills, including `/pr`.
- Rollout to dotfiles and agent-home: `ready-for-human` tickets in those repos after release.

## Further Notes

- The design follows `writing-for-agents`: `AGENTS.md` stays pointers only, mechanical rules become checks, judgement calls go to `CODING_STANDARDS.md`, which the Automated review reads.
- Matt's `/retro` reads session logs on the machine; committed Retro notes are what make retro work when a runner, branch or session is gone, the factory rule that a run's only memory is the ticket tracker and the git host.
- Matt's retro categories may change upstream; the labels use his names, so a rename there needs a template change here.
