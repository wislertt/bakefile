# A deploy section with only `shown=True` counts as a deploy unit

Status: needs-triage

Raised by the 2026-12-22 retro.

## Problem

`_get_flow_deploy_units` in `src/bakelib/spaces/github_actions/zerv_flow.py` counts a deploy section that has jobs or sets `shown`. A repo that shows one for jobs that do not deploy gets an extra Deploy unit, and a bare `Regressed-in: vX.Y.Z` is then refused.

## Evidence

One sighting, a valid trailer refused: in zerv (commit `3ad6bda`), until its lock tests moved to the `checks` section.

## Proposal

1. A line in the zerv flow part of `docs/site/bakelib/managed-content.mdx`: a shown deploy section counts as a Deploy unit, so put jobs that do not deploy in `checks`.
2. If it recurs, a field on `ZervFlowSection` that says whether the section deploys. That is a public name, so a one-way door.

Dropping `or section.shown` is no fix: a repo with hand-written deploy jobs in a shown section would lose its unit.
