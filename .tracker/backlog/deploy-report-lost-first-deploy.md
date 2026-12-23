# The deploy report misses two rare gaps in its notes

Status: needs-triage

Raised by the last review of the deploy report's notes (2026-12-23) and left on purpose: each needs a lost deploy event, and three rounds of patches found ever rarer cases.

## Problem

Both are in `_absent_releases` in `src/bakelib/spaces/deploy_events/report.py`. The line numbers are those of `77e89535`.

- A release's first deploy event was lost, and the same version was deployed again later. A fix or check that names the release prints no note, since the later deploy counts as stored whatever its time (`report.py:776-789`).
- A check fails more than the fix window after the month and names `1.0.0` when only `1.0.0+b1` is stored. It prints no note, since only checks up to the end of the fix window are read (`report.py:787`).

## Evidence

Read in the code. No real report is known to have met either.

## Proposal

For the first, keep each version's earliest deploy time, and call the release absent when there is none before the event. The second has no proposed fix.

## When to pick it up

When a real report shows one of them.
