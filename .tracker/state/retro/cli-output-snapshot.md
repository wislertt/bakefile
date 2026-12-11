# Snapshot CLI output before and after a change

Label: Repeated work
Seen: 2026-12-11
Missed: 0

The before/after proof of moving the stepped engine into `bake` was a hand-written script diffing the `--help` and `--plan` output of the shipped commands.
