# Mechanism: stepped commands that compose

Status: ready-for-agent

Decided on the [map](map.md) (tickets 01 to 14, all resolved) and proven on the prototype branch `prototype/stepped-commands` (worktree `prototype-stepped-commands`). Prose says "phase" and "context"; bake's own object is written `ctx`. The adoption of `build`, `deploy`, `bd` and `test` is a second spec, seeded in `.tracker/backlog/build-deploy-adoption.md`.

## Problem Statement

A bakebook author who wants a stepped command of their own copies a ten-parameter block (`fast`, `slow`, `tier`, `all_tiers`, `include`, `exclude`, `plan`, `fail_fast`, `concurrency`, `verbose`) into the method and hands each one to `run_stepped`. bakelib repeats that block three times (`lint`, `setup-dev`, `update`), and a repo's own command pays the same just to get the rows, the tally and `--plan`. Only the `fail_fast` default differs.

The steps model stops where real commands start:

- A release is build then deploy, but nothing composes two stepped commands into one, so a project either writes a wrapper that loses the steps, or runs two commands and loses one plan, one tally and the flag behaviour.
- Work that must stay open across steps (cloud impersonation, a version bump written into a manifest and restored) lives in `with` blocks around a method body, where a child cannot reach it and a step run alone cannot open it.
- Selection is tiers only. One extra step on top of the default tiers, or exactly one step in a CI job, has no flag.
- Nothing tells a user what a step is for: the plan lists names, and a joined command would list two commands' names side by side.
- A long run prints bare step lines, so nobody can tell build from deploy in a tailed CI log.
- The span name, "checkpoint", reads as a gate between things, while it is a span that holds steps.

## Solution

A `@stepped_command` decorator next to `@command`. The decorated method takes `@command`'s arguments plus `fail_fast=`, returns `Steps`, and delegates to an overridable `_get_<name>_steps(...)` builder. The wrapper appends the shared options to the method's own parameters, so `--help` matches today's and a child changes steps through the builder only.

"Checkpoint" becomes "phase", a span that holds steps. Selection becomes: the tiers pick a base, `--include` adds steps to it, `--exclude` removes them, and `--no-tiers` starts from no steps.

`Steps.join(...)` makes a joined command: it calls its member commands while it builds, and the result is an ordinary `Steps` with one plan, one tally and one tier list, whose phases carry the member command's name as a prefix.

A context is declared on the `Steps` over phases: it opens before its first selected step, closes after its last (also on a failed step and on Ctrl-C), and is not opened when none of its steps is selected. A join carries each member command's contexts.

Steps and contexts take an optional one-line `help=`, shown in a last `HELP` column of `--plan`. A run prints the phase once, dim, where the phase changes. A Space's builder passes on the options it does not know, so an option one Space owns reaches its steps through a chain of Spaces.

`lint` and `setup-dev` move onto the decorator, the platform dry run becomes a context over the `platform` phase, `around=` goes, and `update` stays hand-written on the runner's lower pieces. `assert-setup-dev` renames to `check-setup-dev`.

Breaking changes ship in the beta with no aliases and no Migration: `--include` adds instead of filtering (ADR 0013), the checkpoint names become phase names, and the command rename. The release note lists them.

## User Stories

1. As a bakebook author, I want to declare a stepped command with a decorator, so that I do not copy ten shared options into my signature.
2. As a bakebook author, I want my command's own parameters to appear in `--help` before the shared options, so that my command reads like any other bake command.
3. As a bakebook author, I want to set `fail_fast=` per command, so that a deploy stops at the first failure while lint keeps going.
4. As a bakebook author, I want a command with no phases and no tiers to be just names and functions, so that the simplest command stays short.
5. As a child class author, I want to change a stepped command's steps through the builder alone, so that I repeat none of the parent's settings.
6. As a child class author, I want an undecorated override to inherit the nearest decorated parent's settings, so that adding a parameter means writing the method once.
7. As a bakebook author, I want a clear one-line error when my method does not return `Steps`, so that I fix it at the first run or plan.
8. As a bakebook author, I want to call one stepped command from another in Python, so that a command can compose or extend another.
9. As a Space author, I want shared options accepted in a Python call of a stepped command, so that `lint(exclude=[...])` keeps type checking.
10. As a CI author, I want `--include` to add steps to the tier selection, so that one extra check runs with the default tiers.
11. As a CI author, I want `--no-tiers --include NAME` to run exactly the named steps, so that an upload job runs one step on what another job built.
12. As an operator, I want `--no-tiers` without `--include` to fail with a line that says what to add, so that a mistyped flag never runs nothing silently.
13. As an operator, I want `-n` before the command to stay the dry run, so that global flags keep their place in the launcher.
14. As a bakebook author, I want `bd` to be build then deploy in one plan and one tally, so that one command runs the whole release.
15. As a bakebook author, I want `bake bd FLAGS` to run what `bake build FLAGS` then `bake deploy FLAGS` would, so that flags mean the same on the joined command.
16. As a Space author, I want a child's change to a member command to reach every joined command that has it, so that I add a step once.
17. As a bakebook author, I want a joined command to be an ordinary collection I can `add` to, so that I put a gate between build and deploy.
18. As an infrastructure author, I want to join small stepped commands (`clean`, `init`, `plan`) into one `build`, so that CI also calls each part by name.
19. As a bakebook author, I want a plain command's method usable as a step, so that a one-line part stays a plain command beside the joined ones.
20. As a bakebook author, I want a step name in two member commands to be an error naming both, so that nothing is dropped or kept silently.
21. As a bakebook author, I want shared work to guard itself on `self` and say so when it returns early, so that two member commands can both need it without running it twice for real.
22. As a CI author, I want the member command's name prefixed on a joined plan's phases, so that I can tell build steps from deploy steps.
23. As a project author, I want the span of steps to be called a phase, so that the name says what it is.
24. As a managed-content author, I want `CiStep.phase` renamed to `hook=`, so that "phase" means one thing in bakelib.
25. As a Space author, I want to declare a context over phases, so that impersonation wraps exactly the steps that need it and nothing else.
26. As a bakebook author, I want the version bump as a context, so that the manifest is written and restored around the steps that read it.
27. As an operator, I want a context to close on a failed step and on Ctrl-C, so that the machine is not left impersonated.
28. As an operator, I want `open` and `close` rows for a context, so that I can see what it did and where it ended.
29. As an operator, I want a context that fails to open to fail the run visibly, so that its steps never silently run outside it.
30. As a Space author, I want a context not opened when none of its steps is selected, so that running one step alone does not pay for the impersonation.
31. As a bakebook author, I want a join to carry its member commands' contexts, so that `bd` still impersonates for deploy.
32. As a bakebook author, I want a context name in two member commands to be an error, so that two contexts never merge into a wider span I did not write.
33. As a CI author, I want a `HELP` column in `--plan`, so that I can pick names to include knowing what they do.
34. As a Space author, I want my builder to pass on options it does not know, so that an option another Space owns still reaches its steps.
35. As a bakebook author, I want an option nobody consumes to fail at the root with Python's own error, so that a typo surfaces at the first run or plan.
36. As a bakebook author, I want two unrelated Spaces overriding one stepped command to fail at registration, so that `--help` never silently loses an option.
37. As an operator watching a long joined run, I want a dim line naming the phase where it changes, so that I can tell build from deploy in the stream.
38. As a CI log reader, I want those phase lines in a tailed run, so that a faraway failure says where it happened.
39. As a project author, I want `check-setup-dev` as the command name, so that bake's vocabulary matches the factory's automated checks.
40. As a project author upgrading, I want the renames and the `--include` change listed together in the release note, so that I fix my bakebook in one pass.
41. As a newcomer, I want the stepped commands page to show the decorator as the main example, so that I learn the current form and not the hand-written one.

## Implementation Decisions

### Order of work

- The phase rename is the first ticket and blocks the rest: one ticket, no behaviour change. It renames the checkpoint API (`phases=`, `add_phase`, `.phases`, the `LINT_PHASES`/`SETUP_DEV_PHASES`/`UPDATE_PHASES` constants, the `PHASE` column, internal names and error messages) and `CiStep.phase` to `hook=` with `CiPhase` to `CiHook`. `at=` stays: it is the placement argument, as `after=` is. No aliases, no Migration.
- The same ticket rewrites ADR 0013 in place, with no amendment section (word replaced throughout, title and file name say phases, one Considered Options line about checkpoint until 2026-12). In `docs/reference/GLOSSARY.md` it replaces the Checkpoint entry with the Phase entry ("A named part of a stepped command's run that holds steps. Phases run in series: a step starts only after every step of the earlier phases has finished."), moves "checkpoint" onto its Avoid list, drops "phase" from Step's Avoid list, and says "phases" for "checkpoints" in the Context entry. It adds no glossary term: "check" stays a plain word. As naming guidance, a check is a must-pass gate, deterministic or not, in three forms: a check step in a command's phases, a check job in CI, and a check-X command, which holds command X's checks and runs after X. Avoid assert, verify and validate for it. `check-setup-dev` renames in this spec; its help copy becomes "Check that the development setup is complete", with no "verify". The release note lists the renames beside the `--include` change.

### The decorator

- `@stepped_command` takes every argument of `@command` as an explicit keyword parameter with the same types, plus `fail_fast=` (default off). `fail_fast` is the only per-command default, since it is the only shared option whose default differs between commands today. A test compares the two signatures, so an argument added to `@command` later is not missed.
- The wrapper appends the shared options to the method's own parameters in `__signature__` and `__annotations__`. `--help` lists the method's parameters first, then the shared options with today's help text. A method that declares a parameter with a shared option's name fails when the class is defined.
- The decorated method builds steps only and runs nothing: it returns `self._get_<name>_steps(...)`, passing its own parameters on. `--plan` calls it.
- The builder `_get_<name>_steps` is the preferred way to change steps. `lint`, `setup-dev` and `update` keep theirs.
- An undecorated override inherits the nearest decorated parent's settings, as with `@command`: bake wraps it, on the class that wrote it, at command registration, so `super()` meets a stepped command at every level of the MRO. This replaces any load-time guard.
- The build-time rule: a stepped command called while another stepped command builds its steps only builds its own and returns them. This is what makes `super().release(version).add(...)` work in an override and what lets a join take a member's steps. A shared option passed in such a call is an error. Called at any other time, a stepped command runs, then returns its `Steps`. The docs state the rule where they show an override, since a builder that calls `self.lint()` to lint before building lints nothing, with no error.
- A method that does not return `Steps` fails with one line and exit 2 at the first run or `--plan`: `Stepped command 'release' returned NoneType: Bad.release must return Steps.` With a return annotation, a type checker also flags it on the decorator line.
- For a type checker to accept shared options in a Python call (`self.release(exclude=[...])`), the method adds `**_: Unpack[SteppedOptions]`. It is optional: bakelib's own stepped commands carry it, a one-off command need not.
- The shared options are today's ten plus `--no-tiers` (`-n`, `params.NoTiersOption`), eleven. Ticket 26 superseded the rest of this line: the option types live in `bake.params`, `run_stepped` is internal to `bake.steps.runner`, and a command that must do work after the run takes the shared options through `@stepped_options`.

### Selection

- The model (ADR 0013): the tiers pick a base, `--include` adds steps to it whatever their tier, `--exclude` removes steps and still wins, `--no-tiers` (`-n`, Python argument `no_tiers=True`) starts from no steps on a command with tiers and on one without.
- `--no-tiers` cannot be used with `-s`, `-f`, `--tier` or `-a`. With no `--include` it is an error, exit code 2: `✗ --no-tiers selects no step. Add --include NAME, or for a dry run put -n before the command: bake -n deploy.`
- `-n` after the command is `--no-tiers`; before it, the dry run. The launcher stops reading global options at the first argument, as it does for `-v`, `-f` and `-c`. The empty-selection error is what makes a mistyped `bake deploy -n` safe, and the spec states the two rules together.
- `-s`, `-f`, `--tier` and `-a` combine with `--include`; nothing is silently ignored any more.
- The tally counts as "not run" every step the tiers left out that `--include` did not add back. An excluded step stays uncounted. `--plan` shows every tier unselected under `--no-tiers` and drops its "--include picks the steps" line.
- No `needs=` field and no `--from`/`--to`: a step run without its artifact fails with a line naming the command to run first, a convention the spec states (it covers a context's opening too). Resume and range are not covered, on purpose.

### The join

```python
@stepped_command(help="Build, then deploy", fail_fast=True)
def bd(self, version: VersionOption = None, registry: RegistryOption = "pypi") -> Steps[Step]:
    version = self._resolve_version(version)
    return Steps.join(self.build(version), self.deploy(version, registry))
```

(from the prototype trial; the shape encodes the call-while-building rule)

- `Steps.join` is a classmethod next to `add` and `replace`. The decorator records the command name on the `Steps` a member command returns; `Steps.join` refuses a collection that came straight from a builder, with a line saying to call the command.
- The result is an ordinary `Steps`, so the verbs, `add_phase`, `add_tier` and `set_default_tier` work on a joined command, and a joined command can be a member command.
- One tier list. Member commands that have tiers must share the list and the default, and the joined command takes them; a member with none contributes steps that take the first tier, which `-f` never drops. When the lists differ, the join fails before any step runs and names each list; the author then states `tiers=` and `default_tier=` on the join, and a step on a tier outside the stated list fails by name. Lists are never merged automatically. bakelib's own `build`, `deploy` and `check-deploy` (adoption spec) declare no tiers, or the same list and default.
- The flag rule: `bake bd FLAGS` runs what `bake build FLAGS` then `bake deploy FLAGS` would, in one plan and one tally, when the member commands share their tiers; with stated tiers, the joined command's list and default decide.
- Phases: a member command with none becomes one phase named after it (`build`); one with phases keeps them, prefixed (`build:prepare`). A joined command used as a member command is prefixed again (`bd:build:prepare`).
- Step names are unprefixed, so `--include upload` means the same step in `bd` and in `deploy`. A name in two member commands is an error naming both, exit code 2, when the joined command runs or plans; it cannot show at bakebook load, because builders take parameters and no step exists until then.
- The joined command's body runs at `--plan`, so resolving a shared version there must change nothing. A shared value is resolved in the body only when that needs no step; when it needs one (a version tool a step builds), the joined command passes the unresolved value to each member command and the computed value lives on `self`. The spec states both forms.
- `fail_fast`: the command that was run decides. The member commands' own defaults play no part.
- A plain command is never a member command: its method is used as a step (`Step(self.plan)`) and the plain command stays. A part that has parts of its own is a stepped command, even of one step; a join of one member is allowed and gives the phase `deploy:apply`.
- The same member command twice is an error.
- A child changes a member command through that member's builder, and every joined command that has it follows. It changes the joined result by overriding the joined command.
- A step or context name in two member commands stays an error, also for the same function. The rename is the rule: each named after what it serves. Work that costs something twice guards itself on `self` and prints one line when it returns early ("already built in this run"), as a guideline the runner does not enforce. One context over a whole joined command is written by hand in the joined command's body.

### Contexts

```python
def _get_build_steps(self, version: str) -> Steps[Step]:
    steps = Steps({...}, phases=("prepare", "compile", "check"), ...)
    return steps.add_context(
        "build-version", partial(self._version_bump, version), phases=("compile", "check")
    )
```

(from the prototype trial; the shape encodes declare-on-the-collection over phases)

- `add_context(name, create_context, phases=..., help=...)`, `replace_context(name, create_context=None, phases=None, help=...)` and `remove_context(name)` are methods beside `add`, and `.contexts` reads them. The `Steps` constructor takes no contexts. `create_context` returns a new context manager and is called when the context opens, never while steps are built, so `--plan` starts nothing.
- The span is phase level: `phases=` names the edges, from the earliest named phase to the latest, every phase between included, also one a child adds there later. With `phases=` left out it spans the whole command, the only form a command with no phases has. A step a child adds to a spanned phase is inside with nothing more to write.
- It opens before its first selected step and closes after its last, also on a failed step and on Ctrl-C. It is not opened when none of its steps is selected. Opening and closing happen on the main thread between batches, so parallel steps inside share one opening; the runner opens and closes between batches inside its own loop.
- Contexts nest or stay apart: two whose phases overlap without one holding the other are an error naming both, exit code 2, before any step runs. Of two over the same phases, the first declared is the outer one.
- A join carries each member command's contexts and prefixes their phases like the rest. A whole-command context becomes the phases that member command has at the join; a phase a child later adds to the joined command between two member commands is outside it. Context names are unprefixed; the same name in two member commands is an error, when the joined command runs or plans.
- A failed step is not raised into the context: `__exit__` sees no exception, so a context is written as `try` and `finally`, and the docs say so. With `fail_fast` the context closes at once and the remaining steps are skipped; without it the rest of the span runs inside, then it closes.
- A context that fails to open skips its selected steps and is the failed line of the tally (`open impersonation (exit 4)`); one that fails to close fails the run the same way. Steps outside still run unless `fail_fast` is set. Ctrl-C closes every open context, innermost first, with `KeyboardInterrupt`. A dry run opens contexts as any run does; a context handles a dry run itself, as a step does.
- Output: opening and closing are rows of their own, `open <name>` and `close <name>`, folded like a step's row when they pass, showing what the context printed and its traceback. A passing open or close is not counted in the tally; a failing one counts as one failed and is listed by its row name.
- `--plan` shows the `open` and `close` rows at the place they happen in this run; an `open` row before a phase's first step carries that phase's name. A context with no selected step gets a line under the table ("build-version is not opened: no step from compile to check is selected."). A context's `help=` shows on its `open` row; the `close` row stays bare.
- A collection rebuilt from a parent's keeps the parent's contexts, and fails by name when a context's phase was dropped, as it does for a step. Decided with `around=`'s removal, so a child that rebuilds setup-dev's steps keeps the platform context and never runs `brew` for real on an unsupported platform.
- The platform dry run is a context over the `platform` phase, added by the builder only on an unsupported platform: `steps.add_context("unsupported-platform", self._platform_dry_run, phases=("platform",))`. The dry run is by phase, not by tier: every step at that phase runs as a dry run, and the per-step process-wide override goes. On a supported platform there are no `open` and `close` rows and no "Detected platform" line; on an unsupported one the context prints it inside its `open` row and adds a run summary warning.

### Step and context help

- `Step` gains an optional `help=`, default none; the typed step subclasses inherit the field. One plain line, a `ValueError` where the step is written on a newline, `""` the same as none, printed literally. The convention follows a command's `help=`: a short phrase that starts with a verb, with no full stop.
- `--plan` shows it in a last `HELP` column, present only when some step or context has a text, like the `LOCK` column. Too wide for the terminal, it wraps inside the column at word breaks with nothing cut, the parallel bracket carried through the extra lines and an unselected row's extra lines dimmed. Not a terminal, each text stays on one line, so a CI log has one row per step.
- It shows nowhere else: not on a run row, in the tally, in the "matches no step" error or in `--help`. Code reads it as a field of the step. `replace(name, run=...)` keeps the text; when the new `run` does something else, the same call passes `help=`, and `replace(name, help=None)` clears it. No warning, no reset.
- A join carries every text unchanged. The phase prefix is all that says which member command a step comes from: no member column and no member name in the text. A phase takes none.
- bakelib's own steps get a text only where the name is not a tool's name (the rule goes into the step naming docs); one ticket adds the texts to lint, setup-dev and update.

### Options through builders (the relay)

- A Space's builder ends in `**options` and hands them to `super()`; a builder takes by name the options it knows and consumes them there. The base's builders take only what they know and no `**options`, so an option no Space consumes fails with Python's own `unexpected keyword argument` at the root, when the command plans or runs. This amends the convention "a command's parameters reach its steps through the builder's arguments" with the relay.
- Option or field: `--registry` and `--token` stay command-line options. A field of the bakebook is for a value fixed per project; bakebook fields already read env vars. The spec states the guideline: the user picks an option per run, a project fixes a field.
- Signatures are never merged. The class that combines writes the command's signature when several Spaces add options; when only one does, that Space writes the override, and the default lives on that signature, not per Space. A Space that adds an option to a member command also overrides the joined command when the join should take it, and passes the option to that member in its body.
- Values per Space: one option name, and each Space validates its own values and leaves its steps out for values it does not own, which changes the plan with the flag.
- The silent pick becomes an error: when two classes that do not inherit from each other both override the same stepped command and the bakebook's own class writes none of them, registration fails naming the classes and saying to write the command. One rule for every stepped command, checked where the undecorated-override walk already runs. Plain `@command` keeps Python's MRO and is out of this spec.
- Type checker notes to carry into the docs: a Space builder with `**options: object` handed to `super()` type checks; a builder that drops `**options` over a relaying base is an override error, so the forgotten relay is caught statically; taking a new option by name over a relaying base carries one ignore comment unless the Space derives straight from the base or both Spaces declare the same name. The registration check is the backstop for bakebooks that skip the type checker. Whether to wrap the root's leftover traceback into bake's one line and exit 2 is decided at implementation.
- Wrapping of undecorated overrides happens at command registration; a mixin used with two parents whose settings differ is wrapped once, with the first one's settings. Decide at implementation whether that case needs more.

### Phases in the run

- A run prints the phase once, dim, where the phase changes, before the phase's first step and before its `open` row. The first phase prints too. Uniform for every stepped command: lint gains two or three dim lines, a joined command one per prefixed phase. No separator, no gutter, no per-step prefix. The line prints before a parallel group starts, since the batch shares its phase.
- Nothing else moves: the plan keeps its column, `help=` stays `--plan` only, the tally is unchanged. The dim line is the only phase view CI gets. Its behaviour on a narrow terminal and on a dry run is decided at implementation.

### lint, setup-dev and update

- `lint` is the plain case: decorated, returning `self._get_lint_steps()`.
- `setup-dev` moves onto the decorator; its announcement stays in the method body before the return, so it prints on `--plan` as today. This is the one written exception to "the method builds and runs nothing": a body may print a line that changes nothing.
- No `before=`, `then=` or `around=` on the decorator.
- `around=` goes, from the runner too, with no alias. Its one use becomes the platform context above.
- `update` and the hidden `post-update` stay hand-written on the runner's lower pieces with `then=`, which stay internal with `update` their only caller. It needs the plan before the run, the raw flags, a shared row width and a merged tally; a phase that starts a new process was rejected as a concept built for one user. The lower pieces run contexts, since update's `platform` phase carries the same context as setup-dev's, before `post`, so it opens and closes in the first process.
- `update` and `post-update` take the eleven shared options through `@stepped_options` (ticket 26 superseded writing them out), and a test checks they match the decorator's, `post-update` having no `--plan` as the stated exception. `_UpdateFlags` passes `--no-tiers` on to `post-update`.
- `update` cannot be a member command: `Steps.join` refuses steps that did not come from a decorated command.
- The docs wording "every platform-tier step runs as a dry run" changes to the phase rule. `assert-setup-dev` calls `lint(all_tiers=True)` from Python, which the decorator supports.
- The stepped commands page shows the decorator as the only full example; `@stepped_options` gets one short paragraph (ticket 26 superseded the `run_stepped` one): it takes the same options, and it is for a method that must do work after the run.

### Conventions the spec states

- Steps pass no values: a command's parameters reach its steps through the builder's arguments, relayed by the builders between that do not know them. A value one step makes for a later one lives on `self`, and a consumer run alone computes it itself when it is missing. Artifacts travel on disk or in a registry.
- A step or context an operator needs before another fails with a line naming the command to run first; the convention covers a context's opening.
- A step the builder leaves out (one matrix leg only, not in CI) does not exist in that run, so `--include` on it says "matches no step", the existing error.
- A step that only reports on another says so when it is run alone.
- A phase with no step is not shown in the plan.
- `fail_fast`: lint keeps going so one run shows everything; a build or a deploy sets it on, so a later phase never runs on a broken state. The decorator's default stays off; bakelib's commands set it per command.
- The build-time rule is stated in the docs where they show an override.

## Testing Decisions

- A good test asserts what a user sees: the plan table's text, the run's rows and dim phase lines, the tally, the exit code. It does not reach into the collection's internals. The runner keeps its no-test-file-of-its-own rule: its tests call commands.
- Three existing levels, no new seam:
    1. **Command seam**, most of the work: invoke a stepped command on a test Space and assert on what a user sees. Selection, the join, contexts (open/close rows, failures, Ctrl-C, dry run), the `HELP` column and its wrapping, the dim phase lines, the renames and the platform context all assert here. The test Spaces gain decorator-declared commands, so the decorator, the build-time rule and the shared options are exercised through this seam too.
    2. **Bakebook class and registration seam**: define and register bakebook classes in the test. The "must return Steps" error, a method parameter clashing with a shared option's name, the silent-pick registration error, the wrapping of undecorated overrides, and the signature-comparison tests (decorator against `@command`; `update` and `post-update` hand-written options against the decorator) live here.
    3. **`Steps` collection seam**: `Steps.join` (tier-list rules, the refusal of a builder's collection, the same member twice), the context methods (nest-or-apart error, a rebuild keeping contexts and failing by name on a dropped phase), the `help=` field rules, and phase placement errors.
- Prior art: the stepped command tests that call a command on a small test Space and read what a user sees (`test_lint_stepped.py`, `test_lint_parallel.py`, `test_lint_checkpoints.py`, `test_lint_machine_lock.py`, `test_setup_dev_stepped.py`, `test_update_stepped.py`, `test_own_stepped_command.py`), the collection tests (`test_steps.py`, `test_checkpoints.py`), and the shared utilities in `tests/utils/stepped.py` (`SteppedSpace`, `commands_ran`, `step_rows`, `plain_text`, `invoke`, and `plan_rows` and `documented_lint_steps`, which read the plan table's header and the lint step tables of `docs/site/bakelib/spaces.mdx`). The doc tests that check those tables against the code (`test_built_in_lint_steps_are_listed_in_the_spaces_doc_tables` in `test_lint_checkpoints.py`, `test_factory_lint_steps_are_listed_in_the_spaces_doc_tables` in `test_factory.py`) follow any change to the plan's columns or the phase names. The bakebook registration tests are the prior art for the registration seam.
- A bakebook test that plans every stepped command catches a join's step or context clash, which only shows when the joined command runs or plans.
- No subprocess: the stepped tests run in-process, as today. The prototype trials printed their steps in throwaway bakebooks; their shapes become unit-test Spaces, not integration fixtures.

## Out of Scope

- The adoption spec: `build`, `deploy`, `bd` and `check-deploy` become stepped, `publish` is replaced, and `test` becomes stepped. Seeded in `.tracker/backlog/build-deploy-adoption.md`; it starts only after the developer has tried this mechanism on a real bakebook. Its open questions (the managed `publish.yml`, the npm publisher, `deploy` without `--version`, `check-deploy`'s `--version`) live there.
- A helper for the "values on `self`" convention: it stays a written rule.
- The decorator as the main example in the bakebook README: the page form is decided here, the README form is not.
- Downstream repos: zerv and the other repos fix their overrides and workflows in their own trackers, out of this spec.
- Plain `@command` semantics: an override there keeps Python's MRO, including the silent pick.
- Anything from the task-runner comparison backlog (MetaBakebook, `foreach`, positioning).
- Aliases or Migrations for any rename in this spec: all are hard, beta-time changes.

## Further Notes

- The map (`map.md`) stays as the decision record: tickets 01 to 14 in `issues/` are the grilling, prototype and research trail behind every decision above, and `research/` holds the real shapes the design serves. Implementation tickets continue in the same `issues/`, numbered from 15.
- Breaking changes for the release note: `--include` adds to the tier selection and checkpoint names become phase names (both in ADR 0013, rewritten in place), `assert-setup-dev` becomes `check-setup-dev`, `around=` goes from `run_stepped`, `CiStep.phase` becomes `hook=`. No aliases for any of them.
- The rename breaks no known repo: nothing outside bakefile uses `add_checkpoint`, `checkpoints=`, `.checkpoints` or the constants; about a dozen repos use `at=`, which stays. `CiStep` and `CiPhase` have no outside users.
- The prototype lives on the branch `prototype/stepped-commands` (worktree `prototype-stepped-commands`), in `scripts/prototype/stepped_commands/`: the decorator, the join, the contexts and the runner with the phase lines, plus the three real shapes, the option relay and the join trials. It is never merged and keeps the shipped names (`checkpoints=`, `add_checkpoint`); nothing lands in `src/` from it.
- The step texts for lint, setup-dev and update are one ticket: it adds `help=` to the steps whose name is not a tool's name, under the rule recorded above.
