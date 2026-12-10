# setup-dev onto the decorator; the platform dry run becomes a context

Type: task
Status: ready-for-agent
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

- [ ] `setup-dev` is decorated and behaves exactly as before on a supported platform, announcement included
- [ ] On an unsupported platform, the `platform` phase runs as a dry run inside `open`/`close` rows, with the summary warning and the detected-platform line in the `open` row
- [ ] On a supported platform, no platform rows or platform line print
- [ ] A platform-phase step a child adds runs as a dry run by phase, whatever its tier; a step of another phase runs for real
- [ ] `around=` no longer exists on the runner; the suite passes without it
