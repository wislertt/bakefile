# Contexts on the collection

Type: task
Status: resolved
Blocked by: 15, 18

[A context that spans steps](04-context-that-spans-steps.md). Prototypes: `context.py` and the trial `_context.py` on `prototype/stepped-commands` (books for the child, the clash, the overlap, the failures, the interrupt and the dry run). The largest ticket in the spec; the prototype is the reference.

## What to build

A Space declares a context over phases and the run holds it open around exactly the selected steps, closing it on failure and on Ctrl-C:

```python
def _get_build_steps(self, version: str) -> Steps[Step]:
    steps = Steps({...}, phases=("prepare", "compile", "check"), ...)
    return steps.add_context(
        "build-version", partial(self._version_bump, version), phases=("compile", "check")
    )
```

(from the prototype trial; the shape encodes declare-on-the-collection over phases)

- `add_context(name, create_context, phases=..., help=...)`, `replace_context(name, create_context=None, phases=None, help=...)`, `remove_context(name)` and `.contexts` sit on `Steps` beside `add`; the constructor takes no contexts. `create_context` is called when the context opens, never while steps are built, so `--plan` starts nothing.
- `phases=` names the edges: earliest named phase to latest, everything between included, also a phase a child adds there later. Left out, it spans the whole command (the only form a command with no phases has). A step added to a spanned phase is inside with nothing more to write.
- It opens before its first selected step and closes after its last, also on a failed step and on Ctrl-C; it is not opened when none of its steps is selected. Opening and closing happen on the main thread between batches, inside the runner's own loop, so parallel steps inside share one opening.
- Contexts nest or stay apart: overlapping phases without one holding the other are an error naming both, exit code 2, before any step runs. Of two over the same phases, the first declared is the outer one.
- A join carries each member command's contexts, phases prefixed like the rest; a whole-command context becomes the phases that member command has at the join. Context names are unprefixed; the same name in two member commands is an error when the joined command runs or plans.
- A failed step is not raised into the context (`__exit__` sees no exception); the docs say a context is written as `try` and `finally`. With `fail_fast` it closes at once and the remaining steps are skipped; without it the rest of the span runs inside, then it closes.
- A context that fails to open skips its selected steps and is the failed line of the tally; one that fails to close fails the run the same way; steps outside still run unless `fail_fast` is set. Ctrl-C closes every open context, innermost first, with `KeyboardInterrupt`. A dry run opens contexts as any run does.
- Output: `open <name>` and `close <name>` rows of their own, folded like a step's row when they pass, showing what the context printed and its traceback. A passing open or close is not counted in the tally; a failing one counts as one failed, listed by its row name.
- `--plan` shows the `open` and `close` rows at the place they happen in this run; an `open` row before a phase's first step carries that phase's name. A context with no selected step gets a line under the table ("build-version is not opened: no step from compile to check is selected.").
- A collection rebuilt from a parent's keeps the parent's contexts and fails by name when a context's phase was dropped, as it does for a step.

## Acceptance criteria

- [x] A test bakebook's context opens before its first selected step and closes after its last, with `open`/`close` rows, and opens nothing when no step of its span is selected
- [x] Failure, `fail_fast`, Ctrl-C and the dry run each behave as the spec says; the failing-open and failing-close tallies match
- [x] The overlap error names both contexts; a rebuild keeps contexts and fails by name on a dropped phase
- [x] Under a join, a member command's context spans the prefixed phases and a context-name clash errors at run or plan
- [x] The docs state `try`/`finally`, the no-exception-on-failed-step rule, and the not-opened rule

## Comments

Resolved on 2026-12-10. Decisions made at implementation:

- `PhaseContext(create_context, phases=, help=)` is what `.contexts` returns; `help=` is stored only, ticket 21 validates and shows it. `replace_context(help=None)` clears it, leaving `help=` out keeps it.
- `Steps.context_spans()` returns `ContextSpan`s outer first, every spanned phase listed (`(None,)` for a command with no phases), and raises the overlap error. `plan_stepped_or_exit` calls it, so `SteppedPlan.contexts` carries them and `run_steps`/`run_stepped_command` take `contexts=`.
- The runner's `_Contexts` in `step_runner.py` opens and closes between batches in `run_steps`' own loop; `open`/`close` rows run through `_run_alone`, so they fold and show tracebacks like a step's row. Row width grows to fit `close <name>`.
- In `--plan`, an `open` row goes before the first row of its first selected step's batch, so it never splits a parallel bracket.
- A context name equal to a step name is allowed: the rows read `open x` and `x`.
- Not done here: `update` does not pass `contexts=` to its two parts (`_run_update_part` in `_tools.py`); ticket 20 wires it when the platform context replaces `around=`.
- Docs: a "Contexts" subsection under "Your own stepped command" in `docs/site/bakelib/stepped-commands.mdx`; ticket 25 reworks the page.
