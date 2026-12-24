# Print outside text so it can never act as a GitHub command

Status: needs-triage

2026-12-24, from a review of `bake secret`. Older than that work, and not limited to it.

**Problem:** in GitHub Actions, a printed line that starts with `::name::` (after any spaces) is a workflow command. Text bake did not write itself, such as an exception's message, can hold such a line. Escaping is done at each print, so some places miss it. An annotation also ends at its first raw newline, so its reason is cut off.

**What to build:** one shared guard that all of bake's own messages pass through, with no escaping left to a caller. A tool's own annotations and masks in held output still reach GitHub.

Places that miss it, found on 2026-12-24:

- `src/bake/ui/summary.py`, `_print_entry`: only the first line of an entry is escaped.
- `src/bake/steps/runner.py`, `_show_error`: each line of an exception prints at the start of a line.
- `src/bake/ui/console.py`, `error()` and `warning()` in a nested bake, and `script_block`.
- `::group::{name}` in `src/bake/ui/run/step.py` and `src/bake/ui/run/display.py`.

**Done when:** a test feeds a message with `\n::error::x` through each public printer, nested and not, and no output line is a live command.

Also note, for the spinner: ending bake with SIGTERM while it shows leaves the terminal cursor hidden (`src/bake/ui/run/waiting.py`). Stepped commands use the same helper. Ctrl-C is fine.
