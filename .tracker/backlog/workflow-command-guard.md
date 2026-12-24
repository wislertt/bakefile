# Guard the lines that `echo` prints from acting as GitHub commands

Status: needs-triage

2026-12-24: most of the shared guard is in. The message helpers, `cmd`, `block`, `script_block`, `print_lines`, `echo_line`, the run summary, a step's traceback, the `-v` traceback of a bakefile that does not load and the traceback of an exception a command raises defuse outside text, and `::group::` names are escaped.

**Not done:** these prints of bake's own still send outside text as given, so a name or message in one that holds `\n::error::x` would reach GitHub Actions as a live command:

- the row of `waiting` (`_print` in `src/bake/ui/run/waiting.py`)
- the traceback of an exception the launcher catches (`sys.excepthook` in `src/_bake_launcher/lazy_imports.py`)
- the plan table and the phase line (`console.echo` in `src/bake/steps/runner.py`)
- the "not found" message (`warn_if_no_bakebook` in `src/bake/cli/common/obj.py`)
- the deploy events tables (`_echo` in `src/bakelib/spaces/deploy_events/terminal.py`)
- the npm command (`src/bakelib/spaces/node/npm.py`) and the managed-content views (`src/bakelib/managed_content/content.py`)

**Done when:** a test feeds that message through each of bake's own `echo` and row prints, nested and not, and no output line is a live command. A bakefile's own `console.echo` still prints as given.
