# Three real shapes on the prototype

Type: prototype
Status: resolved
Blocked by: 02, 03, 04

## Question

Does the mechanism from the earlier tickets carry three real commands without private overrides, instance state for parameters, or a step that only works inside the full run?

Rewrite each on `prototype/stepped-commands`, as a bakebook that prints its commands instead of running them:

1. **A library with a per-target build and three registries** (zerv's publish, in [personal repos](../research/personal-repos.md)): eleven things in one body today, with `--target` handed over through instance state, a build needed before the version can be computed, one target that also makes the sdist, and a Linux-only check. As `build` and `deploy`: a matrix leg runs `bake build --version V --target T`, one job runs `bake deploy --registry R` on the collected `dist/`.
2. **A container service** ([patterns from service repos](../research/service-repo-patterns.md)): `build` is image build then push, `deploy` is the release under impersonation, `bd` passes one resolved version to both, and a longer deploy passes an image digest between steps.
3. **Infrastructure with a saved plan**: `build` is clean, init, plan (with validate and show wanted between plan and apply), `deploy` is apply, each also wanted alone.

For each, record what read well, what needed a workaround, and what the mechanism still lacks. Anything lacking becomes a new ticket or a change to an earlier answer.

## Answer

Resolved on 2026-12-09 with the developer. Yes: all three shapes run on the mechanism from [Selection beyond tiers](02-selection-beyond-tiers.md), [Joining stepped commands](03-joining-stepped-commands.md) and [A context that spans steps](04-context-that-spans-steps.md), with no private override, no instance state for a parameter, and no step that only works inside the full run.

The trials are on the branch `prototype/stepped-commands`, in `scripts/prototype/stepped_commands/`: `_shape_library.py`, `_shape_service.py` and `_shape_infra.py`. Run one with `bake -C scripts/prototype/stepped_commands -f <file> [-b <book>] <command>`.

### What the mechanism still lacks

Two gaps, both where commands or Spaces are combined. Each has a workaround that runs today, and each is a new ticket:

- **A step or a context that two member commands share** is an error in a join, so the trial named them apart and the work runs twice: [A step or context shared by two member commands](11-shared-step-or-context-in-a-join.md).
- **An option only one Space knows** cannot travel through a builder chain that two Spaces share: [An option only one Space knows](12-option-only-one-space-knows.md).

### What the spec must carry

- A step the builder leaves out (one matrix leg only, or not in CI) does not exist in that run, so `--include` on it says "matches no step".
- A context can depend on a step: opening it must follow the "fails naming the command to run first" convention too.
- A shared value is resolved in the joined command's body only when that needs no step. When it does (a version tool that must be built first), the joined command passes the unresolved value to each member command and the computed one lives on `self`. A note on [Joining stepped commands](03-joining-stepped-commands.md) says so.
- A part of a joined command is either a plain command whose method is a step (the answer of Joining stepped commands) or a stepped command of one step, which can then be a member command and gets `--plan`. Both work. A part that has parts of its own (`validate`) is a stepped command.
- A joined command of one member (`deploy` as `join(self.apply(env))`) is allowed and gives the phase `deploy:apply`.
- One member command with tiers puts the `TIER` column on the whole joined plan.
- No helper for renaming a member command's tier is needed: the question Joining stepped commands left open.
- A step that only reports on another (`warning` after `sync-jobs`) says so when run alone.
- A phase with no step is not shown in the plan.
- `build`, `deploy` and `bd` all set `fail_fast=True`. The spec should say a build or a deploy wants it on.

### For the adoption seed

- A library's `build` and `deploy` work across a matrix: shape 1 below.
- One `build` and one `deploy` serve a project that is a library and a service at once, when a base owns the commands, their phases and the version bump, and each Space adds steps through `super()`: shape 2 below.
- `--publish/--no-publish` becomes `--exclude 'wheel-*'`.
- A `deploy` with no `--version` can read it off what `build` left (the image label), which answers "What `bake deploy` does without `--version`" for a service. The simple service in the trial still releases `latest`.
- `bd --registry crates` builds a wheel nobody uploads: CI would call `bake deploy --registry crates` alone.

### Shape 1, the library

Trial: `scripts/prototype/stepped_commands/_shape_library.py` on `prototype/stepped-commands`, books `bakebook` and `naive`.

Read well:

- `--target` reaches the step through the builder (`partial(self._wheel, target)`). No instance state.
- The matrix split works across processes: `bake build --version V --target T` in one, `bake deploy --registry test-pypi` in another. On an empty `dist/` the `upload` step fails with "dist/ has no wheel. Run 'bake build' first."
- A version that exists only after a step ran needs nothing new, because a context is created when it opens, after `version-tool` ran.
- The crate's second bump is a context on the crate's `deploy` only.
- `bd` is one line: `join(self.build(version, target), self.deploy(version, registry))`.

Needed a workaround:

- A step two member commands share clashes in a join. `build` and a crate `deploy` both need `version-tool` before their bump, and `bd` says "Step 'version-tool' is in both 'build' and 'deploy', so they cannot be joined." The trial renamed one to `crate-version-tool`, so `bd --registry crates` builds the tool twice. It is now [A step or context shared by two member commands](11-shared-step-or-context-in-a-join.md).
- `bd` cannot resolve in its body a version that needs a built tool. It passes the unresolved `--version` to both member commands, and the computed value lives on `self`. A note on [Joining stepped commands](03-joining-stepped-commands.md) says the spec states both forms.

Accepted, with a sentence in the spec:

- A step for one leg only (`sdist`, `libc-check`) is left out by the builder, so `--include sdist` on another target says "--include 'sdist' matches no step."

Smaller:

- A context can depend on a step: `bake build --no-tiers --include wheel` with no `--version` opens the bump before `version-tool` ran. The "fails naming the command to run first" convention must cover a context's opening.
- `bd --registry crates` builds a wheel nobody uploads. An adoption matter: CI would call `bake deploy --registry crates` alone.
- All three commands set `fail_fast=True`. The default suits lint; a build or a deploy probably always wants it on.
- Not tried: the Linux check on a host build with no `--target`.

### Shape 2, the container service

Trial: `scripts/prototype/stepped_commands/_shape_service.py`, books `bakebook` (the simple service), `platform` (the service plus a wheel and the long Helm deploy) and `wheel` (the library alone).

Layout: a base class owns `build`, `deploy` and `bd`, their phases and the version bump. `Service`, `Wheel` and `Platform(Service, Wheel)` each add to the same `Steps` through `super()._get_build_steps(version)` and `super()._get_deploy_steps(version)`, as `_get_lint_steps` does today. None of them rewrites a command.

Read well:

- One `build` and one `deploy` carry a wheel and an image. `Platform` writes no build code at all: the wheel step and the image step both land in the base's `package` phase, inside the base's one version bump.
- A child grows the parent's deploy without replacing it: three new phases with `add_checkpoint`, ten steps with `add`, the parent's `release` step swapped with `replace`, and the parent's impersonation widened with `replace_context("impersonation", phases=("configure", "sync"))`.
- Phases from two Spaces merge into one order: `Wheel` adds `publish` before `release`, `Platform` adds `configure` before `release`, and the result is prepare, publish, configure, release, verify, sync, report.
- The `--publish/--no-publish` flag goes away: CI runs `bake deploy --exclude 'wheel-*'`.
- The last part alone is `bake deploy --no-tiers --include sync-jobs`. Both contexts open around it and close after it, with no extra code.
- The digest, the values file path and the sync's result live on `self`. `bake deploy --no-tiers --include release` computes the digest and renders the values file itself.
- The version read off the built image needs nothing new: the context reads it when it opens, in a second process, and fails with "No built image. Run 'bake build' first, or pass --version." when there is none.
- `bd` resolves the version once in its body and passes it to both member commands.

Needed a workaround:

- An option only one Space knows cannot travel through the builder chain. `Wheel` wants `--registry`, but `Service._get_deploy_steps(version)` calls `super()` with the version alone. The trial made the registry a field of the bakebook. This is the largest finding of the shape: the library shape passes `--target` and `--registry` through the builder, and that stops working once two Spaces share one command.
- The same version bump is two contexts under `bd`: `version` on `build` and `deploy-version` on `deploy`, named apart because a context name in both member commands is an error. The file is written, restored, and written again. It is the shared-step finding of shape 1, for a context.
- The step that does nothing in CI (`image-push`) is left out by the builder, so `--include image-push` in CI says "matches no step". The same as shape 1's one-leg steps.

Smaller:

- `bd --plan` runs `git describe`, because the body of `bd` resolves the version while it builds the steps.
- A phase with no step is not shown in the plan (`prepare` on the simple service).
- `warning` alone has no sync result, so it prints "no sync in this run: nothing to warn about". A step that only reports on another is not useful alone.
- The simple service's `deploy` with no `--version` still releases `latest` while its `build` computes a version, as the surveyed repos do. `Platform` fixes it by overriding one method.
- The last part as a command of its own was not written: `--no-tiers --include sync-jobs` is longer to type than `bake sync`.

Decided by the developer on 2026-12-09:

- The option only one Space knows is a new grilling ticket: [An option only one Space knows](12-option-only-one-space-knows.md).
- The bump that is two contexts under `bd` goes into the shared-step ticket from shape 1, which covers a step and a context that two member commands share.

### Shape 3, infrastructure with a saved plan

Trial: `scripts/prototype/stepped_commands/_shape_infra.py`, books `bakebook` (one module), `strict` (a child adds a fifth validate part) and `stack` (three modules, planned and applied in parallel).

Layout: every part is a stepped command (`clean`, `init`, `plan`, `show`, `validate`, `apply`), and the larger ones are joins: `build` is `join(self.clean(), self.init(env), self.plan(env))`, `deploy` is `join(self.apply(env))`, `bd` is `join(self.build(env), self.deploy(env))`, and `bd --review` puts `validate` and `show` between the two.

Read well:

- CI's five lines need no flag: `bake init`, `bake plan`, `bake validate`, `bake show`, `bake apply`. Leaving out `clean` is just not calling it, or `bake build --exclude clean`.
- A join of joins works unchanged: `bd` shows the phases `build:clean`, `build:init`, `build:plan`, `deploy:apply`.
- `--env` reaches every part through the arguments of the commands. No instance state.
- The saved plan travels on disk. `show`, `validate` and `apply` in a second process fail with "No saved plan for dev. Run 'bake plan --env dev' first." when it is missing: one command to name, because every part is a command.
- The hook for a child's fifth validate part is the builder: `super()._get_validate_steps(env)` plus one `add`. It shows up in `bd --review` with no further code.
- Validate and show between plan and apply are a parameter of `bd` that picks the member commands. With `fail_fast`, a failed validate part skips `apply`.
- The multi-module variant overrides two builders with one parallel step per module. `--concurrency 2` is the parallelism cap, and `bake plan --no-tiers --include plan-database` is one module alone.
- `validate` has a `slow` tier (the policy check). In `bd --review` the steps of the members with no tiers take `fast`, and `bd --review -s` adds the policy check. No helper for renaming a member's tier was needed.

Needed a workaround:

- A part must be a stepped command to be joined, also when it is one step. `clean`, `init`, `show` and `apply` are each a `Steps` of one step, with a phase and a step of the same name. A plain `@command` cannot be a member. The other layout, from the answer of [Joining stepped commands](03-joining-stepped-commands.md), keeps them plain commands and uses their methods as steps. Accepted by the developer: both stay, with a sentence in the spec.
- `deploy` is `join(self.apply(env))`, a join of one member, so that its phase reads `deploy:apply` and not a bare `apply`.

Smaller:

- One member with tiers puts a `TIER` column and the `TIERS` line on the whole of `bd --review`, where `clean`, `init`, `plan` and `apply` all say `fast`.
- `validate` does not set `fail_fast` (all its parts should report), but inside `bd` it runs under `bd`'s `fail_fast`. A join has one setting.
- Not tried: `unlock` (a plain command, nothing to learn), and an `apply` that reads its own output for markers (inside one step's function).
- The trial's `stack` book fails on `bd --review`, because its `validate` and `show` still read the one-module plan file. A fault of the trial, not of the mechanism: a child that splits `plan` must also override what reads the plan.
