# Moving lint, setup-dev and update onto the decorator

Type: grilling
Status: open
Blocked by: 01

## Question

Do `lint`, `setup-dev` and `update` move onto the decorator in the same spec, and what does the decorator need for the two that do work around the run?

- `lint` only calls `run_stepped`, so it moves as is.
- `setup-dev` announces the command, filters the steps by platform and passes `around=` (`src/bakelib/spaces/base/_tools.py`).
- `update` plans, splits the plan at `post`, and hands the rest to a second bake process through `then=`.

Decide: `before`/`then`/`around` hooks on the decorator, the two staying hand-written on `run_stepped`, or [A context that spans steps](04-context-that-spans-steps.md) covering part of it. Also decide whether the `params` options stay exported for a hand-written stepped command.
