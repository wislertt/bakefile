# A context that spans steps

Type: prototype
Status: resolved
Blocked by: 03

## Question

How does a stepped command hold something open across several steps and close it afterwards, also on failure?

Real cases: cloud impersonation around nine steps of a deploy, and the version bump that writes a version into `pyproject.toml` or `Cargo.toml` and restores it. Today both are `with` blocks around a method body.

Options seen:

- (a) One context around the whole command. It also wraps steps that do not need it.
- (b) A context per phase, entered when its first selected step starts and exited after its last, and not entered when none of its steps is selected. The developer leans here.
- (c) Each step enters the context itself. No new concept, but an impersonation would be set up and torn down once per step.

Build (b) on `prototype/stepped-commands` and answer:

- Where the context is declared, and how a child adds or replaces one.
- That it composes under a join: each member brings its own.
- The version bump as one: `build` bumps and restores, and `deploy` bumps again only where the upload reads the version file (a crate yes, a wheel upload no). A step that must run before the bump (building the tool that computes the version) sits at an earlier checkpoint.
- What happens to the context when a step fails, on Ctrl-C, under `--no-tiers --include` of one step, on a dry run, and with parallel steps.
- How its own output and failure show: `around=` today prints outside the step's row.
- Its name, for the glossary.

## Answer

Resolved on 2026-12-09 with the developer. It was first resolved with the name "scope" and renamed to "context" later on 2026-12-09 at the developer's request, because the thing is a Python context manager. Option (b), declared on the `Steps` over phases, and named a **context**:

```python
def _get_build_steps(self, version: str) -> Steps[Step]:
    steps = Steps({...}, phases=("prepare", "compile", "check"), ...)
    return steps.add_context(
        "build-version", partial(self._version_bump, version), phases=("compile", "check")
    )
```

The prototype is on the branch `prototype/stepped-commands`, in `scripts/prototype/stepped_commands/`: `context.py` (a `Steps` subclass with the three methods, the join that carries contexts, and the runner) and the trial `_context.py`. Run one with `bake -C scripts/prototype/stepped_commands -f _context.py [-b <book>] <command>`. The books are `bakebook` (a service with impersonation), `child`, `no_impersonation`, `library`, `crate`, `clash`, `overlap`, `step_fails`, `step_fails_on`, `open_fails`, `close_fails`, `rolls_back`, `slow` and `interrupted`. The file names say "context", which was the ticket's first word for it and is now its name.

### Decisions

- **A context is declared on the `Steps`, by name, over phases.** `add_context(name, create_context, phases=...)`, `replace_context(name, create_context=None, phases=None)` and `remove_context(name)` are methods beside `add` and `add_phase`, and `.contexts` reads them. The constructor takes no contexts. `create_context` is a function that returns a new context manager (`self._impersonation`, or `partial(self._version_bump, version)`). It is called when the context opens, never while the steps are built, so `--plan` starts nothing.
- **Phase level, not step level.** A step a child adds to a spanned phase is inside with nothing more to write. A mark on each step (`within=`) was rejected: a forgotten mark runs the step outside with no error, and run order or a parallel batch can place an unmarked step between marked ones. Phases run in series, so a phase's edge is the only place where no step is running.
- **`phases=` names the edges.** The context spans from the earliest named phase to the latest, and every phase between them is inside, also one a child adds there later. With `phases=` left out it spans the whole command, which is the only form a command with no phases has.
- **It opens before its first selected step and closes after its last.** It is not opened when none of its steps is selected, so `--no-tiers --include report` opens nothing and `--no-tiers --include upgrade` opens it around that one step. Opening and closing happen on the main thread between batches, so parallel steps inside share one opening.
- **Contexts nest or stay apart.** Two contexts whose phases overlap without one holding the other are an error that names both, exit code 2, before any step runs. Of two contexts over the same phases, the first declared is the outer one.
- **Under a join, each member command brings its own.** `Steps.join` carries a member command's contexts and prefixes their phases with the rest (`deploy:release to deploy:verify`). A whole-command context becomes the phases that member command has at the join. This is how a context joins, which [Joining stepped commands](03-joining-stepped-commands.md) left open.
- **Context names are unprefixed, like step names.** The same name in two member commands is an error that names both, when the joined command runs or plans. So a crate's `build` and `deploy` name their bumps apart (`build-version`, `upload-version`).
- **The version bump is a context.** `build` has one over `compile` to `check`, and the step that builds the version tool sits in `prepare`, before it. A `deploy` whose upload reads the version file (a crate) declares a second one over the whole command. A wheel `deploy` declares none. `bd` on a crate bumps, restores, bumps again and restores.
- **A child** changes a context in the builder: it widens or swaps one with `replace_context`, drops one with `remove_context`, and adds one that nests in a parent's.
- **A failed step is not raised into the context.** `__exit__` sees no exception, so a context must be written as `try` and `finally`, and one that rolls back only on an error does not work. With `fail_fast` the context closes at once and the remaining steps are skipped. Without it the rest of the span runs inside, then it closes.
- **A context that fails to open** skips its selected steps and is the failed line of the tally (`open impersonation (exit 4)`). Steps outside it still run unless `fail_fast` is set. **One that fails to close** fails the run the same way (`close impersonation`), and under `fail_fast` the later steps are skipped.
- **Ctrl-C closes every open context**, innermost first, with `KeyboardInterrupt` as the exception. The developer pressed it during `-b slow deploy`: the step failed with exit 130, `close impersonation` ran, and the tally said "(interrupted)".
- **A dry run opens contexts as any run does.** A context handles a dry run itself, as a step does. Today's `with` blocks already work so: `publish` enters `_version_bump_context` on a dry run and the write goes through `ctx.run`, which prints it.
- **Output**: opening and closing are rows of their own, `open <name>` and `close <name>`, folded like a step's row when they pass. They show what the context printed and its traceback. This replaces printing outside the row, which is what `around=` does today.
- **Tally**: a passing open or close is not counted, so `deploy` with eight steps says "8 passed". A failing one counts as one failed and is listed by its row name.
- **`--plan`** shows `open <name>` and `close <name>` rows in the table, at the place they happen in this run: the rows a run prints. An `open` row before the first step of a phase carries that phase's name. A context with no selected step gets a line under the table ("build-version is not opened: no step from compile to check is selected."). This replaced a `CONTEXTS` section under the table on 2026-12-09: the developer found its line ("compile to check, opens before wheel, closes after wheel") hard to read.
- **Name**: a **context**. It is a Python context manager, so it takes Python's own word. bake already passes an object of type `Context` to every command. In prose that object is always written `ctx`, and the bare word "context" means this one. In code the two do not meet: the methods are `add_context`, `replace_context` and `remove_context`, and bake's object stays `ctx` and `self.ctx`. "Scope" was the first name and is now on the Avoid list. The term is in `docs/reference/GLOSSARY.md`.

### What the spec must carry

- The three methods and `.contexts` are on `Steps`, and `Steps.join` carries contexts. The prototype uses a subclass only because it cannot add to `src/`.
- The docs state that a context is `try` and `finally`, and that it is told of Ctrl-C but not of a failed step.
- A whole-command context of a member command is fixed to that member's phases at the join. A phase a child then adds to the joined command between two member commands is outside it.
- A context opens on the main thread and parallel steps run on worker threads. The prototype's contexts set an attribute on `self` and both parallel steps read it. A context that keeps its state in a thread-local or a `ContextVar` was not tried and may not reach them. How the private impersonation keeps its state was not checked.
- A clash of context names, like a clash of step names, shows only when the joined command runs or plans.
- A context's name can equal a step's name. Decide whether that is an error.
- The prototype's runner calls `run_steps` once per batch to open and close between batches. The real runner does this inside its own loop.
- How the folded `open` and `close` rows look in a terminal was seen only in the developer's Ctrl-C run.
- Added on 2026-12-09 from [Moving lint, setup-dev and update onto the decorator](06-moving-lint-setup-dev-update.md): a collection rebuilt from a parent's keeps the parent's contexts, and fails by name when a context's phase was dropped. That ticket also decided that `around=` goes: the platform dry run is a context over the `platform` phase.
- Added on 2026-12-09 from [Step descriptions in the plan](09-step-descriptions-in-the-plan.md): `add_context` and `replace_context` take an optional `help=`, one plain line, which `--plan` shows on the context's `open` row.
- Added on 2026-12-09 from [A step or context shared by two member commands](11-shared-step-or-context-in-a-join.md): the clash of context names stays an error, also for the same function. The rename is the rule, and shared work guards itself on `self`.

### Left to other tickets

- Whether `around=` (once per step, for the platform tier) stays beside contexts or goes: [Moving lint, setup-dev and update onto the decorator](06-moving-lint-setup-dev-update.md).
- Impersonation around the nine parts of the real Helm deploy, and the bump on a real publisher: [Three real shapes on the prototype](05-three-real-shapes.md).
