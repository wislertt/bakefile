# The steering check should accept paths a shipped class manages

Status: needs-triage

Label: Automated checks. Sightings: 2026-12-15, 2026-12-20, 2026-12-23.

`_dead_path_problems` in `src/bakelib/factories/steering_check.py` fails on a code span that names a path this repo does not have, although a shipped class manages that path downstream:

- 2026-12-15: `.github/settings.yml` in `docs/site/bakelib/managed-content.mdx` (passes since PR 218, when this repo got the file).
- 2026-12-20: `.github/workflows/regressed-in.yml` in the same doc.
- 2026-12-23: a `src/bakelib/factories/_docs/` file for a new optional class could not get its Steering map row before `bakefile.py` listed the class.

The docs work around it by splitting the path, such as "`settings.yml` in `.github/`".
