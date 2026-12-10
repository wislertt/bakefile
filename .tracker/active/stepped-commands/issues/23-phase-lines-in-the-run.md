# Phase lines in the run

Type: task
Status: ready-for-agent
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

- [ ] A run prints one dim line per phase change, first phase included, before the phase's first step and `open` row
- [ ] A joined command's lines use the prefixed phase names; lint's lines are uniform with the same rules
- [ ] A parallel batch prints its line before the batch starts
- [ ] The plan, `help=` and the tally are unchanged
- [ ] The narrow-terminal and dry-run behaviour is decided, implemented and tested
