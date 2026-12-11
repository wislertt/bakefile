# Factory design

The design the Factory code follows. Read it before changing a Factory or a file it manages. When the code and this file disagree, the code is wrong, or this file changes first on purpose.

This file is for bakelib maintainers. The guide for bake users is `docs/site/bakelib/factories.mdx`, which says what a repo gets and how to change it, without the reasons. Terms are defined in the Shared glossary (`docs/reference/SHARED-GLOSSARY.md`). The reasons for single decisions are in `docs/adr/`.

An item marked **(planned)** is agreed but not built yet. Remove the mark when its code lands.

## What a Factory is for

A Factory writes the Steering files of a repo and keeps them the same across every repo that uses it. A human and an agent then follow the same workflow, and Human review and Automated review judge against the same standards.

Studies of agent instruction files found that they grow and rarely shrink, and that generated text helps least when it repeats the repo's other docs. So the design keeps bake's own text short, gives each fact one home, and makes cutting text a routine step.

## Principles

1. **One job and one audience per file.** Each Steering file has one purpose and is for agents only, or for humans and agents. A file written for humans is still a Steering file once an agent is pointed to it.
2. **Each fact has one home.** A fact both humans and agents need lives in a file for both (`CONTRIBUTING.md`, `CODING_STANDARDS.md`, a glossary). Agent files point to it and never copy it. The one exception is the three check commands in `AGENTS.md`: every run needs them, so they sit in the pushed file as well as in `CONTRIBUTING.md`, which holds the rest.
3. **Every part has one owner.** A managed file is made of Managed blocks and Editable blocks:
    - A Managed block is **fixed** when its words are the same in every Factory repo. The template of the class that declares the file holds them.
    - A Managed block is **patterned** when a parent gives the structure and a child fills the detail: the template has a Template hook, and a seam method on a child class returns the text. The child is a slot variant or the repo's own bakebook class.
    - An Editable block holds what only the repo knows.
4. **A repo changes a file in two ways.** Free prose goes in an Editable block. A structured variation (a value, a row, a replaced paragraph) goes through the repo's bakebook class, by a setting or a seam. This is the seam rule under Library scope in `CODING_STANDARDS.md`.
5. **What depends on a slot comes from its variant.** `BaseFactory` writes nothing about a particular ticket tracker. It declares the seam with an empty default, and the variant fills it. This file follows the same split: the base section names no path that belongs to a variant, and a file or folder is described under the class that owns it.
6. **Only `AGENTS.md` is pushed.** Every other Steering file is pointed, and each pointer names the case that should reach the file ("before writing tests: ..."). Facts go in the pushed file and procedures in pointed files.
7. **A rule with no exceptions is a lint step, or a test when it is a fact about the code.** Prose is for judgement calls. Where a lint step already enforces a rule, the prose says only what an agent needs to pass the first time.
8. **Bake's text is short.** A new managed line needs a reason why a repo's other docs do not already say it, and in `AGENTS.md` a reason why a pointer is not enough.
9. **Files read often have a size budget.** The budget is in characters, because characters track tokens and line counts do not. Only `AGENTS.md` and `CODING_STANDARDS.md` have one. Each budget is a setting on the Factory class, so a repo's bakebook class can change it. An edit that takes a file over its budget fails `bake lint`, so it must cut text or move it to a pointed doc.
10. **Cutting text is a step of the retro.** Debriefs record friction, so they add text reliably and remove it by luck. A line that is only unused gets in no run's way, so no run reports it: the retro has to look for it. The steps are in "The retro" below.
11. **A file with no shared text is not managed.** A managed file that is one Editable block adds nothing. For such a file the Factory fixes only the path and the job, so that managed files can point to it and every kind of content has one home.

## Slots

A Factory slot is a part of the Factory that a variant class fills. `REQUIRED_SLOTS` in `core.py` lists them, and bakelib has one, the ticket tracker. A bakebook lists exactly one variant per slot in its bases, or it fails to start.

`BaseFactory` and every variant inherit `FactoryPart`, which holds the seams with empty defaults, so a variant's override wins in any base order.

| Slot           | Variant                       | Fills                                                                                                                                                                                                                                                                  |
| -------------- | ----------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Ticket tracker | `LocalMarkdownTrackerFactory` | its two docs, a `.gitkeep` in each of the three `.tracker/` folders, the tracker paragraphs in `AGENTS.md`, the Tickets part of `CONTRIBUTING.md`, the tracker rows and retro text in `docs/agents/steering.md`, where debriefs go in `docs/agents/debrief.md`, a lint |

## The files

The files are listed under the class that owns them: first `BaseFactory`, then each slot variant. Each class has the files it manages, then the files and folders it leaves to the repo.

Each managed file's entry has the same fields. In a parts table, Owner is who writes the part, Kind is fixed, patterned or editable, and Filled by names the Template hook and its seam, or the Editable block.

A Factory takes over a hand-written file at a managed path (`docs/adr/0006-managed-files-and-bake-lock.md`).

## Base Factory (`BaseFactory`)

What every Factory repo has, whichever variants it uses.

### `AGENTS.md`

- **Why managed:** every run loads it, so the pointers to the other Steering files must be the same in every Factory repo.
- **Audience:** agents.
- **Load:** pushed.
- **Budget:** 6,000 characters (`pushed_char_limit`), bake's text included.
- **Guarded by:** the `steering` lint step (budget, dead paths, pointers not on the Steering map).

The parts, in file order. Fixed parts come in the same place in every repo.

| Part                                       | Owner                     | Kind      | Filled by                                             |
| ------------------------------------------ | ------------------------- | --------- | ----------------------------------------------------- |
| Title                                      | `BaseFactory`             | fixed     | template                                              |
| What the repo is in one to three sentences | repo                      | editable  | block `intro`                                         |
| Commands: the checks every run needs       | `BaseFactory`             | fixed     | template                                              |
| Read before: bake's pointers               | `BaseFactory`             | fixed     | template                                              |
| Agent skills: lines from classes           | ticket tracker, any class | patterned | hook `skills`, from `_get_agents_skills()`            |
| Agent skills: Domain docs, Debrief, Retro  | `BaseFactory`             | fixed     | template                                              |
| Read before: pointers from classes         | any class                 | patterned | hook `shared_pointers`, from `_get_agents_pointers()` |
| Read before: the repo's pointers           | repo                      | editable  | block `pointers`                                      |
| Rules: the heading                         | `BaseFactory`             | fixed     | template                                              |
| Rules: rules from classes                  | any class                 | patterned | hook `shared_rules`, from `_get_agents_rules()`       |
| Rules: the repo's rules                    | repo                      | editable  | block `rules`                                         |

- **Three Editable blocks.** `intro` sits above Commands, `pointers` below bake's pointers, and `rules` under `## Rules`. The title `# AGENTS.md` is fixed text above `intro`, the way the title of `CODING_STANDARDS.md` is. On upgrade a block keeps its content, and the repo deletes its own title from the block that opens with one by hand once. The managed sync step `agents-md-intro` says so while `intro` or `pointers` opens with a title.
- **Four fixed sections.** Commands, Read before, Rules and Agent skills, each under a heading bake writes. `## Rules` is fixed text, and the `body` block of the first tickets was split into `pointers` (under Read before) and `rules` (under Rules); those two rows above replaced its row.
    - On upgrade the content of `body` moves to `pointers`, and a managed sync step tells the repo to move its rules under `## Rules` by hand once.
    - The repo adds no section of its own: the `steering` lint step fails on a `##` heading inside `pointers` or `rules`. A procedure, a layout or an architecture summary goes in a pointed doc, with one line in `pointers`. A `###` heading inside `rules` is allowed, to group many rules.
- **Section seams.** Read before, Rules and Agent skills each have one seam on `FactoryPart`: `_get_agents_pointers()`, `_get_agents_rules()` and `_get_agents_skills()`.
    - Each returns a dict from an id to one line, composed with `super()`. A class adds a line under a new id and drops an inherited one by removing its id, as with `_get_git_hooks()`.
    - Order in a section: under Read before and Rules, bake's fixed lines, then the seam's lines (parent first), then the repo's Editable block. In Agent skills the seam's lines sit above bake's fixed lines, where the ticket tracker wrote them before the seam.
    - Bake's fixed lines are not in a seam, so no class can drop them: the two pointers and the Domain docs, Debrief and Retro lines are the same in every Factory repo. Commands has no seam.
    - A seam line is checked like a line of the repo's blocks: a dead path in it fails `bake lint`, and it counts toward the budget. The dead-path check reads the pointers and rules seams; the skills lines sit beside the tracker's, whose `.scratch/` names a folder only the repo can gitignore, so no skills line is read.
    - `BaseFactory` ships no rule. The seams are for a slot variant, which adds the pointer to each doc it manages, and for a base class an organisation shares between its repos.
- **No `(editable)` comments.** The template leaves them out. A fixed heading follows every block, so bake reads the blocks without them, and where to edit is needed only by the task that edits the file, which reads `docs/agents/steering.md` first (principle 6). That file says to edit only the Editable blocks. The first line is the one every managed file gets, which points to `bake mc view <path>`.
- **Commands.** Three commands, the same in every repo because the base Space defines them:
    - Quick automated checks (before you commit): `bake lint`.
    - Automated checks (before you open a pull request): `bake lint --all-tiers`, then `bake test`.
    - One line pointing to `CONTRIBUTING.md` for the rest (`bake setup-dev`, `bake update`, `bake --help`).
    - The file never tells an agent to read `bake --help` for the daily commands: its output is longer than the whole budget.
    - A command only this repo has, such as how to run one test, is a line in the repo's Rules.
- **Bake's pointers.** `CODING_STANDARDS.md` before writing code or reviewing a diff, and `docs/agents/steering.md` before editing a Steering file.
- **Form of a pointer:** "Read `path` before case", one case per line. Not a topic label ("Architecture: `path`"), not "See `path`", not an "If you ..." opening.
- **Form of a rule:** one line, verb first, the wanted behaviour, with the exact command where one exists. No emphasis words.
- **Checks on the repo's lines.** Review judges the form. The `steering` lint step checks that each path exists.
- **Agent skills.** One line per skill fact, each pointer in the form above. The draft of the text is in the research note.
    - The heading is the convention of the setup skill in `mattpocock/skills`, which finds its block by this name. It means what the agent skills need to know about this repo: the part lists no skill.
- **No nested `AGENTS.md`.** A module's own rules go in its README, reached by a pointer. Harnesses load an `AGENTS.md` in a subfolder in different ways, and with the `.claude/CLAUDE.md` link Claude Code does not read one at all.
- **What the file does not hold:**
    - A layout, an architecture summary, or a stack list.
    - A procedure of more than one step: the file names the duty and points to the steps.
    - A rule a lint step enforces (principle 7).
    - Text for one harness, or one maintainer's preferences.

### `.claude/CLAUDE.md`

- **Why managed:** Claude Code reads this path, and it must be the same text as `AGENTS.md`.
- **What it is:** a relative link to `AGENTS.md`, not a managed file. The managed sync step `claude-md-link` makes it.
- **Guarded by:** the `claude-md-link` lint step.
- **TODO (2026-12-08): remove the link.** Claude Code 2.1.277 and later reads `AGENTS.md` itself when no `CLAUDE.md` exists, so the link only serves older versions. It stays for now. Remove it when those versions are no longer in use.

### `CODING_STANDARDS.md`

- **Why managed:** Implement and Automated review must read the same standards, and the comment and prose rules are the same in every Factory repo.
- **Audience:** humans and agents.
- **Load:** pointed, before writing code or reviewing a diff. Most repos with an agent file keep such rules in the pushed file, and the one source for a separate file reads it at review only. This design keeps both reads, because a rule first met at review costs a fix run, and the budget below limits what the read costs.
- **Budget:** 12,000 characters (`standards_char_limit`), bake's text included.

| Part                                                        | Owner         | Kind     | Filled by    |
| ----------------------------------------------------------- | ------------- | -------- | ------------ |
| Opening line: mechanical rules live in the automated checks | `BaseFactory` | fixed    | template     |
| The repo's judgement calls                                  | repo          | editable | block `body` |
| Comments                                                    | `BaseFactory` | fixed    | template     |
| Prose                                                       | `BaseFactory` | fixed    | template     |

**The title and the opening line are bake's.** They sit above the block. On upgrade a repo's `body` keeps its content, and the repo deletes its own title and opening line from the block by hand once. The managed sync step `coding-standards-title` says so while `body` opens with a title. A hand-written file taken over with `--force` loses only its title line, which bake already writes.

**What the repo's block holds.** Only judgement calls: a rule a reviewer has to weigh. Each rule is written as the rule, one line of reason, and a bad and good pair where one helps. The block does not hold:

- A rule with a fixed pattern (a banned name, a banned call, a file location): that is a lint step (principle 7).
- Anything a formatter fixes: that is tool config.
- How a part of the system behaves: that is `docs/reference/` or a module's README.
- A list of pointers to other docs: `AGENTS.md` and `CONTRIBUTING.md` hold those once.

**Comments.** Fixed lines only.

- The one-line line says a comment is one line, and only for a non-obvious why. It is text, not a lint step: a repo may keep a longer comment where it has a reason, such as a generated file.
- The review line tells a review to check every comment the diff adds against `docs/agents/pstack/comment-sicko.md` and to report each one that fails. The keep-list and the rules for removing the rest live in that file.
- The constraint-comment line says when a `do not remove` style comment may stay, and otherwise has the rule encoded as a type, check, test or lint step, with approval, before the comment goes.
- The `TODO`, `WAITING` and `SOMEDAY` lines keep those comments despite `comment-sicko.md` and fix the form of each marker, with any date as `YYYY-MM-DD`.

**Prose.** The same shape for docs, commit messages, PR bodies and tickets: one summary line (one name per thing, one idea per sentence, name the mechanism or the number) and a review line pointing at `docs/agents/pstack/unslop.md`. Prose is not code, but this is the file the Automated review reads against a diff, and one read holds every rule a review applies.

**How shared standards ship.** They are fixed text in `BaseFactory`, not a Factory slot and not a class a repo adds to its bases. The full rules ship as the two files above, each declared by `BaseFactory` as fixed text with no Editable block: a repo adds its own rules in its block of this file, and changes a fixed line through its bakebook class (principle 4). A slot takes exactly one variant, and standards add up: a repo may want the comment rules, the prose rules, or both. A class the repo must add is forgotten in the next new repo. Neither file has a budget: both are pointed.

**What is not shipped.**

- **House rules:** a ban on a character or a list of banned words is one maintainer's style, and published style guides allow what such rules ban. The repo writes them in its own block. bake ships no lint step for them either: a check of Markdown has to skip code blocks, inline code and quoted text, which is too much machinery for the gain.
- **Commented-out code:** the check is ruff's `ERA001`, so it belongs to the Python Space, not to the Factory, which does not know the stack. The Python Space ships no ruff config file: its `ruff-check` lint step passes `--extend-select` with the rules of the `ruff_extend_select` class attribute, `ERA001` by default, which a bakebook changes or empties.

### `CONTRIBUTING.md`

- **Why managed:** it is the shared ground for how work is done in the repo, and the home of every workflow fact both humans and agents need.
- **Audience:** humans and agents.
- **Load:** pointed.
- **Budget:** none. The file stays short because it routes: a procedure only a maintainer runs lives in `docs/reference/`, and this file links to it.

| Part                                                                                                                                              | Owner                       | Kind      | Filled by                                                                          |
| ------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------- | --------- | ---------------------------------------------------------------------------------- |
| Read first: pointers to `CODING_STANDARDS.md`, `docs/agents/steering.md`, `GLOSSARY-MAP.md` and `docs/adr/`                                       | `BaseFactory`               | fixed     | template                                                                           |
| Setup and checks: the three check commands of `AGENTS.md`, plus the global `bake` install line, `bake setup-dev`, `bake update` and `bake --help` | `BaseFactory`               | fixed     | template                                                                           |
| Workflow: the branch, check and release flow                                                                                                      | a class that knows the flow | patterned | hook `workflow`, from `_get_contributing_workflow()`, empty by default (see below) |
| Tickets: where work is tracked                                                                                                                    | ticket tracker              | patterned | hook `tickets`, from `_get_contributing_tickets()`                                 |
| More to read: architecture, tests, the maintainer procedures in `docs/reference/`                                                                 | repo                        | editable  | block `repo`                                                                       |

- **Workflow is an optional seam, not a slot.** `FactoryPart` declares `_get_contributing_workflow()` with an empty default, the way it declares the tracker seams. A slot is required and takes exactly one variant; this part is neither.
    - **Filled by `ZervFlowFactory`:** a class in `src/bakelib/factories/` that inherits `ZervFlowGitHubActionsSpace` and `FactoryPart`. A repo lists it in place of `ZervFlowGitHubActionsSpace`. The Space itself knows nothing of the Factory.
    - **Filled by another class or the repo:** a class for a different flow overrides the same seam, and so can the repo's own bakebook class (principle 4).
    - **Filled by nobody:** the file has no Workflow section. A repo that lists plain `ZervFlowGitHubActionsSpace` gets no section and no error.
    - **What the text holds:** only what the class derives from its settings, so it cannot go stale: the release branch (`release_branch`), the check jobs CI declares, and one line each for how a version and a release come about. The version line is written only when CI declares the `zerv-versioning` job, and the release line only when CD declares the `semantic-release` job. The wording is a draft.
    - **Not in this part:** the commit message convention and the merge method. They are not settings of the flow.
- **What the file does not hold:**
    - A release procedure, CI internals, or any step only a maintainer runs: `docs/reference/`.
    - Style and design rules: `CODING_STANDARDS.md`.
    - What a pull request is judged on: that is `CODING_STANDARDS.md` too.
    - Instructions for people who use the project, such as trying a pre-release: the docs site or the root `README.md`.
    - A procedure only agents follow: `docs/agents/`.

### `docs/agents/domain.md`

- **Why managed:** how to read the glossaries and ADRs is the same in every Factory repo.
- **Audience:** agents.
- **Load:** pointed.

| Part       | Owner         | Kind  | Filled by |
| ---------- | ------------- | ----- | --------- |
| Whole file | `BaseFactory` | fixed | template  |

### `docs/agents/pstack/comment-sicko.md`

- **Why managed:** the rules a review applies to each comment a diff adds are the same in every Factory repo, and one pointer in `CODING_STANDARDS.md` reaches them, so a review that reads that file applies them with no extra command.
- **Audience:** humans and agents.
- **Load:** pointed, from the Comments part of `CODING_STANDARDS.md`.
- **Source:** the pstack agent `comment-sicko`, as the `backnotprop/pstack` port has it (`skills/no-comments/references/comment-sicko.md`), MIT, Lauren Tan. The port adds the external-claim rule and `REVIEW` to Cursor's original (`cursor/plugins`, `pstack/agents/comment-sicko.md`). The file is copied as written, without the frontmatter, under `docs/agents/pstack/` with the licence.

| Part       | Owner         | Kind  | Filled by |
| ---------- | ------------- | ----- | --------- |
| Whole file | `BaseFactory` | fixed | template  |

### `docs/agents/pstack/unslop.md`

- **Why managed:** the rules a review applies to the prose a diff adds are the same in every Factory repo, and one pointer in `CODING_STANDARDS.md` reaches them.
- **Audience:** humans and agents.
- **Load:** pointed, from the Prose part of `CODING_STANDARDS.md`.
- **Source:** the pstack skill `unslop` (`cursor/plugins`, `pstack/skills/unslop/SKILL.md`), MIT, Lauren Tan. The file is copied as written, without the frontmatter, under `docs/agents/pstack/` with the licence. Each numbered rule is a `- 3\.` bullet, so a Markdown formatter cannot renumber it.

| Part       | Owner         | Kind  | Filled by |
| ---------- | ------------- | ----- | --------- |
| Whole file | `BaseFactory` | fixed | template  |

### `docs/agents/pstack/LICENSE.md`

- **Why managed:** the pstack licence is MIT, which requires its notice to travel with the two files copied from it.
- **Audience:** humans.
- **Load:** none: no Steering file points to it.
- **Source:** `cursor/plugins`, `pstack/LICENSE`, as written, with a `#` before its first line so it is a Markdown heading.

| Part       | Owner         | Kind  | Filled by |
| ---------- | ------------- | ----- | --------- |
| Whole file | `BaseFactory` | fixed | template  |

### `GLOSSARY-MAP.md`

- **Why managed:** when a Factory ships a Shared glossary, every repo lists it first, so new terms go to the repo's own glossary.
- **Audience:** humans and agents.
- **Load:** pointed.

| Part                      | Owner         | Kind      | Filled by                                                     |
| ------------------------- | ------------- | --------- | ------------------------------------------------------------- |
| The Shared glossary line  | `BaseFactory` | patterned | hook `shared`, only when `_get_glossary_topics()` returns any |
| The repo's own glossaries | repo          | editable  | block `repo`                                                  |

### `docs/reference/SHARED-GLOSSARY.md`

- **Why managed:** repos built from one Factory use the same words for the same things (`docs/adr/0023-shared-glossary-in-its-own-file.md`).
- **Audience:** humans and agents.
- **Load:** pointed, through `GLOSSARY-MAP.md`.

| Part       | Owner         | Kind      | Filled by                                                    |
| ---------- | ------------- | --------- | ------------------------------------------------------------ |
| The topics | `BaseFactory` | patterned | hook `topics`, from `_get_glossary_topics()` (`glossary.py`) |

A repo adds no term here. A child class may add a topic through the seam.

**Which terms ship.** None: `BaseFactory._get_glossary_topics()` returns no topic, so bake writes no Shared glossary and no map line for it. A glossary holds a product's domain terms, and bake's words (Managed file, Steering file, Debrief and the rest) are tooling: each is defined in the Steering file that uses it. The seam is for a Factory whose repos share real domain terms, such as a company Factory. bakelib keeps its own words as constants, `BAKEFILE_TOPIC` and `FACTORY_TERMS`, and bakefile's own `bakefile.py` ships them, because there bakefile is the product.

### `docs/agents/steering.md`

- **Why managed:** the rules for maintaining Steering files and the steps of a retro are the same in every Factory repo.
- **Audience:** agents.
- **Load:** pointed, before a retro or an edit to a Steering file.
- **Guarded by:** the `steering` lint step (the Steering map's rows).

| Part                                            | Owner          | Kind      | Filled by                                         |
| ----------------------------------------------- | -------------- | --------- | ------------------------------------------------- |
| Maintenance rules, with the prune rule          | `BaseFactory`  | fixed     | template                                          |
| Retro: the archive, read and watch steps        | ticket tracker | patterned | hook `retro_read`, from `_get_retro_read_steps()` |
| Retro: the route step                           | `BaseFactory`  | fixed     | template                                          |
| Retro: the prune step                           | `BaseFactory`  | fixed     | template                                          |
| Retro: the report step (sizes and state checks) | `BaseFactory`  | fixed     | template                                          |
| Retro: the close step                           | `BaseFactory`  | fixed     | template                                          |
| Which home for which content                    | `BaseFactory`  | fixed     | template                                          |
| Steering map: bake's rows                       | `BaseFactory`  | patterned | hook `rows`, from `BAKE_ROWS` (`steering.py`)     |
| Steering map: the tracker's rows                | ticket tracker | patterned | hook `rows`, from `_get_tracker_steering_rows()`  |
| Steering map: the repo's rows                   | repo           | editable  | block `repo`                                      |

### `docs/agents/debrief.md`

- **Why managed:** the debrief format and its labels are the same in every Factory repo, and the `steering` lint step checks each debrief against them.
- **Audience:** agents.
- **Load:** pointed, before an Implement, Automated review or review-fix run writes its debrief, and in the Read step of a retro.
- **Guarded by:** the `steering` lint step (the format of each debrief).

| Part              | Owner          | Kind      | Filled by                                               |
| ----------------- | -------------- | --------- | ------------------------------------------------------- |
| The format        | `BaseFactory`  | fixed     | template                                                |
| The labels        | `BaseFactory`  | patterned | hook `labels`, from `DEBRIEF_LABELS` (`steering.py`)    |
| Where debriefs go | ticket tracker | patterned | hook `debrief_location`, from `_get_debrief_location()` |

### `docs/adr/.gitkeep`

- **Why managed:** git keeps no empty folder, and `docs/adr/` can start empty, so bake puts it in git from the first sync. It carries a header because bake does not take over a file with no header (`docs/adr/0006-managed-files-and-bake-lock.md`).
- **Audience:** nobody reads it: it only puts the folder in git.
- **Load:** none.

| Part       | Owner         | Kind  | Filled by                           |
| ---------- | ------------- | ----- | ----------------------------------- |
| Whole file | `BaseFactory` | fixed | template `gitkeep`, the header only |

### `docs/reference/.gitkeep`

- **Why managed:** as for `docs/adr/.gitkeep`. `docs/agents/steering.md` routes maintainer procedures and how-it-works docs to `docs/reference/`, so the folder must exist before anything goes there. The template is the one `docs/adr/.gitkeep` uses.
- **Audience:** nobody reads it: it only puts the folder in git.
- **Load:** none.

| Part       | Owner         | Kind  | Filled by                           |
| ---------- | ------------- | ----- | ----------------------------------- |
| Whole file | `BaseFactory` | fixed | template `gitkeep`, the header only |

### Files the base Factory does not manage

All the content here is the repo's own, so bake writes none of it (principle 11). The path and the job are fixed.

| Path                       | Holds                                                                                                                                          | Does not hold                                                         | Audience                   |
| -------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------- | -------------------------- |
| `README.md` (root)         | What the project is, how to install it, first use                                                                                              | How to work in the repo (`CONTRIBUTING.md`), rules for agents         | people who use the project |
| `docs/adr/`                | Why one decision was made, with the options rejected                                                                                           | Rules to follow day to day, how the system works now                  | humans and agents          |
| `docs/reference/`          | Any internal doc: how the system is now (architecture, the repo's glossary), and procedures only a maintainer runs (a release, CI conventions) | Reasons (an ADR), steps every contributor follows (`CONTRIBUTING.md`) | humans and agents          |
| `src/<module>/README.md`   | How one module works, next to its code                                                                                                         | Anything that spans modules                                           | humans and agents          |
| `src/<module>/GLOSSARY.md` | The terms of one context, in a repo with several                                                                                               | Terms the whole repo shares, implementation detail                    | humans and agents          |

- The root `README.md` is not a Steering file: no agent file points to it. Its one overlap with `AGENTS.md` is the sentence saying what the repo is, which every run needs.
- Agents reach `docs/adr/` and the glossaries through `docs/agents/domain.md` and `GLOSSARY-MAP.md`. A module's `GLOSSARY.md` is listed in the Editable block of `GLOSSARY-MAP.md`.
- `CODE_OF_CONDUCT.md`, `SECURITY.md` and pull request templates are outside the Factory: no agent task reads them, and GitHub shows each one on its own.

### Which home for which content

- What the project is and how to use it: root `README.md`.
- A step every contributor follows, a command to run: `CONTRIBUTING.md`.
- A procedure only a maintainer runs (a release, CI conventions): `docs/reference/`, linked from `CONTRIBUTING.md`.
- A judgement call about how to write code, comments or prose: `CODING_STANDARDS.md`.
- A rule with no exceptions: a lint step, or a test when it is a fact about the code.
- What a word of the project's domain means: the repo's glossary, or a module's. A tooling or workflow word: the Steering file that uses it.
- Why a decision was made: an ADR in `docs/adr/`.
- How the system works now: `docs/reference/`, or a module's README.
- A procedure only agents follow: `docs/agents/`.
- What an agent must know on every run: `AGENTS.md`, as a fact or a pointer.
- Work in progress (specs, tickets, research): the ticket tracker. It is temporary, so nothing outside it links into it: a doc that needs a finding from it states the finding itself.

The Route step of the retro uses this list. The Steering map lists only Steering files, so a finding that belongs in an ADR or a reference doc has no row there to follow. A Factory repo does not have this file, so `docs/agents/steering.md` carries the list under the same heading, and the Route step names that heading. `test_design_doc.py` fails when the two lists differ. The ticket tracker of the last row is the slot variant described below.

## Ticket tracker slot: `LocalMarkdownTrackerFactory`

The one variant bakelib has. Tickets are markdown files committed in the repo.

### `docs/agents/issue-tracker.md`

- **Why managed:** every repo with this tracker shares one `.tracker/` layout, so skills and agents find specs and tickets in the same place.
- **Audience:** agents.
- **Load:** pointed.
- **Guarded by:** the `tracker-layout` lint step, which is the rule. The file's prose only helps an agent pass it the first time.

| Part                        | Owner                         | Kind      | Filled by                                       |
| --------------------------- | ----------------------------- | --------- | ----------------------------------------------- |
| Title and opening paragraph | `LocalMarkdownTrackerFactory` | patterned | hook `intro`, from `_get_issue_tracker_intro()` |
| Layout and conventions      | `LocalMarkdownTrackerFactory` | fixed     | template                                        |

### `docs/agents/triage-labels.md`

- **Why managed:** the triage skills expect one label for each role, the same in every repo with this tracker.
- **Audience:** agents.
- **Load:** pointed.

| Part       | Owner                         | Kind  | Filled by |
| ---------- | ----------------------------- | ----- | --------- |
| Whole file | `LocalMarkdownTrackerFactory` | fixed | template  |

### `.tracker/backlog/.gitkeep`

- **Why managed:** git keeps no empty folder, and the folder can start empty. The template is the one `docs/adr/.gitkeep` uses.
- **Audience:** nobody reads it: it only puts the folder in git.
- **Load:** none.

| Part       | Owner                         | Kind  | Filled by                           |
| ---------- | ----------------------------- | ----- | ----------------------------------- |
| Whole file | `LocalMarkdownTrackerFactory` | fixed | template `gitkeep`, the header only |

### `.tracker/active/.gitkeep`

- **Why managed:** as for `.tracker/backlog/.gitkeep`.
- **Audience:** nobody reads it: it only puts the folder in git.
- **Load:** none.

| Part       | Owner                         | Kind  | Filled by                           |
| ---------- | ----------------------------- | ----- | ----------------------------------- |
| Whole file | `LocalMarkdownTrackerFactory` | fixed | template `gitkeep`, the header only |

### `.tracker/archive/.gitkeep`

- **Why managed:** as for `.tracker/backlog/.gitkeep`.
- **Audience:** nobody reads it: it only puts the folder in git.
- **Load:** none.

| Part       | Owner                         | Kind  | Filled by                           |
| ---------- | ----------------------------- | ----- | ----------------------------------- |
| Whole file | `LocalMarkdownTrackerFactory` | fixed | template `gitkeep`, the header only |

### `.tracker/state/retro/.gitkeep`

- **Why managed:** as for `.tracker/backlog/.gitkeep`.
- **Audience:** nobody reads it: it only puts the folder in git.
- **Load:** none.

| Part       | Owner                         | Kind  | Filled by                           |
| ---------- | ----------------------------- | ----- | ----------------------------------- |
| Whole file | `LocalMarkdownTrackerFactory` | fixed | template `gitkeep`, the header only |

### What it fills in base files

| File                      | Part                                                                 |
| ------------------------- | -------------------------------------------------------------------- |
| `AGENTS.md`               | Agent skills: Issue tracker, Triage labels                           |
| `docs/agents/steering.md` | The archive, read and watch steps of a retro, the tracker's map rows |
| `docs/agents/debrief.md`  | Where debriefs go                                                    |
| `CONTRIBUTING.md`         | Tickets: where work is tracked                                       |

### Folders the tracker does not manage

bake writes no file here but the `.gitkeep`. The layout is fixed by `docs/agents/issue-tracker.md` and checked by the `tracker-layout` lint step.

| Path                    | Holds                                                                  |
| ----------------------- | ---------------------------------------------------------------------- |
| `.tracker/backlog/`     | Work that is not a spec yet                                            |
| `.tracker/active/`      | One folder per spec in progress: the spec, tickets, research, debriefs |
| `.tracker/archive/`     | Completed specs, moved there by a retro and deleted when it closes     |
| `.tracker/state/retro/` | Watches: findings a retro saw once, kept by its Watch step             |

Nothing here is lasting knowledge. A retro moves what should last to its home in "Which home for which content".

bake writes a `.gitkeep` in each of these four folders, as it does for `docs/adr/`.

## The retro

The retro is the one routine that changes Steering files, so it is where they are kept small. Its steps are bake's text in `docs/agents/steering.md`. Where debriefs are stored and read belongs to the ticket tracker variant.

What exists today: a run writes a debrief, each line with one of ten labels (`DEBRIEF_LABELS` in `steering.py`), and the retro routes each line to a fix through the Steering map. Every label reports friction a run felt. The retro also looks for three things no run can feel.

**Text nobody needs.** The prune step finds it, with evidence:

- A debrief gets a `Read` line listing the pointed files the run opened. It is not a label and routes nowhere. A pointed file no run read across a whole spec has a badly worded pointer or is not needed.
- The retro reads whole: `AGENTS.md` every time, every Steering file an approved edit touches, the docs of the code its spec changed (the module's README and the `docs/reference/` pages that name it), and the glossary entries and ADRs its spec touched, checked against the code by the `/domain-modeling` rules.
- It proposes cuts by the prune rule in the maintenance rules: stale, said elsewhere (the executable copy stays), found by reading the repo, followed by default, too vague to change behaviour, or in conflict with another line. A line that still matters but not on every run moves behind a pointer. It may propose a doubtful line without proof. The maintainer approves each cut, and the retro commit names each one.

**Work done by hand again and again.** A label, Repeated work: steps a run did by hand that a command could do. A run cannot know it repeats another run, so it reports the steps, and the retro sees them in several debriefs. The route is a bake command when the steps are always the same, then a skill when they need judgement, then a doc behind a pointer. A command comes first because it adds no text to a Steering file (principle 7).

**A rule that was written and still broken.** The retro never adds a second copy of a written rule. When a finding repeats one, the fix is a lint step or a reworded line.

**What the retro reports besides findings:**

- The size in characters of each file with a budget, before and after its edits, so a retro that only adds text shows in its own commit.
- Every Factory file the bakebook detaches.

**When bake's own text is wrong.** A run reports the line as Stale steering and does not need to know who wrote it. The retro cannot edit a Managed block, so the maintenance rules in `docs/agents/steering.md` give the fix, in this order:

1. Change it through the bakebook class, when a setting or a seam covers it.
2. Fix it in bakelib, by a patch or an issue.
3. To fix it now, detach the file, with a TODO comment beside the `.detach()` call that says what to fix in bakelib, and attach it again when the release is out.

Detaching is per file: bake stops updating every Managed block in it, not only the wrong one. So a detach is meant to be short, and the retro lists each one.

## Adding or changing a file

1. Write or change its entry here first, under the class that owns it: why managed, audience, load, budget, and one owner and kind for each part. A file with no shared text gets a row in the unmanaged table of its class.
2. Check it against the principles. The usual failures are a fact that already has a home, tracker text in `BaseFactory`, and a rule that should be a lint step.
3. Change the template and the seams. A patterned part gets a named Template hook and a seam on `FactoryPart` with an empty default.
4. Give the file a row in the Steering map (`BAKE_ROWS`, or the variant's rows).
5. Update the user guide, `docs/site/bakelib/factories.mdx`, with only what a bake user needs.
6. Run `tests/unit/bakelib/factories/test_design_doc.py`. It fails when the files, Editable blocks and Template hooks named in the parts tables here differ from the code, and skips a row or a file heading marked "(planned)". It also fails when the "Which home for which content" list here differs from the one in the `steering.md` template.
