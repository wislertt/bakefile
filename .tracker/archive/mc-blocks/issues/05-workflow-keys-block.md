# 05: `workflow_keys` in the seven workflows

Status: resolved

**What to build:** Each of the seven shipped workflows has one Editable block named `workflow_keys` at the top, with no comment above it. In ci, cd, security and semantic-pull-request it holds `on:` with its triggers, `permissions:` and `concurrency:`. In lint, test and publish it holds `permissions:` and `concurrency:`, and the triggers stay fixed. The blocks `events`, `permissions` and `concurrency` no longer exist. Use the layout recorded in ticket 01.

**Blocked by:** 01

**Status:** resolved

- [x] All seven workflows render with one `workflow_keys` block and no `(editable)` comment above it
- [x] The defaults render the same keys and values as before
- [x] An edit to the block survives a sync and is stored in `bake.lock` under `workflow_keys`
- [x] A repo with stored edits for `events`, `permissions` or `concurrency` gets the existing dropped-content note for each
- [x] Every workflow case passes the template suite, oxfmt and jactionlint, with its `.expected` file regenerated
- [x] The managed-content page describes `workflow_keys` wherever it described the three old blocks
