# Docs overhaul of the stepped commands page

Type: task
Status: resolved
Blocked by: 16, 17, 18, 19, 20, 21, 22, 23, 24

[Moving lint, setup-dev and update onto the decorator](06-moving-lint-setup-dev-update.md)'s docs decision, plus the conventions the spec states. The last ticket; it reads every feature as shipped and makes the page tell one coherent story.

## What to build

The stepped commands page shows the decorator as the only full example, and every mechanism from this spec is documented once, where a reader needs it.

- The page's full example is a decorated command with a builder; the hand-written `run_stepped` form becomes one short paragraph: it exists, it takes the same options, and it is for a method that must do work after the run. (`test_own_stepped_command.py` keeps that form tested.)
- Sections for the join (the `Steps.join` shape, tier rules, prefixes, the clash errors), contexts (declare over phases, `try`/`finally`, not-opened rule), selection (the model in ADR 0013; the two `-n` rules), help (`help=` and the `HELP` column), the relay (where an override is shown) and the phase lines in the run.
- The field table gains `help`, the plan section gains the `PHASE` and `HELP` columns and the `open`/`close` rows, and the flags table gains `--no-tiers`.
- The conventions the spec states live here: steps pass no values (builder arguments, relayed; a value one step makes for a later one on `self`; a consumer run alone computes it itself; artifacts on disk or in a registry); the build-time rule where an override is shown (also stated by ticket 16, kept consistent); a step or context you need first fails naming the command to run; a step the builder leaves out does not exist in that run; a step that only reports on another says so when run alone; a phase with no step is not shown in the plan.
- The lint step tables in `docs/site/bakelib/spaces.mdx` are checked against the code by a test (`documented_lint_steps` in `tests/utils/stepped.py`), so an edit to them must keep that test passing.
- The docs say `update` and `post-update` stay hand-written on the runner's lower pieces, which stay internal.
- Out of scope, unchanged: the bakebook README example (not yet specified), the adoption commands.

## Acceptance criteria

- [x] The page's only full example is the decorated form; the hand-written form is one paragraph
- [x] Join, contexts, selection, help, relay and phase lines each have a section consistent with the shipped behaviour
- [x] The field table, plan section and flags table match what ships
- [x] The conventions above are stated in the page or the pages the spec names
- [x] A reader can write a joined command with a context and select one step from it, following the page alone

## Comments

Resolved on 2026-12-10. Decisions made at implementation:

- `docs/site/bakelib/stepped-commands.mdx`: new "Help texts", "Selecting steps", "Phase lines" and "Conventions" subsections; "Contexts" now comes before "Joining stepped commands" and both use one verified bakebook (`build` with a `build-version` context, `deploy`, `bd`), ending on a `-n --include upload` plan. The plan's `PHASE`, `HELP`, `open`/`close` rows and the hidden empty phase are in "The plan"; the hand-written `run_stepped` form is one paragraph after "Conventions".
- `docs/site/bakelib/spaces.mdx`: "Override `_get_setup_dev_steps()`, not `setup_dev()`" now says to override `setup_dev()` only to add a parameter, building on `super().setup_dev()`, since the body adds the platform context. "Running lint" shows the phase lines and names the `HELP` column.
- Two doc tables are now checked against the code: the "Running one" flags table against the decorator's options (`test_the_stepped_commands_page_lists_every_shared_flag`) and the "A step" field table against `Step`'s fields (`test_the_stepped_commands_page_lists_every_step_field`), through `documented_first_column` in `tests/utils/stepped.py`.
- Fixed a shipped bug found while verifying the page: under bake's PEP 810 lazy imports (Python 3.15), `from bakelib import SteppedOptions, stepped_command` bound `stepped_command` to the module `bakelib/spaces/base/stepped_command.py`, so the decorator failed with `'module' object is not callable`. The module is now `stepped.py`; `test_bakefile_imports_the_stepped_command_decorator_beside_its_options` in `tests/integration/startup/test_lazy_imports.py` runs such a bakefile through real `bake`.

Release-note lines for the whole spec, collected from tickets 15, 17, 20, 22 and 26 (all breaking, no aliases, no Migration):

- Stepped commands: "checkpoint" is now "phase". `Steps(checkpoints=...)` is `Steps(phases=...)`, `add_checkpoint` is `add_phase`, `.checkpoints` is `.phases`, and `LINT_CHECKPOINTS`, `SETUP_DEV_CHECKPOINTS`, `UPDATE_CHECKPOINTS` and `PROJECT_CHECKPOINT` are `LINT_PHASES`, `SETUP_DEV_PHASES`, `UPDATE_PHASES` and `PROJECT_PHASE`. `--plan`'s column is `PHASE`. A step's `at=` is unchanged.
- Managed content: `CiStep`'s first field `phase` is now `hook`, and `CiPhase` is `CiHook`.
- `bake assert-setup-dev` is now `bake check-setup-dev`, and the method an override names is `check_setup_dev`.
- `--include` now adds steps to the tier selection instead of replacing it, and `--exclude` still wins. To run only the named steps, add `--no-tiers` (`-n` after the command, `no_tiers=True` in Python): `bake setup-dev --no-tiers --include apply-migrations`. `-n` before the command is still the dry run.
- `around=` is gone from `run_stepped`, with `StepAround` and `StepRunOptions.around`. The unsupported-platform dry run is now a context over the `platform` phase (rows `open unsupported-platform` and `close unsupported-platform`), by phase rather than by tier; on a supported platform the `-v` "Detected platform" line no longer prints.
- `lint()` and `setup_dev()` are now `@stepped_command`s: they return `Steps`, and an undecorated override inherits their settings. A child changes steps through `_get_lint_steps()` / `_get_setup_dev_steps()` as before.
- A `_get_lint_steps` override must take and relay `**options: object` (`super()._get_lint_steps(**options)`), or `ty` reports `incompatible-method-override`; a downstream bakebook that runs ty must update every override.
- Two unrelated Spaces that both override one stepped command, with the bakebook's own class writing neither, now fail at registration: write the command in the bakebook.
- Stepped commands are a `bake` feature: `Step`, `Steps`, `Skip`, `Warn`, `StepOutcome`, `StepsError`, `stepped_command`, `stepped_options` and `SteppedOptions` import from `bake` (`from bake import stepped_command, Step, Steps`), and `bakelib` no longer exports them. `LintStep`, `SetupDevStep`, `UpdateStep`, their `*Steps` aliases and the shipped phases and tiers stay in `bakelib`. `run_stepped` is internal: a command that must do work after the run is a `@command` with `@stepped_options()` that calls a stepped command. The step option types (`TierOption`, `AllTiersOption`, `NoTiersOption`, `IncludeOption`, `ExcludeOption`, `PlanOption`, `FailFastOption`, `ConcurrencyOption`, `StepsFastOption`, `StepsSlowOption`, `StepsVerboseOption`, `tier_option`) moved from `bakelib.params` to `bake.params`. `filelock` moved from the `lib` extra to the base dependencies, since machine locks now run in `bake`.

New, not breaking: `@stepped_command` and `SteppedOptions`, `Steps.join`, `add_context`/`replace_context`/`remove_context`, `help=` on steps and contexts with the `HELP` plan column, dim phase lines in a run, and `--no-tiers`.
