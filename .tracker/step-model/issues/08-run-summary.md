# 08: Run summary

Type: grilling

Status: resolved

## Question

How does a command put things aside while it runs so that bake prints them together at the very end? The user's case: a result tally ("6 passed, 1 failed") or an important message gets buried under later output, and every command that wants a closing summary builds its own. The step runner's summary line should be one user of this, not a special case.

To settle: the API and its name (`self.ctx.summary.add(...)` is a placeholder), what an entry is (a line, a titled section, a severity), the order and look of the printed summary, and how the step runner's tally and failed-step list use it.

## Settled before this ticket (2026-12-02, with the user, while reviewing the step runner prototype)

- **Explicit only.** A command adds an entry when it needs one. `console.warning` is not collected automatically.
- **It lives on the run, not the Space:** on the context of one bake invocation (`self.ctx`), so `assert-setup-dev` calling `self.lint()` and a test calling a command twice cannot leak entries into another run.
- **bake prints it, once, as the last thing before the process exits,** also when the command fails or is interrupted.
- **Nested and chained commands share one summary** at the very end, not one per inner command.
- **foreach, first version: no special treatment.** Each SubBakebook is its own process, so its summary is part of that entry's normal output. Handing child summaries to the parent is a later version.

## Open, for this ticket

- **CI:** whether the same entries are also written to the GitHub Actions job summary (Markdown appended to the file named by `$GITHUB_STEP_SUMMARY`, shown on the run's Summary page).
- **Warnings inside a step:** the prototype folds `console.success` and `console.info` into the step's row and leaves `console.warning` loose (DAG step runner prototype). With collection explicit, does a warning from a passing step stay loose, or does the step add it to the summary itself?
- **Two processes in update:** `bake update` ends by running `bake post-update` as a fresh process, which would print its own summary (see setup-dev and update as stepped commands).
- **Skipped steps:** the prototype's tally puts a tier that was not selected and a run cut short by `--fail-fast` under one "skipped" count.
- **Returning the result:** whether the step runner also returns its outcome to the calling command, besides adding it to the summary.

## Answer

Settled with the user on 2026-12-02 in one grilling session, after reading the prototype's tally (`prototype/dag-step-runner`), the batch runner's summary and the console helpers.

### Entry

An entry is a severity (success, info, warning, error: the four the console helpers have) and a message of one or many lines. The severity's mark goes on the first line and the other lines are indented under it. There are no titled sections and no separate detail field. Raw text such as a traceback or tool output goes in with `markup=False`.

### API

`self.ctx.summary.success(message)`, `.info`, `.warning`, `.error`, each taking `markup=True` like the console helpers.

- No generic `add`: the severity gives the mark and colour, the GitHub Actions annotation, and the vocabulary `console` already has.
- Append-only: no reorder and no remove. A command controls order by when it adds (a repo's override adds before or after `super().lint()`). A reorder API would let one command rewrite another's entries, and nothing needs it today; it can be added later without a break.
- Adding an entry prints nothing at that moment. A command that wants the line in both places also calls the console helper.

### Printing

bake prints the run summary once, to stderr, as the last output before the process exits: also when the command fails, on Ctrl-C, and after the traceback of an unhandled exception.

- Entries print in the order they were added, after one blank line, with no heading and no rule.
- Nothing prints when there are no entries.
- Entries are display only: an error entry does not change the exit code.

```
! uv-upgrade: 2 packages held back by constraints
✗ lint  6 passed, 1 failed in 3.2s
    ✗ ruff-check (exit 1)
```

### The step tally

The tally is an ordinary entry. Each stepped command adds one:

- It starts with the command name (`lint  6 passed, 1 failed in 3.2s`), so several stepped commands in one run (`assert-setup-dev` running setup-dev, then lint) read apart. In that case lint's tally moves from the middle of the output to the end.
- Success severity when nothing failed, error otherwise, with the failed steps as its following lines.
- The command adds it in a `finally`. On Ctrl-C it is an error entry ending in `(interrupted)`, with the running steps counted as failed and the unstarted ones as skipped.
- `--plan` and `--dry-run` add no tally.

**Skipped** means only "never started after a fail-fast stop", as in the batch summary. A step outside the selected tier, or dropped by `--include` / `--exclude`, is not counted; `--plan` shows those.

### What the step runner returns

The runner returns a result (passed, failed with exit codes, skipped, seconds) and neither prints a tally nor raises. The stepped command adds the tally from it and raises `typer.Exit(1)` when a step failed, so `self.lint()` and `super().lint()` behave as today and return nothing. A child that needs the result calls the runner method directly.

### Warnings inside a step

A `console.warning` from a passing, collapsed step stays loose, printed above the step's row as in the prototype, and is not collected. A step author who needs it at the end calls `self.ctx.summary.warning(...)` instead.

### update's two processes

One summary and one tally, printed by the parent `bake update`.

- The parent names a temp file in the internal variable `_BAKE_RUN_SUMMARY_FILE` and passes it to `bake post-update`.
- A bake process that sees the variable writes its entries (severity, message, markup flag) and its step results to that file as JSON at exit, and prints no summary itself.
- The parent appends the child's entries after its own and merges the step results into one tally (`update  14 passed in 41s`).
- If the child dies without writing, the parent tallies its own steps and adds an error entry for `post-update`.

foreach is unchanged in the first version (each SubBakebook prints its own summary inside its entry's output). The same handover is how child summaries would reach the parent later.

### GitHub Actions

Warning and error entries print as `::warning::` / `::error::` annotations, as the console helpers do, which puts them on the run's Summary page. The annotation carries the entry's first line; the other lines print plain under it. No Markdown is written to `$GITHUB_STEP_SUMMARY` in this effort.

### Internal environment variables (convention, amends Command options models)

The step model adds two variables that one bake process sets for another, so the rule is written down. `_BAKE_REINVOKED` already follows it.

- **Setting**, `BAKE_NAME`: a user may set it; documented; stable.
- **Internal variable**, `_BAKE_NAME`: one bake process sets it for another. Not documented on the site, may change in any release, never set by a user. Each has an `ENV__BAKE_NAME` constant in `src/bake/utils/settings.py`, the only place the string appears.
- `_prepare_subprocess_env` strips every `_BAKE_*` variable from the commands bake runs (it strips `_BAKE_REINVOKED` today), and the code that starts the intended child passes the variable explicitly. So a `ctx.run("bake ...")` inside a step, or a foreach child, cannot write into the parent's summary file.
- The two new variables are `_BAKE_RUN_SUMMARY_FILE` and `_BAKE_CONCURRENCY_BUDGET`. The second renames `BAKE_CONCURRENCY_BUDGET` from Command options models: foreach sets it for its children and a user caps concurrency with `-c`. foreach passes it explicitly to each SubBakebook process.
- The rule goes in `CODING_STANDARDS.md` with the implementation.

### Glossary

Written into `GLOSSARY.md` with the implementation, like the other step model terms:

**Run summary**: the lines a command sets aside during one bake invocation, which bake prints together, in the order they were added, as the last output before it exits. Each is an **entry** with a severity. _Avoid_: summary alone (the batch runner has its own summary line).

No ADR: nothing here is hard to reverse.
