# Retro fixes

One line per fix: its number, the fix and how the next retro sees it held.

- E1 (2026-12-29): `CONTRIBUTING.md` says to commit `bake.lock` with an edit to a managed file. Held when no new debrief reports a commit that the lint hook refused because of `bake.lock`. The text reaches bakefile only, not zerv.
- E2 (2026-12-29): the review line in `CODING_STANDARDS.md` names Dry run. Held when no debrief reports a Dry run that differs from the real run.
- E3 (2026-12-29): the comment on `FNOX_ERROR_CODES` names fnox 1.56.0. Held when no debrief reports a code missing from the list.
- E4 (2026-12-29): how `refresh` of several keys fetches is told only in `docs/site/bakelib/secrets.mdx`. Held when no debrief reports a change to the rows that had to edit both that page and `docs/site/usage/output-style.mdx`.
- E5 (2026-12-29): the issue tracker docs say `.tracker/` holds only debriefs, retro state and watches. Held when no spec or ticket was added under `.tracker/`.
- E6 (2026-12-29): the directory tree is gone from `tests/README.md`. Held when no debrief reports a test folder that was hard to find.
- E7 (2026-12-29): ADR 0003 says "seed secret". Held when `grep -ri 'bootstrap secret' docs/adr` finds nothing.
- S1 (2026-12-29, speed): Renovate opens no PR for actions in managed workflows. Number: failed `ci` runs on Renovate branches that change only managed workflows. Now 4 of the 31 failed `ci` runs created since 2026-12-24 UTC, not all failed for this reason. Target: 0.
