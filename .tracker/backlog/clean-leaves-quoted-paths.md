# `bake clean` leaves a gitignored file with a non-ASCII name

Status: needs-triage

Seen while reviewing the 2026-12-17 pending-migrations and clean dry-run fix; not caused by it.

## Problem

- With git's default `core.quotePath=true`, `git clean -fdX -n` prints a non-ASCII path quoted and octal-escaped: `café.log` shows as `Would remove "caf\303\251.log"`.
- `remove_git_clean_candidates` in `src/bakelib/bakebooks/misc/clean.py` takes the text after `Would remove ` as the path, so it gets `"caf\303\251.log"`, quotes included. That path does not exist: a real `bake clean` prints `- Removing "caf\303\251.log"`, removes nothing and reports no error, and `café.log` stays. `bake -n clean` lists the same escaped name.
- Exclude patterns match against the escaped text too, so a pattern naming the real file would not skip it.
- Reproduced on 2026-12-17 in a throwaway git repo with `.gitignore` `*.log` and files `café.log` and `plain.log`: `plain.log` was removed, `café.log` was left.

## Proposal

- Read the candidates unquoted, for example `git -c core.quotePath=false clean -fdX -n` (still quotes names with control characters or a `"`), or `git ls-files --others --ignored --exclude-standard --directory -z` for NUL-separated raw paths. Decide which one keeps the dry-run output readable.
- Add a case with a non-ASCII name to the integration test `tests/integration/fixtures/bakelib/test_clean.py` and the e2e cells in `tests/e2e/bakelib/test_clean.py`.
