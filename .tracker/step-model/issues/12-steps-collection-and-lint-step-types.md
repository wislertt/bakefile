# 12: `Steps` collection and lint on the new step types

Spec: [step model](../spec.md). Decision detail: [Steps collection type](10-steps-collection-type.md), [Built-in step audit](06-built-in-step-audit.md).

**What to build:** A project changes lint's steps through `_get_lint_steps` with `add`, `replace` and `remove`, and every wrong name fails loudly. Lint steps carry a stage and a priority, and `bake lint` runs them in priority order, still one after another and with today's output.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] A frozen `Step` base has `run`, `tier`, `priority`, `parallel`, `machine_lock` and `interactive`; `LintStep` fixes the lint tiers. `interactive` with `parallel` is an error when the step is built.
- [ ] `priority` is `None` unless set and is resolved from the tier when the command runs; an explicit priority wins.
- [ ] `LintStage` has `PRE_FORMAT = 10`, `FORMAT = 20`, `CHECK = 30`; a lint step defaults to `CHECK`.
- [ ] `Steps` reads like a mapping and is not a dict subclass. `add` (a mapping of name to step, optional `after` or `before`), `replace` (keyword changes or a whole step) and `remove` (one or more names) each return the collection.
- [ ] `add` raises on an existing name, an unknown anchor, both anchors at once, and a resolved priority that differs from the anchor's. `replace` and `remove` raise on an unknown name. Every error lists the existing names.
- [ ] A step added with `after=` stays in place when its anchor is later removed.
- [ ] `LintSteps`, `SetupDevSteps` and `UpdateSteps` are exported aliases; `ty` accepts a hook annotated with one that returns `super()...add({...})`.
- [ ] Every built-in Space and this repo's bakefile return `LintSteps` with no dict spread, and each lint step has the tier and stage of the lint table in Built-in step audit.
- [ ] `_get_lint_steps_before_format` is removed; managed content drift is a `PRE_FORMAT` step and still runs before any formatter in both MRO orders.
- [ ] A hook that returns a plain dict still runs.
- [ ] `Steps` has its own unit tests; lint ordering is tested through `lint()` on test Spaces under the mock context.
