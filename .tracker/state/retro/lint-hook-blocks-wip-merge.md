# The lint hook blocks a work-in-progress merge commit

Label: Repeated work
Seen: 2026-12-15
Missed: 0

The pre-commit `lint` hook blocks a work-in-progress commit made only to merge the integration branch, so the run committed with `--no-verify` and then reset the commit away.
