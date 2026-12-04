# Map: step model

## Destination

A spec with tickets, ready for `/implement-spec`: lint, setup-dev and update built from named steps ordered by priority, with per-command tiers and locks, plus foreach as a general fan-out. Lint is built first. The spec also covers publishing a release candidate to PyPI from a `release/N` branch, the channel the breaking changes are tried through.

## Notes

- Every decision ticket (01 to 10) is resolved and the spec is written: [spec.md](spec.md). Implementation tickets are `issues/11` to `issues/22`.
- Domain: bakefile and bakelib (`src/bake`, `src/bakelib`). Read `GLOSSARY.md`, `CODING_STANDARDS.md`, `src/bake/ui/README.md` (steps, batch display) and `docs/site/bakelib/meta-bakebook.mdx`.
- Skills: grilling and domain-modeling for grilling tickets; prototype for the runner; research for facts.
- Builds on the adopt-bakelib-next branch (named `LintStep` dict, `steps.py`). The map was charted on `feat/step-model`, a child of `feat/adopt-bakelib-next`; implementation happens on `release/1` (see rc release to PyPI).
- The user's real case: run-abc's root bakefile runs children with `update -ff` and serial lint; design for it, migrate it later.

## Decisions so far

- [Step model direction](issues/01-step-model-direction.md): named step dict (its `after`/`before` edges via `graphlib` are superseded by DAG step runner prototype); lint keeps going, setup-dev and update fail fast; collapsed per-step output; one named tier ladder per command; `<Command>Options` models; foreach a general fan-out with per-command default args; `lock=` and `machine_lock=`.
- [Tiers and shared state](issues/03-tiers-and-shared-state-research.md): tiers do not match reach; `mise use` writes the project config; brew fails on a concurrent run and rustup races, while mise, uv, cargo and the pre-commit store wait, so only `brew`, `rustup` and prompting steps need a `machine_lock`; Rust's `rustup update` sits in update's project tier.
- [DAG step runner prototype](issues/02-dag-step-runner-prototype.md): edges work but sibling Spaces cannot name each other's steps and deletes dangle; the model is prek-style `priority` numbers on a per-command `IntEnum` ladder, steps alone unless `parallel=True` (order inside a priority is amended by Built-in step audit), tier separate, no graph and no lock for lint; prototype on branch `prototype/dag-step-runner` (deleted once the work shipped).
- [Lock terms](issues/04-lock-terms.md): no in-run lock; `machine_lock="name"` is an OS file lock per user (`filelock`) that waits with no timeout and names its holder, with no re-entrancy; prompting steps set `interactive=True`; glossary wording for step, stepped command, tier, priority, stage (replaces fixed-point step), parallel step, machine lock and interactive step.
- [setup-dev and update as stepped commands](issues/07-setup-dev-and-update-as-stepped-commands.md): one update dict with `UpdateStage.POST` as the process boundary; platform behaviour belongs to the tier and steps read `self.ctx.platform`; stages `PRE`, `PLATFORM`, `TOOLS`, `PROJECT`, `POST` in both commands; a `Step` base with a default priority per tier; child flags become `--include` / `--exclude` or an options-model field; the old override points are removed.
- [Command options models](issues/05-command-options-models.md): no `<Command>Options` models, stepped commands keep plain typer signatures and a repo overrides the command to change a default (supersedes Step model direction's per-repo defaults); `Step.run` takes no arguments; `lint` keeps `-s`, setup-dev and update keep `-f`, all take `--tier NAME`; foreach divides its concurrency budget among children through `BAKE_CONCURRENCY_BUDGET` (renamed `_BAKE_CONCURRENCY_BUDGET` by Run summary).
- [Built-in step audit](issues/06-built-in-step-audit.md): every built-in lint, setup-dev and update step has its name, tier, stage, `parallel`, machine lock and interactive flag; writers run alone and read-only checks are parallel, with parallel batches in setup-dev and update from the first release; inside one priority steps run in dict order and only neighbouring parallel steps overlap (amends DAG step runner prototype's "after the alone steps"); machine locks are `brew`, `rustup` and `fnox`; `rustup` in update moves to the tools tier; a failed step in a batch lets the running ones finish.
- [Run summary](issues/08-run-summary.md): `self.ctx.summary.success / .info / .warning / .error(message)` adds an entry (a severity and a message of one or many lines), append-only; bake prints the entries once in the order added, to stderr, last before exit; each stepped command's tally is an ordinary entry and the runner returns its result without printing or raising; skipped means only cut by fail fast; `update` and `post-update` share one summary and tally through `_BAKE_RUN_SUMMARY_FILE`; internal environment variables are `_BAKE_*`, stripped from the commands bake runs.
- [rc release to PyPI](issues/09-rc-release-to-pypi.md): every push to a `release/*` pull request with the `pre-release` label publishes zerv's version (`0.0.NrcR.postM`) to PyPI through a `publish-pypi` job in this repo's `ci.yml`, with no CI gate (green first, then label and rerun) and the label as the only switch; a downstream repo opts in by exact pin, globally by an exact `mise use -g`; tag only, no GitHub release; zerv and data-kit get final lower bounds first; the whole step model is the first rc on `release/1`, published once every implementation ticket is done, its integration branch (from `main`, with adopt-bakelib-next merged in first), and ships as the next patch.
- [Steps collection type](issues/10-steps-collection-type.md): the step hooks return `Steps` (aliases `LintSteps`, `SetupDevSteps`, `UpdateSteps`), a mapping to read that changes only through `add`, `replace` and `remove`, each raising on a wrong name (amends Step model direction's named step dict); `add` takes `after=` / `before=` for a spot between two steps of one priority; anchor steps sit five below their stage and priority is resolved from the tier at run time (amends Built-in step audit); an `--include` or `--exclude` name that matches no step fails.

## Not yet specified

- Whether foreach needs a meta-side way to run platform work once.
- Nested SubBakebook directories in foreach: whether an ancestor directory and its descendant may run at once (proposed: never, deepest first). No real repo with nested SubBakebooks has been looked at yet.
- Whether `test` and other commands become stepped commands too.
- Run summary, later versions: writing the entries as Markdown to `$GITHUB_STEP_SUMMARY`, and foreach handing each SubBakebook's summary to the parent through the same handover file `update` uses.
- Writing the internal environment variable convention (Run summary) into `CODING_STANDARDS.md` with the implementation.
- An ADR for the step model (with a paragraph on the named `Steps` collection and how it differs from ADR 0011, per Steps collection type), and writing the settled glossary wording (Lock terms, with Built-in step audit's change to Parallel step, and Run summary's term) into `GLOSSARY.md` with the implementation; release notes for the breaking changes (`--keep-going`, fixed-point hooks, the removed setup-dev and update override points, `rustup` leaving `update -ff`).
- Writing the release candidate trial procedure (rc release to PyPI) into `CONTRIBUTING.md` with the implementation.

## Out of scope

- Migrating run-abc to `MetaBakebook` or parallel lint: designed for here, done later in that repo.
- `<Command>Options` models ([Command options models](issues/05-command-options-models.md)): no repo changes a flag's default today, and adding them later changes no flag.
