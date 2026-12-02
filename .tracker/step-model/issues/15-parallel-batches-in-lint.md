# 15: Parallel batches in lint

Spec: [step model](../spec.md). Decision detail: [DAG step runner prototype](02-dag-step-runner-prototype.md) (facts for the spec), [Built-in step audit](06-built-in-step-audit.md).

**What to build:** `bake lint` runs its read-only checks at the same time and its formatters one at a time, and the output stays one row per step.

**Blocked by:** 14

**Status:** ready-for-agent

- [ ] `-c` / `--concurrency`: `0` is auto (one per CPU, capped at the batch size, the process CPU count where the Python version has it), `1` is serial, `N` is that many; the default is `0`.
- [ ] Neighbouring parallel steps of one priority run together up to the limit; a step that is not parallel is a barrier and runs alone. `--plan` shows the same order with or without `-c`.
- [ ] A batch is one shared display with a row per step, and a command run inside a step writes into that step's row. Only one live display exists at a time.
- [ ] `self.ctx` works inside a step running on a worker thread.
- [ ] `console.success` and `console.info` from a step go into its row; `console.warning` and `console.error` print loose above it.
- [ ] Under fail fast, a failed step in a batch lets the running steps finish and no new step starts.
- [ ] The built-in lint steps have the `parallel` flags of the lint table in Built-in step audit, in every Space and this repo's bakefile.
- [ ] `GLOSSARY.md` has Parallel step with the audit's wording.
- [ ] The batch display tests cover the shared display; batch behaviour is tested through `lint()` on test Spaces.
