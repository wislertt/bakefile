# Step ordering, parallelism and insertion in other tools (research, 2026-12-03)

Input for the question "should a stepped command order its steps by tier plus a bare number, with semi-automatic numbering?" (follow-up to [ADR 0013](../../../docs/adr/0013-stepped-commands-order-by-priority.md)). Sources are official docs, source code and the tools' own issues, all fetched 2026-12-03. Versions read: prek 0.6.0, pre-commit 4.7.0, lefthook 2.2.4, hk 2.15.0, Gradle 9.9.3 docs, Task 3.55.0 docs, just and mise at their default branch.

Tags: **[V]** = read directly from the linked raw doc, source file or issue. **[F]** = read from the official page through a fetch tool that summarises, so a quote may be slightly inexact. **[U]** = from memory or not confirmed. **[I]** = inference.

## Short answer

- **Bare integers exist, and users complain about maintaining them.** prek and lefthook both shipped a bare integer `priority`. In both, users then asked for names or for a plain ordered list. prek added named aliases for the numbers in July 2026. lefthook added an ordered `jobs` list with nested groups and left `priority` behind on the old `commands` map.
- **Auto-numbering by position exists in prek, and it has the shifting problem.** prek documents it and tells users to number every hook whose order matters. No tool surveyed auto-numbers by position and also expects a third party to insert by number.
- **Tools that let a third party insert by number use a constant default, not a positional one.** WordPress (10), tapable (0), NixOS `mkOrder` (1000), lefthook (0, meaning last). A constant default cannot shift.
- **Numbers plus named anchors exist** in tapable (`stage` plus `before`), Maven 4 (named phase, `before:` and `after:`, then `[n]` inside it), NixOS (`mkBefore` = 500, `mkAfter` = 1500) and prek (aliases). In each, the name is the stable part and the number is local to it.
- **"Whether it runs" and "when it runs" are separate fields almost everywhere.** Maven is the exception: its phase is both.
- **Writers and readers:** only hk solves it in the scheduler (per-file read and write locks). prek calls two writers in one priority "undefined" and since November 2026 merges only neighbouring read-only hooks automatically. pre-commit refuses hook-level parallelism for this reason.

## 1. Comparison table

| Tool                                             | Order is expressed by                                                                                                            | Parallelism is expressed by                                                             | Default when the user says nothing                                                  | How a third party inserts a step                                                                            | How the plan is shown                                                                                 |
| ------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------- |
| **prek**                                         | integer `priority` per hook, lower first; ties by config position; optional named aliases (`priorities:` map)                    | equal `priority` = concurrent group                                                     | implicit priority = the hook's 0-based index in the flattened config, so sequential | no inheritance: one config file per project, edited in place                                                | `prek run --dry-run` (hooks and files, no groups); grouped tree in real output                        |
| **pre-commit**                                   | declared order of `repos` then `hooks`                                                                                           | none between hooks; one hook's files are split across processes unless `require_serial` | sequential in file order                                                            | edit the list; hook repos supply definitions, not positions                                                 | none; the run output is the order                                                                     |
| **lefthook** (`commands`)                        | integer `priority`, else numeric name prefix, else name                                                                          | `parallel: true` on the whole hook                                                      | name order (the map has no order); sequential                                       | `extends`, `remotes`, `lefthook-local.yml` merge by command name; place with a number or a `1_` name prefix | `lefthook dump` prints the merged config                                                              |
| **lefthook** (`jobs`, 1.10+)                     | declared list order; nested `group`                                                                                              | `parallel` or `piped` per group                                                         | list order, sequential                                                              | named jobs merge by name; unnamed jobs are appended; no "insert at"                                         | `lefthook dump`                                                                                       |
| **hk**                                           | named edges (`depends`), `exclusive`, `Group` boundaries, per-file locks; declared order matters only for `exclusive` and groups | everything concurrent unless a rule makes it wait                                       | all steps concurrent, serialized only by file locks                                 | Pkl `amends` of a shared module; add or override steps by name                                              | `hk check --plan`, `--why [STEP]`, `--plan --json` (has `orderIndex`, `parallelGroupId`, `dependsOn`) |
| go-task                                          | `cmds` list order; `deps` unordered                                                                                              | `deps` run concurrently                                                                 | `cmds` serial                                                                       | includes add namespaced tasks; no insertion into another task's `cmds` [U]                                  | `--dry` [U]                                                                                           |
| just                                             | dependency list; `&&` for "after"                                                                                                | `[parallel]` attribute on the parent recipe (1.42+)                                     | dependencies not parallel                                                           | none (edit the recipe)                                                                                      | `--dry-run`                                                                                           |
| mise tasks                                       | `depends`, `depends_post`, `wait_for`                                                                                            | everything it can, up to `jobs`                                                         | parallel unless one depends on another                                              | a task in another file can name any task in `depends`                                                       | `mise run --dry-run` prints commands in execution order                                               |
| Gradle                                           | `dependsOn`, `mustRunAfter`, `shouldRunAfter`, `finalizedBy`; lifecycle tasks as named anchors                                   | the graph, with `--parallel`                                                            | graph order                                                                         | a plugin makes a lifecycle task depend on its task, or adds ordering rules by name                          | `--dry-run`; `--task-graph` (since 9.1.0)                                                             |
| MSBuild                                          | `DependsOnTargets`, `BeforeTargets`, `AfterTargets`; file order means nothing                                                    | n/a here                                                                                | n/a                                                                                 | `BeforeTargets="Link"` from any imported file                                                               | n/a                                                                                                   |
| Maven                                            | named phases in fixed order; inside a phase, POM order; Maven 4 adds `before:`/`after:` and `[n]`                                | n/a here                                                                                | packaging goals, then POM order                                                     | bind a goal to a phase (optionally with `[n]`)                                                              | n/a                                                                                                   |
| GitHub Actions                                   | `needs` (named edges) between jobs; list order for steps                                                                         | jobs parallel by default                                                                | jobs parallel, steps serial                                                         | none across workflows                                                                                       | the run graph in the UI [U]                                                                           |
| systemd units                                    | `Before=` / `After=` (named edges)                                                                                               | everything not ordered starts together [U]                                              | unordered                                                                           | a drop-in file adds `After=` to someone else's unit                                                         | `systemd-analyze` [U]                                                                                 |
| systemd drop-ins, udev rules, run-parts, sysv rc | lexicographic file name, by convention a two-digit prefix                                                                        | none                                                                                    | name order                                                                          | drop in a file with a number between two others                                                             | `run-parts --test`                                                                                    |
| pluggy (pytest)                                  | `tryfirst` / `trylast` / wrapper, else LIFO registration                                                                         | none                                                                                    | LIFO                                                                                | mark the hookimpl                                                                                           | none                                                                                                  |
| tapable (webpack)                                | integer `stage` (default 0) plus `before: "name"`                                                                                | n/a                                                                                     | registration order                                                                  | `stage` or `before`                                                                                         | none                                                                                                  |
| WordPress hooks                                  | integer priority (default 10)                                                                                                    | none                                                                                    | registration order at 10                                                            | pass a number                                                                                               | none                                                                                                  |
| NixOS list options                               | `mkOrder n` (default 1000); `mkBefore` = 500, `mkAfter` = 1500                                                                   | n/a                                                                                     | 1000                                                                                | `mkBefore` / `mkAfter` / `mkOrder`                                                                          | n/a                                                                                                   |

## 2. Per-tool facts

### prek (j178/prek, v0.6.0, 2026-12-01)

The model, from the [configuration reference](https://prek.j178.dev/reference/configuration/#priority) ([raw](https://github.com/j178/prek/blob/master/docs/reference/configuration.md)) and the design proposal [docs/proposals/concurrency.md](https://github.com/j178/prek/blob/master/docs/proposals/concurrency.md), first posted as [j178/prek#1242](https://github.com/j178/prek/issues/1242) and implemented in [j178/prek#1232](https://github.com/j178/prek/pull/1232) (merged 2025-12-20):

- **Order.** "Hooks run in ascending priority order: lower `priority` values run earlier." [V]
- **Parallelism.** "Hooks that share the same `priority` value run concurrently, subject to `PREK_CONCURRENT_HOOKS`" (default: number of CPUs). [V]
- **Type.** `u32`, so no negatives. [V, proposal]
- **Default.** "When `priority` is omitted, the scheduler assigns the hook a priority equal to its index in the configuration file, starting at `0`. This preserves the current sequential behavior by giving each hook a unique, increasing priority by default." [V, proposal]. The source agrees: `priority()` returns the explicit value or `self.idx` ([hook.rs](https://github.com/j178/prek/blob/v0.6.0/crates/prek/src/hook.rs), `fn priority`). [V]
- **Index scope.** The index is taken from "the fully flattened hook list for the current configuration file", across all `repos:` entries. Priorities do not coordinate across config files; in workspace mode each project is scheduled on its own. [V]
- **Ties.** Hooks are sorted by `(priority, idx)`, so equal priorities keep config order for display, and run together ([run.rs](https://github.com/j178/prek/blob/v0.6.0/crates/prek/src/cli/run/run.rs), `fn group_hooks`). [V]
- **`require_serial`** only stops concurrent batches of the same hook. "It does not prevent other hooks from running alongside it; use a unique `priority` if you need exclusivity." [V]
- **Fail fast.** prek waits for the hooks of the current priority, then aborts later groups. [V, proposal]

**The mixing problem is documented by prek itself.** [V, proposal, section "Mixing Explicit and Implicit Priorities"]:

- "Implicit priorities are always derived from the hook's position in the configuration (0-based), regardless of any explicitly configured priorities on other hooks."
- Example: index 0 with no priority gets 0; index 1 with `priority: 10` keeps 10; index 2 with no priority gets 2. "This means a later hook with an implicit priority can run before an earlier hook that was assigned a larger explicit priority."
- Advice: "If you want to avoid surprises when introducing explicit priorities, prefer setting `priority` on all hooks (or at least on every hook whose relative order matters)."
- A code comment in `group_hooks` names the collision case: "an explicit priority can coincide with an implicit one, including a hook that writes files." [V] So `priority: 3` silently shares a concurrent group with whichever hook happens to sit at index 3, and that changes when a hook is added above it. [I]

**Hooks that modify files.**

- Docs, as a danger box: "If two hooks run concurrently and both mutate the same files (or depend on shared state), results are undefined. Use separate priorities to avoid overlap." [V]
- Attribution is lost inside a group. "If files are modified during a parallel priority group, prek can only tell that one or more hooks in the group made changes (not which one)." The whole group is printed as a tree and marked failed, while each hook in it shows "Passed". [V] A user reported this as a bug in [j178/prek#1868](https://github.com/j178/prek/issues/1868); the maintainer answered "We don't recommend grouping hooks that modify files alongside other hooks." [V]
- **Automatic read-only grouping** ([j178/prek#3020](https://github.com/j178/prek/pull/3020), merged 2026-11-14): "Group consecutive implicit priorities only when every runnable hook is `ReadOnly`. Preserve explicit priority barriers and apply fail-fast after the entire group finishes." [V] The docs call it "an internal optimization" that "is not guaranteed and must not be relied on". [V] Read-only status is internal knowledge (`HookEffect::ReadOnly` for builtins and known remote hooks in `hook.rs`); I found no config key for a user to declare it. [V for the enum, I for "no key"]
- **`stage_fixed`** ([j178/prek#3085](https://github.com/j178/prek/pull/3085), merged 2026-12-01): a hook that may stage its fixes "runs alone within its project even if other hooks share its priority. Other hooks in that group can still run together before or after it." [V] `group_hooks` gives such a hook its own group. [V]

**User feedback on bare integers.**

- Workaround by a user in [j178/prek#1242](https://github.com/j178/prek/issues/1242): YAML anchors as names, `priority: &read-only 1000` for checks and `priority: &modifies-all-files null` for writers, "so that I don't have to fiddle with the numbers". Another user asked for built-in "write-serial", "write-parallel", "read-only" groups. [V]
- [j178/prek#2331](https://github.com/j178/prek/pull/2331) "Add aliases for hook priorities" (merged 2026-07-18). Author: "I found it very hard to follow which hooks run in which priority" and "assigning and maintaining int based priorities in a toml file with 50 hooks is a real pain". [V]
- The maintainer's worry in the same PR is the one raised here about stages and tiers: "named priorities would introduce a second grouping concept alongside groups, but with unrelated semantics: groups select hooks, while priorities schedule them. The same natural names, such as `format`, `checks`, or `tests`, are likely to be used for both, which could be confusing." [V] It was merged anyway. The docs now carry a note: "Priority aliases control scheduling. `groups` select which hooks run and have no ordering or concurrency meaning." [V]
- The shipped form is a top-level `priorities:` map from name to integer (`format = 0`, `checks = 10`, `tests = 20`), local to one config; a hook writes `priority = "checks"`. Numbers and aliases can be mixed. [V]
- **Limit of numbers versus a graph:** [j178/prek#1694](https://github.com/j178/prek/issues/1694). With `mypy` and `lint` at 0 and `format` at 10, `format` waits for `mypy` although it only needs `lint`. A DAG PR with `group` and `after` ([j178/prek#1704](https://github.com/j178/prek/pull/1704)) was closed unmerged by its author in April 2026. [V]

**Whether versus when.** `stages` (which git hook) and `groups` (labels selected with `--group`, `--no-group`) decide whether a hook runs. `priority` decides when. They are separate fields. [V]

**Plan.** `prek run --dry-run`: "Do not run the hooks, but print the hooks that would have been run" ([CLI reference](https://github.com/j178/prek/blob/master/docs/reference/cli.md)). The per-hook text is "`<hook>` would be run on N files" (`dry_run_hook` in `run.rs`). [V] I did not run it, so whether dry-run output shows the priority groups is not confirmed.

**Insertion.** prek has no shared or inherited hook list. "Each project uses the selected config in full." [V] So prek never faces a third party inserting by number.

### pre-commit (v4.7.0)

- **Order is config order.** `all_hooks` flattens `repos` then `hooks`; `_run_hooks` is a plain `for hook in hooks` loop ([repository.py](https://github.com/pre-commit/pre-commit/blob/main/pre_commit/repository.py), [run.py](https://github.com/pre-commit/pre-commit/blob/main/pre_commit/commands/run.py)). [V] This also settles the gap in the earlier note: hooks do run one after another.
- **`stages`** selects whether a hook runs for a git hook type: the run keeps a hook only `if args.hook_stage in hook.stages`. It has no effect on order. `default_stages` fills it in. `manual` is a stage that only runs on request. ([docs](https://pre-commit.com/#confining-hooks-to-run-at-certain-stages)) [V]
- **`require_serial`**: "execute using a single process instead of in parallel" ([docs](https://pre-commit.com/#hooks-require_serial)). In `run_xargs` it sets `jobs = 1` for that hook's file batches. It is about one hook's processes, not about other hooks. [V]
- **`fail_fast`**: top level, "stop running hooks after the first failure"; per hook, "pre-commit will stop running hooks if this hook fails". The loop breaks when `config['fail_fast'] or hook.fail_fast or args.fail_fast`. [V]
- **Modified files.** A hook fails when `retcode or files_modified`, found by diffing before and after each hook. That only works because one hook runs at a time. [V for the code, I for the consequence]
- **Why no hook-level parallelism.** In [pre-commit/pre-commit#510](https://github.com/pre-commit/pre-commit/issues/510) the maintainer wrote "there's no guarantee as to whether a hook writes a file or not" and floated `readonly: true` or `allow_parallel: true`; the result was per-hook file parallelism with `require_serial` as the opt-out (v1.13.0). In [pre-commit/pre-commit#2050](https://github.com/pre-commit/pre-commit/issues/2050): "there isn't a way to do this safely". [V]
- **Insertion and plan.** None. A hook repository supplies hook definitions; the position is always the user's. There is no dry run. [I from the docs and CLI]

### lefthook (v2.2.4)

Two generations live side by side.

**`commands` and `scripts` (maps).**

- `parallel`: default `false`, "Lefthook runs commands and scripts sequentially by default". It is set on the hook, not per command. ([doc](https://github.com/evilmartians/lefthook/blob/master/docs/configuration/parallel.md)) [V]
- `piped`: "Stop running commands and scripts if one of them fail." An error if combined with `parallel`. The docs example orders with name prefixes: `1_create`, `2_migrate`, `3_seed`. ([doc](https://github.com/evilmartians/lefthook/blob/master/docs/configuration/piped.md)) [V]
- `follow`: stream output; "If used with `parallel` the output can be a mess". ([doc](https://github.com/evilmartians/lefthook/blob/master/docs/configuration/follow.md)) [V]
- `priority`: "Default: `0`", "This option makes sense only when `parallel: false` or `piped: true` is set", "Value `0` is considered an `+Infinity`, so commands or scripts with `priority: 0` or without this setting will be run at the very end." ([doc](https://github.com/evilmartians/lefthook/blob/master/docs/configuration/priority.md)) [V]
- The sort, from `CommandsToJobs` in [internal/config/command.go](https://github.com/evilmartians/lefthook/blob/master/internal/config/command.go): if either command has a non-zero priority, compare priorities with zero last; otherwise compare a leading number parsed from the name, numbered names first; otherwise compare names. [V] So lefthook has two numbering schemes: the field, and a prefix in the name. The second is undocumented; [evilmartians/lefthook#1675](https://github.com/evilmartians/lefthook/issues/1675) (open, 2026-11-29) asks to document it, along with the fact that negative priorities sort first.
- Equal priorities do not run in parallel. That was requested in [evilmartians/lefthook#846](https://github.com/evilmartians/lefthook/issues/846) and answered with `jobs`. [V]

**The design discussion, [evilmartians/lefthook#132](https://github.com/evilmartians/lefthook/issues/132)** [V]:

- Before `priority`, the maintainer's answer was "The order is alphanumeric, so you can do something like `1_do_this`, `2_then_this`".
- A user asked for a `priority` with a default of 50, so that new commands could go before or after existing ones. The maintainer chose 0 meaning last: "it is not obvious that `50` is the default" and "if you decided to use priorities and want your configuration to be clear, use them everywhere, so the reader of the config doesn't have to remember that `50` is the default."
- Why a map and not a list at the time: "One of the key features of lefthook is the ability to use `lefthook.yml` and a `lefthook-local.yml` with some overrides. With dictionary approach this is done with no effort".
- Users against numbers: "By using a list, the order is encoded in the data (list order), without the need to carefully set `priority` values for all commands, taking into consideration external configurations as well." And: "sometimes I need to change the command order or add a new command in the middle, and then I've to change all priorities after that, which is repetitive."
- Another user asked for `dependOn: <command-name>`.
- The maintainer then proposed nested lists with groups, which became `jobs`.

**`jobs` and `group` (lefthook 1.10.0 and later).**

- A job list runs in declared order. A `group` is a nested list with its own `parallel` or `piped`. There is no `priority` on a job. ([jobs](https://github.com/evilmartians/lefthook/blob/master/docs/configuration/jobs.md), [group](https://github.com/evilmartians/lefthook/blob/master/docs/configuration/group.md)) [V]
- **Merging:** "Named jobs are merged across `extends` and local config; unnamed jobs are appended in definition order." A group is mergeable only if the job holding it has a name. [V] So a third party can change a named job or add to a named group, and can append. I found no way to insert a job at a chosen position in an inherited list. [I]
- Merge order is `lefthook.yml`, then `extends`, then `remotes`, then `lefthook-local.yml` ([extends](https://github.com/evilmartians/lefthook/blob/master/docs/configuration/extends.md)). The remotes doc adds: "For simplicity, keep jobs in remote configs independent from other steps." [V]
- The list order of merged configs has already gone wrong once: [evilmartians/lefthook#1218](https://github.com/evilmartians/lefthook/issues/1218), "Job order is reversed when using `extends` in remote configs", where a `setup mise` job ended up after the jobs that needed it. The reporter found it with `lefthook dump`. [V]

**Whether versus when.** `tags` with `exclude_tags`, `skip`, `only` and `glob` decide whether. `priority` or list position decides when. Separate. [V for the fields]

**Files.** `stage_fixed: true` runs `git add` after the command; `fail_on_changes` controls the exit code when tracked files changed. Nothing in the docs coordinates two writers under `parallel: true`. [V for the fields, I for the gap]

**Plan.** `lefthook dump`: "Prints the whole configuration after merging all secondary configs." It shows the merged config, not a schedule. ([doc](https://github.com/evilmartians/lefthook/blob/master/docs/usage/commands/dump.md)) [V]

### hk (jdx/hk, v2.15.0, 2026-11-30)

hk has no numbers. From [hooks.md](https://github.com/jdx/hk/blob/main/docs/hooks.md), "Order steps deliberately" [V]:

> Steps run concurrently, up to the job limit, unless coordination requires them to wait:
>
> - `depends = "eslint"` waits for the named step.
> - `exclusive = true` waits for earlier steps and blocks later ones until it finishes.
> - A `Group` creates a boundary: its children run together, and later groups wait.
> - Read/write locks coordinate steps that select overlapping files.

- **Check versus fix.** "A step's `check` command should report problems without editing files. Its `fix` command may edit them." "hk uses read locks for checks and write locks for fixes." [V]
- **Lock table** ([why-hk.md](https://github.com/jdx/hk/blob/main/docs/why-hk.md)): check a file = read lock, other readers may run; fix a file = write lock, only steps on different files may run. [V]
- **The honesty clause:** "This relies on accurate step definitions. A check must be read-only, and a step must declare the files its commands may touch. Commands that modify undeclared files bypass that protection. Use `depends` or `exclusive` when a tool's effects extend beyond its selected files." [V]
- **Conservative default for unknown checks:** a check that does not declare `effect = "read"`, "such as the builtin type checkers, whose caches may be written, holds write locks". [V]
- **Locks do not order.** "File locking already prevents simultaneous writes to selected files; a dependency additionally establishes their order." A check can pass before a fixer changes the same file; the fix is `depends` on the fixer, or `recheck_after_fix = true`. [V]
- **Groups versus edges.** "Prefer individual dependencies when only a few steps need an order." ([configuration.md](https://github.com/jdx/hk/blob/main/docs/configuration.md)) [V]
- **A missing edge target is silent.** In [step_depends.rs](https://github.com/jdx/hk/blob/main/src/step_depends.rs), `wait_for` returns at once when the named step is not in the table. [V] Whether config validation catches an unknown `depends` name earlier is not confirmed.
- **Whether versus when.** `profiles = List("slow")` with `--profile slow` selects optional steps. It is a separate field from `depends`. [V]
- **Sharing and insertion.** "hk has no setting that fetches a configuration from a Git URL. Because `hk.pkl` is a Pkl module, each repository instead amends a shared module and adds what is specific to it." `hk.local.pkl` must `amends "./hk.pkl"` or it replaces the shared config (hk warns). User config merges additively and the project wins on name collisions. [V] A child adds or overrides steps by name and places a new step with `depends`. Where a new key lands in the Pkl mapping is not confirmed, and matters only for `exclusive` and groups. [I]
- **Plan.** `-P --plan` "Print the plan instead of running the hook"; `-W --why [STEP]` "Show detailed reasons for inclusion/exclusion"; `--plan --json` ([cli/check.md](https://github.com/jdx/hk/blob/main/docs/cli/check.md)). The JSON step carries `orderIndex`, `parallelGroupId`, `dependsOn`, `status` (included or skipped) and typed `reasons` such as `profile_exclude`, `filter_no_match`, `cli_exclude` ([plan.rs](https://github.com/jdx/hk/blob/main/src/plan.rs)). [V]

### Brief: tools with one distinct idea each

- **go-task (3.55.0 docs).** Two lists with different meaning: "Dependencies run concurrently by default" and "The order of entries in `deps` does not set their execution order", while in `cmds` "Task waits for each command or task call to succeed before starting the next". ([doc](https://taskfile.dev/docs/guide/dependencies)) [F] Idea: the field you put a step in says serial or parallel.
- **just.** "Dependencies may be run in parallel with the `[parallel]` attribute" (1.42.0). Prior dependencies run before the recipe; `&&` introduces "subsequent dependencies, which run immediately after the recipe". ([README](https://github.com/casey/just/blob/master/README.md)) [V] That a plain dependency list runs left to right is from memory. [U]
- **mise tasks.** `depends`: "Tasks that must finish before this task runs". `depends_post`: "these tasks run after this task finishes". `wait_for`: "Unlike `depends`, it does not add them to the run; it only waits for them when they are already scheduled", with the example "render writes JS files; if it is running, wait for it". ([doc](https://github.com/jdx/mise/blob/main/docs/tasks/task-configuration.md)) [V] Idea: `wait_for` is an ordering-only edge that tolerates a missing or unselected target. `mise run --dry-run`: "Print each task's command in execution order without running anything." [V]
- **Gradle (9.9.3 docs).** Ordering rules are separate from dependencies: an ordering rule "does not imply any execution dependency between the tasks" and "only has an effect when both tasks are scheduled for execution". `shouldRunAfter` is "similar but less strict" and is ignored when it would create a cycle. Finalizers "are automatically added to the task graph when the finalized task is scheduled to run". ([doc](https://docs.gradle.org/current/userguide/controlling_task_execution.html)) [F] `--dry-run`: "Use this to show which task would have executed"; `--task-graph` (since 9.1.0) prints the task dependency graph. ([doc](https://docs.gradle.org/current/userguide/command_line_interface.html)) [F] Lifecycle tasks (`check`, `assemble`, `build`) as stable named anchors that plugins attach to are from memory. [U]
- **MSBuild.** "The order of the `Target` elements in the XML doesn't determine execution order." `BeforeTargets` and `AfterTargets` "allow you to augment build logic you don't directly control". They hold "regardless of the result of the condition" of the anchor target, so an anchor that is skipped still anchors. The older extension point is a named list property (`$(BuildDependsOn)`) that a project overrides to add targets. ([doc](https://learn.microsoft.com/en-us/visualstudio/msbuild/target-build-order)) [V]
- **Maven.** Phases "are executed sequentially"; "Multiple goals bound to a phase are executed in the same order as they are declared in the POM." ([doc](https://maven.apache.org/guides/introduction/introduction-to-the-lifecycle.html)) [F] Maven 4: "Every lifecycle phase now has a `before:` and an `after:` phase", and "you can order each execution inside a phase by using square brackets with an integer at the end of the phase name", for example `before:integration-test[100]` and `before:integration-test[200]`. The old `pre-*` and `post-*` phases "had inconsistent naming" and are deprecated. ([doc](https://maven.apache.org/whatsnewinmaven4.html)) [F] The doc does not say that lower runs first. Maven is also the one tool here where the phase is both selection and order: `mvn compile` runs everything up to that phase.
- **GitHub Actions.** Jobs "run in parallel by default"; `needs` names jobs that "must complete successfully before this job will run". A failed or skipped job skips its dependents down the chain unless they use a conditional expression. ([doc](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax)) [F] Here "whether" leaks through "when": an ordering edge also propagates a skip.
- **systemd units.** `Before=` and `After=` "configure ordering dependencies between units" and are separate from requirement dependencies. ([systemd.unit](https://github.com/systemd/systemd/blob/main/man/systemd.unit.xml)) [V]
- **systemd drop-ins and config directories.** Drop-ins "are applied in lexicographic order, regardless of which of the directories they reside in". The convention reserves number ranges by owner: "It is recommended to prefix all filenames with a two-digit number and a dash to simplify the ordering. It is recommended to use the range 10-40 for configuration files in `/usr/` and the range 60-90 for configuration files in `/etc/` and `/run/`", which "should lower the risk of package drop-ins overriding accidentally drop-ins defined by users". ([standard-conf.xml](https://github.com/systemd/systemd/blob/main/man/standard-conf.xml)) [V]
- **udev.** "All rules files are collectively sorted and processed in lexicographic order, regardless of the directories in which they live. However, files with identical filenames replace each other." ([udev](https://github.com/systemd/systemd/blob/main/man/udev.xml)) [V] Name is both position and identity: a child overrides a step by reusing its file name.
- **run-parts.** "Files are run sequentially in the lexical sort order"; `--test` prints what would run. ([man page](https://manpages.debian.org/unstable/debianutils/run-parts.8.en.html)) [F]
- **sysv init on Debian.** Hand-picked sequence numbers failed at insertion. The Debian wiki's example: two scripts both at 20, and "Adding your script as 20Y would not cut it, because you need Z to start before X. So you would have to talk to the maintainer of packages providing Z and X". Debian switched to computing the numbers from dependency headers ("leave the number allocation to the dependency resolver"), the default since 2009-07-27. ([wiki](https://wiki.debian.org/LSBInitScripts/DependencyBasedBoot)) [F] The header names (`Required-Start` and so on) are from memory. [U]
- **pluggy (pytest hooks).** "By default hooks are called in LIFO registered order"; `tryfirst` and `trylast` move an implementation to the front or back, and "are still invoked in LIFO order within each category". ([doc](https://github.com/pytest-dev/pluggy/blob/main/docs/index.rst)) [V] Three coarse buckets and no numbers.
- **tapable (webpack's hook library).** `stage`: "Defaults to `0`. Taps with a lower stage run before taps with a higher stage. Taps with the same stage run in registration order." `before`: "The tap is inserted before the named tap(s). Unknown names are ignored. Combined with `stage`, `before` wins for the taps it targets; other taps are still ordered by `stage`." ([README](https://github.com/webpack/tapable/blob/main/README.md)) [V] This is the closest match to "number plus `after=`", with two differences from ADR 0013: the name beats the number instead of raising on a mismatch, and an unknown name is ignored instead of raising.
- **WordPress `add_action`.** `$priority`, default 10: "Lower numbers correspond with earlier execution, and functions with the same priority are executed in the order in which they were added to the action." ([doc](https://developer.wordpress.org/reference/functions/add_action/)) [F] The longest-lived bare-integer scheme I know of; it works with a constant default.
- **NixOS module lists.** "The default order priority is 1000. The functions `mkBefore` and `mkAfter` are equal to `mkOrder 500` and `mkOrder 1500`, respectively." ([doc](https://github.com/NixOS/nixpkgs/blob/master/nixos/doc/manual/development/option-def.section.md)) [V] Named words for the common cases, a raw number as the escape hatch.

## 3. What this means for bakefile

Everything in this section is [I], built on the facts above.

### Does any tool use bare integers without names, and what did users report?

Yes: prek (until aliases), lefthook `commands`, WordPress, tapable, sysv rc.

- **Maintenance pain grows with the count.** prek: "maintaining int based priorities in a toml file with 50 hooks is a real pain". lefthook: "add a new command in the middle, and then I've to change all priorities after that".
- **Users invent names anyway.** prek users used YAML anchors (`&read-only 1000`) before aliases existed. lefthook users use `1_` name prefixes.
- **Both projects moved off bare numbers.** prek added aliases; lefthook added an ordered list with groups.
- **A number cannot express "after X only".** prek [j178/prek#1694](https://github.com/j178/prek/issues/1694): a step waits for a whole earlier priority, not just the one step it needs. ADR 0013 already accepts this cost (about 0.7 s on lint).
- **Collisions between owners.** Debian's `20X`/`20Z` case: two packages picked the same number and a third could not get between them without both maintainers.

Bare integers are fine at bakefile's size (about ten steps per command) if the numbers a child must know are few and stable. The complaints above all come from numbers that many parties must keep in sync.

The author's objection to stage names matches the prek maintainer's objection word for word (the same natural names end up in the selection concept and the scheduling concept). prek's answer was to keep both and document that they differ. The alternative that removes the overlap without losing a stable anchor is to name the anchor after something that is not a tier: a step (see below), or a reserved range by owner as systemd does.

### Does any tool auto-assign numbers, and how does it handle shifting?

- **prek: positional auto-number (index), and it does suffer.** It documents the surprise, and its advice is to number everything that matters. It gets away with it because nobody inserts into someone else's prek config: one file, one owner. The hazard is the same as the prototype's: an explicit number is compared against positions that move when the list above it grows.
- **lefthook: unnumbered means last.** Auto and explicit never share a number space, so nothing shifts. The cost is that "between two unnumbered steps" is not expressible; the maintainer's rule is numbers everywhere or nowhere.
- **WordPress, tapable, NixOS: a constant default.** Unnumbered steps all get the same number and keep registration order. Nothing shifts. A third party picks a number relative to the constant. This is what ADR 0013 does today, with the tier's stage as the constant.
- **Debian insserv: numbers computed from named edges.** The numbers still exist but nobody writes them.
- **prek's read-only merge** is the nearest thing to the idea's "take the previous number if both are parallel": neighbouring implicit read-only hooks join one group, and any explicit priority is a barrier. prek does it on groups after sorting, never by rewriting numbers, and documents that users must not rely on it.

No surveyed tool combines positional auto-numbers with third-party insertion by number. The combination is what breaks. Three ways out, each with a precedent:

1. **Auto numbers are private.** A child may anchor by name to an auto-numbered step, and by number only among explicitly numbered steps. `--plan` marks which numbers are auto. (lefthook's rule; prek's advice.)
2. **Keep a constant default instead of a positional one.** No shifting, at the price of keeping some named or documented constants. (WordPress, tapable, NixOS, today's ADR.)
3. **Pin the anchors.** The base gives explicit numbers to the few steps children are expected to anchor on, and auto-numbers the rest. A base that adds a step in the middle then shifts only auto steps between two pinned ones. This is close to today's "anchor step sits five below its stage", without the stage names.

A check worth adding under any of them: a child's explicit number that equals an auto number (prek's "an explicit priority can coincide with an implicit one") should at least show in `--plan`, since it changes batching silently.

### Which tools combine numbers with named anchors?

| Tool              | Number           | Name                                                 | Which wins                                                     |
| ----------------- | ---------------- | ---------------------------------------------------- | -------------------------------------------------------------- |
| tapable           | `stage`          | `before: "tap"`                                      | the name, for the taps it targets; unknown names ignored       |
| Maven 4           | `[n]`            | phase, `before:phase`, `after:phase`                 | the name scopes the number: `[n]` only orders inside one phase |
| NixOS             | `mkOrder n`      | `mkBefore`, `mkAfter`                                | names are fixed aliases for numbers                            |
| prek              | `priority`       | `priorities:` alias                                  | names are user aliases for numbers                             |
| systemd conf dirs | two-digit prefix | ranges by owner (10 to 40 vendor, 60 to 90 admin)    | convention only                                                |
| bakefile today    | `priority`       | stage enum, `after=` / `before=` inside one priority | raises when they disagree                                      |

- Nobody resolves a name to a number at insertion time and then stores the number, which is what "`add(..., after="name")` takes the named step's number" does. tapable and MSBuild keep the name as the placement. If the resolved number is stored and the base later renumbers, the child keeps following the name only if resolution happens when the plan is built, not when `add` is called. ADR 0013 already made the matching call for default priorities ("a default priority stored when the step is built" was rejected).
- tapable ignoring unknown names and hk silently skipping an unknown `depends` are the behaviour ADR 0013 rejected on purpose (raise and list the names). MSBuild shows the middle path: an anchor that exists but is skipped still anchors.
- mise's `wait_for` and Gradle's `mustRunAfter` are the "order only if both are present" edge. That is the semantics a Space needs for a sibling Space's step, which ADR 0013 says a Space must never name. It would lift that restriction without numbers, at the cost of reintroducing edges.

### Do tools with both "when it applies" and ordering keep them separate?

Yes, nearly all:

| Tool       | Whether it runs                | When it runs                    |
| ---------- | ------------------------------ | ------------------------------- |
| pre-commit | `stages`, `SKIP`               | config order                    |
| prek       | `stages`, `groups`             | `priority`                      |
| lefthook   | `tags`, `skip`, `only`, `glob` | `priority` or list position     |
| hk         | `profiles`, `condition`        | `depends`, `exclusive`, groups  |
| Gradle     | `onlyIf`, requested tasks      | `dependsOn`, `mustRunAfter`     |
| MSBuild    | `Condition`                    | `BeforeTargets`, `AfterTargets` |
| Maven      | the phase you call             | the same phase                  |

- Maven is the fused case, and Maven 4 had to add `before:`, `after:` and `[n]` because one named line was too coarse.
- GitHub Actions shows a leak in the other direction: `needs` orders, and also propagates a skip.
- prek is the direct precedent for the naming clash: selection labels (`groups`) and scheduling labels (priority aliases) attract the same words. Its fix is documentation only.
- So "tier plus a number, no stage" has good company: tier is prek's `groups` or hk's `profiles`, and the number is prek's `priority`. What the stage enum adds today is not a third concept but the constant default and a stable anchor. Dropping the names is safe only if something else provides those two things.

### Steps that modify files versus read-only checks

- **pre-commit:** never together. One hook at a time is what makes "this hook modified files" detectable.
- **prek:** the author's job. Two writers in one priority are "undefined"; a writer in a group loses failure attribution. Auto-merge is limited to hooks prek knows are read-only, and a hook that stages fixes always runs alone.
- **lefthook:** nothing; `parallel: true` is all or nothing per group.
- **hk:** per-file read and write locks, with unknown checks treated as writers, plus `depends` for order, plus an optional recheck when a fixer changed a file a check had already passed.
- **mise:** `wait_for` on the writer.

bakefile's alone-by-default is the conservative end of this range and matches prek's direction of travel (prek started with "author's job" and has since added two automatic safeguards). Two ideas are worth noting for later, not now:

- hk's rule that an undeclared check counts as a writer is the same default as `parallel=False`.
- prek's "merge neighbouring read-only steps, any explicit number is a barrier" is the same shape as "neighbouring parallel steps of one priority run together". prek's lesson from [j178/prek#1868](https://github.com/j178/prek/issues/1868) is to keep a writer out of a batch so a failure can be pinned on one step.

### How the plan is shown

- hk is the model to compare `--plan` against: order index, parallel group id, dependencies, included or skipped, and a typed reason for each. `--why STEP` answers "why is this step here or not here".
- Gradle separates "what would run" (`--dry-run`) from "why in this order" (`--task-graph`).
- prek's and lefthook's users debugged ordering from the merged config or the run output; [evilmartians/lefthook#1218](https://github.com/evilmartians/lefthook/issues/1218) was found with `lefthook dump`.
- If numbers become partly automatic, the plan is where the user learns them. Showing whether a number is auto or explicit, and which batch a step lands in, is the cheapest guard against the shifting problem.

## 4. Open questions and unverified items

- **prek `--dry-run` output:** not run, so whether it shows priority groups is unknown. The exact prek release that first shipped `priority` is not confirmed (the PR merged 2025-12-20).
- **prek read-only declaration:** I found no user-facing key, by search of the reference page only.
- **hk:** whether validation rejects an unknown `depends` name before the run; where a step added through `amends` lands in declared order; whether `--plan` text output (not JSON) shows groups.
- **lefthook:** "no way to insert a job at a position in an inherited list" is an inference from the merge description, not from the merge code. Behaviour of `parallel: true` with two writers is undocumented.
- **go-task:** includes and `--dry` were not read (the guide index was fetched, then only the dependencies page).
- **just:** left-to-right order of a dependency list is from memory.
- **Gradle:** lifecycle tasks as anchors are from memory; the quotes are via a summarising fetch.
- **GitHub Actions, Maven, run-parts, WordPress, Debian wiki:** read through a summarising fetch ([F]); wording may differ slightly from the page.
- **Maven 4 `[n]`:** the page does not state the direction (lower first is implied by its example only).
- **systemd units:** that unordered units start in parallel, and `systemd-analyze` as the plan view, are from memory.
- **Debian LSB header names** and the sysv `S`/`K` prefix details were not read from a primary source.
- **Not covered:** Spring's `@Order` with `@AutoConfigureBefore`/`After`, Drupal weights, Symfony listener priorities, Nx and Turborepo `dependsOn`. They would add more instances of patterns already shown, not new ones.
- **Open design question for bakefile:** if `after="name"` is kept with auto numbers, is the name resolved when `add` is called or when the plan is built? Only the second survives a base class that renumbers.
