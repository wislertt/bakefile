# `check-deploy` fails on one stale registry answer

Status: needs-triage

Raised by the 2026-12-22 retro, from the zerv review on 0.0.135.

## Problem

The Python, Rust and npm `check-deploy` steps ask the Registry once. A stale 404 after `deploy`'s `settle` wait has passed fails the job and records a `check-failed` event, which the report counts as a failed deploy.

Beside it: for PyPI and crates, `settle` retries a 404 but not a 5xx or a network error, since `_get_json` in `src/bakelib/spaces/lib/registry.py` re-raises. The npm path catches them.

## Evidence

Read in the code at `30bcb33c`: the steps pass no `retry` (`src/bakelib/spaces/python/lib.py`, `rust/lib.py` and `node/lib.py`). No failed run is on record here.

## Proposal

- A short retry in the three check steps, for example every 15 s for at most 60 s.
- Catch `OSError` in the PyPI and crates lookups, as npm does.
- Amend `docs/site/bakelib/spaces.mdx`.

## Open question

One lookup with no wait is the documented design, so the retry is a decision for the maintainer.
