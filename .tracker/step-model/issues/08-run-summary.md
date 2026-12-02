# 08: Run summary

Type: grilling

Status: open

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
