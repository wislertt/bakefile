# 02: DAG step runner prototype

Type: prototype

Status: resolved

## Question

Does a dict of named steps with `after=` / `before=` edges, run by `graphlib.TopologicalSorter`, hold up on the real `bake lint`? Build a throwaway runner (edges, `lock=`, `--concurrency`, collapsed per-step output, summary line, keep-going) behind a `bakebook2` (see AGENTS.md) and react to it: is ordering easy to read and override from a child, does `before=` replace `_get_lint_steps_before_format` cleanly, does parallel output stay legible, what breaks.

## Answer

Edges work, but they are more than lint needs and they cause problems a simpler model does not have. The step model moves from `after=` / `before=` edges to **priority numbers** (prek's model). Settled with the user on 2026-12-02 after running both models on the real `bake lint`.

Prototype: branch `prototype/dag-step-runner` (deleted once the work shipped) (`src/bakelib/spaces/base/_prototype_step_runner.py`, a TEMP `bakebook2` / `bakebook3` at the bottom of `bakefile.py`; `bake -b bakebook2 lint2 --plan`, `-s -c 4`, `--fail NAME`). It first ran the edge model, then was reworked to priorities. In its final form the fields sit on the real `LintStep` (`priority`, `parallel`, with `LintStage` in `steps.py`), each Space sets them where it defines its steps, `_get_lint_steps_before_format` is gone, and plain `bake lint` sorts by priority.

### What the edge model showed

- It runs: `graphlib` with dict order as tie-break gave a stable order, keep-going and fail-fast worked, `bake lint -s` went from 4.4s to 1.9s at `-c 4`.
- **A named edge needs its author to know the other step.** A Space knows its bases' steps, never a sibling Space's. `ManagedContentSpace` cannot name `ruff-format`, so "before any formatter" meant listing formatters by name and missed any a sibling added. `_get_lint_steps_before_format` covered that for free.
- **Deleting a step broke the parent's edges** (a child that deleted `toml-sort-mise` got a missing-name error from a step it did not write).
- **Replacing a step replaced its edges**, so a child had to read the parent's edges to reorder safely.
- A `StepGraph` object (steps plus a separate edge map) was weighed and dropped: it split a step's definition in two and did not solve the sibling problem.

### The model

- `priority: int`, lower runs first, ties in dict order. Each command has an `IntEnum` ladder with gaps (lint: `PRE_FORMAT = 10`, `FORMAT = 20`, `CHECK = 30`), so Spaces share names and a child can hook between rungs (`LintStage.FORMAT + 5`). The field has a default, so most steps never write a number.
- **A step runs alone unless it sets `parallel=True`.** The parallel steps of one priority run together, up to `--concurrency`, after that priority's alone steps. A forgotten flag costs speed, not a race. Formatters stay alone at `FORMAT`; read-only checks opt in.
- `tier` is unchanged and separate: tier is whether a step runs, priority is when. (`managed-content-lock` always runs but must come before the upgrades.)
- No graph, no `graphlib`, no `after` / `before`. Add, replace and delete are plain dict edits and nothing can dangle. The fixed-point hooks become enum values.
- Lint needs no lock. With alone-by-default, an in-run `lock=` may not be needed at all (see ticket 04).
- Measured on this repo, `bake lint -s`: 5.9s serial, 2.6s at `-c 4` (the serial format stage costs about 0.7s against the edge model).

prek, checked against its configuration reference: `priority` is an integer or a named alias, same priority runs concurrently, default is one priority per hook in config order, there is no lock ("use a unique `priority` if you need exclusivity"), two concurrent hooks writing the same files are "undefined", and a hook that stages its fixes runs alone. Our alone-by-default rule gives by construction what prek leaves to the config author.

### Facts for the spec

- **Worker threads lose `self.ctx`.** Typer's vendored click keeps the current context per thread; the runner must push the parent's context in each worker (`typer._click.globals.push_context`).
- **One `Live` at a time.** Each `ctx.step` opens its own Rich `Live`, so a parallel batch needs one shared `BatchDisplay` with a row per step; a small window adapter lets `ctx.run` write into its row (hook at `src/bake/ui/run/main.py`, `_RunView`).
- **Parallel output gaps:** Python-level messages (`console.success`) print as loose lines outside their step's row; result lines come in finish order; names pad differently in a batch and alone; an interactive command cannot run inside a batch.
- **Fixed on `feat/step-model` (commit `e380215`, not part of the model):** the three `[locked]` messages in `bakefile.py` lost their prefix because Rich read `[locked]` as a style tag; they now pass `markup=False`. Found while reading the prototype's output.
- **Fixed on `feat/step-model` (same commit), a collapsed step ends without a blank line:** `ctx.step` printed a blank line after every step, right for a block of output and wrong for a one-line row, so a list of collapsed steps came out double-spaced. It is now printed only when the step did not collapse (`_close` in `src/bake/ui/run/step.py`, one test, one README sentence), pass or fail, and the runner calls plain `console.step(name, collapse=True)`. No command in `src/` used a collapsed step before.
- **Fixed on `feat/step-model` (same commit), a failed step's output keeps bake's own colours:** a collapsed step saves its lines as strings, and bake's own lines (`❯ command`, the `✓` / `✗` result line, a folded step's lines) were saved as plain text, so they printed colourless under the gutter while the tool's output kept its colours. They are now saved with their ANSI codes (`to_ansi` and `cmd_line` in `src/bake/ui/look.py`, used by `StepWindow` in `src/bake/ui/run/step.py`). Open for the spec: the failed command's name prints bold under the gutter, as loud as the step's own row.
- **Messages inside a step:** the prototype sends `console.success` and `console.info` into the running step's row (`_wrote_in_step` in `src/bake/ui/console.py`), so a pass shows one row per step and a failure shows them under the gutter. `warning` and `error` still print loose: whether a warning from a passing step stays visible is for the spec.
- Keep-going: a failed step does not stop later steps in lint. `--fail-fast` skips the rest.

### Survey of existing ordering (this repo's Spaces, the company Space layer, work repos, the user's repos)

Every ordering found fits priorities: append after the parent (about nine in ten), a fixed spot before a base step (only `ManagedContentSpace`), replacing a whole method to drop one part (dotfiles, ai-coding-crash-course; named steps make this a delete by key), and a repo's own serial chain (dotfiles). No case needs two independent chains. What does not fit a flat step list is not ordering; it is ticket 07.
