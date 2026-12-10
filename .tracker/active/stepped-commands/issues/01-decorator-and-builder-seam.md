# Decorator and builder seam

Type: prototype
Status: resolved

## Question

Does `@stepped_command`, with the steps built in a separate overridable `_get_<name>_steps(...)`, read well for the author of a command and for a child that changes it?

Build it on `prototype/stepped-commands` and answer:

- The name: `@stepped_command`, or `@command(stepped=True)`.
- How the wrapper adds the ten shared options to the method's own parameters so `--help` matches today's, and how per-command defaults (`fail_fast=`) are given.
- How the method's own parameters (`--version`, `--target`) reach the builder.
- The decorated method stays callable from Python with the shared options, since a command calls another today (`self.lint(exclude=[...])`).
- What happens when a child overrides the decorated method instead of the builder: an error at bakebook load naming the seam, or something else.
- Whether a command with no tiers and no checkpoints stays as short as names and functions.

The proposal and its reasoning are under "The decorator" in [notes.md](../notes.md).

## Answer

Resolved on 2026-12-09 with the developer. Yes: `@stepped_command` with a builder reads well, and a child changes it the way it changes a `@command`.

The prototype is on the branch `prototype/stepped-commands`, in `scripts/prototype/stepped_commands/`: `decorator.py`, the trial `bakefile.py` (books `bakebook`, `child`, `grandchild`, `mixed`, `bad`) and `_mro_check.py` (a six-class chain). Run one with `bake -C scripts/prototype/stepped_commands [-b <book>] [-f _mro_check.py] <command>`.

### Decisions

- **Name**: `@stepped_command`, a decorator of its own. The decorated method returns `Steps` and runs nothing, which is a different contract from `@command`.
- **Arguments**: every argument of `@command`, written out as explicit keyword parameters with the same types, plus `fail_fast=` (default `False`). `fail_fast` is the only per-command default, since it is the only shared option whose default differs between commands today. A test compares the two signatures, so an argument added to `@command` later is not missed.
- **Shared options**: the wrapper appends them to the method's own parameters in `__signature__` and `__annotations__`. `--help` lists the method's parameters first, then the shared options with today's help text. A method that declares a parameter with a shared option's name fails when the class is defined.
- **Own parameters**: the wrapper passes them to the method, which passes them on: `return self._get_release_steps(version)`.
- **The builder is the preferred way to change steps.** A child overrides `_get_<name>_steps` and repeats nothing. `lint`, `setup-dev` and `update` keep their builders.
- **An undecorated override inherits the parent's settings**, as with `@command`. It exists for adding a parameter: the child writes the method with the new parameter and passes it to the builder. bake wraps every undecorated override with its nearest decorated parent's settings, on the class that wrote it, so `super()` meets a stepped command at every level of the MRO. This replaces the load-time guard the notes proposed.
- **The build-time rule**: a stepped command called while another stepped command builds its steps only builds its own and returns them. This is what makes `super().release(version).add(...)` work in an override, and it holds whether the parent has the decorator itself or inherits it. A shared option passed in such a call is an error. Called at any other time, a stepped command runs.
- **Return value**: a stepped command called from Python runs, then returns its `Steps`. The decorator's type is then the method's own (`Callable[P, StepsT]`), and a child's override type checks against its parent.
- **A method that does not return `Steps`** fails with one line and exit 2 at the first run or `--plan` (`Stepped command 'release' returned NoneType: Bad.release must return Steps.`). With a return annotation, `ty` also flags it on the decorator line.
- **Shared options in a Python call**: the wrapper accepts them at runtime always. For a type checker to accept `self.release(exclude=[...])`, the method adds `**_: Unpack[SteppedOptions]`. It is optional: bakelib's own stepped commands carry it, a one-off command need not.
- **The shortest command** stays short: the decorator, a signature and `Steps({...})` of names and functions, with no builder. That form is for a class nobody inherits from.

### What the spec must carry

- The wrapping of undecorated overrides belongs where `Bakebook` registers commands. The prototype does it in a stand-in base class. A mixin used with two parents whose settings differ is wrapped once, with the first one's settings: decide whether that case needs more.
- The build-time rule is hidden behaviour. A builder that calls `self.lint()` to lint before it builds its steps lints nothing, with no error. The docs state the rule where they show an override.
- A wrong override that does work in the method body runs that work during `--plan`, before the "must return Steps" error, because `--plan` calls the body.
- `ty` 1.2.0 does not flag a misspelt keyword passed through `**_: Unpack[SteppedOptions]`, and it calls an override incompatible when it adds a parameter to a parent that has `**_`. Without `**_` on the parent, adding a parameter type checks.
- The prototype's runner still has the old `--include`. The eleventh shared option, `--no-tiers`, is added with [Selection beyond tiers](02-selection-beyond-tiers.md).

### Left to other tickets

- Hooks around the run (`before=`, `then=`, `around=`): [Moving lint, setup-dev and update onto the decorator](06-moving-lint-setup-dev-update.md).
- Whether the build-time rule is how `bd` takes the steps of `build` and `deploy`: [Joining stepped commands](03-joining-stepped-commands.md).
- A description for a step: [Step descriptions in the plan](09-step-descriptions-in-the-plan.md).
