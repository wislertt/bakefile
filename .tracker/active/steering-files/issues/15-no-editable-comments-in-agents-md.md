# 15: `AGENTS.md` without `(editable)` comments

Status: resolved
Blocked by: 14, 19

Spec: [../spec.md](../spec.md), `AGENTS.md` sections and seams (story 75).

## What to build

The `AGENTS.md` template drops its `(editable)` comment lines, as the Factory design doc (`src/bakelib/factories/README.md`), under `AGENTS.md` ("No `(editable)` comments"). A fixed heading follows every block, so bake reads the blocks without them. The hint moves to where the editing task reads: `docs/agents/steering.md` lists the places a repo may edit in `AGENTS.md`. The first line is the one every managed file gets from ticket 19, which points to `bake mc blocks`, so no template sets a sentence of its own. Only `AGENTS.md` changes here: the other Steering files and the upgrade of a file with the old comments are ticket 20.

## Acceptance criteria

- [x] Main seam: the synced `AGENTS.md` has no `(editable)` line, and its first line is the shared one of ticket 19.
- [x] A repo upgraded from the file with comments keeps the content of every block; a second sync changes nothing.
- [x] An edit inside each block survives a resync; an edit outside them still fails `bake lint` as drift.
- [x] `docs/agents/steering.md` lists the editable places of `AGENTS.md`: the title and intro, the lines after bake's in Read before, the lines after bake's in Rules.
- [x] "Rules for templates" in `docs/site/bakelib/managed-content.mdx` says when a template may leave the comments out. The doc's mark is removed. Bake's text in `AGENTS.md` is measured before and after, in Comments.

## Comments

- 2026-12-09: reworded after the answer of ticket 16 and tickets 17 to 20. The first line is the shared one of ticket 19, so the sentence per template and its criterion are gone, and this ticket waits for 19 where it waited for 16.
- **Criterion 1**: the two `<!-- (editable) ... -->` lines leave `src/bakelib/factories/managed/agents.md`; nothing else in the template moves. The first line stays ticket 19's shared one. Bake reads the blocks because fixed text that is not blank bounds each: `intro` under the fixed title before `## Commands`, `pointers` against bake's pointer lines before `## Rules`, `rules` under `## Rules` before `## Agent skills`. The suite's exclusion of `agents.md` from `assert_no_editable_comment` (`tests/unit/bakelib/managed_content/test_templates.py`) is gone, so the check now covers it, and bakefile's own `AGENTS.md` is resynced (2,634 to 2,539 characters).
- **Criterion 2**: `test_an_upgrade_from_the_file_with_comments_keeps_every_block_and_is_stable` (`tests/unit/bakelib/factories/test_factory.py`) locks a repo on `CommentsLayoutBakebook`, the template as tickets 13 and 14 wrote it with both comment lines, then syncs: the three blocks keep their hand content, no comment line is left, and a second sync reports up to date. The upgrade rides `bake.lock`, so the lock must be current, as the docs site's upgrade note says.
- **Criterion 2, edited and not locked**: `test_an_upgrade_from_the_file_with_comments_edited_and_not_locked_keeps_the_text` pins the state the hard cut-off of ticket 20 recorded for the other Steering markdown: sync succeeds and keeps every block's text, and the old comment line stays as repo text inside the block it sat above. The way out is unchanged: `bake mc lock` with the previous bakelib before the upgrade, or delete the lines by hand.
- **Criterion 3**: the existing tests hold with the markers gone: `test_both_edited_blocks_survive_a_resync` (the three blocks), the drift tests of `tests/unit/bakelib/spaces/base/test_managed_content.py` (an edit outside a block fails), and the `##`-heading check of the steering step, which reads `pointers` and `rules` through `Template.read` and so follows the template. `bake lint --all-tiers` passes on this repo after the resync.
- **Criterion 4**: the "bake writes the managed parts" bullet of the `steering.md` template (`src/bakelib/factories/managed/steering.md`) now names the places: "In `AGENTS.md`, they are the intro, the lines after bake's in Read before, and the lines after bake's in Rules." bakefile's own `docs/agents/steering.md` is resynced. `test_the_maintenance_rules_name_the_editable_places_of_agents_md` pins it.
- **Criterion 4, a decision to weigh**: the criterion lists "the title and intro" as one place. The title has been bake's fixed text since ticket 21, whose sync note tells a repo to delete a title from `intro`, and the design doc's parts table (the standard, where it differs from the spec) marks the Title fixed. So the line lists `intro` only. The criterion's wording predates ticket 21.
- **Criterion 5**: "No comment markers" in `docs/site/bakelib/managed-content.mdx` states when a template may leave the comment out: fixed text that is not blank bounds the block on each side, and the block has default text or sits on a line of fixed text (the Steering markdown all read this way). The "(planned)" mark is off the design doc bullet, and the stale "`AGENTS.md` also marks each with an `(editable)` comment" leaves `docs/site/bakelib/factories.mdx`.
- **Measurement**: bake's text in `AGENTS.md`, rendered by the engine on the template of tickets 13 and 14 and on this one: the whole default file is 1,264 to 1,169 characters, and the file with the three blocks emptied, bake's fixed text alone, is 1,003 to 908. The 95 characters are the two comment lines with the blank lines around them; the repo's stubs are unchanged.
- **Tickets 21 to 26 intact**: the Commands check lines are untouched, `CODING_STANDARDS.md` is untouched, the `agents-md-intro` note still fires in the upgrade test, and the take-over past `## Rules` down to `## Agent skills` still passes (`TestTakeOver`, the one-block and body-layout upgrade tests).
- **2026-12-09 (review-fix)**: the 70-word sentence in "No comment markers" (criterion 5) is split at its semicolon; the wording is otherwise unchanged.
