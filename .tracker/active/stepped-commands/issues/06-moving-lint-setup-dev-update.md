# Moving lint, setup-dev and update onto the decorator

Type: grilling
Status: resolved
Blocked by: 01

## Question

Do `lint`, `setup-dev` and `update` move onto the decorator in the same spec, and what does the decorator need for the two that do work around the run?

- `lint` only calls `run_stepped`, so it moves as is.
- `setup-dev` announces the command, filters the steps by platform and passes `around=` (`src/bakelib/spaces/base/_tools.py`).
- `update` plans, splits the plan at `post`, and hands the rest to a second bake process through `then=`.

Decide: `before`/`then`/`around` hooks on the decorator, the two staying hand-written on `run_stepped`, or [A context that spans steps](04-context-that-spans-steps.md) covering part of it. Also decide whether the `params` options stay exported for a hand-written stepped command.

## Answer

Resolved on 2026-12-09 with the developer. All three move in the mechanism spec. `lint` and `setup-dev` go onto the decorator, which gains no hook. `update` stays hand-written on the runner's lower pieces.

### Decisions

- **`lint`** is the plain case: `@stepped_command(help=...)` returning `self._get_lint_steps()`.
- **No `before=`, `then=` or `around=` on the decorator.** No real shape in [Three real shapes on the prototype](05-three-real-shapes.md) needed one, and each use bakelib has today gets another home below.
- **`around=` goes, from the runner too.** Its one use, setup-dev's and update's platform handling, becomes a context over the `platform` phase. The builder adds it only on an unsupported platform: `steps.add_context("unsupported-platform", self._platform_dry_run, phases=("platform",))`. A supported platform gets no `open` and `close` rows. This answers what [A context that spans steps](04-context-that-spans-steps.md) left open.
- **The dry run is by phase, not by tier.** Every step at the `platform` phase runs as a dry run on an unsupported platform. In bakelib these are the platform-tier steps. A child's platform-tier step at another phase runs for real, and a project-tier step at `platform` becomes a dry run.
- **`_platform_steps_alone_if_unsupported` goes.** The dry-run override is process-wide, and the context opens and closes at a phase edge, where no step is running, so parallel steps inside are safe.
- **The platform lines**: when the context opens it adds its warning to the run summary (`ctx.summary.warning`) and prints "Detected platform: linux" inside its `open unsupported-platform` row. `--plan` shows the `open` and `close` rows. On a supported platform nothing is printed, so the "Detected platform: macos" line under `-v` goes.
- **The announcement stays in the body.** The decorated `setup_dev` calls `self._announce_stepped_command()` before it returns the steps, so the line prints on `--plan` as today. This is the one written exception to "the method builds and runs nothing": a body may print a line that changes nothing.
- **`update` and the hidden `post-update` stay hand-written** on `plan_stepped_or_exit` and `run_stepped_command` with `then=`. `update` needs the plan before the run, the raw flags, a shared row width and a merged tally, which a `then=` on the decorator would not give. A phase that starts a new process was rejected as a concept built for one user.
- **No helper for the hand-written options.** `update` and `post-update` write out the eleven shared options. A test compares their names, types and help to the decorator's, with `post-update` having no `--plan` as the stated exception.
- **Exports**: the `params` option types and `run_stepped` stay exported from `bakelib`, and `params.NoTiersOption` is added. `run_stepped` loses `around=` with no alias, and gains `no_tiers` and contexts. `plan_stepped_or_exit`, `run_stepped_command` and `then=` stay internal, with `update` their only caller.
- **Docs**: the stepped commands page shows the decorator as the only full example. The hand-written `run_stepped` form is one short paragraph: it exists, it takes the same options, and it is for a method that must do work after the run. `test_own_stepped_command.py` stays, so the form is tested.
- **A rebuild keeps contexts.** A collection built from a parent's (`SetupDevSteps(parent, checkpoints=...)`) keeps the parent's contexts, and fails by name when a context's phase was dropped, as it does for a step. Without this, a child that rebuilds setup-dev's steps would run `brew` for real on an unsupported platform.

### What the spec must carry

- `update` cannot be a member command: `Steps.join` refuses steps that did not come from a decorated command.
- `_UpdateFlags.as_args` passes `--no-tiers` on to `post-update`.
- The lower pieces run contexts, since update's `platform` phase has the same context as setup-dev's. That phase is before `post`, so the context opens and closes in the first process.
- The body of `setup_dev` would print its line once more if setup-dev were ever a member command.
- `assert-setup-dev` calls `self.lint(all_tiers=True)` from Python, which the decorator supports ([Decorator and builder seam](01-decorator-and-builder-seam.md)).
- `docs/site/bakelib/spaces.mdx` says "every platform-tier step runs as a dry run": it changes to the phase rule.
- Not prototyped: this ticket was decided on the code as shipped and on the context prototype of ticket 04.
