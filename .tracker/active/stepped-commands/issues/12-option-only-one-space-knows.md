# An option only one Space knows

Type: grilling
Status: resolved
Blocked by: 05

## Question

How does an option that only one Space knows reach that Space's steps, when several Spaces add to one stepped command?

Raised by [Three real shapes on the prototype](05-three-real-shapes.md). A project that is a library and a service has one `build` and one `deploy`. A base owns the commands, and each Space adds steps through `super()._get_deploy_steps(version)`, as `_get_lint_steps` does today. The wheel Space wants `--registry`, but the service Space calls `super()` with the version alone, so the option cannot travel through the chain. The trial made the registry a field of the bakebook (`_shape_service.py`, class `Wheel`).

This touches two earlier decisions: "a command's parameters reach its steps through the builder's arguments" (the map), and "`--registry` stays a parameter of `deploy`" (Adoption scope). Alone, a library passes `--target` and `--registry` through its builder without trouble (`_shape_library.py`).

The options:

- **A field of the bakebook.** Simple, and what the trial did. It cannot be set per call on the command line, so `bake deploy --registry test-pypi` becomes an env var or a second book.
- **Builders pass on what they do not know.** Each builder takes `**options` and hands them to `super()`. `--registry` keeps working, but every Space must remember to pass them on, and a mistyped name is silent. The command's signature still has to declare the option somewhere.
- **The command keeps its options where a builder can read them.** The chain's signature stays `(version)`. New mechanism, and close to the instance state the map wanted to avoid.
- **A command of its own for such a Space.** `publish --registry` is a stepped command, and `deploy` joins it. It leans on the join, and meets [A step or context shared by two member commands](11-shared-step-or-context-in-a-join.md).

Also to decide: who declares the option on the command, when the base's `deploy` does not know the Space exists.

## Answer

Resolved on 2026-12-09 with the developer. The option travels through the builders: every builder in a Space passes on what it does not know and takes by name what it knows, and the command's signature is written by hand where it is needed.

The trial is on the branch `prototype/stepped-commands`, in `scripts/prototype/stepped_commands/_options.py`, books `platform`, `typo`, `norelay` and `silentpick`. Run one with `bake -C scripts/prototype/stepped_commands -f _options.py [-b <book>] <command>`. The classes speak of language Spaces, not the wheel Space of the question: a wheel is a Python-only format, and the story is the Python Space (wheel steps, test-pypi and pypi), the Rust Space (crates) and a future npm Space (npmjs, Verdaccio) sharing one `--registry` name.

### Decisions

- **The relay.** A Space's builder ends in `**options` and hands them to `super()`. A builder takes by name the options it knows and consumes them there. The base's builders take only what they know and no `**options`, so an option no Space consumes (a typo like `registy=`) fails with Python's own `unexpected keyword argument` at the root, when the command plans or runs. The `typo` book shows the misspelt forward dying at the root; the `norelay` book shows a Space that forgets `**options` failing the first time it is combined with a Space that has an option, with Python naming its builder.
- **This amends the map's convention.** "A command's parameters reach its steps through the builder's arguments" gains: relayed by the builders between that do not know them. In zerv's shape the relay stays dormant, because every builder that sees `--registry` knows it by name.
- **Option or field.** `--registry` and `--token` (same shape) stay command-line options. A field of the bakebook stays for a value fixed per project (the mixed project's one registry, `deploy_account`); bakebook fields already read env vars (`Bakebook` is a pydantic `BaseSettings`). The spec states the guideline: the user picks an option per run, a project fixes a field.
- **Out**: a `publish`-shaped command of its own joined into `deploy` (the question's fourth option). It does not answer the question, since the base still cannot declare the option, and it brings back the command the adoption scope replaces.
- **Signatures are never merged**, as in [Joining stepped commands](03-joining-stepped-commands.md). The class that combines writes the command's signature when several Spaces add options; when only one does, that Space writes the override (zerv's `WheelMixin.publish` is the pattern today: one signature with all registries, `scripts/mixins/wheel.py:164`). The default lives on that signature, not per Space. A Space that adds an option to a member command also overrides the joined command when the join should take it, and passes the option to that member in its body (the trial's Python Space writes `bd`).
- **The silent pick becomes an error.** At command registration, when two classes that do not inherit from each other both override the same stepped command and the bakebook's own class writes none of them, registration fails naming the classes and saying to write the command. One rule for every stepped command, no per-command special case, checked where the undecorated-override walk of [Decorator and builder seam](01-decorator-and-builder-seam.md) already runs. Plain `@command` keeps Python's MRO: a whole method replaces another there, nothing partial is lost, and it is out of this map's scope. Today this is silent: the `silentpick` book shows `--help` losing `--registry` while the plan still runs both Spaces' steps on their defaults.
- **Values per Space.** One option name, and each Space validates its own values (zerv already validates the union of both publishers' registries, `wheel.py:160-162`). A Space leaves its steps out for values it does not own, which changes the plan with the flag, as a per-target build already does.
- **No new term.** The relay is Python, not a bake concept; nothing goes into `docs/reference/GLOSSARY.md`.

### What `ty` does

- The correct relay type checks: a Space builder with `**options: object` handed to `super()` is clean, and taking an option by name over a builder that declares no `**options` is clean.
- ty enforces the relay statically: a builder that drops `**options` over a relaying base is an `incompatible-method-override` error ("the signature must accept arbitrary keyword arguments"), and the combining class of such a diamond is flagged too. The `norelay` fault is caught before any run.
- ty already errors on the silent pick: `SilentPick(EnvSpace, Python)` draws `incompatible-method-override` and `lost-keyword-for-regular-parameter` ("Base classes disagree on keywords for method `deploy`"). The registration check is the backstop for bakebooks that skip the type checker.
- One wart: a builder that takes a new option by name over a relaying base is an `incompatible-method-override` error (`object` is not assignable to `str`), so it carries a `# ty: ignore[incompatible-method-override]`. It does not hit a Space derived straight from the base, nor two Spaces that declare the same name (the zerv shape, where both language Spaces declare `registry`).

### What the spec must carry

- The relay sentence and the registration check, placed where the spec shows an override and where it registers commands.
- The option-versus-field guideline, with `--registry` and `--token` as the options and the mixed project's registry as the field.
- zerv's `WheelMixin.publish` as the existing pattern and `self._target = target` (`wheel.py:181`) as the instance state this kills.
- The root's leftover error is Python's traceback naming the builder, not bake's one line and exit 2. Decide there whether to wrap it.
- The `ty` notes above, next to the ones [Decorator and builder seam](01-decorator-and-builder-seam.md) recorded.
- The build-time rule still forbids shared options (`--exclude`) in a call made while another command builds; a member command's own parameter (`registry=`) is not a shared option and passes freely. Nothing in [Joining stepped commands](03-joining-stepped-commands.md) changes.
