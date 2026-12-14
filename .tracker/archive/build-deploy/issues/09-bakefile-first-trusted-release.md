# 09: bakefile's first trusted-publishing release

Status: resolved

**What to build:** The integration branch lands and bakefile releases through the generated deploy jobs with no token, proving the change on bakefile before any other repo moves.

**Blocked by:** 01, 02, 03, 04, 05, 06, 07, 08

- [x] The integration branch is merged to `main`
- [x] The release's `cd.yml` run builds once and `deploy-pypi` uploads by trusted publishing; `deploy-test-pypi` uploads the same files
- [x] `bake check-deploy --registry pypi --version V` with the release's `dist/` passes
- [x] A `pre-release` labelled PR uploads to TestPyPI from `ci.yml`

## Comments

2026-12-14: v0.0.111 shipped. [wislertt/bakefile#205](https://github.com/wislertt/bakefile/pull/205) merged to `main`. In `cd.yml` run 49188926054, `build` ran once, `deploy-pypi` ran `uv publish --trusted-publishing always`, and `deploy-test-pypi` succeeded. `bake check-deploy --registry pypi --version 0.0.111` with that run's `dist/` passed.
