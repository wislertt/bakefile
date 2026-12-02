# 05: Command options models

Type: grilling

Status: open

## Question

How does a `<Command>Options` pydantic model bind to a typer command's defaults, so the repo's model sets the default and the CLI flag still wins? Where do the models live, how does a child Space extend one when it adds an option, and should `BaseSettings` let env vars set them (for example `SETUP_DEV_OPTIONS__FAST=1`)?

## Settled before this ticket (2026-12-02, while reviewing the step runner prototype)

These concern `--concurrency/-c` and feed the options models:

- **One meaning for every `-c` in bake**, lint and foreach alike: `0` is auto (one per CPU, capped at the batch size), `1` is serial, `N` is that many. The user chose `0` over an `auto` keyword and over a bare `-c`; typer 0.29.3 cannot give an option an optional value (it ignores `is_flag` / `flag_value`, and `-c lint` would swallow a positional).
- **The default is `0` (auto), not 1.** A step runs alone unless it sets `parallel=True`, so concurrency only touches steps their author declared safe; the default no longer waits for the built-in step audit. This supersedes "default 1 until the built-in steps are audited" in Step model direction.
- **foreach today** takes `-c N` with `min=1` and treats omitted (`None`) as auto, through `os.cpu_count()`. To match: accept `0`, make `foreach_concurrency` an int defaulting to `0`, and use `os.process_cpu_count()` where it exists (3.13+), which respects a container's CPU limit.

Still open, for this ticket: **foreach times the inner command.** An auto outer run over an auto inner run can start cores x cores processes. Proposed: foreach divides the budget, passing each child about `max(1, budget // children)` unless the user gives `-c` (always passing `-c 1` wastes cores when there are few SubBakebooks). A Make-style jobserver only if that measures as too slow.

## Added by setup-dev and update as stepped commands (2026-12-02)

A step reads a child's own option from the options model. Case to cover: a child flag whose value changes what a step does (not just whether it runs, which is `--include` / `--exclude`). The child extends the model, adds the flag to the command, and the step reads the resolved value:

```python
class LeetcodeLintOptions(LintOptions):
    skip_docs: bool = False


def _gen_catalog(self) -> None:
    if not self.lint_options.skip_docs:
        self.ctx.run("uv run python scripts/gen_catalog.py")
```

To settle here: how the CLI flag's value reaches the model the step reads (the resolved options of this run, not only the repo's defaults), and the attribute's name.
