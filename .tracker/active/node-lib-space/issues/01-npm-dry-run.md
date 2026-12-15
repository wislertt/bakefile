# 01: npm dry run through NodeLibSpace

Status: ready-for-agent

**Blocked by:** None (can start immediately)

**What to build:** A Library maintainer subclasses `NodeLibSpace`, implements its three hooks (`_npm_packages`, `_npm_publish_phases`, `_npm_rehearse`), and runs `bake deploy --registry npm --dry-run`. It checks the version, checks the npm CLI, packs every Publish phase and prints each publish in phase order with its dist-tag, uploading nothing. See the spec's Implementation Decisions for placement, registries and version rules.

- [ ] `NodeLibSpace` subclasses `BaseLibSpace`, is exported from `bakelib`, and adds `npm` and `local-npm` to the publish registries, the publisher lookup and the registry jobs (`local-npm`: no permissions, per-target artifacts; `npm`: `id-token: write`, per-target artifacts, reusable).
- [ ] Each hook fails with bakelib's "method not available" error when a subclass does not implement it.
- [ ] `NpmPublisher` accepts `npm` and `local-npm`, uses the semver format and needs a version; it is ported as is, with no `Publisher` redesign.
- [ ] `npm-version-check` refuses a version with `+` build metadata before packing.
- [ ] `npm-cli-check` refuses an npm older than 11.5.1, also in a dry run, and accepts 11.5.1 and later.
- [ ] The dry run prints every publish in phase order, `pre-release` for a prerelease version and `latest` for a release, and uploads nothing.
- [ ] The GitHub event name is read through `bake_settings`, not the environment directly.
- [ ] No docstrings; `bake lint` passes, including complexipy.
- [ ] Tests drive `deploy` on a test Space with fake tarballs and a fake `npm` at `ctx.run`.
