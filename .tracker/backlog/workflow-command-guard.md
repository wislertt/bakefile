# Guard the lines that `echo` prints from acting as GitHub commands

Status: needs-triage

2026-12-24: most of the shared guard is in. The message helpers, `cmd`, `block`, `script_block`, `print_lines`, the run summary and a step's traceback defuse outside text, `::group::` names are escaped, and SIGTERM now stops bake as Ctrl-C does.

**Not done:** the first version of this item asked for one guard that all of bake's own messages pass through. `console.echo` still prints its text as given, and so do the rows and totals bake prints through `echo_line` (`src/bake/ui/rows.py`). A name or reason in such a row that holds `\n::error::x` would reach GitHub Actions as a live command.

**Done when:** a test feeds that message through each of bake's own `echo` and row prints, nested and not, and no output line is a live command. A bakefile's own `console.echo` still prints as given.
