# Three real shapes on the prototype

Type: prototype
Status: open
Blocked by: 02, 03, 04

## Question

Does the mechanism from the earlier tickets carry three real commands without private overrides, instance state for parameters, or a step that only works inside the full run?

Rewrite each on `prototype/stepped-commands`, as a bakebook that prints its commands instead of running them:

1. **A library with a per-target build and three registries** (zerv's publish, in [personal repos](../research/personal-repos.md)): eleven things in one body today, with `--target` handed over through instance state, a build needed before the version can be computed, one target that also makes the sdist, and a Linux-only check. As `build` and `deploy`: a matrix leg runs `bake build --version V --target T`, one job runs `bake deploy --registry R` on the collected `dist/`.
2. **A container service** ([patterns from service repos](../research/service-repo-patterns.md)): `build` is image build then push, `deploy` is the release under impersonation, `bd` passes one resolved version to both, and a longer deploy passes an image digest between steps.
3. **Infrastructure with a saved plan**: `build` is clean, init, plan (with validate and show wanted between plan and apply), `deploy` is apply, each also wanted alone.

For each, record what read well, what needed a workaround, and what the mechanism still lacks. Anything lacking becomes a new ticket or a change to an earlier answer.
