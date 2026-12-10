# Phase lines in the run

Type: task
Status: resolved
Blocked by: 18, 19

[Phases in the run](14-phases-in-the-run.md). The form is visible in the prototype: `context.py`'s runner prints it, so `bake -C scripts/prototype/stepped_commands -f _context.py -b bakebook bd` shows every phase line in dim.

## What to build

A run, not only `--plan`, says where it is: a long `bd` stream can tell build from deploy, and a tailed CI log names the phase a failure happened in.

- One dim line with the phase's name, printed where the phase changes, before the phase's first step and before its `open` row. The first phase prints too, so every run starts by naming where it is.
- Uniform for every stepped command: lint gains two or three dim lines, a joined command one per prefixed phase (`deploy:release`). No special case for joined commands; no separator, no dashes, no gutter, no per-step prefix.
- The line prints before a parallel group starts, since the batch's steps share their phase.
- Nothing else moves: the plan table keeps its column, a step's `help=` stays `--plan` only, the tally line is unchanged.
- The dim line is the only phase view CI gets, which is the reason for it.
- Decided here: how the line behaves on a narrow terminal and on a dry run.
- The change belongs in the shipped runner's live output, not in `Steps`: the plan is unchanged, the run gains the lines.

## Acceptance criteria

- [x] A run prints one dim line per phase change, first phase included, before the phase's first step and `open` row
- [x] A joined command's lines use the prefixed phase names; lint's lines are uniform with the same rules
- [x] A parallel batch prints its line before the batch starts
- [x] The plan, `help=` and the tally are unchanged
- [x] The narrow-terminal and dry-run behaviour is decided, implemented and tested

## Comments

Resolved on 2026-12-10. Decisions made at implementation:

- `_show_phase` in `src/bakelib/spaces/base/step_runner.py` prints the line on stderr with the step rows, from `run_steps`' batch loop before `open_before`. A command with no phases prints none.
- Narrow terminal: the line prints whole on one line, never wrapped or cut, so a tailed log keeps the full name. bake's console already prints that way (overflow `ignore`), so no option is passed.
- Dry run: the lines print as on any run, since a dry run walks the same steps and contexts.
- A run inside an open step indents its lines two spaces per step around it, like its rows; inside a step's window they fold with the rows, unindented.
- Tests: `tests/unit/bakelib/spaces/base/test_phase_lines.py`; `rows_and_phase_lines` in `tests/utils/stepped.py` reads rows and whole dim lines from a colour terminal, a phase shown as `[name]`.
