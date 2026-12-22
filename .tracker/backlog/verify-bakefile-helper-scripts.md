# Helper scripts for the verify-bakefile skill

Status: needs-triage

Raised by the 2026-12-22 retro.

## Problem

The deploy-events and monorepo pages of `.agents/skills/verify-bakefile/features/` need a long setup by hand, and no script does it: `scripts/` holds `prepare` and `cleanup`, which make and delete the run folder, and `run-folder.sh`, the check both share.

## Evidence

Four sightings from 2026-12-20 to 2026-12-22: 13 hand-written evidence captures in one run, a monorepo recipe checked by hand, about 40 commands in one sweep, and a throwaway script for `de-older-format`.

## Proposal

1. A script for the deploy-events setup: the stub edit to `bakefile.py`, a bare origin, a fake CI, a seeded `bake-data` branch, and the `git` wrapper that stalls a call for `de-timeouts`.
2. Then `scripts/drive <name> <command>`, which writes a command, its output and its exit code to `$RUN/evidence/`.

A `tests/e2e` fixture monorepo could cover the monorepo recipe, except the recording.
