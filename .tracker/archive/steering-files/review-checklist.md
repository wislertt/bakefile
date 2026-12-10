# Review checklist: steering-files

Branch `factory`, not pushed. Tickets 01 to 12 are merged at `ecdf58ef`; ticket 16 is resolved; tickets 13 to 15 and 17 to 20 are open. The spec work starts after `77b89e07`.

See one file's change with `git diff 77b89e07..HEAD -- <path>`.

Each "Decide" line is a place where the build differs from the spec or the design doc. Tick it once you accept it or have asked for a change.

## 1. Steering files in this repo

- [x] `AGENTS.md`
    - [x] Decide: bake's text grew from 1,090 to 1,180 characters. Story 15 says "no longer than today's".
    - [x] Decide: your editable part is 1,388 characters. The ticket said "about 1,300" (it was 2,096).
    - [x] Your pointers were reworded as cases ("Read X before Y"). Check none lost its meaning.
    - [x] The `bakebook2` procedure moved to `tests/README.md`.
    - [x] Decide: the Triage labels line no longer lists the five labels.
    - Decided in the grilling session (built by the tickets in section 10):
        - [x] `## Rules` becomes bake's fixed heading; `body` is split into `pointers` and `rules` (ticket 13).
        - [x] No `##` section of the repo's own; `###` allowed inside `rules` (ticket 13).
        - [x] One seam each for Read before, Rules and Agent skills; bake's fixed lines cannot be dropped; Commands has no seam (ticket 14).
        - [x] The `## Agent skills` heading keeps its name.
        - [x] No `(editable)` comments in `AGENTS.md`, with the first line every managed file gets (tickets 15 and 19, after the PoC in ticket 16).
    - Still to review, line by line (`AGENTS.md`, and its template `src/bakelib/factories/managed/agents.md`):
        - [x] The intro: the title and the one sentence on what bakefile is.
            - Change asked: the title becomes bake's fixed text (section 11, note 1).
        - [x] Commands: the three lines bake writes (quick check, slow check, the pointer to `CONTRIBUTING.md`).
            - Change asked: the two check lines are reworded (section 11, note 2).
        - [x] Read before: bake's two pointers (`CODING_STANDARDS.md`, `docs/agents/steering.md`).
        - [x] Read before: your eight pointers. Three got narrower than before:
            - Change asked: the eight pointers are sorted by path (section 11, note 3).
            - [x] `docs/reference/architecture.md` fires only "before changing" how bake finds, loads or runs a `bakefile.py`, not for reading or debugging the load flow.
            - [x] `src/bake/ui/README.md` fires "before printing with the `console` helpers", not before changing the helpers.
            - [x] The glossary and `docs/adr/` are reached in two hops, through `docs/agents/domain.md`.
        - [x] Your four rules under `## Working rules` (the heading becomes `## Rules` in ticket 13).
        - [x] Agent skills, the five lines: Issue tracker, Triage labels, Domain docs, Retro notes, Retro.
        - [x] The placeholder text a new repo gets in each Editable block (in the template).
- [x] `CODING_STANDARDS.md`
    - Reviewed. Changes asked: section 11, notes 4, 5 and 6.
    - [x] Decide: the title is now bake's fixed text, so the opening line can sit under it.
        - Change asked: the opening line names the full check command (section 11, note 4).
    - [x] Your "Reference" list became "House rules", with the dash rule added.
        - Change asked: "House rules" and the dash rule are deleted for now (section 11, note 4).
    - [x] Your tagline was removed. "The lint command runs `ruff` and `ty`." was kept.
        - Change asked: that line is deleted (section 11, note 4).
    - [x] The NumPy docstring line stays (ruff's convention setting cannot replace it; reason in ticket 11's Comments).
        - Decided: keep the line (section 11, note 4).
- [x] `CONTRIBUTING.md`
    - [x] The file is now managed (taken over). Check the "Read first", "Setup and checks", Workflow and Tickets text bake writes.
        - Change made: "Setup and checks" opens with a line on installing the `bake` CLI globally with uv or mise.
    - [x] Three of your lines that repeated bake's text were removed from your block.
    - [x] The Editable block was renamed from `body` to `repo`.
- [x] `docs/agents/steering.md`
    - [x] The retro steps: Archive, Read, Route, Prune, Report, Close.
    - [x] Decide: the "(planned)" report is fixed text in every repo. Story 54 says bakefile only.
    - [x] Decide: the content table is copied here ("Which home for which content"). A test fails if it differs from the design doc.
    - [x] The Repeated work label in Retro notes.
- [x] `docs/agents/domain.md` (two-line change)

## 2. Where your moved text landed

Check nothing was lost or reworded on the way.

- [x] `docs/reference/ci-caching.md` (CI caching, moved whole from `CONTRIBUTING.md`)
- [x] `docs/reference/releasing.md` (release material, moved whole)
- [x] `docs/site/getting-started/installation.mdx` ("Trying a beta or release candidate", both pre-release sections)
- [x] `tests/README.md`
    - [x] The `bakebook2` procedure from `AGENTS.md`.
    - [x] One sentence reworded to drop the path `.git/info/exclude` (the steering check reported it as dead inside a worktree).
    - [x] Known gap: the Test Utilities list names files `tests/utils/` does not hold.

## 3. The design doc

- [x] `src/bakelib/factories/README.md`
    - [x] Implementers edited it to match what they built. Read the whole diff: this file is the standard, so every changed sentence is a changed decision.
    - [x] The "830 against 946" line was dropped.
    - [x] The remaining "(planned)" marks are still true.

## 4. Templates (what every Factory repo gets)

The files in section 1 are these templates rendered for this repo. Read them for wording, since other repos get the same text.

- [x] `src/bakelib/factories/managed/agents.md`
- [x] `src/bakelib/factories/managed/coding-standards.md`
- [x] `src/bakelib/factories/managed/contributing.md`
- [x] `src/bakelib/factories/managed/steering.md`
- [x] `src/bakelib/factories/managed/domain.md`
- [x] `src/bakelib/factories/managed/gitkeep` (and `docs/adr/.gitkeep`, the three tracker `.gitkeep` files)

## 5. Public behaviour changes

- [x] Breaking: `pushed_line_limit` is removed. `pushed_char_limit = 6000` and `standards_char_limit = 12000` replace it. Check the two numbers.
- [x] Decide: the `Read` line stands outside the ten-line and 200-character limits, and a second `Read` line fails the check. The spec did not ask for either. (`src/bakelib/factories/steering_check.py`)
- [x] Decide: `_get_issue_tracker_skill()` and `_get_triage_labels_skill()` now return only the text after the bold label, so an existing override renders differently. (`src/bakelib/factories/tracker/local_markdown.py`)
- [x] New seams `_get_contributing_tickets()` and `_get_contributing_workflow()`. (`src/bakelib/factories/core.py`)
- [x] New `ZervFlowFactory`, and `MyBakebook` in `bakefile.py` now lists it. (`src/bakelib/factories/zerv_flow.py`)
- [x] Decide: ERA001 is a class setting, `PythonSpace.ruff_extend_select`, not ruff config as story 62 says. (`src/bakelib/spaces/python/space.py`)
- [x] `template_blocks` is now public and `.gitkeep` gets a `#` header. (`src/bakelib/managed_content/engine.py`)
- [x] Sync notes `agents-md-intro` and `coding-standards-title` tell an upgraded repo what to delete by hand.
- [x] Known quirk: `bake mc sync` stops with "expected '## Workflow'" when the class swap and a `CONTRIBUTING.md` block edit land together.

## 6. Site docs

- [x] `docs/site/bakelib/factories.mdx` (trimmed from 2,444 to 1,943 words, with the "what goes where" guide)
- [x] `docs/site/bakelib/managed-content.mdx`
- [x] `docs/site/bakelib/spaces.mdx`

## 7. Tests

A skim is enough: the suite passes (4,991 passed, 1 skipped, 3 xfailed).

- [x] `tests/unit/bakelib/factories/test_design_doc.py` and `tests/utils/design_doc.py` (the doc-versus-code test; check it compares what you want compared)
- [x] `tests/unit/bakelib/factories/test_factory.py`, `test_zerv_flow.py`, `test_slots.py`
- [x] The `*.expected` files under `tests/unit/bakelib/factories/managed/`

## 8. Process

- [x] Hook skipped: the first commits of tickets 02, 03, 07, 08 and 09 were made with `SKIP=lint`. Lint was rerun after every merge and passes now.
- [x] Read the Retro notes in `retro/` (one per ticket, plus the review fix).
- [x] Left as is: `**_: bool` (ruff ARG001 needs it).

## 9. Your steps, when you name them

- [x] Run the retro on this spec. The spec names it as the check of the retro steps. It archives this folder and updates the design doc's research links.
- [x] Squash merge `factory` to `main`, and push.

## 10. Agreed after the review started (not built yet)

The `AGENTS.md` design we agreed in the grilling session. The design doc holds it, marked "(planned)", and the spec has stories 70 to 80.

- [x] Read the planned bullets and rows under `AGENTS.md` in `src/bakelib/factories/README.md`.
- [x] Ticket 13: fixed `## Rules` heading, `pointers` and `rules` blocks, no `##` heading of the repo's own.
- [x] Ticket 14: one seam each for Read before, Rules and Agent skills (`_get_agents_pointers()`, `_get_agents_rules()`, `_get_agents_skills()`).
- [x] Ticket 16 (resolved): PoC of no `(editable)` comment in any managed file. Read its `## Answer`: the comments cannot go everywhere, because in workflow and config files a comment is the fixed line between two blocks.
- [x] Ticket 17: a template fails to load when only blank text separates two blocks or bakefile values.
- [x] Ticket 18: `bake mc blocks`, and an error for an edit outside a block that names the nearest blocks.
- [x] Ticket 19: one first line for every managed file, `managed by bakefile; run "bake mc blocks" to see what you may edit`.
- [x] Ticket 20: drop the `(editable)` comments that are only labels (the other four Steering markdown files; inline blocks and pins if a test passes).
- [x] Ticket 15: `AGENTS.md` without `(editable)` comments, with the first line of ticket 19.
- [x] Decided, nothing to build: the `## Agent skills` heading keeps its name.

## 11. Review notes (changes asked, not built yet)

Notes from the line-by-line review. They become tickets together, and are built in one run, once the review is done.

1. **`AGENTS.md`: the title `# AGENTS.md` becomes bake's fixed text.** It sits above the `intro` block, as the title of `CODING_STANDARDS.md` does. `intro` keeps only the one to three sentences on what the repo is, and its placeholder loses the `# Repo name` line.
    - A repo can no longer title the file after itself.
    - An upgraded repo deletes its own title from `intro` by hand once, and a sync note says so (as `coding-standards-title` does).
    - It changes story 1 of the spec, and the title row and the "Two Editable blocks" bullet under `AGENTS.md` in `src/bakelib/factories/README.md`.
    - It fits ticket 13, which already reshapes the blocks and has a manual upgrade step.
2. **Commands: the two check lines say when each runs, in the words of the `/software-factory` skill ("Automated checks").** The third line stays.

    ```markdown
    - Quick automated checks (pre-commit): `bake lint`.
    - Automated checks (before you call the work done): `bake lint --all-tiers`, then `bake test`.
    ```

    - `--all-tiers` replaces `--slow`: it runs every tier whatever the tiers are, and it is what CI runs (`.github/workflows/lint.yml`).
    - The same two lines change in the `CONTRIBUTING.md` template and in the design doc (`src/bakelib/factories/README.md`, under `AGENTS.md`).
    - This repo's own rule "the developer runs `bake test` before committing" is reworded or removed, since the agent now runs the tests before it calls the work done.
    - To check when built: whether a Factory repo can be without the `lint` pre-commit hook, which would make "(pre-commit)" false there.

3. **Read before: this repo's eight pointers are sorted by path.** A one-time edit by hand of the block in `AGENTS.md`, for this repo only: no lint rule and no change to the template.
    - By path, not by line text: the templates line starts with `Read "Rules for templates" in`.
    - The order: `docs/reference/architecture.md`, `docs/reference/ci-caching.md`, `docs/site/bakelib/managed-content.mdx`, `src/bake/bakebook/README.md`, `src/bake/ui/README.md`, `src/bake/ui/logger/README.md`, `src/bakelib/factories/README.md`, `tests/README.md`.

4. **`CODING_STANDARDS.md`: the opening line names the full check command, and this repo's block is cut to the seam rule.** The Comments and Prose sections are note 5, and the Steering files section is note 6.
    - Bake's fixed opening line, for every Factory repo: ``Mechanical rules live in the automated checks (`bake lint --all-tiers`). This file holds the judgement calls.``
    - This repo's `body` block, part by part:

        | Part                                    | What happens                                                                                                                                                                                                                           |
        | --------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
        | "The lint command runs `ruff` and `ty`" | Deleted.                                                                                                                                                                                                                               |
        | Naming (`bakebook`)                     | Deleted: every file already uses the name.                                                                                                                                                                                             |
        | Types (`Field()` in `Annotated`)        | Deleted: ruff has no rule for it, and `src/bake/utils/settings.py` does not follow it as written.                                                                                                                                      |
        | Docstrings (NumPy format)               | Open. ruff cannot replace the line: with `convention = "numpy"` and `D1` ignored, Google `Args:` and Sphinx fields still pass (ticket 11's Comments). Either the line stays, or it is deleted because agents write no docstrings here. |
        | Spaces: the seam rule                   | Cut to its first two sentences plus "new and changed Spaces are reviewed against this rule". The table and the two bullets go.                                                                                                         |
        | Environment variables                   | Deleted: `settings.py` shows the naming, and `_prepare_subprocess_env` already has comments for the stripping and for `_BAKE_NESTED`.                                                                                                  |
        | Testing (`mock_ctx`)                    | Moved to `tests/README.md`, without the code example. Its line that says "`CODING_STANDARDS.md` says to read the dry-run output" is reworded.                                                                                          |
        | Lint checks                             | Deleted: it is "do not duplicate code" for one module.                                                                                                                                                                                 |
        | House rules (dashes)                    | Deleted for now.                                                                                                                                                                                                                       |

    - To check when built: whether principle 4 of `src/bakelib/factories/README.md` ("the seam rule in `CODING_STANDARDS.md`") still reads right.

5. **`CODING_STANDARDS.md`: every review checks the comments and the prose a diff adds, against rules that ship with the repo.** The goal: a `/code-review` run, which reads `CODING_STANDARDS.md`, applies the rules of the pstack skills `no-comments` and `unslop` with no extra command.
    - Two new managed docs, the same in every Factory repo, written in bake's own words with the two skills named as the source in the design doc:
        - `docs/agents/comments.md`: the keep-list and the kill rules of `no-comments` (`references/comment-sicko.md`). Left out: the persona voice, the `MUST KILL` flags, the TypeScript suppression lines, and the skill's own steps (spawn a subagent, `/architect`, `/why`).
        - `docs/agents/prose.md`: the numbered rules of `unslop`, less rule 13 (dashes, and parentheses in their place).
    - The two sections of `CODING_STANDARDS.md` become a short summary and a pointer. A draft:

        ```markdown
        ## Comments

        - A comment is one line and says why, not what. When unsure, leave it out.
        - A review checks every comment the diff adds against `docs/agents/comments.md` and reports each one that fails.

        ## Prose

        - One name per thing. One idea per sentence. Name the mechanism or the number.
        - A review checks the prose the diff adds (docs, commit messages, PR bodies, tickets) against `docs/agents/prose.md` and reports each line that fails.
        ```

    - A new lint step fails on a comment longer than one line (two comment lines in a row), with an error that states the rule. It is the only part that fails a run: the rest is a reviewer's judgement.
    - The review reports and does not delete: the review-fix run removes what it reports.
    - Each new file needs its Factory entry, and its rows in `src/bakelib/factories/README.md` and `docs/agents/steering.md`.
    - To check when built: the licence of `no-comments` (`unslop` is MIT, Lauren Tan), and what the one-line lint step reports on the existing code.
    - Open for later: whether the two skills themselves could ship with a repo, so a rule has one source.
6. **`CODING_STANDARDS.md`: the Steering files section is removed.** It is a routing line, not a coding standard. Bake's pointer in `AGENTS.md` (Read before) is widened to cover the review: "Read `docs/agents/steering.md` before editing a Steering file or reviewing a diff to one."
    - `CODING_STANDARDS.md` then ends after Prose.
    - It changes the part table under `CODING_STANDARDS.md` and the "Bake's pointers" bullet under `AGENTS.md` in `src/bakelib/factories/README.md`.
    - To check when built: whether a review subagent gets `AGENTS.md` in its context on its own. If it does not, the line goes under Read first in `CONTRIBUTING.md`, which `/code-review` always reads.
7. **`docs/agents/steering.md`: split out the Debrief, and rename Retro notes to Debrief.** Built and committed (`86796a8c`); the drafts are deleted.
    - `docs/agents/debrief.md` (new managed file): the format, the labels as a list, and the location hook. Every Implement, Automated review and review-fix run reads it, so it stays small.
    - `docs/agents/steering.md` keeps the Maintenance rules, the retro steps, "Which home" (now a list) and the Steering map. Only an edit to a Steering file or a retro reads it.
    - Cuts in `steering.md`: the "Read this file before…" sentence, the `AGENTS.md` holds pointers rule, the mechanical-rule line, the list of `AGENTS.md` editable blocks, the `writing-for-agents` line, the restore sentence in Close, and the "(planned)" report item (bakefile only; the design doc's own opening line already says to remove the mark when its code lands).
    - Prune: one rule in the Maintenance rules holds the cut tests (stale, said elsewhere with the executable copy kept, found by reading the repo, followed by default, too vague, in conflict, or move behind a pointer). The retro's Prune step points to it, and also reads the glossary entries and ADRs the spec touched, checked against the code by the `/domain-modeling` rules. Source: Matt's pruning lessons (crash course 05-steering 09 to 11, cohort 02-domain-language 07 to 10, 06-feedback-loops 02).
    - Rename: "Retro notes" becomes "Debrief" (glossary _Avoid_: retro notes, session log, learnings), and the `retro/` folder of a spec becomes `debriefs/`. The `AGENTS.md` line becomes "**Debrief**: write one after every … run … Read `docs/agents/debrief.md` before writing it." No migration: only `.tracker/active/steering-files/retro/` exists, and the Factory has not shipped.
    - Bug fix: the template numbers the retro steps from `3.`, assuming the `retro_read` hook gives exactly two (`steering.md@BaseFactory.expected` starts at `3.`). Decided: option A, the steps become bullets named in bold (`- **Route**: …`), in the template and in the hook text, so no step count is assumed.
    - No default for a repo with no tracker: the ticket tracker slot is required (`_check_slots`), so only the `BaseFactory` snapshot renders without one.
    - Two-column tables become lists (labels, "Which home"); the Steering map stays a table.
    - It changes: `render_retro_labels()`, the `_get_retro_notes_*` seams and `retro-notes-location.md`, `tracker/layout.py` (`retro` folder checks), the steering check, the Shared glossary, the Factory file list and design doc tables, the Steering map rows, tests and snapshots.
    - Open: Matt deletes a superseded ADR, while `/domain-modeling`'s `ADR-FORMAT.md` keeps it with a `superseded by` status.
