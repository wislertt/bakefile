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

- **View.** Run `bake mc view`. Exit code `0`; it lists every managed file with its editable block count: on 2026-12-20, 12 files, the `.github/workflows/*.yml`, `.github/renovate.json5`, `.gitignore`, `.pre-commit-config.yaml`, `.releaserc.mjs` and `oxfmt.config.ts`. A bakefile that manages `.worktreeinclude` lists it too, with one editable block (not driven yet).
- **Write.** `setup-dev` runs `managed-content-sync` and prints `written` per file; `update -f` runs `managed-content-refresh`; `lint` runs `managed-content-drift`. Read those lines in their logs.

## Gotchas

- On an older downstream, `setup-dev` warns that a bakefile value inside an editable block differs from the Bakebook and rewrites it: expected after a Space default changed, and listed per file with `!`.
