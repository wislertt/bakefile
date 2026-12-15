# 03: check-deploy --registry npm

Status: resolved

**Blocked by:** 01

**What to build:** `bake check-deploy --registry npm` confirms every package of every Publish phase is on npm at the version, polling through npm's publish lag, without needing build artifacts.

- [x] `lookup_release` gains an npm branch that keeps a scoped name's `@` and encodes its `/`, and returns a release with no file hashes.
- [x] Package names come from `_npm_packages`, so nothing is packed.
- [x] Missing packages and failed lookups (a 5xx or a network error) are retried every 10 s for at most 600 s.
- [x] Each package is reported `Present`, `Missing` or `Lookup failed` with the error; any unconfirmed package fails the command.
- [x] The version checked is the semver one npm publishes.
- [x] Under `bake -n` it prints what it would check and makes no request.
- [x] Tests reuse the existing registry fake from the Library Space tests.
