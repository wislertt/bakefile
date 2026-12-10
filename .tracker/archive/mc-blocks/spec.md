# mc-blocks: a drawn view of a managed file, and no `(editable)` comments

Status: ready-for-agent

Decisions: grilling on 2026-12-09. This spec adds to the four commits already on branch `mc-blocks` (the blank-text rule between two captures, `bake mc blocks`, the new first line, and the removal of the `(editable)` comments that were only labels). All of it ships in one release.

Integration branch: `mc-blocks`, branched from `main`.

Prototype: branch `prototype/mc-blocks` (worktree `mc-blocks-prototype`), cut from `mc-blocks`. It holds the drawn view in three styles and is the place for the PoC of ticket 01.

## Problem Statement

A maintainer whose repo has Managed files wants to know which lines they may edit. Today two things answer that, and neither does it well:

- **`bake mc blocks <path>` prints a list.** It names each Editable block with its line numbers (`lines 6-9 (events)`). The maintainer must open the file next to the terminal and match numbers to lines. The first line of every Managed file sends them to this command, so it is the first thing a newcomer sees.
- **Some `(editable)` comments are still in the files.** 46 remain in what bake writes: 44 in shipped Templates, one per generated git hook, and one per zerv section. They are fixed text that only exists because the engine cannot tell two touching captures apart, or because a formatter changes the layout without them. A maintainer reads a comment above some blocks and none above others, and cannot tell why.

The maintainer also gets no hint from the engine when they write their own Template with two touching captures: the error says what is wrong, not what to do.

## Solution

- **The drawn view.** `bake mc blocks <path>` prints the whole file with line numbers. A legend line at the top explains the marks. Each Editable block on its own lines sits between `┌ <name>` and `└`, with a `│` gutter on its lines. An inline Editable block has `[ ]` around its text and `← <name>` at the end of the line. An empty block shows as `┌ <name> (empty, add lines here)` and `└`. On a terminal the marks are green and the fixed text is dim; piped output is plain text.
- **No `(editable)` comment in anything bake ships.** Shipped Templates and the text bake generates for git hooks and zerv sections carry none. Blocks that touched are merged or moved so that fixed text separates every pair of captures. A Template author may still write such a comment in their own Template.
- **A better engine error.** The error for two touching captures suggests combining them into one block or adding a fixed line between them.
- **A hard cut off.** There is no Migration and no code that reads the old layout. The upgrade note says what a maintainer does once.

## User Stories

### The drawn view

1. As a maintainer, I want `bake mc blocks <path>` to print the file itself, so that I see where I may edit without opening the file beside the terminal.
2. As a maintainer, I want every line of the file shown, so that the view is a complete picture and not an extract.
3. As a maintainer, I want the line numbers in the view to match the file on disk, so that I can jump to the same line in my editor.
4. As a newcomer sent here by the first line of a Managed file, I want a legend line at the top, so that I understand the marks with no other context.
5. As a newcomer, I want the legend to say how many parts I may edit, so that I know what to look for in a long file.
6. As a newcomer, I want the legend to say that bake restores every other line, so that I know what happens if I edit outside a block.
7. As a maintainer, I want an Editable block on its own lines to sit between `┌ <name>` and `└` with a `│` gutter, so that its start and end are unmistakable.
8. As a maintainer, I want the gutter and the two rules drawn with the same line weight, so that they read as one frame.
9. As a maintainer, I want an inline Editable block shown with `[ ]` around the editable text, so that I see which part of the line is mine.
10. As a maintainer, I want the name of an inline block after `←` at the end of its line, so that a file with many pins does not grow by two lines per pin.
11. As a maintainer, I want every block name inside `< >`, on its own lines and inline alike, so that a name never reads as file content.
12. As a maintainer, I want an empty Editable block shown with "(empty, add lines here)", so that I can find a block that has no lines yet.
13. As a maintainer, I want the names in the view to be the names in the Drift error and in `bake.lock`, so that I can find the block an error names.
14. As a maintainer on a terminal, I want the marks in green and the fixed text dim, so that the editable parts stand out.
15. As a maintainer who pipes the output or reads it in CI logs, I want plain text with no colour codes, so that the output stays readable.
16. As a maintainer whose file has Drift, I want the view to draw the file as bake last wrote it, under a warning that names the first line out of place, so that I still see where the blocks are.
17. As a maintainer, I want `bake mc blocks` with no path to keep listing every Managed file with its number of blocks, so that I know which path to pass.
18. As a maintainer, I want the Drift error of `bake lint` and `bake mc sync` to stay a few text lines naming the nearest blocks, so that CI logs stay short, and to point me to `bake mc blocks <path>` for the picture.
19. As a maintainer, I want one way to see a file's blocks, so that I do not choose between a view and a list.

### No `(editable)` comments

20. As a maintainer, I want no `(editable)` comment in any Managed file bake ships, so that the files hold only content and one consistent pointer on the first line.
21. As a maintainer, I want the generated git hooks and zerv sections to carry no `(editable)` comment either, so that the rule has no exceptions.
22. As a maintainer of a workflow, I want one Editable block named `workflow_keys` at the top of each of the seven workflows, so that the triggers, `permissions:` and `concurrency:` are edited in one place with one name everywhere.
23. As a maintainer of a workflow, I want my own jobs to go in a block at the top of `jobs:` (and at the top of each section in ci and cd), so that the block has fixed text on both sides with no comment.
24. As a maintainer of the security workflow, I want to edit the trivy-action inputs under a fixed `with:` line, so that the block needs no comment above it.
25. As a maintainer, I want the `.gitignore` and the last block of `.pre-commit-config.yaml` to keep one plain comment line, so that the files still work where a merge is impossible.
26. As a maintainer, I want `oxfmt.config.ts` to pass oxfmt after every sync with no `(editable)` comment, so that `bake lint` stays green.
27. As a maintainer, I want every shipped workflow to pass jactionlint after the change, so that the new layout is valid.

### Template authors

28. As a Template author, I want the error for two touching captures to suggest combining them into one block or adding a fixed line, so that I know how to fix my Template.
29. As a Template author, I want to stay free to write my own comment above a block, so that the engine does not dictate my Template's text.
30. As a Template author of a company Space, I want the Template hooks of the shipped Templates to keep working after the blocks move, so that my inserted jobs and inputs still render.

### Upgrade

31. As a maintainer upgrading bakelib, I want the upgrade note to list every block that was merged, renamed or moved, so that I know which of my edits to reapply.
32. As a maintainer upgrading bakelib, I want bake to say which stored block contents it dropped and that `git diff` shows them, so that nothing is lost silently.
33. As a maintainer upgrading bakelib, I want the note to give the exact commands for the one-time upgrade, so that I do not have to work them out.
34. As a maintainer of bakelib, I want no compatibility code for the old first line or the old comments, so that the engine stays simple.

### Docs

35. As a reader of the managed-content docs, I want them to describe the drawn view and the new block names, so that the docs match what bake prints.
36. As a reader of the ADRs, I want ADR 0006 and ADR 0011 to use the new first line and to stop naming `(editable)` comments, so that they describe how things work now.

## Implementation Decisions

### The drawn view

- **Style.** Style b of the prototype, with the changes agreed in review: a thin `│` gutter, block names in `< >`, `← <name>` for inline blocks, and a legend line. The command has no style option and no list option. This sample from the prototype fixes the layout:

    ```
    9 parts are yours to edit, each named in < >: the lines between ┌ and └, and the text inside [ ]. Bake owns every other line and restores it.

      4   on:
        ┌ <events>
      6 │     push:
      7 │         branches:
        └
     30 │     uses: owner/repo/path@[22b15cf3 # v0.8.47]   ← <pin_job_owner_repo>
        ┌ <repo> (empty, add lines here)
        └
    ```

- **Legend wording.** The wording above is the starting point; ticket 01 may adjust it.
- **Where positions come from.** The view takes each block's position from the match of the Template's read pattern against the file on disk. The engine gains one way to ask a Template where each Editable block matched in a text (start, end, and whether it is inline). This replaces the positions that the list took from a second render, so the line numbers are always those of the file.
- **A file bake cannot read.** When the file does not match the Template, the view draws the file as bake last wrote it (the Template rendered with the block contents in `bake.lock`), under a warning that names the first line out of place.
- **The list goes.** The per-file list output of `bake mc blocks <path>` and the code that only served it are removed. The index printed with no path stays.
- **The Drift error stays text.** It keeps naming the three nearest blocks and pointing to `bake mc blocks <path>`. Its closing sentence changes from "lists every editable block" to wording that fits a view.
- **Output.** The view goes through the existing console helper, so colour follows the terminal and piped output has no escape codes.

### No `(editable)` comments

- **Rule.** Nothing bake ships contains the text `(editable)` in a comment: shipped Templates, generated git hook entries, and generated zerv sections. The engine does not enforce this on other Templates.
- **`workflow_keys`.** One Editable block at the top of each of the seven workflows. In ci, cd, security and semantic-pull-request it holds `on:` with its triggers, `permissions:` and `concurrency:`. In lint, test and publish it holds `permissions:` and `concurrency:`; their triggers stay fixed. The blocks `events`, `permissions` and `concurrency` no longer exist.
- **Jobs blocks.** The block for a repo's own jobs moves from the end to the top: directly under `jobs:`, and directly under each section banner in ci and cd. Job order does not change how GitHub runs jobs. The block names stay.
- **Steps blocks.** A job's block for extra steps must have fixed text on both sides and leave a layout that oxfmt accepts. Ticket 01 finds the layout.
- **Trivy.** `with:` of the trivy-action step is fixed text. The block `trivy_scan_with` holds only the inputs, and its Template hook stays inside it.
- **Gitleaks and Renovate.** `gitleaks_env` with `gitleaks_steps`, and `extends` with `repo` in `renovate.json5`, are merged or separated by fixed text. Ticket 01 decides which, per pair.
- **Plain comment lines.** `.gitignore` keeps one plain comment line before its block, because the neighbour is a Bakefile value and the gitignore code finds the cached stack section by that line. `.pre-commit-config.yaml` keeps one before its last block, because the neighbour is a generated options block. Neither line contains `(editable)`. Ticket 01 fixes the wording.
- **`oxfmt.config.ts`.** oxfmt rewrites an empty `ignorePatterns` array. Ticket 01 tries one merged block for the patterns and the extra options first.
- **Engine error.** The error for whitespace-only text between two captures gains a suggestion: combine the two into one block, or add a fixed line between them. The rule itself does not change.

### Upgrade

- **Hard cut off.** No Migration is added. The code that reads a file starting with the previous first line is removed from the engine.
- **Dropped edits.** Bake carries stored edits over by block name. Edits stored for a block that no longer exists are dropped with the existing note ("no longer in the template, its content is dropped (git diff shows it)"). This applies to `events`, `permissions`, `concurrency` and any block ticket 01 merges or renames.
- **Upgrade note.** The managed-content docs get one upgrade note for this release. It lists the blocks that were merged, renamed or moved, and gives the commands. It is written from an upgrade observed in ticket 01, not from reading the code.

### Docs

- The managed-content page describes the drawn view, the new block names and layouts, and drops every sentence that names an `(editable)` comment.
- ADR 0006 and ADR 0011 are updated to the new first line and the new layout.
- `GLOSSARY.md` does not change.

### Order of work

- **Ticket 01 is a PoC** on the prototype branch. It proves the template changes before any other ticket starts and records, per Template, the layout that works. It passes when all 59 template cases load, read edits back, are stable under a second sync, pass oxfmt and jactionlint, contain no `(editable)` comment, and a real upgrade from the current layout has been run and written down.
- Ticket 16 of the steering-files effort tried removing every comment with no other change, and 41 of 59 template cases failed. The verdicts in this spec about which blocks can merge come from reading code. Ticket 01 exists because reading was not enough last time.

## Testing Decisions

A good test here checks what a maintainer sees or what lands on disk: the printed view, the written file, the error text, `bake.lock`. It does not check how positions are computed or how the Template is parsed.

Three seams, all existing:

- **The Space command.** The view is tested by calling the `blocks` command of a small test Space on a temp project and comparing the captured output, as the current tests of `bake mc blocks` do. Captured output is plain text, which also covers the piped case. Cases: a block on its own lines, an inline block, two inline blocks on one line, an empty block, a file with Drift, a path that is not managed, and no path.
- **The template suite.** The shipped Templates are tested through the template suite and its `.expected` files, which already render every case, read it back, sync twice, and run oxfmt and jactionlint. One assertion is added there: no rendered case contains an `(editable)` comment. The `.expected` files are regenerated for the new layouts.
- **Sync on a temp project with two Template versions.** The upgrade is tested as the current tests of a changed Template are: sync with the old fixture, edit, sync with the new one, and check the file, the note and `bake.lock`. Cases: a merged block drops its stored edits with the note, and a file with the previous first line is no longer read.

The new engine error wording is checked in the existing parametrised test of the blank-text rule. The generated git hook and zerv section texts are checked in their existing tests, which hard-code the comment lines today.

No test checks colour codes. Colour is the console helper's concern and is covered where that helper is tested.

## Out of Scope

- A Migration, or any code that reads the old first line or the old comments.
- A way to rename an Editable block and keep its stored edits.
- A list or machine-readable output of `bake mc blocks <path>`.
- Changing the Drift error into a drawn view.
- Any engine rule that forbids `(editable)` comments in Templates outside bakelib.
- The rest of the steering-files effort on branch `factory`.

## Further Notes

- **Not yet observed.** What a maintainer sees when a repo whose files still start with the previous first line upgrades, now that the engine no longer reads that line. Ticket 01 runs this and the upgrade note follows what it shows. If the result is worse than one documented command, that comes back to the developer before the note is written.
- **`on:` becomes editable.** In four workflows `workflow_keys` contains the `on:` key itself, so a repo can now remove it. jactionlint in `bake lint` catches a workflow with no triggers.
- **Template hooks.** The security workflow has a Template hook named `jobs` between two blocks today. Moving the jobs block to the top changes what sits around that hook; ticket 01 checks a company Space that fills it.
- **The prototype is not the implementation.** It marks its code as prototype, keeps three styles and a flag that hides comments, and has no tests. The tickets build the view test-first and take only the layout from it.
