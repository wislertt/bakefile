# The `@stepped_command` decorator, lint moves onto it

Type: task
Status: ready-for-agent
Blocked by: 15

[Decorator and builder seam](01-decorator-and-builder-seam.md). Prototype: `decorator.py` and `_mro_check.py` on `prototype/stepped-commands` (worktree `prototype-stepped-commands`), and the spec's "The decorator" section.

## What to build

A bakebook declares a stepped command in a decorated method plus a builder, and gets everything `lint` gets today: the rows, the tally, `--plan` and the shared flags. bakelib's `lint` ships that way, its hand-written option block deleted.

- `@stepped_command` takes every argument of `@command` as an explicit keyword parameter with the same types, plus `fail_fast=` (default off; the only per-command default). A test compares the two signatures so an argument added to `@command` later is not missed.
- The wrapper appends the shared options (the ten of today; `--no-tiers` comes with ticket 17) to the method's own parameters in `__signature__` and `__annotations__`. `--help` lists the method's parameters first, then the shared options with today's help text. A method that declares a parameter with a shared option's name fails when the class is defined.
- The decorated method builds steps only: it returns `self._get_<name>_steps(...)`, passing its own parameters on. The builder is the preferred way to change steps.
- An undecorated override inherits the nearest decorated parent's settings: bake wraps it at command registration, on the class that wrote it, so `super()` meets a stepped command at every level of the MRO. A mixin used with two parents whose settings differ is wrapped once, with the first one's settings; decide there whether that case needs more.
- The build-time rule: a stepped command called while another builds its steps only builds its own and returns them; a shared option passed in such a call is an error. Called at any other time, a stepped command runs, then returns its `Steps`.
- A method that does not return `Steps` fails with one line and exit 2 at the first run or `--plan` (`Stepped command 'release' returned NoneType: Bad.release must return Steps.`).
- For shared options in a Python call, the method adds `**_: Unpack[SteppedOptions]`; optional, bakelib's own stepped commands carry it.
- A command with no phases and no tiers stays `Steps({...})` of names and functions.
- The build-time rule is stated in the docs where they show an override (a builder that calls `self.lint()` to lint before building lints nothing).

Tests at all three seams per the spec's Testing Decisions; the command-seam lint tests keep passing unchanged.

## Acceptance criteria

- [ ] A test bakebook's own stepped command works with a decorated method and a builder, `--plan` and the flags included
- [ ] `lint` is decorated and behaves exactly as before; its ten hand-written parameters are gone
- [ ] An undecorated override inherits the decorated parent's settings; a six-class MRO chain type checks and runs
- [ ] The build-time rule, the must-return-Steps error and the shared-option name clash each have a test
- [ ] The signature-comparison tests exist: decorator against `@command`, and `update`/`post-update`'s hand-written options against the decorator
