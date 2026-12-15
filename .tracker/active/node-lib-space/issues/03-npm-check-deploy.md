# 03: check-deploy --registry npm

Status: ready-for-agent

**Blocked by:** 01

**What to build:** `bake check-deploy --registry npm` confirms every package of every Publish phase is on npm at the version, polling through npm's publish lag, without needing build artifacts.

- [ ] `lookup_release` gains an npm branch that keeps a scoped name's `@` and encodes its `/`, and returns a release with no file hashes.
- [ ] Package names come from `_npm_packages`, so nothing is packed.
- [ ] Missing packages and failed lookups (a 5xx or a network error) are retried every 10 s for at most 600 s.
- [ ] Each package is reported `Present`, `Missing` or `Lookup failed` with the error; any unconfirmed package fails the command.
- [ ] The version checked is the semver one npm publishes.
- [ ] Under `bake -n` it prints what it would check and makes no request.
- [ ] Tests reuse the existing registry fake from the Library Space tests.
