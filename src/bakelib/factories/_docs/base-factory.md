# Base Factory (`BaseFactory`)

Part of the Factory design, whose `src/bakelib/factories/README.md` holds the principles cited by number: the files `BaseFactory` manages and the ones it leaves to the repo.

What every Factory repo has, whichever variants it uses.

## `AGENTS.md`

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
    - Automated checks (before you open a pull request): `bake test`. A new worktree needs `bake setup-dev` first. Leave `bake lint --all-tiers` to the pull request's CI. Run it locally only to reproduce a CI failure or when CI does not run it.
    - One line pointing to `CONTRIBUTING.md` for the rest (the options of `bake setup-dev`, `bake update`, `bake --help`).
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

## `.claude/CLAUDE.md`

- **Why managed:** Claude Code reads this path, and it must be the same text as `AGENTS.md`.
- **What it is:** a relative link to `AGENTS.md`, not a managed file. The managed sync step `claude-md-link` makes it.
- **Guarded by:** the `claude-md-link` lint step.
- **TODO (2026-12-08): remove the link.** Claude Code 2.1.277 and later reads `AGENTS.md` itself when no `CLAUDE.md` exists, so the link only serves older versions. It stays for now. Remove it when those versions are no longer in use.

## `CODING_STANDARDS.md`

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

**How shared standards ship.** They are fixed text in `BaseFactory`, not a Factory slot and not a class a repo adds to its bases. The full rules ship as the two files above, each declared by `BaseFactory` as fixed text with no Editable block: a repo adds its own rules in its block of `CODING_STANDARDS.md`, and changes a fixed line through its bakebook class (principle 4). A slot takes exactly one variant, and standards add up: a repo may want the comment rules, the prose rules, or both. A class the repo must add is forgotten in the next new repo. Neither file has a budget: both are pointed.

**What is not shipped.**

- **House rules:** a ban on a character or a list of banned words is one maintainer's style, and published style guides allow what such rules ban. The repo writes them in its own block. bake ships no lint step for them either: a check of Markdown has to skip code blocks, inline code and quoted text, which is too much machinery for the gain.
- **Commented-out code:** the check is ruff's `ERA001`, so it belongs to the Python Space, not to the Factory, which does not know the stack. The Python Space ships no ruff config file: its `ruff-check` lint step passes `--extend-select` with the rules of the `ruff_extend_select` class attribute, `ERA001` by default, which a bakebook changes or empties.

## `CONTRIBUTING.md`

- **Why managed:** it is the shared ground for how work is done in the repo, and the home of every workflow fact both humans and agents need.
- **Audience:** humans and agents.
- **Load:** pointed.
- **Budget:** none. The file stays short because it routes: a procedure only a maintainer runs lives in `docs/reference/`, and this file links to it.

| Part                                                                                                                                                            | Owner                       | Kind      | Filled by                                                                          |
| --------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------- | --------- | ---------------------------------------------------------------------------------- |
| Introduction: an opening for contributors, above Read first                                                                                                     | repo                        | editable  | block `intro`, empty by default                                                    |
| Read first: pointers to `CODING_STANDARDS.md`, `docs/agents/steering.md`, the two review checklists in `docs/agents/pstack/`, `GLOSSARY-MAP.md` and `docs/adr/` | `BaseFactory`               | fixed     | template                                                                           |
| Setup and checks: the three check commands of `AGENTS.md`, plus the global `bake` install line, `bake setup-dev`, `bake update` and `bake --help`               | `BaseFactory`               | fixed     | template                                                                           |
| Setup and checks: more commands to run before a pull request                                                                                                    | any class                   | patterned | hook `pre_pr_commands`, from `_get_pre_pr_commands()`, empty by default            |
| Workflow: the branch, check and release flow                                                                                                                    | a class that knows the flow | patterned | hook `workflow`, from `_get_contributing_workflow()`, empty by default (see below) |
| Tickets: where work is tracked                                                                                                                                  | ticket tracker              | patterned | hook `tickets`, from `_get_contributing_tickets()`                                 |
| More to read: architecture, tests, the maintainer procedures in `docs/reference/`                                                                               | repo                        | editable  | block `repo`                                                                       |

- **The review checklists are always there.** `BaseFactory` manages both files beside this one, so the Read first line never points at a missing file.
- **Extra commands before a pull request** are one line per name, so a child class can drop a parent's. They show here only. `AGENTS.md` keeps its three fixed check lines (Commands has no seam) and points here for the rest.
- **Workflow is an optional seam, not a slot.** `FactoryPart` declares `_get_contributing_workflow()` with an empty default, the way it declares the tracker seams. A slot is required and takes exactly one variant; this part is neither.
    - **Filled by `ZervFlowFactory`:** a class in `src/bakelib/factories/` that inherits `ZervFlowGitHubActionsSpace` and `FactoryPart`. A repo lists it in place of `ZervFlowGitHubActionsSpace`. The Space itself knows nothing of the Factory.
    - **Filled by another class or the repo:** a class for a different flow overrides the same seam, and so can the repo's own bakebook class (principle 4).
    - **Filled by nobody:** the file has no Workflow section. A repo that lists plain `ZervFlowGitHubActionsSpace` gets no section and no error.
    - **What the text holds:** only what the class derives from its settings, so it cannot go stale. That is the release branch (`release_branch`), the check jobs CI declares and `semantic-pull-request` while the repo keeps its workflow file, one line each for how a version and a release come about, and one on the jobs a fork's pull request skips. The version line is written only when CI declares the `zerv-versioning` job, the release line only when CD declares the `semantic-release` job, and the fork line only when CI declares `tag-pre-release`, which carries the own-repo gate. The wording is a draft. A check job written by hand in the `checks` block of `ci.yml` is not listed, because counting it would make this file depend on the text of another one. A repo declares the job in `_get_zerv_flow_jobs()` instead, which writes it to `ci.yml` and to this line.
    - **The checks line is `BaseFactory`'s:** the text only marks its place with the hook `pull_request_checks`, and a class names its checks in `_get_pull_request_checks(managed_paths)`. `BaseFactory` calls it once every class has given its files, since only then does it show whether the repo dropped a check's workflow.
    - **Not in this part:** the commit message convention and the merge method. They are not settings of the flow.
- **What the file does not hold:**
    - A release procedure, CI internals, or any step only a maintainer runs: `docs/reference/`.
    - Style and design rules: `CODING_STANDARDS.md`.
    - What a pull request is judged on: that is `CODING_STANDARDS.md` too.
    - Instructions for people who use the project, such as trying a pre-release: the docs site or the root `README.md`.
    - A procedure only agents follow: `docs/agents/`.

## `docs/agents/domain.md`

- **Why managed:** how to read the glossaries and ADRs is the same in every Factory repo.
- **Audience:** agents.
- **Load:** pointed.

| Part       | Owner         | Kind  | Filled by |
| ---------- | ------------- | ----- | --------- |
| Whole file | `BaseFactory` | fixed | template  |

## `docs/agents/pstack/comment-sicko.md`

- **Why managed:** the rules a review applies to each comment a diff adds are the same in every Factory repo, and one pointer in `CODING_STANDARDS.md` reaches them, so a review that reads that file applies them with no extra command.
- **Audience:** humans and agents.
- **Load:** pointed, from the Comments part of `CODING_STANDARDS.md`.
- **Source:** the pstack agent `comment-sicko`, as the `backnotprop/pstack` port has it (`skills/no-comments/references/comment-sicko.md`), MIT, Lauren Tan. The port adds the external-claim rule and `REVIEW` to Cursor's original (`cursor/plugins`, `pstack/agents/comment-sicko.md`). The file is copied as written, without the frontmatter, under `docs/agents/pstack/` with the licence.

| Part       | Owner         | Kind  | Filled by |
| ---------- | ------------- | ----- | --------- |
| Whole file | `BaseFactory` | fixed | template  |

## `docs/agents/pstack/unslop.md`

- **Why managed:** the rules a review applies to the prose a diff adds are the same in every Factory repo, and one pointer in `CODING_STANDARDS.md` reaches them.
- **Audience:** humans and agents.
- **Load:** pointed, from the Prose part of `CODING_STANDARDS.md`.
- **Source:** the pstack skill `unslop` (`cursor/plugins`, `pstack/skills/unslop/SKILL.md`), MIT, Lauren Tan. The file is copied as written, without the frontmatter, under `docs/agents/pstack/` with the licence. Each numbered rule is a `- 3\.` bullet, so a Markdown formatter cannot renumber it.

| Part       | Owner         | Kind  | Filled by |
| ---------- | ------------- | ----- | --------- |
| Whole file | `BaseFactory` | fixed | template  |

## `docs/agents/pstack/LICENSE.md`

- **Why managed:** the pstack licence is MIT, which requires its notice to travel with the two files copied from it.
- **Audience:** humans.
- **Load:** none: no Steering file points to it.
- **Source:** `cursor/plugins`, `pstack/LICENSE`, as written, with a `#` before its first line so it is a Markdown heading.

| Part       | Owner         | Kind  | Filled by |
| ---------- | ------------- | ----- | --------- |
| Whole file | `BaseFactory` | fixed | template  |

## `GLOSSARY-MAP.md`

- **Why managed:** when a Factory ships a Shared glossary, every repo lists it first, so new terms go to the repo's own glossary.
- **Audience:** humans and agents.
- **Load:** pointed.

| Part                      | Owner         | Kind      | Filled by                                                     |
| ------------------------- | ------------- | --------- | ------------------------------------------------------------- |
| The Shared glossary line  | `BaseFactory` | patterned | hook `shared`, only when `_get_glossary_topics()` returns any |
| The repo's own glossaries | repo          | editable  | block `repo`                                                  |

## `docs/reference/SHARED-GLOSSARY.md`

- **Why managed:** repos built from one Factory use the same words for the same things (`docs/adr/0023-shared-glossary-in-its-own-file.md`).
- **Audience:** humans and agents.
- **Load:** pointed, through `GLOSSARY-MAP.md`.

| Part       | Owner         | Kind      | Filled by                                                    |
| ---------- | ------------- | --------- | ------------------------------------------------------------ |
| The topics | `BaseFactory` | patterned | hook `topics`, from `_get_glossary_topics()` (`glossary.py`) |

A repo adds no term here. A child class may add a topic through the seam.

**Which terms ship.** None: `BaseFactory._get_glossary_topics()` returns no topic, so bake writes no Shared glossary and no map line for it. A glossary holds a product's domain terms, and bake's words (Managed file, Steering file, Debrief and the rest) are tooling: each is defined in the Steering file that uses it. The seam is for a Factory whose repos share real domain terms, such as a company Factory. bakelib keeps its own words as constants, `BAKEFILE_TOPIC` and `FACTORY_TERMS`, and bakefile's own `bakefile.py` ships them, because there bakefile is the product.

## `docs/agents/steering.md`

- **Why managed:** the rules for maintaining Steering files and the steps of a retro are the same in every Factory repo.
- **Audience:** agents.
- **Load:** pointed, before a retro or an edit to a Steering file.
- **Guarded by:** the `steering` lint step (the Steering map's rows).

| Part                                            | Owner                     | Kind      | Filled by                                           |
| ----------------------------------------------- | ------------------------- | --------- | --------------------------------------------------- |
| Maintenance rules, with the prune rule          | `BaseFactory`             | fixed     | template                                            |
| Retro: the Last retro to Speed steps            | ticket tracker            | patterned | hook `retro_read`, from `_get_retro_read_steps()`   |
| Retro: the route step                           | `BaseFactory`             | fixed     | template                                            |
| Retro: the prune step                           | `BaseFactory`             | fixed     | template                                            |
| Retro: the report step (sizes and state checks) | `BaseFactory`             | fixed     | template                                            |
| Retro: the close step                           | `BaseFactory`             | fixed     | template                                            |
| Which home for which content                    | `BaseFactory`             | fixed     | template                                            |
| Retro: prune steps from classes                 | any class                 | patterned | hook `retro_prune`, from `_get_retro_prune_steps()` |
| Docs beside the code: the README of an area     | `BaseFactory`             | fixed     | template                                            |
| Which home: lines from classes                  | any class                 | patterned | hook `homes`, from `_get_content_homes()`           |
| Steering map: bake's rows                       | `BaseFactory`             | patterned | hook `rows`, from `BAKE_ROWS` (`steering.py`)       |
| Steering map: rows from classes                 | ticket tracker, any class | patterned | hook `rows`, from `_get_steering_rows()`            |
| Steering map: the repo's rows                   | repo                      | editable  | block `repo`                                        |

## `docs/agents/debrief.md`

- **Why managed:** the debrief format and its labels are the same in every Factory repo, and the `steering` lint step checks each debrief against them.
- **Audience:** agents.
- **Load:** pointed, before an Implement, Automated review or review-fix run, or a follow-up session, writes its debrief, before a worker ends its report, and in the Read step of a retro.
- **Guarded by:** the `steering` lint step (the format of each debrief).

| Part              | Owner          | Kind      | Filled by                                                                        |
| ----------------- | -------------- | --------- | -------------------------------------------------------------------------------- |
| The format        | `BaseFactory`  | fixed     | template                                                                         |
| The labels        | `BaseFactory`  | patterned | hook `labels`, from `DEBRIEF_LABELS` (`steering.py`) and `_get_debrief_labels()` |
| Where debriefs go | ticket tracker | patterned | hook `debrief_location`, from `_get_debrief_location()`                          |

## `docs/adr/.gitkeep`

- **Why managed:** git keeps no empty folder, and `docs/adr/` can start empty, so bake puts it in git from the first sync. It carries a header because bake does not take over a file with no header (`docs/adr/0006-managed-files-and-bake-lock.md`).
- **Audience:** nobody reads it: it only puts the folder in git.
- **Load:** none.

| Part       | Owner         | Kind  | Filled by                           |
| ---------- | ------------- | ----- | ----------------------------------- |
| Whole file | `BaseFactory` | fixed | template `gitkeep`, the header only |

## `docs/reference/.gitkeep`

- **Why managed:** as for `docs/adr/.gitkeep`. `docs/agents/steering.md` routes maintainer procedures and how-it-works docs to `docs/reference/`, so the folder must exist before anything goes there. The template is the one `docs/adr/.gitkeep` uses.
- **Audience:** nobody reads it: it only puts the folder in git.
- **Load:** none.

| Part       | Owner         | Kind  | Filled by                           |
| ---------- | ------------- | ----- | ----------------------------------- |
| Whole file | `BaseFactory` | fixed | template `gitkeep`, the header only |

## Files the base Factory does not manage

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

## Which home for which content

- What the project is and how to use it: root `README.md`.
- A step every contributor follows, a command to run: `CONTRIBUTING.md`.
- A procedure only a maintainer runs (a release, CI conventions): `docs/reference/`, linked from `CONTRIBUTING.md`.
- A judgement call about how to write code, comments or prose: `CODING_STANDARDS.md`.
- A rule with no exceptions: a lint step, or a test when it is a fact about the code.
- What a word of the project's domain means: the repo's glossary, or a module's. A tooling or workflow word: the Steering file that uses it.
- Why a decision was made: an ADR in `docs/adr/`.
- A doc for internal contributors, such as how the system works now: `docs/reference/`, or a module's README.
- A procedure only agents follow: `docs/agents/`.
- What an agent must know on every run: `AGENTS.md`, as a fact or a pointer.
- Work in progress (specs, tickets, research): the ticket tracker. It is temporary, so nothing outside it links into it: a doc that needs a finding from it states the finding itself.

The Route step of the retro uses this list. The Steering map lists only Steering files, so a finding that belongs in an ADR or a reference doc has no row there to follow. A Factory repo does not have the Factory design, so `docs/agents/steering.md` carries the list under the same heading, and the Route step names that heading. A class adds a home after the last item, through `_get_content_homes()`. `test_design_doc.py` fails when the two lists differ. The ticket tracker of the last row is the slot variant described in `src/bakelib/factories/_docs/tracker-factory.md`.
