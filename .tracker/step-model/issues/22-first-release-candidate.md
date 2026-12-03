# 22: First release candidate

Spec: [step model](../spec.md). Decision detail: [rc release to PyPI](09-rc-release-to-pypi.md).

**What to build:** The whole step model is published as the first release candidate from `release/1` and tried in a work repo, before it reaches `main`.

**Blocked by:** 11, 21, 30, 31

**Status:** ready-for-human

- [ ] zerv (`bakefile>=0.0.42a0`) and data-kit (`bakefile[lib]>=0.0.60a0`) have final-version lower bounds.
- [ ] CI is green on the `release/1` pull request, the `pre-release` label is added and the run is rerun.
- [ ] The release candidate is on PyPI under zerv's version and has its git tag.
- [ ] A work repo pins the exact version and runs lint, setup-dev and update.
- [ ] `mise use -g 'pipx:bakefile[extras=locked]@<version>'` installs the exact release candidate (confirmed or recorded as not working).
