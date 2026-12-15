# 02: Real npm upload

Status: ready-for-agent

**Blocked by:** 01

**What to build:** `bake deploy --registry npm` in GitHub Actions uploads every Publish phase in order by trusted publishing, skipping what npm already has and waiting until npm serves each phase before the next, so a re-run after a partial failure finishes the release.

- [ ] Each package is looked up with `npm view --prefer-online` before upload; a package npm has is reported skipped.
- [ ] Only `E404` reads as absent; any other failed lookup fails the upload instead of publishing.
- [ ] A publish npm refuses for a version it then serves counts as a skip.
- [ ] Before each later phase, every package of the previous one must be served, checked every 10 s for at most 600 s; a package never served fails before the next phase.
- [ ] A `latest` version is refused when the GitHub event is `pull_request`, before packing; a prerelease on a pull request publishes under `pre-release`.
- [ ] A real upload outside GitHub Actions is refused with a hint to pass `--dry-run`.
- [ ] Every publish passes `--access public` and the npm registry URL.
- [ ] A unit test shows a second full publish skips every package (the idempotency guarantee).
