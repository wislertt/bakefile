<!-- managed by bakefile; edit only the parts marked "editable" -->

# Steering files

A Steering file directs an agent's work in this repo: `AGENTS.md`, which every context loads, and the files it points to. Read this file before a retro or an edit to a Steering file.

## Maintenance rules

- `AGENTS.md` holds pointers: each line names a file and the case that should reach it.
- A mechanical rule becomes a check in the lint command; a judgement call goes in `CODING_STANDARDS.md`.
- Each meaning lives in one file; other files point to it.
- Write what the repo cannot show: the reason behind a choice, an unwritten convention, a gotcha. Configs, scripts and `--help` speak for themselves.
- State the behaviour you want; keep a prohibition for a hard guardrail.
- Whoever edits a Steering file prunes it: drop stale lines and lines the model follows by default.
- bake writes the managed parts: change them through `bakefile.py` or upstream in bakelib, and edit only the editable blocks by hand.
- Route each change through the Steering map below.
- The `writing-for-agents` skill, where installed, gives the reasoning behind these rules.

## Retro notes

Every Implement, Automated review and review-fix run writes one Retro notes file and commits it with its work, before it opens a PR or resolves a ticket. Each line is `- **<Label>**: <fact>`, one fact about the repo naming the file or path involved, at most ten lines of at most 200 characters. Leave out labels with nothing to report, and write no file when nothing is left. Notes are committed, so they hold facts about the repo only, nothing personal from the session.

| Label              | Routes to                                                |
| ------------------ | -------------------------------------------------------- |
| Navigation         | an `AGENTS.md` pointer or a doc                          |
| Automated checks   | the lint command, a hook or CI                           |
| Coding standards   | `CODING_STANDARDS.md`                                    |
| Global AGENTS.md   | move a line out of `AGENTS.md`                           |
| Tool economy       | a quieter command, or an oversized doc behind a pointer  |
| No-ops             | delete the line                                          |
| Information access | access to logs or a service                              |
| Stale steering     | fix the wrong or outdated line                           |
| Human correction   | the label it reveals, from a maintainer's review comment |

Name the file by where the work lives (`<task>` is `implement`, `review` or `review-fix`):

- **A ticket of a spec**: `.tracker/active/<slug>/retro/<YYYY-MM-DD>-<NN>-<task>.md`, `<NN>` the ticket's number.
- **A review of the whole spec**: `.tracker/active/<slug>/retro/<YYYY-MM-DD>-<task>.md`.
- **A task with no spec folder**: `.tracker/archive/<YYYY-MM-DD>-<slug>.md`.

## Running a retro

1. **Archive**: move every completed spec folder from `.tracker/active/` to `.tracker/archive/`. A folder is completed when every ticket in its `issues/` has `Status: resolved` (every child ticket for a `/wayfinder` map); a folder with no tickets yet stays active.
2. **Read**: read every notes file in `.tracker/archive/` (`archive/*/retro/` and the single notes files), and the session log when one exists. A spec folder whose `retro/` has notes but no `<YYYY-MM-DD>-review.md` missed its Automated review notes: report that as an Automated checks finding.
3. **Route**: match each finding to a row of the Steering map by its label, propose the edit, and present the proposals for the maintainer's approval. A rejected finding becomes an ADR only when it meets the ADR bar.
4. **Close**: apply the approved edits and delete every notes file read, accepted or rejected. When the maintainer asks for the commit, commit the archive moves, the edits and the deletions as one `chore(retro): …` naming what it consumed.

## Steering map

Load: pushed (in every context), pointed (reached through a pointer), skill (loaded with a skill) or check (run by the lint command). Read by: the task that needs the file. Edit when: the Retro notes labels that route to it.

| File                                          | Load    | Read by                                     | Edit when                                                          |
| --------------------------------------------- | ------- | ------------------------------------------- | ------------------------------------------------------------------ |
| `AGENTS.md`                                   | pushed  | Explore, Implement, Automated review, Retro | Navigation, Global AGENTS.md, Tool economy, No-ops, Stale steering |
| `CODING_STANDARDS.md`                         | pointed | Implement, Automated review                 | Coding standards, Stale steering                                   |
| `docs/agents/steering.md`                     | pointed | Retro                                       | Stale steering                                                     |
| `docs/agents/domain.md`                       | pointed | Explore                                     | Navigation, Stale steering                                         |
| `GLOSSARY-MAP.md` and the glossaries it lists | pointed | Explore, Implement                          | Navigation, Stale steering                                         |
| `docs/adr/`                                   | pointed | Explore, Retro                              | Human correction, Stale steering                                   |
| `bake lint`                                   | check   | Implement, Automated review                 | Automated checks                                                   |
| `docs/agents/issue-tracker.md`                | pointed | Explore, Implement, Retro                   | Navigation, Stale steering                                         |
| `docs/agents/triage-labels.md`                | pointed | Explore                                     | Stale steering                                                     |

<!-- (editable) this repo's own rows -->

| File                                    | Load    | Read by                     | Edit when                                      |
| --------------------------------------- | ------- | --------------------------- | ---------------------------------------------- |
| `docs/reference/architecture.md`        | pointed | Explore, Implement          | Navigation, Stale steering                     |
| `src/bake/bakebook/README.md`           | pointed | Implement                   | Navigation, Stale steering                     |
| `src/bake/ui/README.md`                 | pointed | Implement                   | Navigation, Stale steering                     |
| `src/bake/ui/logger/README.md`          | pointed | Implement                   | Navigation, Stale steering                     |
| `tests/README.md`                       | pointed | Implement, Automated review | Coding standards, Tool economy, Stale steering |
| `docs/site/bakelib/managed-content.mdx` | pointed | Implement, Automated review | Coding standards, Stale steering               |
| `CONTRIBUTING.md`                       | pointed | Implement                   | Navigation, Stale steering                     |
| `.claude/skills/software-factory/`      | skill   | Explore                     | Stale steering                                 |
