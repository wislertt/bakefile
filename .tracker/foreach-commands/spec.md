# Spec: foreach commands, a per-command `-v`, and a demo you can copy

Status: ready-for-agent

Builds on the step model (`.tracker/step-model/`), not yet released. Decision record: [ADR 0014](../../docs/adr/0014-verbose-means-output-per-command.md). New glossary term: **Foreach command**.

## Problem Statement

`bake foreach` runs any word as a command in every SubBakebook. Nothing tells a user which commands make sense: `bake foreach --help` lists only foreach's own flags, a typo starts one failing process per SubBakebook, and a command that only some SubBakebooks have (`foo` exists only in `examples/simple`) fails in the rest. The `foreach_commands` table already holds default arguments, but the help does not show it, and this repo does not use it: `-ff` for `update` is written by hand in the update step.

Seeing what ran is just as unclear. Foreach hides the output of every SubBakebook that passed. A stepped command folds each passing step to one line, and the only way to unfold it is the global `bake -v`, which also turns on warning logs; `bake lint -v`, the form people type, is an error. Even `bake -v` does not unfold a foreach run.

The demo shows the machine lock only inside one process, where nothing ever waits on it, and it never shows a step that runs alone beside a parallel batch across SubBakebooks. Most scenes print output without saying which command or flag produced it, so a reader cannot tell what `stepped-plan` is about or reproduce a scene outside the demo.

## Solution

A MetaBakebook declares its **foreach commands**: the only commands `bake foreach` runs, each with its default arguments, its concurrency, the SubBakebooks it exists in, and whether it takes `-v`. `bake foreach --help` lists them with the resolved SubBakebooks, and an undeclared command fails before any process starts. Arguments typed after the command replace its default arguments whole.

`-v` gets one meaning per place. The global `bake -v` sets the log level only. `bake lint -v`, `bake setup-dev -v`, `bake update -v` and `bake foreach -v` show everything inside the run, passing output included, down through a foreach run that a step starts. Foreach also passes the dry run to each SubBakebook.

The examples gain a stepped `warm` command whose first step holds a shared machine lock, and a `check` command that fails on purpose in one example. The demo gains scenes for every foreach behaviour, the lock wait across processes included, and every scene prints the command line that reproduces it.

## User Stories

1. As a MetaBakebook author, I want to declare which commands `bake foreach` runs, so that users run only commands that make sense across my SubBakebooks.
2. As a user, I want `bake foreach --help` to list the declared foreach commands, so that I know what I can run without reading the bakefile.
3. As a user, I want the help to show each foreach command's default arguments, so that I know what `bake foreach update` really runs.
4. As a user, I want the help to show each foreach command's concurrency when it has one, so that I know why it runs one SubBakebook at a time.
5. As a user, I want the help to show which SubBakebooks each foreach command runs in, so that I am not surprised when it skips one.
6. As a user, I want the help to list the resolved SubBakebook paths, so that I know where foreach will run.
7. As a user, I want the help to show "none declared" when the table is empty, so that I know why every command is rejected.
8. As a user, I want the usage line to show the declared command names, so that the first line of help already answers what I can run.
9. As a user, I want an undeclared command to fail before any process starts, so that a typo costs nothing.
10. As a user, I want that error to list the declared foreach commands, so that I can fix the typo at once.
11. As a MetaBakebook author, I want to declare that a command exists only in some SubBakebooks, so that `bake foreach build` runs where `build` exists and does not fail in the rest.
12. As a MetaBakebook author, I want a foreach command's SubBakebooks given as paths or globs, so that I declare them the same way as the MetaBakebook's own SubBakebooks.
13. As a MetaBakebook author, I want loading to fail when a foreach command names SubBakebooks outside the MetaBakebook's own, so that a wrong path does not silently run nothing.
14. As a user, I want `--include` and `--exclude` to narrow within the command's own SubBakebooks, so that the table says where a command can run and the flags pick from that for one run.
15. As a user, I want `bake foreach update` to run `update -ff` in each SubBakebook when the table says so, so that I do not type the same flags every time.
16. As a user, I want any arguments I type after the command to replace the default arguments whole, so that what I type is exactly what runs and count flags never add up.
17. As a user, I want the help to say that typed arguments replace the defaults, so that the rule is not a surprise.
18. As a repo maintainer, I want the update step that updates the examples to use the declared `update` defaults, so that `bake update` and `bake foreach update` share one source of flags.
19. As a user, I want `bake lint -v` to show the output of every step, passing ones included, so that I can see what a check printed without failing it.
20. As a user, I want `bake setup-dev -v` and `bake update -v` to do the same, so that every stepped command reads alike.
21. As a user, I want `bake foreach -v` to show each SubBakebook's output, passing ones included, so that I can see what each run printed.
22. As a user, I want `bake update -v` to show the output of a foreach run inside a step, so that `-v` means everything inside, all the way down.
23. As a MetaBakebook author, I want to mark a foreach command as taking `-v`, so that `bake foreach -v update` also unfolds the steps inside each SubBakebook.
24. As a user, I want foreach `-v` not to pass `-v` to a command that is not marked, so that `bake foreach -v hello` does not fail with "No such option".
25. As a user, I want `bake -v` to set the log level only, so that seeing logs and seeing output are separate choices.
26. As a user, I want a passing step to stay folded under `bake -v lint`, so that turning on logs does not flood the step rows.
27. As a bakebook author using `ctx.step` in a plain command, I want its folding not to depend on log verbosity, so that every command folds the same way.
28. As a user, I want `bake -n foreach update` to run each SubBakebook's update as a dry run, so that I see what each would do, not only the command lines foreach would start.
29. As a reader of the examples, I want a small stepped `warm` command in each example, so that I see a stepped command with a locked step, a parallel batch and a step that runs alone.
30. As a demo viewer, I want `bake foreach warm` to show one SubBakebook waiting for the other's machine lock, so that I see what a machine lock does across bake processes.
31. As a demo viewer, I want the same run to show a step that runs alone next to a parallel batch, so that I see the difference between running alone within one run and the machine lock across runs.
32. As a reader of the examples, I want a `check` command that passes in one example and fails in the other, with a comment saying the failure is on purpose, so that the foreach failure demo uses a real failure and no one mistakes it for a bug.
33. As a demo viewer, I want a foreach scene that fails in one SubBakebook and goes on in the other, so that I see what `--no-fail-fast` does.
34. As a demo viewer, I want a scene that runs an undeclared command, so that I see it rejected before any process starts.
35. As a demo viewer, I want a scene that runs a command declared for one SubBakebook only, so that I see foreach skip the other.
36. As a demo viewer, I want a scene that shows default arguments as a dry run, so that I see `-ff` added without anything real running.
37. As a demo viewer, I want foreach scenes with and without `-v`, so that I see the difference passing output makes.
38. As a demo viewer, I want stepped scenes with `-v`, so that I see the same flag work on a stepped command.
39. As a demo viewer, I want every scene to print the command line that reproduces it, so that I can copy it and get the same output.
40. As a demo viewer, I want a scene that differs only by a flag to be that flag on the base demo command, so that the printed line is a real command and names the flag.
41. As a demo viewer, I want a scene with no CLI behind it to print its demo command and the API call it shows, so that I know which part of the API I am looking at.
42. As a maintainer, I want `bake demo all` to still exit 0 only when every scene passes or fails as meant, so that CI keeps catching a broken scene.
43. As a downstream repo maintainer, I want the release notes to list the allow-list and the `-v` split as breaking changes, so that I know to declare my foreach commands and move my `-v`.
44. As a MetaBakebook author, I want the MetaBakebook docs to describe foreach commands, their SubBakebooks, `-v` and the help, so that I can declare them without reading the code.
45. As a bakebook author, I want the stepped command docs and the console output docs to say what `-v` does now, so that the docs match the behaviour.

## Implementation Decisions

- **Foreach commands are an allow-list.** `bake foreach` runs only commands declared in the MetaBakebook's `foreach_commands` table. Any other command exits 1 before any process starts, with an error that lists the declared commands. There is no escape hatch.
- **`ForeachCommand` gains two fields.** `sub_bakebooks` holds paths or globs of where the command exists; it defaults to all of the MetaBakebook's SubBakebooks. `verbose` (default false) says the command takes `-v`. The existing `args` and `concurrency` stay.
- **A foreach command's SubBakebooks must fall inside the MetaBakebook's.** An entry that matches no SubBakebook of the MetaBakebook fails at load, with a message naming the entry.
- **Selection order.** A run starts from the command's SubBakebooks, then applies `--include` and `--exclude`. A filter pattern that matches nothing in that set fails as today.
- **Default arguments.** Arguments typed after the command replace the default arguments whole, as today. The help states the rule.
- **Help.** `bake foreach --help` shows the declared command names in the usage line, and an epilog that lists each foreach command with its default arguments, its concurrency when set, and its SubBakebooks, then the resolved SubBakebook paths. An empty table shows "none declared". Resolving paths for the help must not fail the help when a SubBakebook entry matches nothing; it shows the entry as matching nothing instead.
- **The `_foreach` step applies the same rules.** A subclass that calls the protected `_foreach` directly gets the allow-list, the command's SubBakebooks and its defaults, like the `foreach` command.
- **A per-command `-v`.** `lint`, `setup-dev`, `update` and `foreach` take `-v`/`--verbose` (a plain on flag, not a count). In a stepped command it turns off folding for every step and batch of the run. In foreach it makes the runner show passing output, and appends `-v` to the child command only when the foreach command is declared `verbose`.
- **`-v` reaches a foreach run inside a step.** The run's output setting is readable by a foreach that a step starts, so `bake update -v` unfolds the SubBakebook output of its examples step. The setting is per run, held where a step can read it, not a process-wide global.
- **The global `bake -v` sets the log level only.** Neither the step runner nor `ctx.step` reads log verbosity any more. `ctx.step` keeps quiet result lines for passing commands in an open block unconditionally; a plain command that wants an output flag declares its own. Recorded in ADR 0014.
- **Dry run reaches the children.** Under `bake -n`, foreach starts each SubBakebook with the dry-run flag, so the child does its own dry run.
- **This repo declares its foreach commands.** The root bakefile declares `update` (default `-ff`, verbose), `hello`, `foo` (only in `examples/simple`), `warm` (verbose), and `check`. The update step that updates the examples calls `_foreach` with `update` alone and no fail fast, taking `-ff` from the table.
- **Examples.** Each example gains a stepped `warm` command: a first step holding the machine lock named `examples-cache` (about one second, then an echo), two parallel steps, and one step that runs alone. Each gains `check`, which passes in `examples/simple` and fails in `examples/python-package` with a readable message and a one-line comment saying it fails on purpose for the foreach demo.
- **Demo scenes.** The foreach scenes become: `foreach` (hello, parallel), `foreach-sequential`, `foreach-verbose`, `foreach-defaults` (update under dry run), `foreach-subset` (foo), `foreach-fail` (check, no fail fast), `foreach-undeclared`, `foreach-lock` (warm). The foreach scenes run the real `foreach` command path, so the line they print is the real command.
- **Flag variants are flags.** A scene that differs from another only by a flag is that flag on the base demo command: `bake demo stepped --plan`, `bake demo stepped -v`, `bake demo stepped-meta --plan`, `bake demo stepped-meta -v`. The separate `stepped-plan` and `stepped-meta-plan` commands go. Scenes with different steps (`stepped-fail`, `stepped-flat` and the like) stay separate commands.
- **Every scene prints its command line.** Before its output, each scene prints a `$ ...` line that reproduces it when copied: a real `bake foreach ...` line, `bake demo <scene> <flags>`, or for a scene with no CLI behind it, `bake demo <scene>` followed by one dim line naming the API call it shows (such as `ctx.run(..., collapse=True)`). `bake demo all` prints the same lines.
- **Docs.** The MetaBakebook docs, the stepped command docs, the console output docs (the `ctx.step` quiet line rule) and the step-model release notes are updated. The release notes list two breaking changes: `bake foreach` rejects undeclared commands, and the global `-v` no longer unfolds steps.

## Testing Decisions

- A good test drives a command through its CLI and asserts on what a user sees or what would run: the exit code, the printed output, the child command lines and the runner settings. It does not assert on private helpers.
- **MetaBakebook, through its CLI with a fake runner.** Prior art: the MetaBakebook unit tests, which invoke the bakebook through a typer runner and replace both task runners with a fake that records tasks and keyword arguments. New tests cover: an undeclared command exits 1 with no runner started and the declared names listed; a command limited to some SubBakebooks gets only those tasks; such an entry outside the MetaBakebook's SubBakebooks fails at load; `--include`/`--exclude` narrow within the command's set; typed arguments replace defaults; the help lists commands, defaults, concurrency, SubBakebooks and resolved paths, and "none declared"; `-v` shows passing output and appends `-v` only for a `verbose` command; the dry run reaches each child command line; `_foreach` called from another command obeys the same rules. Existing tests that run an undeclared command are updated to declare it.
- **Stepped commands, through their CLI.** Prior art: the lint, setup-dev and update stepped tests. Test the unfolding once through the shared runner on one command, and check that each of the three accepts `-v`. Cover: `-v` shows a passing step's output; global verbosity alone leaves it folded; `-v` reaches a foreach run inside a step.
- **`ctx.step` in core bake.** Prior art: the console run tests. Cover that a passing command's result line in an open block is quiet whatever the log verbosity.
- **The demo.** No new unit tests. `bake demo all` exiting 0 stays the check (CI runs it). It also fails when a scene did not print its `$ ...` line.
- **Real processes.** One targeted test in the MetaBakebook integration fixtures: two SubBakebooks whose steps hold the same machine lock, run through `bake foreach`, where one reports waiting for the other. Run it alone, never the whole `bake test-integration`.
- Run targeted tests during development, not the full suite.

## Out of Scope

- A `bake foreach --list` command (the help covers it).
- Discovering a SubBakebook's commands by spawning it.
- A lock held per SubBakebook across runs (a "bakebook-level lock"). Running alone within one run and the machine lock across runs are the two concepts, and the demo shows both.
- An output flag for plain commands that open `ctx.step`; each declares its own if it wants one.
- Accepting the global `-v` after a command name.
- Renaming the CI workflow or job from console-demo to demo.
- Any real `bake setup-dev` or `bake update` in the platform or tools tier while building or testing this (only `--plan` or `--dry-run`), and weakening the `no_real_platform_tools` guard.

## Further Notes

- Nothing on the step model branch has been released, so the breaking changes land in the same release notes as the step model.
- `-v` on a stepped command is free today: none of lint, setup-dev or update has a `-v` option.
- The demo `foreach` scenes depend on the root bakefile's foreach commands, so `bake foreach --help` in this repo lists the demo commands next to `update`. They are real commands of the examples, so that is accurate.
- The project Python fix for a skipped active venv (commit `5715687`) matters for running `examples/python-package` from a shell with this repo's venv active.
