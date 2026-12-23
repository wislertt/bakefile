# Tests for the verify-bakefile scripts

Status: needs-triage

Raised by the 2026-12-23 retro.

## Problem

No test covers `prepare`, `cleanup` and `run-folder.sh` in `.agents/skills/verify-bakefile/scripts/`, which delete folders and write a file that is sourced.

## Evidence

Four sightings on 2026-12-22 and 2026-12-23. Each run checked the scripts by hand, with fake checkouts and stubs for `uv`, `git clone` and `toml-sort`. The bugs, all fixed since:

- `cleanup` deleted an empty folder it never made.
- Two checkouts given one run folder could delete each other's build.
- A run folder named with `$(...)` or backticks ran as a command when `env.sh` was sourced.
- `link/../new` got round the check that the run folder is outside the checkout.

## Proposal

Integration tests, skipped on Windows, that run the scripts from a scratch checkout with a stub `uv` that stops `prepare` at the build. Cover each refusal, the bugs above, and `cleanup` of a folder with this checkout's marker.
