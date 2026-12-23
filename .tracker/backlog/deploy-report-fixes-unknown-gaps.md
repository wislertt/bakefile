# Deploys with unknown fixes the report does not name

Status: needs-triage

Raised on 2026-12-22 in the retro's fix round, after `bake deploy-report` gained the "Fixes unknown: N deploys" note.

A deploy whose event holds no `fixes` because they could not be read may hide a failed release, so the change fail rate may be too low. The note counts only the month's deploys with `lead_time_source: none` (`_notes` in `src/bakelib/spaces/deploy_events/report.py`). The report says nothing about unknown fixes in three cases:

- **Dirty deploys**: their events never hold `fixes`, but their note speaks only of lead time.
- **Deploys after the month, inside the fix window**: their fixes count towards the month's releases, but the note does not count these deploys when their fixes are unknown.
- **The "Repo total" table**: `build_report` gives it no notes at all, so its change fail rate stands without the caveat its unit tables carry.
