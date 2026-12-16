# Let sync recover when an upgrade declares a label the repo wrote

Status: needs-triage

Raised on 2026-12-16 by the review of the branch that turned on GitHub settings in this repo. Seen at `606f18a3`. No known repo is affected.

## Problem

A repo writes a label, such as `released`, in the `labels` block of its GitHub settings file. A bakefile upgrade then declares the same label, and sync fails on the clash, as it should. The obvious ways out fail too:

- Deleting the written label and syncing is refused, because the file changed since `bake.lock` was written.
- `bake mc sync --force`, and deleting the file then syncing, fail with the same clash.

Cause: `_block_contents` in `src/bakelib/managed_content/engine.py` returns the old blocks from `bake.lock`, so the deleted label comes back. The docs give steps that work: "A label you wrote that an upgrade declares" in `docs/site/bakelib/managed-content.mdx`.

## Work

- Read the blocks from the current file instead. A reviewer's prototype of about 15 lines did this and fixed the clash.
- Decide first: `--force` would then keep block edits that it discards today.
- Afterwards, replace the steps in the docs with "delete one of the two and sync".
