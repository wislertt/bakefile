# 14: Section seams for Read before, Rules and Agent skills

Status: resolved
Blocked by: 13

Spec: [../spec.md](../spec.md), `AGENTS.md` sections and seams (stories 73, 74).

## What to build

Each of Read before, Rules and Agent skills gets one seam on `_FactoryPart`, as the Factory design doc (`src/bakelib/factories/README.md`), under `AGENTS.md` ("Section seams"): `_get_agents_pointers()`, `_get_agents_rules()` and `_get_agents_skills()`. Each returns a dict from an id to one line and is composed with `super()`, the shape `_get_git_hooks()` has. A Template hook in each section takes the lines. Bake's fixed lines stay template text. The ticket tracker variant moves its two lines to `_get_agents_skills()`, and the `ticket_tracker` hook with its two seams goes.

## Acceptance criteria

- [x] Main seam: a bakebook class that adds a line under a new id in each seam gets it in the synced file, after bake's fixed lines and before the repo's Editable block.
- [x] A child class that removes an inherited id gets a file without that line; a parent's lines come before a child's.
- [x] No seam returns bake's two pointers or the Domain docs, Retro notes and Retro lines: a class that returns an empty dict from every seam still gets them.
- [x] With the local markdown tracker the synced `AGENTS.md` is the same as before this ticket, character for character.
- [x] A line from a seam gets the steering check like any other: a dead path in it fails `bake lint`, and it counts toward `pushed_char_limit`.
- [x] The doc's marks for the three seams are removed, and its `ticket_tracker` row is deleted. `docs/site/bakelib/factories.mdx` shows how to add and how to drop a line.

## Comments

- **2026-12-09 (implement)**
    - **The seams**: `_get_agents_pointers()`, `_get_agents_rules()` and `_get_agents_skills()` on `_FactoryPart` (`src/bakelib/factories/core.py`), each returning a dict from an id to one line, composed with `super()` in the shape `_get_git_hooks()` has. `TestAgentSeams` in `tests/unit/bakelib/factories/test_factory.py`: `test_a_class_line_lands_after_bakes_fixed_lines_and_before_the_block` (the exact render, and a second sync up to date), `test_a_child_that_drops_an_inherited_id_loses_its_line`, `test_a_parent_line_comes_before_a_child_line`, `test_a_class_that_returns_an_empty_dict_from_every_seam_still_gets_bakes_lines`.
    - **The template**: `agents.md` carries the three hooks. `shared_pointers` sits between bake's pointers and the `pointers` block, `shared_rules` under `## Rules`, and `skills` where `ticket_tracker` sat, so a seam line joins the list above it. With no seam lines the render is byte-identical to ticket 13's, so the expected snapshots in `tests/unit/bakelib/managed_content/expected/` needed no rewrite.
    - **The tracker lines move**: `LocalMarkdownTrackerFactory._get_agents_skills()` (`src/bakelib/factories/tracker/local_markdown.py`) returns the two lines under the ids `issue-tracker` and `triage-labels`; the `ticket_tracker` hook and its two seams (`_get_issue_tracker_skill()`, `_get_triage_labels_skill()`) are deleted. `test_writes_agents_md_with_its_parts_in_the_design_doc_order` pins the unchanged render, and `test_dropping_the_tracker_ids_loses_the_tracker_lines` shows a class can drop the variant's lines.
    - **The check**: `_check_steering` reads the pointers and rules seam lines like repo text, so a dead path in one fails `bake lint` (`test_a_dead_path_in_a_seam_line_fails`), and every seam line counts toward `pushed_char_limit` (`test_a_seam_line_counts_toward_the_pushed_char_limit`, the whole file is measured).
    - **Decision a reviewer may weigh: the skills lines are not read by the dead-path check.** The tracker's own line names `.scratch/`, which only the repo can gitignore, so reading the skills seam would fail a fresh tracker repo's `bake lint`. The design doc's "Section seams" bullet says so; per-id exemptions were considered and dropped as a new mechanism.
    - **Order in Agent skills**: the seam's lines stay above bake's fixed lines, where the tracker wrote them before the seam; criterion 4 pins it. The doc's order bullet now says Read before and Rules differ from Agent skills.
    - **Design doc** (`src/bakelib/factories/README.md`): the three marks removed; the `ticket_tracker` row deleted and the "Agent skills: lines from classes" row moved up beside the fixed skills row (the table is in file order); the "(planned)" sentence in "Four fixed sections" dropped; the seams bullet unmarked and the transition sentence gone. `tests/unit/bakelib/factories/test_design_doc.py` passes.
    - **docs site**: `docs/site/bakelib/factories.mdx` names the three seams in the changing table and shows adding a line and dropping an inherited one; the path-rules paragraph says the pointers and rules seams are checked.
    - **The old-template fixtures**: `ONE_BLOCK_AGENTS` and `BODY_LAYOUT_AGENTS` carry the hook under its new name, and their fixed text keeps the tracker lines, because a bakebook that swaps the template in drops the inserts sync would have applied.
    - **bakefile**: `bake mc sync` twice reports "managed content up to date": the repo's bakebook adds no seam lines, so its `AGENTS.md` and `bake.lock` are untouched (criterion 4, live).
    - **Checks**: `bake lint --all-tiers` passes (17 steps); `bake test` passes (5,173 passed, 1 skipped, 3 xfailed).
- **2026-12-09 (review-fix)**
    - **Criterion 5's deviation stands after review**: the skills seam stays unread by the dead-path check, so a fresh tracker repo passes `bake lint` out of the box; per-id exemptions stay dropped as a new mechanism. The detached-`AGENTS.md` test shows the other side: detached, the tracker's own `.scratch/` line fails lint until the repo has the folder.
    - **The seam test is renamed**: `test_a_class_line_lands_after_bakes_fixed_lines_and_before_the_block` is now `test_a_class_line_lands_in_each_section_of_the_synced_file`; the skills seam lands its lines above bake's fixed lines, so the old name matched two of the three seams the test renders.
