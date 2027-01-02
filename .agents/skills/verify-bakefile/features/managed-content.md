# Managed content

`bake managed-content` (`bake mc`) owns files a Space writes into a repo, apart from their editable blocks, and records them in `bake.lock`. `setup-dev` writes them, `update` refreshes them and `lint` fails on drift.

## Sub-features

- `mc-check` lists the managed files and their editable blocks and reports drift.
- `mc-refresh` rewrites managed files from the Bakebook, keeping editable blocks.

## How to get to it (user POV)

- `bake mc view`, `bake mc view <path>`, `bake mc sync`, `bake mc lock`.

## Driving it with the sandbox shell

Preconditions:

- `setup-dev` passed in `$RUN/leetcode-py`.

- **View.** Run `bake mc view`. Exit code `0`; it lists every managed file with its editable block count, the `.github/workflows/*.yml`, `.gitignore`, `.worktreeinclude`, `AGENTS.md` and `CONTRIBUTING.md` among them, then the files with none.
- **Write.** `setup-dev` runs `managed-content-sync` and prints `written` per file; `update` runs `managed-content-refresh`; `lint` runs `managed-content-drift`. Read those lines in their logs.

## Gotchas

- On an older downstream, `setup-dev` warns that a bakefile value in the fixed text differs from the Bakebook and rewrites it: expected after a Space default changed, and listed per file with `!`.
- The first `bake mc sync` after an older bakefile adds `follows.` lines to `bake.lock`. A note that starts with `bake.lock does not say whether you changed` names blocks it kept as the repo's: expected only for a file edited since that older lock, or one with no entry in `bake.lock`.
- `sync` exits `2` with `the template no longer has the editable blocks` when a file has an edit that is not locked and its template dropped a block, such as after a Registry was removed. This is expected, and the message gives the way out. When the file cannot be read either, such as after the first Registry was removed, the message is `expected '...'` instead. Putting the Registry back, `bake mc lock`, removing it again and `sync` works there too.
