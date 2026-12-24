# The drift gotcha in the lint verification page names only `release-age`

Status: needs-triage

Label: Stale steering. Sighting: 2026-12-24.

The gotcha in `.agents/skills/verify-bakefile/features/lint.md` (line 30) says `release-age` fails with `update CONTRIBUTING_SETUP in bakefile.py` when leetcode-py drifts. Any step that reads managed files can fail this way: the message also came from `expired-migrations`, `pending-migrations`, `managed-content-drift` and `steering`.

Edit it with the `maintain-verification-skill` skill, which owns these pages.
