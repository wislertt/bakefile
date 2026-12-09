# 02: Drawn view for `bake mc blocks <path>`

**What to build:** `bake mc blocks <path>` prints the Managed file itself instead of a list. Every line is shown with its line number. A legend line at the top says how many parts are editable, what the marks mean, and that bake restores every other line. An Editable block on its own lines sits between `┌ <name>` and `└` with a `│` gutter. An inline Editable block has `[ ]` around its text and `← <name>` at the end of the line. An empty block shows as `┌ <name> (empty, add lines here)` and `└`. On a terminal the marks are green and the fixed text is dim; captured or piped output is plain.

Positions come from matching the Template against the file on disk, so line numbers are always the file's. The list output of this command, and code that only served it, are removed. `bake mc blocks` with no path keeps printing the index of Managed files.

This sample from the prototype (branch `prototype/mc-blocks`) fixes the layout; take the layout from it, not the code:

```
9 parts are yours to edit, each named in < >: the lines between ┌ and └, and the text inside [ ]. Bake owns every other line and restores it.

  4   on:
    ┌ <events>
  6 │     push:
  7 │         branches:
    └
 30 │     uses: owner/repo/path@[22b15cf3 # v0.8.47]   ← <pin_job_owner_repo>
    ┌ <repo> (empty, add lines here)
    └
```

A file with Drift is ticket 03; until then it may keep today's behaviour.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] The view shows every line of the file, numbered as on disk
- [ ] The legend line gives the number of Editable blocks and explains `< >`, the frame and `[ ]`
- [ ] A block on its own lines, an inline block, two inline blocks on one line, and an empty block are each drawn as described
- [ ] Block names are the names used in the Drift error and in `bake.lock`
- [ ] Captured output contains no colour codes
- [ ] The command takes no style or list option, and the old list output is gone
- [ ] A path that is not managed, a detached file, and no path behave as they do today
- [ ] Tests call the command of a small test Space and compare the captured output
- [ ] The managed-content page describes the view where it described the list
