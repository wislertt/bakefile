# Init steps, lazy-init steps and a truly lazy `lazy_init`

Status: ready-for-agent

## Problem Statement

A bakebook built from layers of Spaces and mixins has no shared way to set up derived values after its fields load. Each layer adds its own init hook (in data-kit: `_init_glz`, plus set, resolve and validate methods per layer) and chains to the parent with `super()`. The result is hard to follow and hard to change:

- Each layer's set, resolve and validate all finish before the next layer starts, so a child that needs a value set before its parent's set runs has to work around it (data-kit's Cloud Run layer reads `run_region_name or glz_region_name` to get round this).
- A child that wants to replace one piece of a parent's work has to let the parent run, capture its result and overwrite it (data-kit's Cloud Run layer does this to the Artifact Registry artifact name).
- A parent validates before a child has filled the values it checks.
- A layer that overrides a hook without calling `super()` silently drops the parent's work. data-kit's `lazy_init` override already skips bake's own `lazy_init`.

`lazy_init`, the place for heavy work on the selected env, has the same problem, one method each layer overrides by hand with no way to warn and carry on, and two more:

- It is not lazy. `get_bakebook()` (or Bakebook construction) runs it when the bakefile loads, so heavy work also runs on `bake --help`, tab completion and command listing.
- It does not run once. Nothing stops a second call from repeating everything.

Logging set-up has a matching gap. bake defers logging until it is needed (`setup_logging_when_needed`), but after the bakefile loads the CLI runs its own second set-up from the bakebook's fields instead of calling the bakebook. A bakebook that overrides `setup_logging()` (data-kit adds a GCP JSON sink) loses that override under `bake`.

## Solution

**Lazy** gets one meaning across bake: deferred until it is needed, and run once.

A bakebook declares its init work as named steps in a `Steps` collection, the same collection stepped commands use (ADR 0013). A child gets its parent's collection and edits it by name: add, insert after a named step, replace or remove. A wrong name raises `StepsError` instead of being silently ignored.

There are two kinds:

- **Init steps** run when the bakebook is constructed, for every env. They compute cheap derived values in three default phases: set, resolve, validate. An init step passes or raises.
- **Lazy-init steps** run from `lazy_init()`, which now runs once, the first time a command of that bakebook runs. `--help`, tab completion and listing never run it. They hold heavy or side-effect work. The base collection holds a `lazy_setup_logging` step, so steps after it can log. A lazy-init step may return Warn (bake shows a warning and carries on) or Skip (quiet).

Logging set-up splits into two roles, each guarded in code. `bootstrap_logging` is the CLI's set-up before any bakefile loads, armed once per process. `lazy_setup_logging` is the bakebook's set-up, run once per process from its `lazy_init`; it replaces the bootstrap, so a `setup_logging()` override applies under `bake` too. Both keep today's deferral: Loguru is set up only at the first record or the first Loguru import.

A bakebook that declares no steps keeps today's behaviour, except that `lazy_init` runs later and only once, and does not load the step engine.

## User Stories

1. As a bakebook author, I want to declare my init work as named steps, so that the order of the whole chain is readable in one place.
2. As a bakebook author, I want my init steps in set, resolve and validate phases, so that every layer's set finishes before any layer resolves, and every resolve before any validate.
3. As a child-layer author, I want to add an init step to my parent's collection, so that I extend the chain without overriding a hook.
4. As a child-layer author, I want to insert my step before or after a named parent step, so that a value the parent reads is set before the parent's step runs.
5. As a child-layer author, I want to replace a named parent step, so that I change one piece of the parent's work without letting it run and then overwriting its result.
6. As a child-layer author, I want to remove a named parent step, so that I can drop work that does not apply to my layer.
7. As a child-layer author, I want a wrong step name to raise `StepsError`, so that a renamed parent step breaks loudly instead of silently.
8. As a bakebook author, I want validate-phase steps to run after every layer's set and resolve steps, so that a parent never validates values a child has not filled yet.
9. As a bakebook author, I want an init step's exception to come out of construction unchanged, so that the error names the bad input the same way it does today.
10. As a bakebook author, I want an init step that returns Skip or Warn to raise `StepsError` naming the step, so that I don't think a warning was shown when it was not.
11. As an EnvBakebook author, I want init steps to run for every env when it is built, so that a bad config in any env fails at load, not only in the env I happen to select.
12. As a bakebook author, I want init steps to finish before `lazy_init` starts, so that `lazy_init` can read every derived value.
13. As a bakebook author, I want to declare heavy work as lazy-init steps, so that it runs only when a command needs it.
14. As a bake user, I want `bake --help`, tab completion and command listing to skip `lazy_init`, so that they stay fast however heavy the lazy-init steps are.
15. As a bakebook author, I want `lazy_init` to run once even when a command calls another command, or when I call it again, so that heavy work never repeats.
16. As an EnvBakebook author, I want only the env whose command runs to run `lazy_init`, so that heavy work for unused envs never runs.
17. As a bakebook author, I want a lazy-init step to return Warn and have bake show the warning and carry on, so that a non-fatal problem doesn't stop the run.
18. As a bakebook author, I want a lazy-init step to return Skip quietly, so that work that does not apply is not reported.
19. As a bakebook author, I want a lazy-init step that raises to fail the command, so that broken heavy set-up is not hidden.
20. As a bakebook author, I want the base lazy-init collection to hold a `lazy_setup_logging` step, so that my heavy steps placed after it can log.
21. As a bakebook author, I want to add a step before `lazy_setup_logging` (data-kit's stdout noise suppression), so that I don't override `lazy_init` and skip bake's own work.
22. As a bakebook author who overrides `setup_logging()` (a custom JSON sink), I want my override used under the `bake` CLI, so that commands log the way I configured.
23. As a bake user, I want errors while the bakefile loads still logged, so that a broken bakefile is reported before any bakebook logging is set up.
24. As a bake user, I want logging still deferred until the first record or the first Loguru import, so that a run that logs nothing stays fast.
25. As a bakebook author, I want a second `lazy_setup_logging` call with the same settings to do nothing and one with different settings to raise, so that a stray second set-up is loud instead of silently replacing the first.
26. As a Python user of a bakebook without the CLI, I want to call `lazy_init()` myself to set it up, so that I control when heavy work runs.
27. As an author of an existing bakebook that overrides `lazy_init()`, I want my override to keep working (now run lazily and once), so that adopting lazy-init steps is optional.
28. As an author of an existing bakebook with hand-written init hooks, I want them to keep working, so that I can move to init steps one layer at a time.
29. As a bake user, I want a bakefile with no init or lazy-init steps to start as fast as today, so that this feature costs nothing for bakefiles that don't use it.
30. As a step author, I want an init step or lazy-init step that sets a run-only field (tier, parallel, machine lock, interactive, nested rows) to raise when declared, so that I don't expect behaviour init does not have.
31. As a step author, I want init and lazy-init steps to print no pass or fail lines, so that every command stays as quiet as today.
32. As a maintainer, I want init steps and lazy-init steps to reuse the `Steps` collection, so that there is one ordering model to learn and maintain.

## Implementation Decisions

- **Meaning of lazy.** Lazy means deferred until needed and run once. `lazy_init` and `lazy_setup_logging` both follow it. The glossary gets a **Lazy** entry.
- **Hooks.** Bakebook gets two overridable methods that return a `Steps` collection: one for init steps, one for lazy-init steps. A child calls `super()` to get the parent's collection, edits it by name, and returns it.
- **Init steps.** The base init collection has the phases set, resolve and validate and no steps. Bakebook construction builds the collection and runs it after the fields load and the commands register. Steps run one at a time in `run_order()` order. Construction does nothing else: it no longer calls `lazy_init`.
- **When `lazy_init` runs.** Under the CLI, just before the first command body of that bakebook runs, through the bakebook's own app. `--help`, tab completion, listing and any other path that runs no command body never run it. From Python without the CLI, the caller runs `lazy_init()` explicitly. A command method called directly as a Python method does not trigger it.
- **Run once.** `lazy_init` keeps a per-instance guard: a second call, a nested command or a command run after it does nothing. If a lazy-init step raises, the guard is not set, so the error surfaces each time instead of leaving a half-initialised bakebook that looks ready.
- **Removed:** the `_auto_lazy_init` class flag and the `lazy_init` argument of `get_bakebook()` and its EnvBakebooks wrapper. Nothing runs at construction any more, so there is nothing to switch off. `get_bakebook()` only selects; the selected bakebook runs `lazy_init` when its command runs, and unselected envs never run a command. This is a breaking change.
- **Lazy-init steps.** The base lazy-init collection holds one step, `lazy_setup_logging`, which calls the bakebook's `setup_logging()` method, so overriding that method still works. `lazy_init()` builds the collection and runs it. A child places a step before `lazy_setup_logging` with `after=` on that step (through `extend`), and after it by plain declared order. It has no default phases; a child may add them.
- **Logging, two roles.** The deferred helper `setup_logging_when_needed` and the settings flag that guards it today are replaced by two entry points that share its deferral (set up Loguru at the first record at or above the level floor, or the first Loguru import, at most once per arming):
    - `bootstrap_logging`: the CLI's set-up before any bakefile loads, from CLI args and env vars, so loading errors are logged. Armed once per process; a second call does nothing. Where no bakebook loads (a `bakefile` CLI command, a missing bakefile), it stays in force. Not called lazy, since it runs at start-up.
    - `lazy_setup_logging`: the bakebook's set-up, called only through its `lazy_setup_logging` lazy-init step, which calls the bakebook's `setup_logging()` method so overrides still apply. Runs once per process and replaces the bootstrap. A second call with the same settings does nothing; with different settings it raises, naming both. The CLI no longer runs its own set-up after the bakefile loads.
    - The CLI's `--bake-log` and verbosity options must still win over the bakebook's fields as they do today.
    - Tests need a private way to reset both guards between cases; it is not public API.
- **Outcomes.** An init step that returns Skip or Warn raises `StepsError` naming the step and saying that those outcomes are allowed only in lazy-init steps. A lazy-init step that returns Warn adds a warning naming the step, the reason, its hint and output to the run summary, as a stepped command's step does, so it prints after the command's output; outside a `bake` command it prints at once through bake's console helpers. Then it carries on; Skip is quiet; any exception propagates. Allowing Warn in init steps later is a non-breaking change.
- **Step type.** A slim step type for init and lazy-init steps holds only the callable, its phase and its `after=` list. Setting a run-only Step field on it raises at declaration. Whether this is a separate type or a check in the runner is the implementer's call, as long as the `Steps` collection accepts it and the public behaviour above holds.
- **No step engine at startup.** When a bakebook class does not override a hook, Bakebook does not build that collection: init does nothing and `lazy_init()` calls `setup_logging()` directly. The step engine loads only when a class overrides a hook.
- **Backward compatibility.** `lazy_init()` stays the public entry point. A class that overrides `lazy_init()` without `super()` keeps its own behaviour (and so runs no lazy-init steps), now deferred and run once.
- **Glossary.** Add **Lazy**, **Init step** and **Lazy-init step** to this repo's glossary. Init steps and lazy-init steps are kinds of Step with no pass or fail line, so the Step entry gains a note that these two kinds print none. Phase keeps _Avoid_: hook.
- **Docs.** The Bakebook README, the logger README (its logging lifecycle) and the logging usage page describe the new order: `bootstrap_logging` before load, init steps at construction, `lazy_init` with `lazy_setup_logging` at the first command.
- **Shape from the POC.** The approach-A POC ran a chain like this and matched the legacy hook chain on 252 cases (5 envs × 18 Cloud Run configs, plus error cases). The child-layer edit that removed data-kit's two workarounds:

    ```python
    steps.add({"cloud_run_defaults": Step(self._set_cloud_run_defaults, at="set"), ...})
    # Artifact Registry's set reads the run region and image name, so they are set first
    steps.extend("ar_docker_set", after="cloud_run_defaults")
    steps.replace("ar_docker_artifact", run=self._set_run_artifact)
    ```

## Testing Decisions

- Test external behaviour only: values on the built bakebook, which steps ran in which order (recorded by the steps themselves), raised errors, shown warnings, log output, and loaded modules. Do not assert on the collection's internals.
- **Seam 1: building a Bakebook subclass chain directly.** Covers phase order across layers, insert, replace, remove, wrong-name `StepsError`, an init step's exception coming out unchanged, Skip or Warn in an init step raising `StepsError`, a run-only field raising at declaration, construction not running `lazy_init`, `lazy_init` running once, a raising lazy-init step leaving the guard unset, lazy-init steps running after `lazy_setup_logging` by default, a step placed before it, Warn shown and carrying on, Skip quiet, and an old-style `lazy_init()` override still working.
- **Seam 2: a real `bake` run through the CLI.** A command runs `lazy_init` once before its body, also when it calls another command; `--help`, tab completion and listing do not run it; with EnvBakebooks only the selected env runs it while init steps ran for every env; a `setup_logging()` override (a custom sink) is used for the command's logs; a second `lazy_setup_logging` with the same settings does nothing and with different settings raises; `--bake-log` still wins over the bakebook's field; an error while loading a broken bakefile is still logged.
- **Seam 3: startup.** A bakefile whose bakebook overrides neither hook does not import the step engine, and a run that logs nothing does not import Loguru.
- Prior art: `tests/unit/bake/steps/test_phases.py` (ordering by phase), `tests/unit/bake/bakebook/test_bakebook.py` (`lazy_init` on construction, to be rewritten), `tests/unit/bakelib/bakebooks/environ/test_get.py` (env selection), `tests/unit/bake/ui/logger/test_deferred_setup.py` (deferred logging), `tests/unit/_bake_launcher/test_lazy_imports.py` (startup imports). `tests/README.md` describes how to try a real `bake` run.

## Out of Scope

- Migrating bakelib's own after-construction work (BaseSpace's bakebook check, DvcSpace's post-init, MetaBakebook's after-validator) to init steps. A follow-up once this lands.
- Migrating data-kit. It adopts init steps and lazy-init steps in its own repo, and drops its `lazy_init` override in favour of a step before `lazy_setup_logging`.
- Running `lazy_init` when a command method is called directly from Python.
- Pass or fail lines, timing, tiers, parallel runs or machine locks for init or lazy-init steps.
- Showing init steps in `--help` or any listing.

## Further Notes

- ADR 0013 lets a stepped command's step return Skip, Warn or None. Init steps narrow that to None or raise, for three reasons: no current case warns at init; a warning at init would repeat once per env; and logging is not set up until `lazy_init`. Lazy-init steps keep ADR 0013's outcomes. This narrows ADR 0013 for one kind of step and does not contradict it.
- Two decisions here are hard to reverse and surprising without context, so each deserves an ADR when it lands: init steps run at construction for every env, and `lazy_init` runs at the first command instead of at load.
- The CLI's dropped `setup_logging()` override was found while writing this spec, not reported by a user. Confirm it with a failing test before fixing.
- The POC (legacy, approach A and approach B ports of data-kit's init chain, with the equivalence test) is in `poc/init_phases/` on local branch `poc/init-phase-methods`. Run it with `uv run pytest poc/init_phases/test_same.py`.
