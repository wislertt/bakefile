# Sync stores an edit under the wrong block when a template swaps two blocks

Status: needs-triage

Raised on 2026-12-16 by the retro of the sync fix in PR 219. Reproduced at `cd16867b`.

## Problem

When a template swaps two editable blocks and keeps its fixed lines, and the file holds an edit made since the last sync, `bake mc sync` stores the edit under the other block. It exits 0 and prints no message about the edit.

## Reproduction

1. In a repo with `bake_manage_content = True`, return this from `_get_managed_files()` and run `bake mc sync`:

    ```python
    {
        "conf.yml": ManagedFile.from_text(
            "# one\n{% editable a %}\n{% endeditable %}\n"
            "# two\n{% editable b %}\n{% endeditable %}\nend: 1\n"
        )
    }
    ```

2. Add `x: 1` below `# one` in `conf.yml` and run `bake mc sync`. `bake.lock` holds `editable.a = "x: 1\n"`.
3. Change `x: 1` to `x: 2`, swap the names `a` and `b` in the template, and run `bake mc sync`.

`bake.lock` now holds `editable.b = "x: 2\n"` and nothing for `a`, and `x: 2` stays below `# one`. The expected result is `x: 2` stored under `a` and written below `# two`, or exit 2 with nothing written.

Without step 2's sync (the first edit of the block, made together with the swap) the result is the same.

## Cause

`relock` in `src/bakelib/managed_content/engine.py` reads a changed file with the current template before `_block_contents` runs. The swapped template reads the file too, so `relock` writes a new lock entry with the edit under `b`. The entry then matches the file, so `proven_blocks` returns it without a check.

## Work

- Decide what sync does with a changed file that reads under the current template when the template may have changed since the lock. The lock tells the two templates apart only when it holds an edited block: rendering the new template with the locked blocks then gives another hash. For the first edit in the reproduction both templates render the same text, so `bake.lock` would need to record more, such as the order of the blocks.
- Update `docs/adr/0006-managed-files-and-bake-lock.md`. It says "A file that reads under the current template is the source", which is the rule that causes this.
- Remove the skip in `test_sync_never_stores_an_edit_under_another_block_after_a_random_template_change` in `tests/unit/bakelib/managed_content/test_engine.py`, and add the reproduction as an example test.
