# Docs overhaul of the stepped commands page

Type: task
Status: ready-for-agent
Blocked by: 16, 17, 18, 19, 20, 21, 22, 23, 24

[Moving lint, setup-dev and update onto the decorator](06-moving-lint-setup-dev-update.md)'s docs decision, plus the conventions the spec states. The last ticket; it reads every feature as shipped and makes the page tell one coherent story.

## What to build

The stepped commands page shows the decorator as the only full example, and every mechanism from this spec is documented once, where a reader needs it.

- The page's full example is a decorated command with a builder; the hand-written `run_stepped` form becomes one short paragraph: it exists, it takes the same options, and it is for a method that must do work after the run. (`test_own_stepped_command.py` keeps that form tested.)
- Sections for the join (the `Steps.join` shape, tier rules, prefixes, the clash errors), contexts (declare over phases, `try`/`finally`, not-opened rule), selection (the model in ADR 0013, into which ticket 17 folds ADR 0025; the two `-n` rules), help (`help=` and the `HELP` column), the relay (where an override is shown) and the phase lines in the run.
- The field table gains `help`, the plan section gains the `PHASE` and `HELP` columns and the `open`/`close` rows, and the flags table gains `--no-tiers`.
- The conventions the spec states live here: steps pass no values (builder arguments, relayed; a value one step makes for a later one on `self`; a consumer run alone computes it itself; artifacts on disk or in a registry); the build-time rule where an override is shown (also stated by ticket 16, kept consistent); a step or context you need first fails naming the command to run; a step the builder leaves out does not exist in that run; a step that only reports on another says so when run alone; a phase with no step is not shown in the plan.
- The lint step tables in `docs/site/bakelib/spaces.mdx` are checked against the code by a test (`documented_lint_steps` in `tests/utils/stepped.py`), so an edit to them must keep that test passing.
- The docs say `update` and `post-update` stay hand-written on the runner's lower pieces, which stay internal.
- Out of scope, unchanged: the bakebook README example (not yet specified), the adoption commands.

## Acceptance criteria

- [ ] The page's only full example is the decorated form; the hand-written form is one paragraph
- [ ] Join, contexts, selection, help, relay and phase lines each have a section consistent with the shipped behaviour
- [ ] The field table, plan section and flags table match what ships
- [ ] The conventions above are stated in the page or the pages the spec names
- [ ] A reader can write a joined command with a context and select one step from it, following the page alone
