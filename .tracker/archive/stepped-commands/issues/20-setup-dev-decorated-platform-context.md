# setup-dev onto the decorator; the platform dry run becomes a context

Type: task
Status: resolved
Blocked by: 16, 19

[Moving lint, setup-dev and update onto the decorator](06-moving-lint-setup-dev-update.md). Builds on the decorator and the contexts tickets; `update` stays hand-written here and is not touched.

## What to build

`setup-dev` ships decorated, and the platform handling that `around=` did is a context: on an unsupported platform the `platform` phase runs as a dry run between `open` and `close` rows; on a supported platform nothing prints that did not print as a step.

- `setup-dev` moves onto `@stepped_command`; its announcement stays in the method body before the return, so it prints on `--plan` as today. This is the one written exception to "the method builds and runs nothing": a body may print a line that changes nothing.
- The platform dry run is a context over the `platform` phase, added by the builder only on an unsupported platform (`add_context("unsupported-platform", self._platform_dry_run, phases=("platform",))`). The dry run is by phase, not by tier: every step at that phase runs as a dry run, and the per-step process-wide override goes.
- When the context opens it adds its warning to the run summary and prints "Detected platform: linux" inside its `open unsupported-platform` row. On a supported platform there are no `open` and `close` rows and no "Detected platform" line.
- `around=` goes, from the runner too, with no alias. The runner keeps contexts (it already runs them per ticket 19); the phase is before `post`, so a hand-written command's context still opens and closes in the first process.
- The docs wording "every platform-tier step runs as a dry run" changes to the phase rule.
- `update` is not in this ticket: it stays hand-written on the runner's lower pieces with `then=`, which stay internal with `update` their only caller (that decision ships as docs with ticket 25).

## Acceptance criteria

- [x] `setup-dev` is decorated and behaves exactly as before on a supported platform, announcement included
- [x] On an unsupported platform, the `platform` phase runs as a dry run inside `open`/`close` rows, with the summary warning and the detected-platform line in the `open` row
- [x] On a supported platform, no platform rows or platform line print
- [x] A platform-phase step a child adds runs as a dry run by phase, whatever its tier; a step of another phase runs for real
- [x] `around=` no longer exists on the runner; the suite passes without it

## Comments

Resolved on 2026-12-10. Decisions made at implementation:

- The context is added by `_add_platform_context(steps)` in `src/bakelib/spaces/base/_tools.py`, called at the end of the base builders `_get_setup_dev_steps` and `_get_update_steps`, as the spec states. A child that rebuilds from the parent's collection keeps it, and one that drops the `platform` phase fails by the context's name (the rebuild rule of ticket 19). A child that builds from scratch, without `super()`, has no platform context. `PLATFORM_PHASE` joins `PROJECT_PHASE` in `steps.py`. (Changed at the review fix of 2026-12-10: the first version added it in the `setup_dev` body and `_plan_update` and skipped a collection with no `platform` phase.)
- `_unsupported_platform()` (named `_platform_dry_run()` before the review fix) prints "Detected platform: <name>", adds the summary warning "Platform 'linux' is not officially supported, so the platform phase runs as a dry run." and returns `ctx.override_dry_run(True)`. The warning marks the row `! open unsupported-platform`, and a warned row unfolds, so the platform line shows without `-v` too. On a supported platform nothing prints, `-v` included (the old `-v` platform line is gone).
- In the dry run a platform-phase row prints only its `●` line, as before; the `close unsupported-platform` row starts inside the dry run and prints the same way.
- `_announce_platform`, `_platform_step_context` and `_platform_steps_alone_if_unsupported` are gone; `StepAround`, `StepRunOptions.around`, `run_stepped(around=)` and the runner's per-step wrapper are gone, with no alias. `_run_update_part` passes `contexts=` to both parts; post-update's steps sit outside the `platform` phase, so it never opens the context.
- Docs: the platform paragraph in `docs/site/bakelib/spaces.mdx` states the phase rule; `docs/site/bakelib/stepped-commands.mdx` names `setup_dev()` as decorated. Ticket 25 reworks the page.
