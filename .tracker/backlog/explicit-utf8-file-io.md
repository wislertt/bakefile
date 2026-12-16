# Read and write text files as UTF-8 everywhere

Status: needs-triage

Raised on 2026-12-16: a test that read a UTF-8 file with a bare `read_text()` failed in CI on Windows with Python 3.11 to 3.14, where the default is the Windows code page. Python 3.15 defaults to UTF-8.

## Problem

About 30 `read_text()` and `write_text()` calls in `src/` pass no `encoding`, so they can garble or reject non-ASCII text on Windows before 3.15. Among them are calls on users' own files: `pyproject.toml`, `Cargo.toml`, `package.json`, `bakefile.py`. List them with `grep -rnE '(read|write)_text\(' src | grep -v encoding`. No user has reported a failure.

## Work

- Pass `encoding="utf-8"` in each call, after checking that no file is meant to use the platform's encoding.
- Add a check that stops new ones. Ruff's preview rule `PLW1514` finds some calls, but missed the test line that failed. Running the unit tests once under a non-UTF-8 locale catches it on macOS: `LC_ALL=en_US.ISO8859-1 PYTHONUTF8=0 uv run pytest <path>`.
