# Renovate bumps miss the pin sources

Label: Automated checks
Seen: 2026-12-19
Seen: 2026-12-22

Renovate's action bumps edit the generated `.github/workflows/*.yml` but not the pin sources (`src/bakelib/spaces/github_actions/managed/`, `src/bakelib/spaces/python/space.py`), so the next managed-content refresh undoes them, and its `uv_build` bump missed `examples/python-package/pyproject.toml`. `bake update` covers both.

The zerv workflow pins have the same gap: they live in four templates under `src/bakelib/spaces/github_actions/zerv_flow_jobs/`, while Renovate edits only the generated `ci.yml` and `cd.yml`.
