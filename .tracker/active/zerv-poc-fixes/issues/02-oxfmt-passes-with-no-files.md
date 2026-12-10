# The oxfmt lint step passes in a folder with no file it formats

Type: task
Status: resolved

## What to build

`_oxfmt()` in `src/bakelib/spaces/base/_lint.py` runs `oxfmt "**/*.{<OXFMT_SUFFIXES>}"`, which exits 2 when the glob matches nothing (a `rust/` crate folder). Pass `--no-error-on-unmatched-pattern`. Check the `oxfmt` check variant of the step, if any, gets the same flag.

## Acceptance criteria

- [ ] The oxfmt step's command carries `--no-error-on-unmatched-pattern`
- [ ] A test covers the command, and `bake lint` in a folder with no matching file passes the step
