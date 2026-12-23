# Betas and release candidates

A [beta](./GLOSSARY.md) lets a downstream repo try breaking changes before they reach `main`; a [release candidate](./GLOSSARY.md) is optional, for when a beta needed large fixes. The `deploy-pypi` job in `.github/workflows/ci.yml` uploads one to PyPI on every push to a pull request from `develop`, a `beta/N` or a `release/N` branch that carries the `pre-release` label, under the same condition that creates the pre-release tag. PyPI versions are permanent, and the job does not wait for the test or lint jobs, so the order below matters.

**The branches:**

```text
feature PRs ──squash──▶ develop
develop ──PR, pre-release label──▶ main        beta:              0.0.95b1.post3, then the final release
```

`develop` lives for one feature effort: create it from `main`, and delete it once it reaches `main`. To add a release candidate, open `release/N` from `develop` and its pull request into `main` instead: it publishes `0.0.95rc1.post3`. To number a beta series past `b1`, or run a second beta line beside `develop`, open `beta/N` the same way: it publishes `0.0.95b2.post3` for `beta/2`. Put the number in the name: zerv gives `beta/<name>` a 5-digit hash as its beta number, such as `b48213`, which sorts above every numbered beta and stays on PyPI. Do not open `beta/1`: it publishes the same versions as `develop`, and a published version cannot be reused.

**Publishing:**

1. Open the pull request (`develop` or `beta/N` into `main` for betas, or `release/N` into `main` for release candidates) without the label and get CI green.
2. Add the `pre-release` label and rerun the ci workflow. That run publishes the first one.
3. From then on every push to the pull request publishes a new one, a merged ticket branch included. Remove the label to pause publishing, and add it again to resume.
4. To release, remove the label and squash-merge the pull request into `main`.

Release notes come from the commit messages (`.releaserc.mjs`, angular preset). A breaking change lists under "BREAKING CHANGES" from a `!` header, such as `feat(scope)!:`, or a `BREAKING CHANGE:` footer, which also carries its own text; a release stays a patch. Only `#` and a number links as an issue.

**Announcing a breaking change:** mark the title with `!`, name each rename in the commit message, and give a warning period only for commands.

The version is zerv's as it comes: the next patch, then `b1` on `develop`, `b` plus the branch number on `beta/N` or `rc` plus the branch number on `release/N`, then `post` plus the commit distance, for example `0.0.95b1.post3` or `0.0.95rc1.post3`. PEP 440 orders them beta, release candidate, final. Published versions have gaps. A beta or release candidate gets its git tag and no GitHub release.
