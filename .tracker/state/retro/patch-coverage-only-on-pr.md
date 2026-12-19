# Patch coverage is checked only on the pull request

Label: Automated checks
Seen: 2026-12-15
Seen: 2026-12-17

Codecov's patch target is 100% (`.codecov.yml`), and `bake test` reports no per-patch coverage, so untested lines show only on the PR: 16 in `src/bakelib/spaces/node/`, and `list_git_clean_candidates` in `src/bakelib/bakebooks/misc/clean.py`, which an autouse unit stub replaces. A `diff-cover` check against `main` would catch it locally.
