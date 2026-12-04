# 11: Foreach commands with their own options

Spec: [foreach commands](../spec.md) (Revision 2). Glossary: **Foreach command**.

**What to build:** a MetaBakebook author can give a foreach command its own options. `ForeachCommand.args` takes either a sequence of strings (as today) or a function: typer reads the function's parameters as the subcommand's options and arguments, and the function returns the arguments for the SubBakebooks. So a `lint` that runs `--fix -s --tier slow` by default can offer `bake foreach lint --no-fix`, which runs `lint -s --tier slow`. A command with a function takes only what it declares: no pass-through.

**Blocked by:** 10

**Status:** ready-for-agent

- [ ] A foreach command whose `args` is a function runs the arguments the function returns for the options typed, in each SubBakebook.
- [ ] An unknown option or argument on such a command is a usage error (exit 2) before any process starts.
- [ ] `-v` on the group still appends `-v` after the function's arguments for a `verbose` command.
- [ ] `bake foreach <command> --help` lists the function's options like any typer option; the group help row summarises the command without a default argument line.
- [ ] `_foreach` with the bare name runs the function with its defaults; further arguments are passed to the SubBakebooks as written, replacing what the function would return.
- [ ] The root bakefile gives one cheap foreach command (not `update`) a function with one option, and a `foreach-options` demo scene shows it with its `$ ...` line; `bake demo all` passes.
- [ ] The MetaBakebook docs describe foreach commands with options, with an example.
- [ ] Targeted tests through the MetaBakebook CLI with the fake runner, and `bake lint`, pass.
