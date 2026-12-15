# `bake mc sync --force` drops editable edits

Label: Automated checks
Seen: 2026-12-14
Missed: 1

After a setting changed a managed line, `bake mc sync --force` rewrote `AGENTS.md` and `CONTRIBUTING.md` with their editable blocks from `bake.lock`, dropping edits made in the files since the last sync; the edits had to be made again and synced without `--force`.
