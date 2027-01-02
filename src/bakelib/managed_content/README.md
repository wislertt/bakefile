# Managed content design

The design the managed content code follows. Read it before changing managed content, `bake.lock` or sync.

The guide for users is [Managed content](../../../docs/site/bakelib/managed-content.mdx). It holds the commands, the exit codes, the [lock format](../../../docs/site/bakelib/managed-content.mdx#bakelock) and the [template grammar](../../../docs/site/bakelib/managed-content.mdx#template-grammar). Why it works this way, what was turned down and the known limits are in [ADR 0006](../../../docs/adr/0006-managed-files-and-bake-lock.md). This page links to them and does not repeat them.

## How it works

`bake.lock` (`LockEntry`) keeps three things per managed file, beside its template's key:

- the hash of the whole file, as bake last wrote or locked it
- the text of each editable block the repo owns (`editable.<name>`)
- for every other block, the hash of the default it last followed (`follows.<name>`)

It keeps no old template. The installed template is the only one bake has.

**Relock** (`relock`) runs first in `sync`, `lock` and the drift check of `bake lint`. For a file that changed since the lock, it reads each block and records the ones the repo changed. It leaves the entry as it is when the file does not parse (`Template.read`), or when the template dropped a block the entry names (`_dropped_blocks`).

**Sync** (`plan_sync`), **when the file matches the lock**, takes no block from the file. Each block gets its text from the lock, or the template's default. So an upgrade may change the template in any way.

**Sync, when the file does not match the lock**, depends on the relock:

- The file parsed with the current template, so the lock now holds its edits and sync goes on as above.
- The file did not parse, or the template dropped a block. Sync keeps an edit only when the lock's hash proves its block (`proven_blocks`). Otherwise it stops and writes nothing. With `--force` it takes the lock's text or the default.

A file without the managed header goes through a takeover instead (`_take_over`).

## The files

| File         | Holds                                                                                         |
| ------------ | --------------------------------------------------------------------------------------------- |
| `engine.py`  | `ManagedFile`, the template parser, the lock, relock and the plan of a sync. It never prints. |
| `content.py` | `ManagedContent`, which runs view, lock, sync and the drift check, and prints.                |
| `view.py`    | The drawing of a file with its editable blocks marked, for `bake mc view`.                    |
| `testing.py` | `TemplateSuite`, the tests a package runs on its own templates.                               |

The commands themselves are in `../spaces/base/_managed_content.py`.

## Principles

The tests named here are in `tests/unit/bakelib/managed_content/test_engine.py`.

1. **Fixed text follows the template, and a changed block is the repo's.** A block follows the template's default until the repo first changes it. From then on no default replaces it. [Why](../../../docs/adr/0006-managed-files-and-bake-lock.md#two-rules). Test: `test_blocks_follow_the_default_until_the_first_change_through_random_syncs`.
2. **Managed content never looks at what a block holds.** A version, a timeout and a sentence are all text. What must understand the content belongs to `bake update`, Renovate or the template. [Why](../../../docs/adr/0006-managed-files-and-bake-lock.md#two-rules). No test.
3. **Hold a report against rule 1 first.** Behaviour that follows the rule is by design, so it gets a line in the docs and no code. Behaviour that breaks it is fixed in the general mechanism, for every block. [Why](../../../docs/adr/0006-managed-files-and-bake-lock.md#two-rules). No test, since it is a way of working.
4. **A rare case gets no code of its own.** Sync stops and writes nothing, and `--force` takes the lock's text. Losing an edit that is not in the lock is acceptable there. The case becomes a known limit, which the repo fixes by hand. [Why](../../../docs/adr/0006-managed-files-and-bake-lock.md#built-for-agents-not-for-every-case). Tests: `test_an_unlocked_edit_stops_sync_when_the_template_dropped_a_block` and `test_block_edit_the_lock_does_not_prove_is_refused_and_force_writes_the_lock`.

The [known limits](../../../docs/adr/0006-managed-files-and-bake-lock.md#known-limits) are an edit stored under the wrong block, an edit that `--force` loses and old text that stays in the file.
