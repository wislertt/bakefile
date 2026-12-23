# A test that refuses `/` path literals in expected output

Status: needs-triage

Raised by the 2026-12-22 retro.

## Problem

A test that compares command output with a `/` path literal passes on macOS and Linux and fails on Windows, which prints `\`. Only CI runs Windows. Guideline 6 of `tests/README.md` already states the rule, and tests still break it.

## Evidence

Three sightings, two on 2026-12-20 and one on 2026-12-21. The last was the reverse case: `str()` where the code needed `as_posix()`.

## Proposal

A unit test that parses the files under `tests/`, as `tests/unit/test_text_encoding.py` does for `src/`. It fails on a string literal that starts with a word bake prints before a `Path`, such as `Refused` or `Kept`, and holds a `/` path.

- Survey the messages that print a `Path` first, to build the word list. A search for `Refused`, `Kept`, `Moving`, `Removed` and `Wrote` found no such literal left in `tests/`.
- It does not catch the `str()` case.
