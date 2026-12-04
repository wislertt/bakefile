# 11: Foreach commands with their own options

Spec: [foreach commands](../spec.md) (Revision 2). Glossary: **Foreach command**.

**What to build:** a MetaBakebook author can give a foreach command its own options. `ForeachCommand.args` takes either a sequence of strings (as today) or a function: typer reads the function's parameters as the subcommand's options and arguments, and the function returns the arguments for the SubBakebooks. So a `lint` that runs `--fix -s --tier slow` by default can offer `bake foreach lint --no-fix`, which runs `lint -s --tier slow`. A command with a function takes only what it declares: no pass-through.

**Blocked by:** 10

**Status:** resolved

- [x] A foreach command whose `args` is a function runs the arguments the function returns for the options typed, in each SubBakebook.
- [x] An unknown option or argument on such a command is a usage error (exit 2) before any process starts.
- [x] `-v` on the group still appends `-v` after the function's arguments for a `verbose` command.
- [x] `bake foreach <command> --help` lists the function's options like any typer option; the group help row summarises the command without a default argument line.
- [x] `_foreach` with the bare name runs the function with its defaults; further arguments are passed to the SubBakebooks as written, replacing what the function would return.
- [x] The root bakefile gives one cheap foreach command (not `update`) a function with one option, and a `foreach-options` demo scene shows it with its `$ ...` line; `bake demo all` passes.
- [x] The MetaBakebook docs describe foreach commands with options, with an example.
- [x] Targeted tests through the MetaBakebook CLI with the fake runner, and `bake lint`, pass.

## Comments

- A command with a function shows `<name> [OPTIONS]` in its group help row where a pass-through command shows its default argument line. Its own help leaves out the default arguments line and the replace rule.
- The root bakefile's `hello` takes `--name` (default `world`), so `bake foreach hello` now runs `hello --name world` in each example. The `foreach-options` scene runs `bake foreach -v hello --name bakers`, with `-v` so the greetings show the name.
- `_foreach` now resolves the arguments and hands off to `_run_foreach(name, given, ...)`, which the CLI subcommand also calls. That way a function returning `[]` is not mistaken for "no arguments typed".
