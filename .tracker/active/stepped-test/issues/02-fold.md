# 02: `fold=False` keeps a step's output on a pass

Status: ready-for-agent

**What to build:** A bakebook author marks a step `fold=False`, and on a pass the step's row keeps its output, as an interactive step's does today, while the other steps of the run fold to `✓ name  time`. Unlike `interactive`, it means only "keep the output": the step may be parallel. See the spec's second Implementation Decision and the glossary's Fold.

**Blocked by:** None (can start immediately)

- [ ] `Step` has a `fold` field, default `True`; existing steps behave exactly as today
- [ ] A passing `fold=False` step keeps its output; a failing one shows its output as any failed step does
- [ ] A `fold=False` step may be `parallel`; with neighbours running beside it, its output is kept and theirs folds
- [ ] `-v` still unfolds every step, whatever `fold` says
- [ ] `fold` survives `replace`, `extend` and `Steps.join`, and is listed with the run-only fields where `interactive` is
- [ ] Tests at the CLI seam (interactive terminal fixture and the log shape) cover the above
- [ ] The stepped-commands docs page lists `fold` in the `Step` field table and says how it differs from `interactive`
