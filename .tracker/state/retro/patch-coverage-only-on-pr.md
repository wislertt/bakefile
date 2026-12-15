# Patch coverage is checked only on the pull request

Label: Automated checks
Seen: 2026-12-15
Missed: 0

Codecov's patch target is 100% (`.codecov.yml`), and `bake test` reports no per-patch coverage, so 16 untested lines in `src/bakelib/spaces/node/` showed only on PR 212. A `diff-cover` check against `main` would catch it locally.
