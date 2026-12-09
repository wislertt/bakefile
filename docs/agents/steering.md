<!-- managed by bakefile; run "bake mc blocks" to see what you may edit -->

# Steering files

A Steering file directs an agent's work in this repo: `AGENTS.md`, which every context loads, and the files it points to. Read this file before a retro or an edit to a Steering file.

## Maintenance rules

- `AGENTS.md` holds pointers: each line names a file and the case that should reach it.
- A mechanical rule becomes a check in the lint command; a judgement call goes in `CODING_STANDARDS.md`.
- Each meaning lives in one file; other files point to it.
- Write what the repo cannot show: the reason behind a choice, an unwritten convention, a gotcha. Configs, scripts and `--help` speak for themselves.
- State the behaviour you want; keep a prohibition for a hard guardrail.
- Whoever edits a Steering file prunes it: drop stale lines and lines the model follows by default.
- bake writes the managed parts: edit only the editable blocks by hand. In `AGENTS.md`, they are the intro, the lines after bake's in Read before, and the lines after bake's in Rules. When a managed line is wrong, fix it in this order:
    1. Change it through the bakebook class in `bakefile.py`, when a setting or a seam covers it.
    2. Fix it in bakelib, by a patch or an issue.
    3. To fix it now, detach the file, with a TODO comment beside the `.detach()` call that says what to fix in bakelib, and attach it again when the release is out. A detach stops bake updating the whole file, so keep it short.
- Route each change through the Steering map below.
- The `writing-for-agents` skill, where installed, gives the reasoning behind these rules.

## Retro notes

Every Implement, Automated review and review-fix run writes one Retro notes file and commits it with its work, before it opens a PR or resolves a ticket. Each line is `- **<Label>**: <fact>`, one fact about the repo naming the file or path involved, at most ten lines of at most 200 characters. Leave out labels with nothing to report, and write no file when nothing is left. Notes are committed, so they hold facts about the repo only, nothing personal from the session.

End the file with one `- **Read**: <files>` line naming the pointed files the run opened (Load pointed in the Steering map below), when it opened any. It is not a label and routes nowhere: it shows the retro which pointers work, and it stands outside the ten lines and the 200 characters.

Repeated work is for steps the run did by hand that a command could do. Report the steps: a run cannot know it repeats another, and the retro sees them across notes files.

| Label              | Routes to                                                 |
| ------------------ | --------------------------------------------------------- |
| Navigation         | an `AGENTS.md` pointer or a doc                           |
| Automated checks   | the lint command, a hook or CI                            |
| Coding standards   | `CODING_STANDARDS.md`                                     |
| Global AGENTS.md   | move a line out of `AGENTS.md`                            |
| Tool economy       | a quieter command, or an oversized doc behind a pointer   |
| No-ops             | delete the line                                           |
| Information access | access to logs or a service                               |
| Stale steering     | fix the wrong or outdated line                            |
| Human correction   | the label it reveals, from a maintainer's review comment  |
| Repeated work      | a bake command, else a skill, else a doc behind a pointer |

Name the file by where the work lives (`<task>` is `implement`, `review` or `review-fix`):

- **A ticket of a spec**: `.tracker/active/<slug>/retro/<YYYY-MM-DD>-<NN>-<task>.md`, `<NN>` the ticket's number.
- **A review of the whole spec**: `.tracker/active/<slug>/retro/<YYYY-MM-DD>-<task>.md`.
- **A task with no spec folder**: `.tracker/archive/<YYYY-MM-DD>-<slug>.md`.

## Running a retro

1. **Archive**: move every completed spec folder from `.tracker/active/` to `.tracker/archive/`. A folder is completed when every ticket in its `issues/` has `Status: resolved` (every child ticket for a `/wayfinder` map); a folder with no tickets yet stays active.
2. **Read**: read every notes file in `.tracker/archive/` (`archive/*/retro/` and the single notes files), and the session log when one exists. A spec folder whose `retro/` has notes but no `<YYYY-MM-DD>-review.md` missed its Automated review notes: report that as an Automated checks finding.
3. **Route**: match each finding to a row of the Steering map by its label, or, when the map has no row for it, to its home in "Which home for which content" below. Propose the edit, and present the proposals for the maintainer's approval. Before a Coding standards finding adds a line, check whether the rule is already written: when it is, propose a lint step or a reworded line, never a second line. A wrong managed line follows the order in the Maintenance rules. A rejected finding becomes an ADR only when it meets the ADR bar.
4. **Prune**: read whole `AGENTS.md`, every Steering file an approved edit touches, and the docs of the code the spec changed (the module's README and the `docs/reference/` pages that name it). Propose lines to cut: stale, said elsewhere, enforced by a lint step, or followed by default. A doubtful line needs no proof, and a pointed file that no `Read` line names across a whole spec has a badly worded pointer or is not needed. The maintainer approves each cut.
5. **Report**: apply the approved edits and cuts, then report beside the findings:
    - The size in characters of each file with a size budget (`AGENTS.md` and `CODING_STANDARDS.md`), before and after the edits.
    - Every managed file `bakefile.py` detaches (a `.detach()` call).
    - Every "(planned)" mark in the repo's docs whose code has landed.
6. **Close**: delete every notes file read, accepted or rejected. When the maintainer asks for the commit, commit the archive moves, the edits and the deletions as one `chore(retro): …` that says what it consumed, names each cut and gives the sizes. A later note restores a cut line whose mistake comes back.

## Which home for which content

| Content                                                        | Home                                             |
| -------------------------------------------------------------- | ------------------------------------------------ |
| What the project is and how to use it                          | root `README.md`                                 |
| A step every contributor follows, a command to run             | `CONTRIBUTING.md`                                |
| A procedure only a maintainer runs (a release, CI conventions) | `docs/reference/`, linked from `CONTRIBUTING.md` |
| A judgement call about how to write code, comments or prose    | `CODING_STANDARDS.md`                            |
| A rule with no exceptions                                      | a lint step                                      |
| What a word means                                              | the repo's glossary, or a module's               |
| Why a decision was made                                        | an ADR in `docs/adr/`                            |
| How the system works now                                       | `docs/reference/`, or a module's README          |
| A procedure only agents follow                                 | `docs/agents/`                                   |
| What an agent must know on every run                           | `AGENTS.md`, as a fact or a pointer              |
| Work in progress: specs, tickets, research                     | the ticket tracker                               |

## Steering map

Load: pushed (in every context), pointed (reached through a pointer), skill (loaded with a skill) or check (run by the lint command). Read by: the task that needs the file. Edit when: the Retro notes labels that route to it.

| File                                          | Load    | Read by                                     | Edit when                                                          |
| --------------------------------------------- | ------- | ------------------------------------------- | ------------------------------------------------------------------ |
| `AGENTS.md`                                   | pushed  | Explore, Implement, Automated review, Retro | Navigation, Global AGENTS.md, Tool economy, No-ops, Stale steering |
| `CODING_STANDARDS.md`                         | pointed | Implement, Automated review                 | Coding standards, Stale steering                                   |
| `docs/agents/comments.md`                     | pointed | Implement, Automated review                 | Coding standards, Stale steering                                   |
| `docs/agents/prose.md`                        | pointed | Implement, Automated review                 | Coding standards, Stale steering                                   |
| `CONTRIBUTING.md`                             | pointed | Explore, Implement                          | Navigation, Stale steering                                         |
| `docs/agents/steering.md`                     | pointed | Retro                                       | Stale steering                                                     |
| `docs/agents/domain.md`                       | pointed | Explore                                     | Navigation, Stale steering                                         |
| `GLOSSARY-MAP.md` and the glossaries it lists | pointed | Explore, Implement                          | Navigation, Stale steering                                         |
| `docs/adr/`                                   | pointed | Explore, Retro                              | Human correction, Stale steering                                   |
| `bake lint`                                   | check   | Implement, Automated review                 | Automated checks                                                   |
| `docs/agents/issue-tracker.md`                | pointed | Explore, Implement, Retro                   | Navigation, Stale steering                                         |
| `docs/agents/triage-labels.md`                | pointed | Explore                                     | Stale steering                                                     |

| File                                    | Load    | Read by                     | Edit when                                      |
| --------------------------------------- | ------- | --------------------------- | ---------------------------------------------- |
| `docs/reference/architecture.md`        | pointed | Explore, Implement          | Navigation, Stale steering                     |
| `docs/reference/ci-caching.md`          | pointed | Implement, Automated review | Navigation, Stale steering                     |
| `src/bake/bakebook/README.md`           | pointed | Implement                   | Navigation, Stale steering                     |
| `src/bake/ui/README.md`                 | pointed | Implement                   | Navigation, Stale steering                     |
| `src/bake/ui/logger/README.md`          | pointed | Implement                   | Navigation, Stale steering                     |
| `src/bakelib/factories/README.md`       | pointed | Implement, Automated review | Navigation, Stale steering                     |
| `tests/README.md`                       | pointed | Implement, Automated review | Coding standards, Tool economy, Stale steering |
| `docs/site/bakelib/managed-content.mdx` | pointed | Implement, Automated review | Coding standards, Stale steering               |
| `.claude/skills/software-factory/`      | skill   | Explore                     | Stale steering                                 |
