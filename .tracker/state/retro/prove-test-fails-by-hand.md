# Proving a new test fails without its fix is done by hand

Label: Repeated work
Seen: 2026-12-21
Seen: 2026-12-21

One run edited `src/bakelib/utils/data_branch.py` by hand and restored it; another ran `git stash push -- src/`, the tests, then `git stash pop`.
