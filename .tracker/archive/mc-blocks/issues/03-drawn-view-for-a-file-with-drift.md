# 03: Drawn view for a file with Drift

Status: resolved

**What to build:** When the file on disk does not match its Template, `bake mc blocks <path>` still shows where the blocks are: it draws the file as bake last wrote it (the Template with the block contents stored in `bake.lock`), under a warning that says the file has changes outside its Editable blocks and names the first line out of place.

The Drift error of `bake lint` and `bake mc sync` stays a few text lines naming the nearest blocks. Its last sentence, which says the command "lists every editable block", is reworded to fit a view.

**Blocked by:** 02

**Status:** resolved

- [x] A file with an edit outside its Editable blocks is drawn as bake last wrote it, with the warning above the legend
- [x] The warning names the first line out of place
- [x] A file with Drift that was never locked is drawn with the Template defaults
- [x] The Drift error of lint and sync keeps its three nearest blocks and points to the view with the new wording
- [x] The managed-content page shows the new error text

## Comments

- Added after ticket 02 (developer decision): a Managed file that does not exist yet is drawn too, as bake would write it (the Template with the block contents in `bake.lock`, else the defaults), under the one-line notice "`<path>`: does not exist yet. This is the file as bake would write it." Tests: `test_file_that_does_not_exist_yet_is_drawn_with_the_template_defaults` and `test_file_that_does_not_exist_yet_is_drawn_with_the_blocks_in_the_lock`.
- The list goes: `ManagedContent._list_blocks` is removed, so `bake mc blocks <path>` has one output, the drawn view. `blocks_from_lock`, `BlockSpan` and `Template.block_spans` stay, since the Drift error names its nearest blocks with them; `BlockListing` gains `text`, the rendered file the view draws.
- Warning for Drift: "`<path>`: has changes outside its editable blocks: expected '...', but line N is '...'. This is the file as bake last wrote it." It ends in "would write it" when the file was never locked or its Template changed since the lock. The warning and the notice go to stderr, the view to stdout.
- Drift error closing sentence: "`bake mc blocks <path>` draws the file with every editable block marked."
- The test of an inline block that starts its line moved from the list output to the Drift error, which still prints that line.
