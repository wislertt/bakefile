# The steering check rejects a path that only downstream repos have

Label: Automated checks
Seen: 2026-12-15
Seen: 2026-12-20 (`dora/debriefs/2026-12-20-05-implement.md`)

`_dead_path_problems` in `src/bakelib/factories/steering_check.py` failed `docs/site/bakelib/managed-content.mdx` on the code span `.github/settings.yml`, because this repo had `.github/` but not that file. The docs write "`settings.yml` in `.github/`" instead. This repo has the file since PR 218, so that path passes now, but another path that only downstream repos have still fails.

It failed again on `.github/workflows/regressed-in.yml` in the same doc, a workflow only downstream repos render.
