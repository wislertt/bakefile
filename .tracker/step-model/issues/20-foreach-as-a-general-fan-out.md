# 20: foreach as a general fan-out

Spec: [step model](../spec.md). Decision detail: [Step model direction](01-step-model-direction.md), [Command options models](05-command-options-models.md).

**What to build:** A root bakefile runs any command across its SubBakebooks with arguments passed through and per-command defaults, and an auto outer run over auto inner runs does not start more processes than the machine has CPUs.

**Blocked by:** 13, 15

**Status:** ready-for-agent

- [ ] foreach runs any command across the SubBakebooks and passes its arguments through.
- [ ] A table on `MetaBakebook` gives a command its default arguments and concurrency. The defaults apply only when the user passes no arguments; the user's replace them whole.
- [ ] A command not in the table uses `foreach_concurrency`, an int defaulting to `0`. `-c` accepts `0` and means what it means in the stepped commands.
- [ ] foreach takes a budget (the CPU count, or its `-c N`), runs `min(budget, children)` SubBakebooks at once and passes each `max(1, budget // running)` explicitly in `_BAKE_CONCURRENCY_BUDGET`.
- [ ] A stepped command's auto concurrency reads that variable as its cap; an explicit `-c` in the passed arguments is left alone.
- [ ] `--keep-going` is replaced by `--fail-fast` / `--no-fail-fast`.
- [ ] Each SubBakebook prints its own run summary inside its entry's output.
- [ ] The `MetaBakebook` tests cover the table, the pass-through and the budget; the meta-bakebook docs are updated.
