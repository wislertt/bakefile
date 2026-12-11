# The option relay and the registration check

Type: task
Status: resolved
Blocked by: 16

[An option only one Space knows](12-option-only-one-space-knows.md). Prototype: `_options.py` on `prototype/stepped-commands`, books `typo`, `norelay` and `silentpick`. Parallel-safe with tickets 17 to 21.

## What to build

An option one Space owns reaches its steps through a chain of Spaces, and an override nobody wrote down fails at registration instead of silently picking.

- The registration check: when two classes that do not inherit from each other both override the same stepped command and the bakebook's own class writes none of them, registration fails naming the classes and saying to write the command. One rule for every stepped command, with no list of exceptions, checked where the undecorated-override walk of ticket 16 already runs. Prior art for walking a bakebook's bases at load: `_check_slots`, called from `BaseFactory._check_bakebook` in `src/bakelib/factories/core.py`. The `silentpick` book shows the fault: `--help` losing `--registry` while the plan still runs both Spaces' steps on their defaults.
- The docs state the relay where they show an override: a Space's builder ends in `**options` and hands them to `super()`, takes by name what it knows; the base takes only what it knows, so an option nobody consumes fails with Python's own `unexpected keyword argument` at the root when the command plans or runs. This amends "a command's parameters reach its steps through the builder's arguments".
- Every shipped lint builder above the base takes `**options` and relays it, the Factory parts included: `BaseFactory._get_lint_steps` in `src/bakelib/factories/core.py` and `LocalMarkdownTrackerFactory._get_lint_steps` in `src/bakelib/factories/tracker/local_markdown.py`. None of them takes it today.
- The option-versus-field guideline: command-line options for what the user picks per run (`--registry`, `--token`), a bakebook field for a value the project fixes (it already reads env vars). The spec states the guideline; the docs carry it.
- Values per Space: one option name, each Space validates its own values and leaves its steps out for values it does not own, which changes the plan with the flag. Signatures are never merged; the Space that owns the option writes the command when it is the only one, otherwise the combining class does, and the default lives there.
- The `ty` notes are recorded next to ticket 16's: a relaying builder with `**options: object` type checks; a builder that drops `**options` over a relaying base is an override error, so the forgotten relay is caught statically; taking a new option by name over a relaying base carries one ignore comment unless the Space derives straight from the base or both Spaces declare the same name. The registration check is the backstop for bakebooks that skip the type checker.
- Decided here: whether to wrap the root's leftover traceback into bake's one line and exit 2, or leave Python's traceback naming the builder.
- Plain `@command` keeps Python's MRO, including the silent pick, and is out of scope.

## Acceptance criteria

- [x] Two unrelated Spaces overriding one stepped command without the bakebook writing the command fail at registration, naming the classes
- [x] The `typo` and `norelay` faults fail at the root with Python's own error, naming the builder
- [x] The zerv shape (two Spaces declaring the same option name) works through the relay with no new code
- [x] The relay sentence, the guideline and the `ty` notes are in the docs where the spec places them
- [x] The root-traceback decision is made and recorded in this ticket

## Comments

Resolved on 2026-12-10. Decisions made at implementation:

- The root's leftover stays Python's traceback, not bake's one line and exit 2. It is a bug in a bakebook, not a user's input, and the traceback points at the line; the `TypeError` names the builder (`Deploy._get_deploy_steps() got an unexpected keyword argument 'registy'`).
- The registration check (`_check_no_silent_pick` in `src/bake/bakebook/bakebook.py`) counts a class as an override when one of its own bases also defines the method, and fails when the first override in the MRO does not inherit from a later one. So a class between the bakebook and the two Spaces that writes the command passes too, and a mixin whose bases define no such method (ticket 16's `Mixin`) is not an override.
- ty enforces the relay on every override of a relaying builder, so every `_get_lint_steps` in `bakefile.py`, the tests and the docs now takes `**options: object` (or `**_: object` when it replaces the collection without `super()`). A downstream bakebook that runs ty and overrides `_get_lint_steps` must do the same: a breaking change for the release note.
- Docs: "An option one Space owns" under "Your own stepped command" in `docs/site/bakelib/stepped-commands.mdx`; ticket 25 rewrites the page.
