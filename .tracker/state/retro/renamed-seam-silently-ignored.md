# A downstream override of a renamed seam is ignored with no error

Label: Coding standards
Seen: 2026-12-23

A repo's override of a renamed seam is ignored with no error, and no rule asks a rename for a check. `src/bakelib/factories/core.py` raises on the old `_get_tracker_steering_rows` only because a review found the lost Steering map rows. `docs/reference/releasing.md` asks only to name a renamed seam in the commit message.

Fix: one bullet in `CODING_STANDARDS.md`: a renamed seam raises on the old name.
