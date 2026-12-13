# 09: bakefile's first trusted-publishing release

Status: ready-for-human

**What to build:** The integration branch lands and bakefile releases through the generated deploy jobs with no token, proving the change on bakefile before any other repo moves.

**Blocked by:** 01, 02, 03, 04, 05, 06, 07, 08

- [ ] The integration branch is merged to `main`
- [ ] The release's `cd.yml` run builds once and `deploy-pypi` uploads by trusted publishing; `deploy-test-pypi` uploads the same files
- [ ] `bake check-deploy --registry pypi --version V` with the release's `dist/` passes
- [ ] A `pre-release` labelled PR uploads to TestPyPI from `ci.yml`
