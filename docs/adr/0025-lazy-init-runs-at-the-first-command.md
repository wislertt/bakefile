# `lazy_init` runs at the first command, once, instead of at load

`lazy_init` holds a bakebook's heavy work on the selected env (cloud clients, auth, log sinks). Bakebook construction ran it, so it also ran on `bake --help`, tab completion and command listing, and nothing stopped a second call from repeating it. EnvBakebook switched it off at construction with a class flag (`_auto_lazy_init`) and `get_bakebook()` ran it on the selected env instead.

## Decision

`lazy_init` is lazy: deferred until needed, and run once. Under the `bake` CLI it runs just before the first command body of that bakebook runs: each command the bakebook registers in its own app calls `lazy_init()` and then the command. `--help`, tab completion and listing run no command body, so they never run it. From Python without the CLI, the caller runs `lazy_init()` itself; calling a command method directly does not run it.

A per-instance guard wraps every `lazy_init` override where it becomes the resolved method, so a second call, a nested command, a chained command or a direct call does nothing, whether or not the override calls `super()`. While `lazy_init` runs, the guard lets a parent's `lazy_init` reached through `super()` run and makes a re-entrant call to the outermost `lazy_init` (an override or a lazy-init step that calls `self.lazy_init()`, or runs a command of the bakebook) do nothing. A `lazy_init` that raises leaves the guard unset, so the error surfaces again on the next call instead of leaving a half-initialised bakebook that looks ready.

`_auto_lazy_init` and the `lazy_init` argument of `get_bakebook()` and `EnvBakebooks.get()` are removed: construction runs nothing, so there is nothing to switch off. With EnvBakebooks, only the selected env runs a command, so only it runs `lazy_init`.

## Consequences

- Breaking: a script that builds a bakebook from Python and relied on construction running `lazy_init` (its logging set-up included) now calls `lazy_init()` itself.
- Breaking: `get_bakebook(lazy_init=...)` and `EnvBakebooks.get(lazy_init=...)` raise `TypeError`.
- A typer callback registered on the bakebook's app is a wrapper of the command, not the command itself; the method on the class is unchanged.

## Considered Options

- **Run `lazy_init` from a callback on the bakebook's own app.** The spec's first route. Dropped: the `bake` CLI adds the bakebook's app with `add_typer` and no name, and typer ignores the callback of such an app (`get_group_from_info` in `typer/main.py`), so the callback never runs. Bakebook wraps each command it registers instead.
- **Run `lazy_init` in `BakeCommand.invoke`, from `ctx.obj.bakebook`.** Rejected: a command registered with another `cls`, or run from a bakebook's app without a `BakefileObject`, would skip it.
- **Keep running it at load and only add the run-once guard.** Rejected: `--help` and tab completion would still pay for the heavy work.
- **Guard only the base `lazy_init`.** Rejected: an override that skips `super()` would run on every call.
