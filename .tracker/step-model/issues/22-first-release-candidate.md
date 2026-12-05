# 22: First release candidate

Spec: [step model](../spec.md). Decision detail: [rc release to PyPI](09-rc-release-to-pypi.md).

**What to build:** The whole step model is published as a beta from `develop`, then as the first release candidate from `release/1` and tried in a work repo, before it reaches `main`.

**Blocked by:** 11, 21, 30, 31

**Status:** ready-for-human

- [ ] zerv (`bakefile>=0.0.42a0`) and data-kit (`bakefile[lib]>=0.0.60a0`) have final-version lower bounds.
- [ ] CI is green on the pull request from `develop` into `release/1`, the `pre-release` label is added and the run is rerun.
- [ ] A beta (`0.0.95b1.postM`) is on PyPI with its git tag, and a work repo pins it and runs lint, setup-dev and update.
- [ ] `develop` squash-merges into `release/1`; CI is green on the pull request from `release/1` into `main`, the `pre-release` label is added and the run is rerun.
- [ ] The release candidate is on PyPI under zerv's version and has its git tag.
- [ ] A work repo pins the exact version and runs lint, setup-dev and update.
- [ ] `mise use -g 'pipx:bakefile[extras=locked]@<version>'` installs the exact release candidate (confirmed or recorded as not working).

## Comments

- 2026-12-05: replaced by the 0.0.95 beta trial (`.tracker/.scratch/beta-0.0.95/spec.md`, untracked): betas from the pull request from `develop` into `main`, no `release/1`, rc optional. Resolve this ticket when the trial ends.
