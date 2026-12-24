# No e2e test covers a monorepo or the release age

Label: Automated checks
Seen: 2026-12-23
Seen: 2026-12-24

`tests/e2e/bakelib/` has no monorepo test, so `bake foreach` and the root's `bake clean` against the built wheel are checked only by drives. The release age drives in `.agents/skills/verify-bakefile/features/` need no network, so an e2e test could take them over.
