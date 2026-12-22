# A convention for announcing a breaking change or a rename

Status: needs-triage

Raised by the 2026-12-22 retro.

## Problem

No doc says how to announce a breaking change or a renamed class. `docs/reference/releasing.md` says only how a `!` title reaches the release notes.

## Evidence

Three sightings from 2026-12-15 to 2026-12-21:

- The one precedent for a deprecation is `publish` in `src/bakelib/spaces/lib/space.py`: a `console.warning` plus a Migration with `expires`.
- The repo keeps no changelog, so a breaking change shows only in the docs and the `!`.
- `SquashMergeGitHubSettingsSpace` became `ZervFlowGitHubSettingsSpace` with no alias, hint or Migration.

## Proposal

One paragraph in `docs/reference/releasing.md`: when to use `console.warning` plus a Migration with `expires`, when a rename with no alias is fine, and that the squash body names each rename.

## Open question

The convention itself is the maintainer's decision.
