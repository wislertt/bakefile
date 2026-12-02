# 05: Command options models

Type: grilling

Status: resolved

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

## Answer

Settled with the user on 2026-12-02 in one grilling session, after reading the stepped commands in `src/bakelib/spaces/base/`, `MetaBakebook`, and every `bakefile.py` under `~/vault/repos`.

### No `<Command>Options` models in this effort

Stepped commands keep plain typer signatures with bakelib's defaults. This supersedes the "Per-repo defaults" bullet of Step model direction.

- **Why:** no repo changes a flag's default today. The overrides of `lint`, `setup_dev` and `update` in data-kit, glz-projects, gcp-landing-zone, xbrain and leetcode-py add steps, which the step dict covers. run-abc's case (children run with `update -ff` and serial lint) is the foreach table, set on the meta side. Concurrency and fail-fast already have settled defaults.
- **A repo that wants another default** overrides the command and calls `super()` with it.
- **Adding models later breaks nothing:** the flags stay the same and a model would only supply their defaults.
- **No env var layer**, since there is no model to set.

Considered and dropped on the way:

- Generating the command's flags from the model's fields (each field carrying a `typer.Option`). It works on typer 0.29.3 (checked: count flags, `--x/--no-x` pairs, `--help` defaults, a subclass's extra field), but the method no longer shows its flags, it is a new mechanism in `bake`, and it served one case with no user.
- Explicit signatures with `None` for "not given" and a model supplying the defaults. Plain, but still a layer for a default nobody has asked to change. This is the shape to start from if a real case appears.

### A child flag whose value changes what a step does

No shared mechanism. The child overrides the command, adds the flag, and keeps the value on itself for the step to read. If a real case shows that is too clumsy, the fix is a run-scoped value on `self.ctx`, not arguments on `Step`.

### A step's inputs

`Step.run` stays a zero-argument callable (confirms "no kwargs on `Step`" from setup-dev and update as stepped commands). `Step(fn, args=...)` would bind at the moment the dict is built, the same moment a lambda does, so it adds nothing.

| Input                                                      | Where the step gets it                            |
| ---------------------------------------------------------- | ------------------------------------------------- |
| A value known when the step is defined (a command, a path) | Bound into `run` with a lambda or `partial`       |
| Repo configuration                                         | A field or method on the bakebook, through `self` |
| The run's environment (dry run, verbosity, platform)       | `self.ctx`                                        |
| A value several steps need                                 | A method on the Space, cached if expensive        |

A step stashing a value on `self` for a later step is possible but unsupported: the value is missing when the earlier step is excluded, skipped by tier, deleted or replaced, the read can come first when both are parallel, and nothing survives into update's `POST` process.

### Tier flags

As today: `lint` takes `-s` (default position `fast`), `setup-dev` and `update` take `-f` (default position `platform`). All three take `--tier NAME`, which runs only that tier. Both flags on every stepped command was considered for undoing a repo's default; with no model there is nothing to undo, and the second flag would be dead.

### Concurrency

- `-c` as settled before this ticket (above): `0` auto, `1` serial, `N` that many, default `0`; `foreach_concurrency` an int defaulting to `0`; `os.process_cpu_count()` where it exists.
- **foreach over an auto inner run:** foreach takes `budget` = the CPU count, or its `-c N`. It runs `min(budget, children)` SubBakebooks at once and gives each `max(1, budget // running)` through the env var `BAKE_CONCURRENCY_BUDGET`, which the child's auto (`-c 0`) reads as its cap in place of the CPU count. An explicit `-c N` in the passed args is left alone. By env var, not by appending `-c`, because foreach runs any command and one that is not stepped would reject the flag. No jobserver.
- **foreach's own settings** stay plain fields on `MetaBakebook`: `foreach_concurrency` and the `ForeachCommand` table.

No glossary change and no ADR.

## Comments

- 2026-12-02: Run summary renames `BAKE_CONCURRENCY_BUDGET` to `_BAKE_CONCURRENCY_BUDGET` under its convention for internal environment variables (leading underscore, stripped from the commands bake runs, passed explicitly by foreach to each SubBakebook process). The mechanism above is unchanged.
