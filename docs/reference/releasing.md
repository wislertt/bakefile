# Betas and release candidates

A [beta](./GLOSSARY.md) lets a downstream repo try breaking changes before they reach `main`; a [release candidate](./GLOSSARY.md) is optional, for when a beta needed large fixes. The `deploy-pypi` job in `.github/workflows/ci.yml` uploads one to PyPI on every push to a pull request from `develop` or a `release/N` branch that carries the `pre-release` label, under the same condition that creates the pre-release tag. PyPI versions are permanent, and the job does not wait for the test or lint jobs, so the order below matters.

**The branches:**

```text
feature PRs ──squash──▶ develop
develop ──PR, pre-release label──▶ main        beta:              0.0.95b1.post3, then the final release
```

`develop` lives for one feature effort: create it from `main`, and delete it once it reaches `main`. To add a release candidate, open `release/N` from `develop` and its pull request into `main` instead: it publishes `0.0.95rc1.post3`.

**Publishing:**

1. Open the pull request (`develop` into `main` for betas, or `release/N` into `main` for release candidates) without the label and get CI green.
2. Add the `pre-release` label and rerun the ci workflow. That run publishes the first one.
3. From then on every push to the pull request publishes a new one, a merged ticket branch included. Remove the label to pause publishing, and add it again to resume.
4. To release, remove the label and squash-merge the pull request into `main`.

Release notes come from the commit messages (`.releaserc.mjs`, angular preset), so a spec line asking the release note to list a breaking change means the squash commit's `BREAKING CHANGE:` footer.

The version is zerv's as it comes: the next patch, then `b1` on `develop` or `rc` plus the branch number on `release/N`, then `post` plus the commit distance, for example `0.0.95b1.post3` or `0.0.95rc1.post3`. PEP 440 orders them beta, release candidate, final. Published versions have gaps. A beta or release candidate gets its git tag and no GitHub release.
