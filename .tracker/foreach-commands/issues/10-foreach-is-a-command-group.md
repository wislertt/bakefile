# 10: `bake foreach` is a command group

Spec: [foreach commands](../spec.md) (Revision 2). Glossary: **Foreach command**.

**What to build:** `bake foreach` becomes a typer command group and each declared foreach command becomes one of its subcommands, so typer draws the help and each command has its own `--help`. Foreach's own flags (`--include`, `--exclude`, `-c/--concurrency`, `--fail-fast/--no-fail-fast`, `-v`) are options of the group and go before the command name. A foreach command passes everything after its name to the SubBakebooks, replacing its default arguments whole, as today. `ForeachCommand` gains an optional `help`. The current epilog, the usage-line override and the per-bakebook help command class go. Build the subcommands per MetaBakebook from its `foreach_commands` table on bake's existing command group registration.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] `bake foreach -c 1 -v update` runs `update` with its default arguments in each SubBakebook, one at a time, with passing output shown; the runner settings and child command lines match what the old `bake foreach` produced.
- [ ] Everything after a foreach command's name, unknown options included, reaches the SubBakebooks and replaces the default arguments whole.
- [ ] `bake foreach <command> --help` shows the command's help, default arguments, concurrency (when set), SubBakebooks and whether it is verbose, and states that typed arguments replace the defaults; `bake foreach <command> -- --help` passes `--help` to the child.
- [ ] An undeclared command exits 2 before any process starts, with an error that lists the declared foreach commands; `_foreach` called directly keeps its exit 1 error.
- [ ] `bake foreach --help` lists the foreach commands in typer's own Commands panel, each row showing its `help` when given, else a summary (default argument line, SubBakebooks when not all, `verbose`); a SubBakebooks panel in typer's style lists the resolved paths, with a plain-text form when rich or markup is off.
- [ ] An empty table shows "none declared" in the group help; a SubBakebook entry matching no bakefile does not fail the help.
- [ ] `bake foreach` with no command shows the group help.
- [ ] `_foreach(args, ...)` keeps its signature and rules; `bake -n foreach ...` still passes the dry run to each child.
- [ ] The demo foreach scenes use the group form and `bake demo all` ends with every scene passing or failing as meant (`foreach-undeclared` now exits 2).
- [ ] The MetaBakebook docs show the new help and exit code, the step-model release notes say an undeclared command is a usage error, and the glossary entry for **Foreach command** says it is a subcommand of `bake foreach` and drops "sub-command" from _Avoid_.
- [ ] The meta CLI tests are rewritten for the group form; targeted tests and `bake lint` pass.
