# Spec: step model

Status: ready-for-agent

Ordering by priority and stages is superseded by [checkpoints and tiers](spec-checkpoints.md).

Synthesised from the resolved tickets of [the step model map](map.md). Each decision below names the ticket that holds its detail and reasons; read the ticket before implementing that part.

## Problem Statement

`bake lint`, `bake setup-dev` and `bake update` are the commands every bakelib repo runs most, and today each is hard to change and hard to read.

- A project that wants to add, drop or reorder one piece of setup-dev or update overrides a whole method (`_setup_tools`, `_update_project`) and copies the parent's body, or uses one of three fixed-spot hooks that only cover the spots bakelib thought of.
- Everything runs one command after another, although most checks and upgrades are independent. A slow lint takes about 6 seconds here where 2.6 is possible.
- Output is a long scroll. A failure in the middle is buried under what follows, and there is no closing line that says what passed and what failed.
- A root bakefile that runs its child projects (run-abc) can fan out only a fixed set of commands, cannot set per-command defaults, and has no protection when two children run `brew` or `rustup` at once.
- The fixes are breaking changes for the company Space layer and the work repos, and there is no way to try them in those repos before they reach `main`: pre-release versions go to Test PyPI only, which dependencies do not resolve from.

## Solution

Lint, setup-dev and update become **stepped commands**: each is a set of named **steps** that a project adds to, replaces, removes or places by name through one hook per command.

- A step says whether it runs (its **tier**), when it runs (its **priority**, usually a named **stage**), and whether it is safe to overlap with its neighbours (a **parallel step**). Steps run alone unless they say otherwise, so a forgotten flag costs speed and never a race.
- Each step prints one row: a live window while it runs, one line on a pass, its full output on a failure. The command ends with a tally, printed with any other set-aside messages as the **run summary**, the last output of the run.
- Steps that change state outside the project hold a **machine lock**, so two bake processes never run `brew` or `rustup` at once. Steps that may prompt are **interactive steps**.
- `foreach` becomes a general fan-out for any command, with per-command default arguments and a concurrency budget shared with the children.
- A **release candidate** is published to PyPI from a `release/N` branch's labelled pull request, and a downstream repo tries it by pinning its exact version.

Lint is built first, then setup-dev and update. The first release candidate is published from `release/1` once all of it is complete.

## User Stories

### Changing a command's steps (project and Space authors)

1. As a repo author, I want to add a step to lint, setup-dev or update by returning the parent's steps plus mine from one hook, so that I never copy the parent's method.
2. As a repo author, I want adding a step under a name that already exists to fail with a clear message, so that I do not silently replace a step I did not know about.
3. As a repo author, I want to replace an inherited step by name and pass only what changes, so that its tier, machine lock and interactive flag are kept without my knowing them.
4. As a repo author, I want to restate a whole inherited step when I really mean to, so that I can change everything about it in one call.
5. As a repo author, I want replacing or removing a step under a misspelled name to fail and list the existing names, so that a typo does not leave the old step running.
6. As a repo author, I want to remove one or several inherited steps by name, so that I can drop a tool my project does not use (dotfiles dropping `mise`, ai-coding-crash-course dropping three).
7. As a repo author, I want to place a step between two steps of the same priority with `after=` or `before=`, so that I can sit between `fnox-age-key` and `fnox-bootstrap-secrets` without moving the parent's steps.
8. As a repo author, I want a positional add to fail when the anchor name is unknown or my step's priority differs from the anchor's, so that the position I asked for is never silently ignored.
9. As a Space author, I want to place a step relative to a named stage (`FORMAT + 5`, `TOOLS - 2`), so that I can order my step against steps from sibling Spaces I cannot name.
10. As a Space author, I want anchor steps such as `mise-tools`, `mise-upgrade` and `clean` on their own priority, so that I can land after them and before the rest of their stage by a number alone.
11. As a Space author, I want my step to get its tier's default priority when I set none, so that a platform step never runs after the project install by accident.
12. As a repo author, I want changing a replaced step's tier to move it to that tier's stage, so that tier and timing stay consistent unless I set a priority.
13. As a repo author, I want the hook's return type to be a named type that my type checker understands, so that a wrong shape is flagged before I run anything.
14. (Superseded: a dict hook fails, see the decisions.) As a repo author with no type checker, I want a hook that still returns a plain dict to keep working, so that the new type does not break my repo for a style point.
15. As a repo author, I want my steps to take no arguments and read what they need from `self` and `self.ctx`, so that every step has one shape.
16. As a repo author, I want a step that needs the platform to read it from the context, so that the same step works in any tier.
17. As a Space author migrating from the old API, I want release notes with a before and after for each removed override point, so that I can rewrite my overrides once.
18. As a repo author, I want written advice on step size and naming, so that my steps look like the built-in ones.

### Running a stepped command (developers)

19. As a developer, I want `bake lint` to run every formatter one at a time and then the read-only checks together, so that it is faster without two tools writing the same file.
20. As a developer, I want `bake setup-dev` and `bake update` to run their independent steps together, so that a fresh machine or a weekly update finishes sooner.
21. As a developer, I want `-c 0` to mean one per CPU, `-c 1` serial and `-c N` that many, with `0` the default, in every command that takes `-c`, so that concurrency reads the same everywhere.
22. As a developer, I want lint to keep going after a failure and report every failed step, so that one run shows me everything to fix.
23. As a developer, I want setup-dev and update to stop at the first failure, so that later steps do not run on a broken state.
24. As a developer, I want `--fail-fast` and `--no-fail-fast` on every stepped command, so that I can flip either default.
25. As a developer, I want a failed step in a parallel batch to let the running steps finish, so that `uv sync` or `cargo update` is never killed halfway.
26. As a developer, I want `-s` on lint and `-f` on setup-dev and update to keep today's meanings, so that my habits and scripts still work.
27. As a developer, I want `--tier NAME` to run only that tier, so that I can run platform work alone (`bake update --tier platform`).
28. As a developer, I want `--include` and `--exclude` by step name or glob, so that I can run or skip a few steps without editing the bakefile.
29. As a developer, I want an `--include` or `--exclude` name that matches no step to fail, so that a typo does not run the step I meant to skip.
30. As a developer, I want `--plan` to print every step in order with its tier and stage and whether it is selected, so that I can see what a run would do and why a step sits where it does.
31. As a developer, I want `bake update` to apply migrations and refresh managed content with the newly installed code, so that an update never runs old logic against new files.
32. As a developer, I want `bake update -ff` to leave the Rust toolchain alone, so that a project-only update makes no machine-wide change.

### Reading the output

33. As a developer, I want each step shown as one row that is live while it runs and folds to `✓ name  time` on a pass, so that a clean run fits on one screen.
34. As a developer, I want a failed step's full output printed under its row with its colours kept, so that I can read the error where it happened.
35. As a developer, I want a parallel batch drawn as one display with a row per step, so that concurrent output does not interleave.
36. As a developer, I want success and info messages printed by a step to stay inside its row, so that a pass is still one line.
37. As a developer, I want a warning printed by a passing step to stay visible above its row, so that it is not folded away.
38. As a developer, I want `-v` to show every step's full output, so that I can watch a run in detail.
39. As a developer in CI, I want each step in its own `::group::`, so that the log is collapsible per step.
40. As a developer, I want a step that may prompt to run alone with the real terminal attached, so that I can type a sudo password or a secret.
41. As a developer, I want one flat list of rows with no group headers, so that the output is the same shape in every command.

### The run summary

42. As a developer, I want a closing line per stepped command (`lint  6 passed, 1 failed in 3.2s`) with the failed steps under it, so that the result is the last thing on screen.
43. As a developer, I want the summary printed also when the command fails, when I press Ctrl-C and after an unhandled exception, so that I always see how far the run got.
44. As a developer, I want "skipped" to count only steps cut by a fail-fast stop, so that the tally is not inflated by steps I did not select.
45. As a developer running `assert-setup-dev`, I want one summary at the very end with a tally per stepped command, so that setup-dev's and lint's results read apart.
46. As a developer, I want `bake update` and its `post-update` process to print one summary and one tally, so that the two processes look like one command.
47. As a command author, I want to set a message aside with a severity during a run and have bake print it at the end, so that an important note is not buried.
48. As a command author, I want the step runner to return its result without printing or raising, so that my own command can act on it.
49. As a developer in GitHub Actions, I want warning and error entries to be annotations, so that they show on the run's Summary page.

### Machine-wide safety

50. As a developer running several bake processes at once, I want a `brew`, `rustup` or `fnox` step to wait for another process's step of the same name, so that brew does not fail with "already locked" and rustup does not race.
51. As a developer waiting on a machine lock, I want a line that names the holder's pid, command and folder and repeats with the elapsed time, so that I know what I am waiting for and can spot a stuck holder.
52. As a developer, I want a machine lock released the moment its holder dies, so that a killed run never blocks the next one.
53. As a Space author, I want to give my own step a machine lock by name, so that my machine-wide tool is protected the same way.

### foreach (root bakefiles)

54. As the author of a root bakefile, I want foreach to run any command across the SubBakebooks with the arguments passed through, so that I do not need a wrapper per command.
55. As the author of a root bakefile, I want per-command default arguments and concurrency (children run `update -ff`, lint runs serially), so that the root encodes how its children should run.
56. As a developer, I want my own arguments to replace the defaults whole, so that count flags never add up.
57. As a developer, I want foreach to share one concurrency budget with its children, so that an auto outer run over auto inner runs does not start cores times cores processes.
58. As a developer, I want `--fail-fast` and `--no-fail-fast` on foreach in place of `--keep-going`, so that it matches the stepped commands.

### Release candidates

59. As the bakefile maintainer, I want every push to a labelled `release/*` pull request published to PyPI as a release candidate, so that work repos can try breaking changes before they reach `main`.
60. As the bakefile maintainer, I want removing the label to stop publishing, so that I control the stream with the switch I already use.
61. As a downstream repo owner, I want to try a release candidate by pinning its exact version and leave by changing one line, so that the trial is explicit and reversible.
62. As a downstream repo owner who did not opt in, I want never to receive a release candidate on a normal upgrade, so that my repo stays on final versions.
63. As a developer, I want to try a release candidate in my global install with one exact-version command, so that I can test the Global `bakefile.py` and repos that rely on the pipx copy.

## Implementation Decisions

### The step and its fields (tickets 02, 04, 07, 10)

- One frozen `Step` base with the fields `run` (a zero-argument callable), `tier`, `priority`, `parallel`, `machine_lock` and `interactive`, and a thin subclass per command (`LintStep`, `SetupDevStep`, `UpdateStep`) that fixes the tier type and the defaults.
- **Tier** is whether a step runs; **priority** is when. They are separate fields.
- `priority` is `None` unless set, and is resolved from the step's tier when the command runs. An explicit priority wins and stays put. This amends ticket 07's "never `None`" (ticket 10).
- `parallel` defaults to `False`. `interactive=True` together with `parallel=True` is an error when the steps are built.
- `machine_lock` is a name or `None`.
- Steps do not pass values to each other and take no arguments. A step's inputs come from a value bound into `run`, from the bakebook through `self`, from `self.ctx`, or from a method on the Space (ticket 05).
- `self.ctx.platform` is a new context property for a step that needs the platform (ticket 07).

### Stages (tickets 02, 07, 10)

- Each stepped command has an `IntEnum` of stages with gaps, so a step can sit between two (`LintStage.FORMAT + 5`).
- Lint: `PRE_FORMAT = 10`, `FORMAT = 20`, `CHECK = 30`. A lint step of either tier defaults to `CHECK`.
- setup-dev and update: `PRE = 10`, `PLATFORM = 20`, `TOOLS = 30`, `PROJECT = 40`, `POST = 50`, as two enums because `POST` is the process boundary only in update. The tiers platform, tools and project default to the stage of the same name.
- Anchor steps sit five below their stage: `mise-tools` in setup-dev and `mise-upgrade` in update at `TOOLS - 5`, `clean` in setup-dev at `PROJECT - 5`, `rustup` in update at `TOOLS - 5`, `action-pin-sources` in update at `PROJECT - 5`.

### The `Steps` collection and the hooks (ticket 10)

- The three hooks (`_get_lint_steps`, `_get_setup_dev_steps`, `_get_update_steps`) are the only extension points. They return `Steps`, one generic class, annotated through the exported aliases `LintSteps`, `SetupDevSteps` and `UpdateSteps`.
- `Steps` reads like a mapping (lookup by name, iteration in order, `in`, `len`). It is not a dict subclass and changes only through three verbs, each returning the collection:
    - `add` takes a mapping of name to step, with an optional `after` or `before` anchor name (one of them, never both). It raises when a name already exists, when the anchor is unknown, and when a new step's resolved priority differs from the anchor's.
    - `replace` takes a name and either keyword changes (every other attribute is kept) or a whole step, one form per call. It raises on an unknown name.
    - `remove` takes one or more names and raises on an unknown one.
- Every error lists the existing names.
- A positional add is resolved into the collection's order when it runs. A later removal of the anchor leaves the added step in place.
- A hook builds a new collection on every call and never returns a shared or cached one.
- Superseded by [checkpoints and tiers](spec-checkpoints.md): the runner reads the collection's tiers and order, so a hook that returns a plain dict fails with `AttributeError`.
- The dict spread goes from every built-in Space, this repo's bakefile and the docs.

### The runner (tickets 02, 06, 08)

- Steps are selected by tier, then by `--include` and `--exclude`, then sorted by resolved priority with ties in the collection's order.
- Inside that order, neighbouring parallel steps run together up to the concurrency limit, and a step that is not parallel is a barrier: it runs alone.
- Worker threads lose the current typer context, so the runner pushes the parent's context in each worker (found by the prototype).
- Under fail fast, a failed step in a running batch lets the running steps finish and no new step starts.
- The platform dry-run override applies to every step whose tier is platform, and the "Detected platform" line and the unsupported-platform warning print once per run, before the first platform step. `_platform_tools_context` and the `platform` parameter go away.
- The runner returns a result (passed, failed with exit codes, skipped, seconds). It prints no tally and does not raise. The stepped command adds the tally and raises an exit of 1 when a step failed, so calling `self.lint()` behaves as today.

### Flags of a stepped command (tickets 01, 05, 07, 10)

- Plain typer signatures with bakelib's defaults. No options models. A repo that wants another default overrides the command and calls `super()` with it.
- `lint` takes `-s` (default position fast). `setup-dev` and `update` take `-f` (default position platform). All three take `--tier NAME`, which runs only that tier.
- `--concurrency` / `-c`: `0` is auto (one per CPU, capped at the batch size, using the process CPU count where the Python version has it), `1` is serial, `N` is that many. The default is `0`.
- `--fail-fast` / `--no-fail-fast`: lint defaults to keep going, setup-dev and update to fail fast.
- `--include` and `--exclude` take step names or globs, on the CLI and as Python arguments. A name that matches no step fails.
- `--plan` prints every step in run order with its tier and stage and whether it is selected. It and `--dry-run` add no tally.

### Output (tickets 01, 02, 04, 07)

- Each step is a collapsed step named by its key: a live window while running, one `✓ name  time` row on a pass, full output under the gutter on a failure, a `::group::` per step in CI, names padded to one width whether a step runs alone or in a batch.
- A parallel batch uses one shared batch display with a row per step, and a window adapter lets a command run inside a step write into that step's row. Only one live display exists at a time.
- `console.success` and `console.info` from inside a step go into its row. `console.warning` and `console.error` print loose, above the row.
- An interactive step is shown as an open block with the terminal attached, never collapsed.
- The three group headers of setup-dev and of update go away.

### Run summary (ticket 08)

- `self.ctx.summary` has `success`, `info`, `warning` and `error`, each taking a message of one or many lines and a markup flag. Entries are append-only and adding one prints nothing.
- The summary lives on the context of one bake invocation. Nested and chained commands share it.
- bake prints it once, to stderr, as the last output before exit, after one blank line, with no heading: also on failure, on Ctrl-C and after the traceback of an unhandled exception. Nothing prints when there are no entries. Entries never change the exit code.
- Each stepped command adds its tally as an ordinary entry in a `finally`: it starts with the command name, has success severity when nothing failed and error otherwise with the failed steps as following lines, and ends in `(interrupted)` on Ctrl-C with running steps counted as failed and unstarted ones as skipped.
- Skipped means only "never started after a fail-fast stop".
- In GitHub Actions, warning and error entries print as annotations carrying the entry's first line.

### update's two processes (tickets 07, 08)

- One collection for update. `bake update` runs every selected step below `POST`, then starts the hidden `post-update` command, which builds the same collection from the newly installed code and runs the steps at or above `POST`. No second process starts when no selected step sits there.
- The tier, fail-fast, include and exclude flags are passed on.
- The parent names a temp file in `_BAKE_RUN_SUMMARY_FILE`. A bake process that sees the variable writes its entries and step results there as JSON at exit and prints no summary. The parent appends the child's entries and merges the results into one tally. If the child dies without writing, the parent tallies its own steps and adds an error entry for `post-update`.

### Internal environment variables (ticket 08)

- A variable one bake process sets for another is named `_BAKE_NAME`, has one constant in the settings module, and is stripped from every command bake runs. The code that starts the intended child passes it explicitly.
- The two new ones are `_BAKE_RUN_SUMMARY_FILE` and `_BAKE_CONCURRENCY_BUDGET`.

### Machine lock (ticket 04)

- `filelock.FileLock` (the OS lock, never the soft lock), a new runtime dependency of bake. The lock file is in a `bake/locks` folder under the user's cache directory, one file per name, and stays on disk after release.
- Reach: every bake process of the current user on the machine.
- Waiting has no timeout. The waiting line names the holder (pid, command, folder), repeats about every 30 seconds with the elapsed time, and falls back to "held by another bake process" when that pid is not alive. The holder's details are text for the message only and live in a file beside the lock file.
- No re-entrancy: a step holding a machine lock must not start a bake that takes the same lock.
- A waiting step keeps its concurrency slot.

### The built-in steps (ticket 06, amended by ticket 10)

- Every built-in lint, setup-dev and update step takes its name, tier, stage, `parallel`, machine lock and interactive flag from the three tables in ticket 06, with ticket 10's anchor priorities.
- Rules behind the tables: a step that writes files runs alone, a read-only check is parallel, the machine locks are `brew`, `rustup` and `fnox`, and the interactive steps are `brew` and `fnox-bootstrap-secrets`.
- Behaviour changes: `rustup` in update moves to the tools tier; `managed-content-sync` in setup-dev moves to `PRE`; applying migrations is a named step in both commands.
- Removed with no compatibility layer: `_setup_platform_tools`, `_setup_tools`, `_setup_project`, `_update_platform_tools`, `_update_tools`, `_update_project`, and the four fixed-spot hooks (`_get_lint_steps_before_format`, `_get_setup_dev_steps_before_clean`, `_get_update_steps_before_upgrade`, `_get_update_steps_after_upgrade`). `_get_install_commands` stays, since CI install reads it; the `install-dependencies` step runs it.
- This repo's bakefile: `locked-pins` is a slow parallel lint check, and the locked-pins and examples updates are two alone project steps added after the batch.
- Naming convention for built-in steps, as advice in the docs: a tool or subject in kebab case, the same name for the same work in every command, a verb suffix only when one tool has several steps.

### foreach (tickets 01, 05)

- foreach runs any command across the SubBakebooks and passes its arguments through.
- A table on `MetaBakebook` gives a command its default arguments and concurrency. The default arguments apply only when the user passes none; the user's replace them whole. A command not in the table uses `foreach_concurrency`, an int defaulting to `0`.
- `-c` has the same meaning as in the stepped commands and accepts `0`.
- foreach takes a budget (the CPU count, or its `-c N`), runs `min(budget, children)` SubBakebooks at once and gives each `max(1, budget // running)` through `_BAKE_CONCURRENCY_BUDGET`, which a child's auto concurrency reads as its cap. An explicit `-c` in the passed arguments is left alone.
- `--keep-going` becomes `--no-fail-fast`.
- Each SubBakebook prints its own run summary inside its entry's output.

### Release candidate channel (ticket 09)

- A `publish-pypi` job in this repo's ci workflow, in the editable block beside the Test PyPI job, calls the publish workflow with the PyPI registry and token. It runs under the condition that tags a pre-release today: the `pre-release` label on a pull request from a `release/*` (or `develop`) branch. It is this repo's own job, not a zerv flow job and not a template change.
- It does not wait for the test or pre-commit jobs. The Test PyPI job is unchanged.
- The version is zerv's as it comes (`0.0.NrcR.postM`). An rc gets its git tag and no GitHub release.
- It is the first step model change on `release/1`.

### Documents written with the implementation

- `GLOSSARY.md`: Step (widened), Stepped command, Tier, Priority, Stage, Parallel step (ticket 06's wording), Machine lock, Interactive step, Run summary; the Fixed-point step entry is deleted (tickets 04, 06, 08).
- One ADR for the step model: priorities over named edges, alone by default, and why the hooks return a named collection with verbs where ADR 0011 chose a list (tickets 02, 10).
- `CODING_STANDARDS.md`: the internal environment variable convention (ticket 08).
- `CONTRIBUTING.md`: the release candidate procedure (ticket 09).
- The docs site: the stepped commands, the `Steps` verbs with "prefer a priority, use `after=` or `before=` only between two steps of one priority", the note that a Space does not name a sibling Space's step, step size and naming advice, and that an alone step between two parallel ones splits their batch.
- Release notes for every breaking change, with a before and after for the removed override points.

## Testing Decisions

A good test here calls a command the way a project does and asserts on what a user can observe: the commands that ran and their order, the output, the exit code. It does not assert on the runner's internals (thread counts, private scheduling state), so the runner can be rewritten without touching the tests.

- **Main seam: the stepped command on a Space under the mock context.** Build a small test Space, call its `lint`, `setup_dev` or `update`, and assert on the commands the context ran and on stderr. Prior art: the existing fixed-point step tests and setup-dev step tests, including their both-MRO-orders parametrisation. Through this seam:
    - order by priority and collection order, the barrier rule, parallel batches, sibling Spaces in both orders;
    - tiers, `--tier`, `--include` and `--exclude` with the unmatched-name failure, `--plan`;
    - keep going and fail fast, the tally, skipped counts, the exit code;
    - a child adding, replacing, removing and placing steps through its hook;
    - the built-in steps: one test per audit table that reads `--plan`, so a changed tier, stage or flag shows as a diff.
- **`Steps` on its own:** the three verbs, the positional add, and every error message. A pure value with its own interface.
- **Machine lock on its own**, against a temp cache directory: waiting, the holder line, release when the holder dies.
- **The bake CLI through the `run_cli` fixture:** the run summary printed last, on failure and on interrupt, and `_BAKE_*` variables stripped from the commands bake runs.
- **One integration test** with a temporary fixture project: `update` handing over to a real `post-update` process and printing one merged tally.
- **Reused as they are:** the batch display tests for the shared display, and the `MetaBakebook` tests for foreach (pass-through arguments, the per-command table, the concurrency budget).
- **Not tested by code:** the `publish-pypi` job. `bake lint` checks the workflow with jactionlint, and the first release candidate is the real test.
- The fixed-point step tests are replaced by stage tests, not kept beside them.

## Out of Scope

- Migrating run-abc to `MetaBakebook` or parallel lint: designed for here, done later in that repo.
- `<Command>Options` models and an env var layer for defaults (ticket 05).
- Named dependency edges between steps (ticket 02), and an in-run named lock (ticket 04).
- A meta-side way for foreach to run platform work once, and rules for nested SubBakebook directories.
- `test` and other commands as stepped commands.
- Writing run summary entries to `$GITHUB_STEP_SUMMARY`, and foreach handing child summaries to the parent.
- A check for two sibling Spaces picking the same step name beyond `add` raising.
- Rewriting the downstream repos' overrides: each repo does that when it takes the release.
- The fnox vault-versus-environment mismatch noticed in ticket 06.

## Further Notes

- **Order of work.** `release/1` is the integration branch, created from `main`, with adopt-bakelib-next merged in first. The `publish-pypi` job is the first change. Then the step and `Steps` types, the runner and its output, and lint on top of them. Then the machine lock, setup-dev, update, the run summary handover and foreach. The `pre-release` label goes on only when every implementation ticket is done, so the first release candidate carries the whole step model. The tickets are `issues/11` to `issues/22`.
- **Before the first release candidate**, by hand: zerv and data-kit change their bakefile lower bounds from pre-release to final versions. They are the only two repos that would take an rc unasked.
- **To confirm on the first release candidate:** that mise installs an exact rc version of `pipx:bakefile`.
- **To verify when implementing the machine lock:** that the holder details survive in a file beside the lock file (filelock is believed to truncate the lock file on each acquire attempt). OS file locks on a network home directory are untested.
- **Left open by the prototype:** the failed command's name prints bold under the gutter, as loud as the step's own row. Decide when the output is built.
- **Watch:** `clippy` and `ty` compete for CPU in a mixed Python and Rust repo.
- **The prototype** is on branch `prototype/dag-step-runner` (deleted once the work shipped). It is a reference for the runner, the shared batch display and the context push in workers, not code to merge.
- **Accepted risk:** a step renamed or removed upstream stops the command in every repo whose hook names it, until that hook is fixed.
- **The final release** is a squash merge of `release/1` into `main` with no `[MAJOR]` or `[MINOR]` marker, so it ships as the next patch.

## Comments

### Code review fixes

Behaviour, each with a test written first:

- **Ctrl-C while a parallel step waits for a machine lock** no longer hangs bake. `machine_lock(name, stop=event)` polls the lock and raises `MachineLockWaitStopped` (a `KeyboardInterrupt`) once the batch sets its stop event; the step counts as failed (exit 130) in the interrupted tally. Waiting still has no timeout.
- **A step name that matches nothing** (`--include`, `--exclude`, or a hook's `add`, `replace`, `remove`) ends `lint`, `setup-dev` and `update` with one error line that lists the step names and exit code 2, no traceback. `Steps` raises `StepsError` (a `ValueError`) for a Python caller; `plan_steps_or_exit` in `step_runner.py` is where the three commands turn it into the line. Calling `space.lint(include=["typo"])` from Python now raises `typer.Exit(2)`.
- **`post-update` gets `_BAKE_CONCURRENCY_BUDGET`** when `bake update` was given one.
- **`bake -v update` reaches `post-update`:** `_bake_command` passes on `-v`, `--bake-log` and `--log-pretty` when they differ from the defaults. `--dry-run` is not passed on: a dry run only prints the command.
- **A raising `around`** (the platform handling) is a failed step, alone and in a batch, with its traceback shown.
- **No handover row:** a passing `bake update` shows no `bake … post-update` row. The two error entries (`post-update failed`, `post-update ended without reporting its steps`) name the command instead.
- **Spinner frames in captured output:** the common cause was `FORCE_COLOR` making rich read a pipe as a terminal, so the console was interactive. `bake.ui.console` now sets `force_interactive=False` when the stream is not a terminal and `TTY_INTERACTIVE` is unset, which covers a child of foreach and `post-update` in a log. The ticket 18 workaround stays in a narrower form: `post-update` is told to force colour only where the parent's console has colour, so one log is coloured in both processes or in neither.
- **`--plan`** has two more columns: `RUNS` (`parallel`, `alone`, `interactive`) and `LOCK` (the machine lock or `-`). The three audit-table tests read every audited attribute from it, and the docs examples are real output.

Documented standards:

- Tests use the `ENV__BAKE_*` constants; generated bakefile text has the constant put in.
- `tests/README.md` lists `isolate_machine_locks`, `no_real_platform_tools`, the new shared helpers and the `ctx.run` exception of `test_update_stepped.py`, and says the runner is tested through the commands.
- `tests/unit/bake/ui/test_summary.py` is new and mirrors `bake/ui/summary.py`; the `run_cli` tests stay in `tests/unit/bake/cli/bake/test_run_summary.py`. The guard test moved to `tests/unit/bakelib/spaces/base/`.
- What-comments removed or rewritten as a why, bare "lock" replaced in `spaces.mdx`, and `wait_interruptibly` is public in `bake.ui.run.main`.

Refactors, with no behaviour change:

- `update()` runs through `run_stepped_command`, which takes `then=` for what follows the steps (the handover). `_StepFlags` in `_tools.py` carries the six flags of setup-dev, update and post-update and builds the `post-update` arguments (`as_args`). `_FastOption` and `_TierOption` are declared once. The three `_plan_*_steps` wrappers are gone.
- `auto_concurrency()` in `bakelib/utils/_concurrency.py` is the one budget read; `INTERRUPTED_EXIT_CODE` is in `bake.ui.run.step`.
- `UpdateTier` is `SetupDevTier`; `MACHINE_TIERS`, `LINT_TIERS`, `PLATFORM_TIER` and `TOOLS_TIER` are in `steps.py`, and the default stage of each tier is derived from the stage enum. Both stage enums stay. `BREW_MACHINE_LOCK`, `RUSTUP_MACHINE_LOCK` and `FNOX_MACHINE_LOCK` are in `machine_lock.py`.
- Shared test Spaces, readers and fixtures are in `tests/utils/stepped.py` and `tests/unit/bakelib/spaces/base/conftest.py`.
- The batch row gets its display, lock and process callback passed in, the parallel-step message is on the row, and `step()` and `StepBatch.step()` share `_entered`.
- `console.VERBATIM` replaces the repeated `markup=False, highlight=False, emoji=False`; `around` defaults to a null `StepAround`.
- Renamed: `_fold_into_step`, `_run_step_showing_its_traceback`, `_show_traceback`, `_say_outside_the_row`, `_home_relative`, `_describe_holder`, `_register_with_step`, and `codes_at_interrupt` in place of the rebound `ended`.
- `machine_lock` lost `command=` and `folder=`: the holder details are always the process's own command line and folder, and the tests set those. `repeat_seconds=` stays, since the repeat line cannot be tested in reasonable time without it.

Left as it is:

- **The four severity methods of `RunSummary`.** `functools.partialmethod` would make them one line each, but the type checker then stops checking their arguments, and they are the public `ctx.summary.warning(...)` interface. Each is already one line.
- **Four typer signatures** (`lint`, `setup_dev`, `update`, `post_update`) still declare the options. Plain typer reads them from the signature, so a new option is one line in each plus one field of `_StepFlags`.
- **Tier names in stack Spaces** (`tier="tools"`) stay string literals: that is the form the docs teach, and the `Literal` type checks them.
- Not touched, as agreed: `_tools.py` holding several concerns, the runner not attaching the terminal for an interactive step, and the scope additions recorded in the ticket Comments.

### Output fixes after the first real `bake update`

- The `brew` step is three steps in setup-dev and update: `brew-update`, `brew-upgrade` (the only interactive one) and `brew-cleanup`. `brew list` and `brew leaves` no longer run. This replaces the `brew` row of the audit tables in ticket 06.
- The "Detected platform" line prints only with the command's `-v` (or the global log level); the unsupported-platform warning is unchanged.
- `action-pin-sources` runs `actions-up` through the context, so its output stays in the step's row.
- A `foreach` started inside a step prints its rows and no tally of its own.
- `update` and `post-update` pad their rows to one width, the longest selected step name of the whole plan.
- `mise-upgrade` passed with a warning when `mise upgrade` failed, while Homebrew's mise was broken. Superseded: it fails again now that the fix shipped.

### Step outcomes, after the second real `bake update`

- A step's function returns `Skip(reason)` or `Warn(message, output=..., hint=...)`; any other value is a pass and an exception is a failure. Rows show `✓`, `- name  reason`, `!` and `✗`, and the tally counts warned steps (a warning tally when none failed). A run summary warning added inside a step marks that step and the steps around it as warned. Only a failure sets a non-zero exit code; whether it stops the run stays `--fail-fast`. ADR 0013 records the choice.
- `Warn` output is cut the same way for every step: from the first line that mentions an error (else the last lines), at most 10 lines, without colour codes, blank lines or earlier progress frames. Summary detail lines wrap under their indent on a terminal.
- `mise-upgrade` returned `Warn` with a hint that linked the upstream issue. Superseded: it fails again now that Homebrew's mise is fixed.
- `bakefile-upgrade`, setup-dev's `bakefile-sync` and lint's `bakefile-lint` are renamed `pep723-bakefile-upgrade`, `pep723-bakefile-sync` and `pep723-bakefile-lint`, and all three are planned only for a `bakefile.py` with PEP 723 metadata. This replaces their rows of the audit tables in ticket 06.
- Rows opened inside a step (a nested step, a `foreach` run from a step) are indented under it. In an open step at verbosity 0, a command that passes prints no result line, and an open block ends without a blank line.
