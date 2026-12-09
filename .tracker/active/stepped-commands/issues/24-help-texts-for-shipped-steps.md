# help texts for bakelib's own steps

Type: task
Status: ready-for-agent
Blocked by: 21

[Step descriptions in the plan](09-step-descriptions-in-the-plan.md)'s rule for shipped steps.

## What to build

The steps of lint, setup-dev and update that need a text have one, and the rule is written down.

- A step gets a `help=` only where the name is not a tool's name. A step named for its tool (`ruff-format`, `oxfmt`, `ty`, `rustup`) needs none. A step named for a subject (`steering`, `locked-pins`, `claude-md-link`, `expired-migrations`, `install-dependencies`) gets one.
- One ticket adds the texts to the steps of lint, setup-dev and update under that rule, as short phrases that start with a verb, with no full stop.
- A text on every shipped step was rejected: about sixty lines that repeat the name.
- The rule goes into the step naming guidance in the Spaces docs ("Step size and names").

## Acceptance criteria

- [ ] Every shipped step of the three commands either has a tool's name or carries a `help=` under the rule
- [ ] `--plan` on lint, setup-dev and update shows the texts in the `HELP` column
- [ ] The naming guidance states the rule
