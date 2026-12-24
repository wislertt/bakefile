# Bring every bake command to the output style

Status: needs-triage

2026-12-24, chosen by the maintainer as the next task after the current release.

**What to build:** every `bake` and `bakefile` command prints in the style of `docs/site/usage/output-style.mdx`. `bake secret`, `bake setup-fnox` and, except for their total, stepped commands follow it already. The page is the target: where a command differs, the command changes.

## 1. Audit, before any change

List every command, bakelib's Spaces included, with what it prints on a pass, a warning, a failure and a wait, on a terminal and piped. Mark each difference from the page. The maintainer reads the list before the changes start.

Known starting points, from a search of `src/` on 2026-12-24:

- **Cyan**: `src/bake/ui/style.py` (`code()`), `src/bake/ui/logger/utils.py`, `src/bake/cli/utils/version.py`, the help texts in `src/bake/cli/bakefile/run.py` and `uv.py`, `src/bakelib/spaces/rust/space.py` and `src/bakelib/spaces/deploy_events/terminal.py`. `src/bake/ui/README.md` lists `[cyan]` as a common tag.
- **Whole sentences in colour**: `console.info` prints its message in blue, with no `●`.
- **Total lines**: a stepped command (`tally_message()` in `src/bake/steps/runner.py`) and a batch (`src/bake/ui/run/display.py`) colour their counts and make skipped ones yellow. The page keeps counts normal and skipped things dim. `tally_message()` also leaves the command's name out of bold, and dims the failed output it repeats.
- **Dry run of `get`**: `bake -n secret get` prints a plain line, without the blue `●` that the other dry runs have.

## 2. Change

- [ ] The audit covers every command, and each difference in it is fixed or has the maintainer's reason to stay.
- [ ] No output uses cyan.
- [ ] Every command that waits on the network or another tool shows the shared spinner while it waits, by the spinner rules on the page. Quick local work gets none.
- [ ] `bake secret get`, `bakefile env` and `bakefile export` stay plain: no colour, no spinner and no extra text on stdout.
- [ ] Without colour, each command's output still says how it went.
- [ ] `docs/site/usage/output-style.mdx` no longer says that some commands differ, and `docs/site/usage/logging.mdx` and `src/bake/ui/README.md` describe the helpers as they then print.
