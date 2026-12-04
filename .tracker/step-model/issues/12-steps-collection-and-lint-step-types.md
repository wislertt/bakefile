# 12: `Steps` collection and lint on the new step types

Spec: [step model](../spec.md). Decision detail: [Steps collection type](10-steps-collection-type.md), [Built-in step audit](06-built-in-step-audit.md).

**What to build:** A project changes lint's steps through `_get_lint_steps` with `add`, `replace` and `remove`, and every wrong name fails loudly. Lint steps carry a stage and a priority, and `bake lint` runs them in priority order, still one after another and with today's output.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] A frozen `Step` base has `run`, `tier`, `priority`, `parallel`, `machine_lock` and `interactive`; `LintStep` fixes the lint tiers. `interactive` with `parallel` is an error when the step is built.
- [x] `priority` is `None` unless set and is resolved from the tier when the command runs; an explicit priority wins.
- [x] `LintStage` has `PRE_FORMAT = 10`, `FORMAT = 20`, `CHECK = 30`; a lint step defaults to `CHECK`.
- [x] `Steps` reads like a mapping and is not a dict subclass. `add` (a mapping of name to step, optional `after` or `before`), `replace` (keyword changes or a whole step) and `remove` (one or more names) each return the collection.
- [x] `add` raises on an existing name, an unknown anchor, both anchors at once, and a resolved priority that differs from the anchor's. `replace` and `remove` raise on an unknown name. Every error lists the existing names.
- [x] A step added with `after=` stays in place when its anchor is later removed.
- [x] `LintSteps`, `SetupDevSteps` and `UpdateSteps` are exported aliases; `ty` accepts a hook annotated with one that returns `super()...add({...})`.
- [x] Every built-in Space and this repo's bakefile return `LintSteps` with no dict spread, and each lint step has the tier and stage of the lint table in Built-in step audit.
- [x] `_get_lint_steps_before_format` is removed; managed content drift is a `PRE_FORMAT` step and still runs before any formatter in both MRO orders.
- [x] A hook that returns a plain dict still runs.
- [x] `Steps` has its own unit tests; lint ordering is tested through `lint()` on test Spaces under the mock context.

## Comments

- `SetupDevSteps` and `UpdateSteps` need a step type, so `steps.py` has `SetupDevStep` and `UpdateStep` with their tier types only. Their stages, default priorities and exports are left to tickets 17 and 18; until then `resolved_priority` on one without a `priority` raises `KeyError`.
- `parallel` is not set on any built-in lint step: ticket 15 owns those flags.
- Following the audit table, `stray-lockfiles` is a `CHECK` step, so in a Node repo it now runs after `lint-script` (`FORMAT`) where it used to run first. Two tests in `test_node.py` changed with it.
- The docs and the Fixed-point step glossary entry were changed only where they named the removed hook or the dict spread; the glossary terms are ticket 14.
