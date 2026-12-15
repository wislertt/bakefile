# 04: Rehearsal on local-npm

Status: ready-for-agent

**Blocked by:** 02

**What to build:** `bake deploy --registry local-npm` runs a Rehearsal: start a throwaway Verdaccio, publish every Publish phase to it, then install and run the package through `_npm_rehearse`. The container is always removed. Zerv's publisher self-test (`npm-publish-partial`, `npm-publish-again`) is not ported, but a subclass can add it.

- [ ] Steps in order: the three checks and pack from 01, then `verdaccio-start`, `npm-publish`, `npm-rehearse`, inside a context that removes the container even after a failed step.
- [ ] Verdaccio runs from an image pinned by digest, with no uplinks, anonymous publish, a free localhost port and a temp npmrc, and is pinged until ready.
- [ ] A pull request rehearses a `latest` publish (`local-npm` is exempt from the pull request refusal).
- [ ] A failing `_npm_rehearse` fails the deploy.
- [ ] `deploy --registry local-npm --dry-run` starts no container and prints the publishes.
- [ ] `bake -n deploy --registry local-npm` lists the Rehearsal steps in order and runs nothing.
- [ ] A seam lets a subclass add one step between `verdaccio-start` and `npm-publish` and one after `npm-publish` (steps order only by `after`); a test Space adds both and they run in place.
- [ ] No test starts Docker; the container is faked at `ctx.run`.
