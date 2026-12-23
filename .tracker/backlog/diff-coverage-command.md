# A command that reports uncovered changed lines

Status: needs-triage

Raised by the 2026-12-22 retro.

## Problem

Codecov's patch target is 100% (`.codecov.yml`), but `bake test` reports no coverage of the changed lines, so gaps show only on the pull request.

## Evidence

Four sightings from 2026-12-15 to 2026-12-21. One run computed it by hand from `coverage.xml` and `git diff -U0`.

## Proposal

A command in this repo's `bakefile.py` that runs `diff-cover` on `coverage.xml` against `main`. It reports and does not fail: Codecov merges the uploads of every OS, so one local run misses lines that CI counts.
