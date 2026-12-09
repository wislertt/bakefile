# Phases in the run

Type: grilling
Status: resolved

## Question

Should a run, not only `--plan`, show which phase its steps belong to, and how?

Raised on 2026-12-09 while touring the prototype: a run prints bare step lines, so a long `bd` stream cannot tell build from deploy, and the context `open` and `close` rows (ticket 04) float without saying where they sit. The shipped runner prints no phase during a run; the phase exists only in the plan table. CI, which tails the run, has no map at all.

The options, shown on the real `bakebook bd` run with its five phases: a dim phase line where the phase changes; a plan-style gutter column on every live line; the phase prefixed on every step name; nothing (today).

## Answer

Resolved on 2026-12-09 with the developer. The run prints the phase once, dim, where the phase changes; step lines stay as they are. No separator line, no dashes, no gutter, no per-step prefix.

- **One dim line with the phase's name**, printed before the phase's first step, and before its `open` row. The first phase prints too, so every run starts by naming where it is.
- **Uniform for every stepped command**: lint gains two or three dim lines, `bd` gains one per phase. No special case for joined commands; the names are the prefixed ones the plan already shows (`deploy:release`).
- **Parallel groups**: the line prints before the group starts, since the batch's steps share their phase.
- **Nothing else moves**: the plan table keeps its column, a step's `help=` stays `--plan` only ([Step descriptions in the plan](09-step-descriptions-in-the-plan.md)), and the tally line is unchanged.
- **No new term.** "Phase" per [Checkpoint or phase](10-checkpoint-or-phase.md).

The form is visible in the prototype: `context.py`'s runner prints it as of 2026-12-09, so `bake -C scripts/prototype/stepped_commands -f _context.py -b bakebook bd` shows every phase line in dim.

### What the spec must carry

- The change belongs in the shipped runner's live output (`step_runner.py`), not in `Steps`: the plan is unchanged, the run gains the lines.
- The dim line is the only phase view CI gets, which is the reason for it.
- Decide there how the line behaves on a narrow terminal and on a dry run.
