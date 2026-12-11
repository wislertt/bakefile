# Init steps run at construction, for every env

A bakebook built from layers of Spaces and mixins computes derived values after its fields load. Each layer used to add its own init hook and chain to its parent with `super()`, so a parent validated before a child had filled its values, and a child replaced a parent's piece by letting it run and then overwriting the result. A bakebook now declares this work as **init steps**: named steps in a `Steps` collection with the phases set, resolve and validate, which a child edits by name through `_get_init_steps()` (ADR 0013).

## Decision

**Init steps run when the bakebook is constructed, after its fields load and its commands register.** They are not deferred to the first command, as `lazy_init` is. An EnvBakebook group constructs one bakebook per env, so every env runs its init steps when the `bakefile.py` loads, the selected one and the rest alike. A bad config in any env fails at load, on `bake --help` too, not only when someone selects that env. In exchange, init steps hold only cheap work that reads fields and sets fields: no network, no subprocess, no files. Heavy work goes in `lazy_init`.

**An init step passes or raises.** One that returns `Skip` or `Warn` raises `StepsError` naming the step. ADR 0013 lets a stepped command's step return either; init steps narrow that for three reasons: no current case warns at init, a warning at init would repeat once per env, and logging is not set up until `lazy_init`. Allowing `Warn` later is a non-breaking change.

**An init step has only a function, a phase and its waits.** `InitStep` raises at declaration when it sets a field only a stepped command's run reads (tier, parallel, machine lock, interactive, nested rows), and the init runner raises the same way, naming the step, for a plain `Step`. Init steps print no pass or fail line, are untimed, and never show in `--help` or a plan.

**A bakebook that declares no init steps does not load the step engine.** Bakebook runs the init collection only when a class overrides `_get_init_steps()`, so a plain `bakefile.py` starts as fast as before.

## Consequences

- An env that is never selected must still build: a value only one env can compute (a project ID that needs a secret) belongs in `lazy_init`, not in an init step.
- An init step's exception comes out of construction unchanged, so a `bakefile.py` that fails at load names the bad input the way a field validator does.

## Considered Options

- **Run init steps for the selected env only, at the first command, with `lazy_init`.** Rejected: a bad config in an unused env would surface only on the day someone deploys it, and `lazy_init` could not rely on derived values being set before it starts.
- **Pydantic `model_post_init` or an `@model_validator(mode="after")` per layer.** Rejected: one method per layer with `super()` chaining, which is the chain this replaces.
- **Phase methods (`_init_set`, `_init_resolve`, `_init_validate`) each layer overrides.** Rejected: the POC's approach B. It orders phases, but a layer that forgets `super()` still drops its parent's work silently, a child places its work only before or after the whole parent call, and a child replaces a piece only where the parent wrote a hook method for it.
