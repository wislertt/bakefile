# 13: Fixed `## Rules` heading, `pointers` and `rules` blocks

Status: resolved
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), `AGENTS.md` sections and seams (stories 70 to 72).

## What to build

`AGENTS.md` gets four fixed sections, as the Factory design doc (`src/bakelib/factories/README.md`), under `AGENTS.md` ("Four fixed sections"). `## Rules` becomes text bake writes. The `body` Editable block is split in two: `pointers` under bake's pointers in Read before, and `rules` under `## Rules`. The repo writes no section of its own, and the `steering` lint step says so. An upgraded repo keeps its text and is told the one manual step.

## Acceptance criteria

- [x] Main seam: sync writes Commands, Read before, Rules and Agent skills in that order, with `## Rules` outside any block; a second sync changes nothing; both blocks survive a resync.
- [x] The placeholder text of `pointers` shows the form of a pointer, and that of `rules` the form of a rule.
- [x] A repo with the `body` layout keeps all of that content in `pointers` after sync, and a managed sync step says to move the rules under `## Rules` while `pointers` holds a `## ` heading.
- [x] `bake lint` fails, naming the file and the line, on a `##` heading inside `pointers` or `rules`. A `###` heading inside `rules` passes.
- [x] bakefile is resynced: its rules sit in `rules` under `## Rules` (no `## Working rules`), and `bake lint` passes.
- [x] The doc's marks for the heading and the two blocks are removed, and its `body` row is deleted. `docs/site/bakelib/factories.mdx` and the block names in "Rules for templates" follow.

## Comments

- **2026-12-09 (implement)**
    - **Main seam**: `TestSync` in `tests/unit/bakelib/factories/test_factory.py` covers the exact render of a fresh sync (the four fixed sections in order, `## Rules` between the two blocks), a second sync that changes nothing, and `test_both_edited_blocks_survive_a_resync` for an edit in each of `pointers` and `rules`. The placeholders keep the two stubs the `body` block had, one per block: the pointer stub in `pointers`, the rule stub in `rules`.
    - **The upgrade**: `move_block(old, into)` is a new method on `ManagedFile` (`src/bakelib/managed_content/engine.py`); `_carry_over` puts the content stored under a renamed block into its new one, with a note, instead of dropping it. `_agents_md()` calls `.move_block("body", into="pointers")` (`src/bakelib/factories/core.py`). `test_an_upgrade_from_the_body_layout_moves_its_content_to_pointers` runs it through a copy of the template tickets 01 to 26 wrote; the one-block upgrade test expects the moved note too; `test_the_upgrade_note_stops_once_the_rules_moved_under_the_fixed_heading` shows the note stops after the hand move.
    - **The notes compose**: `agents-md-intro` warns for `intro` and `pointers` (an upgrade from the one-block layout lands its title in `pointers`), and the new `agents-md-rules` step warns while `pointers` holds a `##` heading. Neither says "move the title lines".
    - **The forced takeover**: `.take_over_hand_file(into=AGENTS_POINTERS, until=SKILLS_HEADING)` takes a hand file down to `## Agent skills` instead of the first fixed line after the block, `## Rules`, which a hand file from the old layout repeats; `Template.check_takeover()` fails a template whose `until` is not a fixed line after `into`. `TestTakeOver` covers it.
    - **The lint**: `check_steering()` takes `blocks`, the watched blocks with their first line in the file (`BaseFactory._agents_blocks` reads the spans of the written `AGENTS.md`). A `##` heading in either block fails naming the file, the line, the block and the fix; a `###` heading inside `rules` passes. Three new tests in `TestLintSteering`.
    - **The two `(editable)` comments stay** (tickets 14 and 15 held): the one above `intro` verbatim; the second is reworded to "this repo's pointers" and still sits above the first repo block. Nothing marks `rules`, which sits under the fixed heading. Ticket 15 removes both.
    - **Design doc**: the `body` row is deleted, the three built rows lose their marks, "Two Editable blocks" becomes "Three Editable blocks", and "Four fixed sections" loses its mark. The rows for the seams of ticket 14 stay "(planned)". `tests/unit/bakelib/factories/test_design_doc.py` passes.
    - **bakefile**: resynced live. The first sync printed the moved note and the rules note; the four rules moved under `## Rules` by hand (`## Working rules` is gone); the second sync relocked `pointers` and `rules`.
    - **Checks**: `bake lint --all-tiers` passes (17 steps), `bake test` passes (5,166 tests), and `bake mc sync` reports the repo's managed content up to date. The expected renders of `agents.md.expected` and the block snapshots were rewritten with `BAKE_UPDATE_EXPECTED=1`.
- **2026-12-09 (review-fix)**
    - **A detached `AGENTS.md` never reaches the `##`-heading check**: the review suspected `_agents_blocks` missing `detached` would check a detached file's headings, but `load_templates` already skips detached files, so no repo saw it. `_agents_blocks` skips it itself now (the whole text is the repo's), and `test_a_section_heading_in_a_detached_agents_md_passes` pins the scope.
    - **`_fixed_lines_after` keeps its longer reach**: the mutation that stops it at the next block, as `_fixed_lines_before` does, fails `TestTakeOver`: the takeover `until` (`## Agent skills`) sits past the `rules` block, so it must reach past later editable blocks.
    - **`check_takeover()` stands after review**: it validates the public `until=` argument at load time, where a wrong name would otherwise surface as a confusing takeover.
    - **`_title_note` and `_rules_note` stay two factories**: the shared shape (lock read, early return, warn) is plain scaffolding; one helper needs a `text -> message or None` contract for two call sites and turns the rules case into a two-branch function returning a constant.
    - **A `##` heading has one definition**: `SECTION_HEADING` and `holds_section_heading` live in `src/bakelib/factories/steering.py` now; the lint loop keeps its per-line shape, since it reports every heading line, not the first.
    - **`MOVED_BODY`**: the `body` constant of `_agents_md()` is renamed; its stored edits are moved, not removed.
