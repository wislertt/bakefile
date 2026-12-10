# 19: One first line for every managed file

Status: resolved
Blocked by: 18

Spec: [../spec.md](../spec.md), Where a managed file may be edited (story 79).

## What to build

The first line of every managed file changes from `managed by bakefile; edit only the parts marked "editable"` to:

```
managed by bakefile; run "bake mc blocks" to see what you may edit
```

It is true for a file with comments, a file without them and a file with no block, so no template sets a sentence of its own. This replaces the per-template sentence of ticket 15 and of the Factory design doc (`src/bakelib/factories/README.md`, "No `(editable)` comments").

A file written with the previous first line is still read. The PoC of ticket 16 found that a reworded first line makes a file edited and not locked fail with `managed header missing on a file bake.lock manages`, whose only hint is `--force`, which drops the edit (its `## Answer`, "Upgrading from the file with comments").

## Acceptance criteria

- [x] Main seam: sync writes the new first line in every managed file, in each comment form (`#`, `//`, `<!-- -->`); a second sync changes nothing.
- [x] A file with the previous first line upgrades without `--force` and keeps every block in each of these states: unchanged, edited and locked, edited and not locked, and no `bake.lock` entry.
- [x] A file with neither first line fails as it does today.
- [x] bakefile is resynced, and `bake lint` passes.
- [x] The design doc's sentence on the first line of `AGENTS.md`, and every place in `docs/site/bakelib/managed-content.mdx` that quotes the first line, follow.

## Comments

- **Where the previous line is accepted**: `Template.read` in `src/bakelib/managed_content/engine.py` reads a file that starts with `PREVIOUS_HEADER` as if it started with `HEADER`. Sync, `bake mc lock`, the lock that `bake lint` and `bake update` run first, `bake mc blocks` and the steering check's `repo_written_text` all go through it, so no migration and no `--force` is needed. The hash in `bake.lock` stays the hash of the file on disk, so the unchanged file still takes the upgrade path.
- **Four states**: `TestPreviousFirstLine` in `tests/unit/bakelib/spaces/base/test_managed_content.py` covers unchanged, edited and locked (by the previous bakelib, and by `bake mc lock` of this one), edited and not locked, and no `bake.lock` entry. The last two worked only by accident before: sync relocks first, and the relock now reads the file.
- **Hand edit outside a block in a file not yet upgraded**: chosen to print what it prints under the new first line. The first line is not reported as the mismatch, the blocks are listed "as bake last wrote it" (the first line is one line in both wordings, so the lines hold), and the upgrade hint is left out. `_blocks_from_lock` gets there by also comparing the locked hash with the render under the previous first line. When the template body changed too, the hash matches neither and the "would write" wording and the upgrade hint come back.
- **A file with neither first line**: unchanged, `managed header missing on a file bake.lock manages` with a lock entry, the take-over rules without one.
- **Design doc**: the sentence on the first line of `AGENTS.md` in `src/bakelib/factories/README.md` already read "the one every managed file gets, which points to `bake mc blocks`" since the commit that planned this ticket, so the file is not changed.
- **Docs**: `docs/site/bakelib/managed-content.mdx` quotes the new line in its four places and says a file with the earlier wording is still read. The line numbers of its two examples hold. `docs/adr/0006-managed-files-and-bake-lock.md` still quotes the previous wording: an ADR is a record, and the ticket does not name it.
- **Not removed later**: `PREVIOUS_HEADER` has no end date. Dropping it would bring back the `--force` only failure for any repo that skipped the releases in between.
- 2026-12-10: reverted. Commit 070751c6 brought this branch in line with `main`: the first line is ``managed by bakefile; run `bake mc view <path>` to see what you may edit``, and `PREVIOUS_HEADER` is gone (`.tracker/archive/mc-blocks/issues/08-hard-cut-off-previous-first-line.md`). `TestPreviousFirstLine` in `tests/unit/bakelib/spaces/base/test_managed_content.py` asserts that a file starting with an earlier first line is refused like any file without bake's first line.
