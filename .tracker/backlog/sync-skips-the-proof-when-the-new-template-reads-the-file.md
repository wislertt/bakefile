# Sync stores an edit under the wrong block when the new template still reads the file

Status: needs-triage

Raised on 2026-12-16 by the retro of the sync fix in PR 219. Reproduced at `cd16867b`.

## Problem

The bug needs three things at once:

- The template changed since the last sync.
- The file holds an edit made since the last sync.
- The new template can still read the file.

`bake mc sync` then stores the edit under whichever block the new template finds at that place. It exits 0 and prints no message about the edit. `bake mc sync --force` does the same.

These template changes each trigger it:

- **Swap.** Two blocks trade places. The edit is stored under the other block.
- **Rename without `.move_block()`.** The edit is stored under the new name. ADR 0006 says a block the template dropped is dropped with a note.
- **Changed fixed lines.** A removed block is one case. The block that takes its place stores the edit and the fixed line below it.

The random test named under Work generates 3,000 cases. Without its skip, sync stored a wrong result in 101 of them:

| Template change                                        | Wrong results |
| ------------------------------------------------------ | ------------- |
| Same block names in another order                      | 14            |
| Other block names, same fixed lines                    | 26            |
| Other fixed lines                                      | 55            |
| Other fixed lines, and the old template cannot read it | 6             |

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
3. Change `x: 1` to `x: 2` in `conf.yml`.
4. Make one of the template changes below and run `bake mc sync`.

| Template change                       | `bake.lock` after the sync     |
| ------------------------------------- | ------------------------------ |
| Swap the names `a` and `b`            | `editable.b = "x: 2\n"`        |
| Rename `a` to `c`                     | `editable.c = "x: 2\n"`        |
| Remove block `a` and the line `# two` | `editable.b = "x: 2\n# two\n"` |

`bake.lock` holds nothing for `a`, and `conf.yml` is not rewritten. After the swap, the right result is `x: 2` stored under `a` and written below `# two`, or exit 2 with nothing written.

The result is the same without the sync in step 2, when the edit is the first one of the block.

## Cause

`relock` in `src/bakelib/managed_content/engine.py` reads a changed file with the current template before `_block_contents` runs. When that reading works, `relock` writes a new lock entry from it. The entry then matches the file, so `proven_blocks` returns it without a check.

## Work

- Decide what sync does with a changed file that the current template reads, when the template may have changed since the lock.
- Decide whether `bake.lock` must record more, such as the order of the blocks. Today sync can notice a template change by rendering the new template with the locked blocks and comparing the hash. That fails for the first edit in the swap and the rename, because both templates render the same text.
- Update `docs/adr/0006-managed-files-and-bake-lock.md`. Its rule "A file that reads under the current template is the source" causes this bug.
- Remove the skip in `test_sync_never_stores_an_edit_under_another_block_after_a_random_template_change` in `tests/unit/bakelib/managed_content/test_engine.py`. The test fails on both seeds without it today.
- Add the three reproductions as example tests.
