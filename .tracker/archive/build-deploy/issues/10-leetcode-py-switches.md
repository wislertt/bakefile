# 10: leetcode-py switches

Status: resolved

**What to build:** leetcode-py releases through the generated deploy jobs by trusted publishing. The work happens in leetcode-py; this ticket tracks it.

**Blocked by:** 09

- [x] leetcode-py's bakelib is bumped to the release from ticket 09 and synced; `publish.yml` is gone and the deploy jobs are rendered
- [x] PyPI and TestPyPI trusted publishers are registered for leetcode-py's workflows that deploy
- [x] Any `bake publish` or `bake assert-deploy` call in leetcode-py is replaced
- [x] A real release succeeds by trusted publishing, and `check-deploy` passes against it

## Comments

2026-12-14: done. leetcode-py's `main` requires `bakefile[lib]>=0.0.111`, has `build.yml` and no `publish.yml`, and calls neither `bake publish` nor `bake assert-deploy`. `cd.yml` run 49190273073 released 1.0.26 with `uv publish --trusted-publishing always` to PyPI and TestPyPI, so both trusted publishers are registered. `bake check-deploy --version 1.0.26` with that run's `dist/` passed for `--registry pypi` and `--registry test-pypi`.
