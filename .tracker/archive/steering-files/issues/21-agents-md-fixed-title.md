# 21: `AGENTS.md` title is bake's fixed text

Status: resolved
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), After the line-by-line review (stories 81 to 83). Source: [../review-checklist.md](../review-checklist.md), section 11, note 1.

## What to build

Bake writes the title `# AGENTS.md` above the `intro` Editable block, the way it writes the title of `CODING_STANDARDS.md`. `intro` holds only the one to three sentences on what the repo is. An upgraded repo keeps its text and is told the one manual step: delete its own title from `intro`.

Tickets 13, 14 and 15 are held and not part of this ticket. The file keeps its two-block layout and its two `(editable)` comments.

## Acceptance criteria

- [x] Main seam: sync writes `# AGENTS.md` as fixed text above `intro`; a second sync changes nothing; an edit inside `intro` survives a resync.
- [x] The placeholder text of `intro` asks for one to three sentences on what the repo is and has no title line.
- [x] A repo whose `intro` opens with a title keeps its text after sync, and a managed sync step says to delete that title, as `coding-standards-title` does. The note stops once the title is gone.
- [x] The note for a repo upgrading from the one-block layout (`agents-md-intro`) agrees with this: it no longer tells the repo to move a title into `intro`.
- [x] The Factory design doc follows: the title row and the "Two Editable blocks" bullet under `AGENTS.md`. The doc-versus-code test passes.
- [x] bakefile is resynced: its own title is deleted from `intro`, the file has one title, and `bake lint` passes.

## Comments

- **Main seam**: the title is the first line of the template, as in `coding-standards.md`, and the `(editable)` comment sits directly above its block, below the title. Covered by `TestSync` in `tests/unit/bakelib/factories/test_factory.py`: the exact render of a fresh sync, a second sync that changes nothing, and `test_both_edited_blocks_survive_a_resync`. bakefile's own `AGENTS.md` is 2,576 characters before and after: bake's title replaces the repo's own, one for one.
- **The note**: `agents-md-intro` warns for each block of `AGENTS.md` that opens with a title: "the title is bake's, delete it from the block". It checks `intro` (the upgrade from today's two-block template, criterion 3) and `body`, because a repo upgrading from the one-block layout lands its title in `body` (criterion 4); it no longer tells anyone to move a title into `intro`. `_title_note` in `src/bakelib/factories/core.py` takes the blocks as a tuple, and `coding-standards-title` passes one block, unchanged in behaviour. The note stops once the title is deleted from the block.
- **The two-block layout and both `(editable)` comments are kept verbatim** (tickets 13 to 15 held). The first comment still reads "the title and what this repo is", which now overstates what `intro` holds by the title; ticket 15 removes the comments.
- **Design doc**: the parts table under `AGENTS.md` splits the title row: Title is a fixed part of `BaseFactory`'s template, "What the repo is in one to three sentences" stays the repo's `intro`. The "Two Editable blocks" bullet states the fixed title and the one manual step. `docs/site/bakelib/factories.mdx` follows: the forced-takeover paragraph, the `AGENTS.md` row of "What you get" and the `intro` bullet. `tests/unit/bakelib/factories/test_design_doc.py` passes.
- **Checks**: `bake lint --all-tiers` passes (17 steps), `bake test` passes (5,143 tests), and `bake mc sync` reports the repo's managed content up to date. The expected renders of `tests/unit/bakelib/managed_content/test_templates.py` were rewritten with `BAKE_UPDATE_EXPECTED=1`: `agents.md.expected` and `agents.md@LocalMarkdownFactory.expected`, the title line and the stub only.
