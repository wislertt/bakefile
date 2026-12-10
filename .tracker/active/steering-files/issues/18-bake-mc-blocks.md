# 18: `bake mc blocks`, and an error that names the blocks

Status: resolved
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), Where a managed file may be edited (story 78).

## What to build

A reader learns where a managed file may be edited from bake, before the edit and after a failed one, instead of from the comments alone.

- `bake mc blocks <path>` lists the Editable blocks of one managed file: the name of each, its lines in the file, and whether it is empty. With no path it lists the managed files and how many blocks each has.
- The error for an edit outside a block names the blocks nearest the line that differs, and points to `bake mc blocks <path>` for the rest.

The draft message, and what it takes to build, are in the `## Answer` of ticket 16 ("Proposed error message"). `block_lines` in `../poc/no_editable_comments.py` computes the line span of each block from the template's parts and the block contents.

## Acceptance criteria

- [x] Main seam: `bake mc blocks <path>` prints one line per block with its name and its line or lines in the file on disk. An empty block reads as "new lines after line N", and an inline block names the text before it on its line.
- [x] A file that does not match its template (an edit outside a block) still gets a list, from the content in `bake.lock`, and the output says the lines are those of the file as bake last wrote it.
- [x] A path bake does not manage, and a detached file, exit 2 with a message that says so. A file with no block says so and exits 0.
- [x] `bake mc blocks` with no path lists every managed file with its number of blocks.
- [x] The error of `bake lint` (the `managed-content-drift` step) and of `bake mc sync` for an edit outside a block names the line, at most the three blocks nearest it, and `bake mc blocks <path>`.
- [x] The hint for a file changed by a bakefile upgrade (reinstall the previous bakefile, then `bake mc lock`) no longer prints for a plain hand edit, or is the last line of the message. The choice is recorded in Comments.
- [x] `docs/site/bakelib/managed-content.mdx` documents the command and shows the new message.

## Comments

- **Upgrade hint**: both options of the criterion. The hint prints only when the content in `bake.lock`, written through the template as it is now, no longer has the locked hash, which means the template or a bakefile value changed since the lock was written. A plain hand edit never prints it. When it prints, it is the last line of the message.
- **Message**: the first sentence keeps the wording `expected '...', but line N is '...'`, so the line is named as before. The blocks listed are the three with the smallest distance to that line, in file order. A file with at most three blocks lists them all under "You may edit".
- **Lines**: `bake mc blocks <path>` reads a file that matches its template from disk. Otherwise the blocks come from `bake.lock`, and the output says "as bake last wrote it" when the locked content still has the locked hash, "as bake would write it" when it does not or when there is no entry or no file.
- **Not changed**: `Template.first_mismatch` names the first line of a non-empty block when the fixed line after that block was edited, since it cannot tell where the block ends. The message and the nearest blocks start from that line.
- **GitHub Actions**: `console.error` writes one `::error::` prefix for the whole message, so only its first line is the annotation. The other lines print as plain log lines.
- 2026-12-10: reverted. The mc-blocks and mc-view efforts on `main` (`.tracker/archive/mc-blocks/spec.md`, `.tracker/archive/mc-view/spec.md`) replaced this command with `bake mc view`, which draws the file. Commit 070751c6 brought this branch in line, so `bake mc blocks` no longer exists.
