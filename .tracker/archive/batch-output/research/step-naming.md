# Naming the `console.step` / `ctx.step` unit (research, 2026-12-01)

Answers the open name question in [10: `ctx.step`](../issues/10-ctx-step.md): a named context manager that prints `● name`, wraps several commands, and closes with `✓ name  1.8s` or `✗ name  exit 1  0.9s`; it nests (printed flat), can collapse into a spinner window, and in GitHub Actions the outermost one becomes `::group::`. Candidates: step, group, stage, phase, task, section, span.

Sources are official docs or source code. Source links are pinned to the commit read on 2026-12-01.

## CI log viewers

**GitHub Actions: step, and group as a log fold.**

- Step: "Each step is either a shell script that will be executed, or an action that will be run." "Steps are executed in order and are dependent on each other." A job is "a set of steps" ([understand GitHub Actions](https://docs.github.com/en/actions/get-started/understand-github-actions)). Each step has a result: `steps.<step_id>.outcome` / `.conclusion` is `success`, `failure`, `cancelled` or `skipped` ([contexts](https://docs.github.com/en/actions/reference/workflows-and-actions/contexts)). Steps do not nest (a step is a script or an action, per the definition above).
- Group: `::group::{title}` / `::endgroup::` "Creates an expandable group in the log ... Anything you print to the log between the `group` and `endgroup` commands is nested inside an expandable entry" ([workflow commands, grouping log lines](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands#grouping-log-lines)). The docs give no status, no time, and say nothing about nesting groups.

**GitLab CI: collapsible section.** Written `\e[0Ksection_start:UNIX_TIMESTAMP:SECTION_NAME\r\e[0K` + header and `section_end:UNIX_TIMESTAMP:SECTION_NAME`; `[collapsed=true]` collapses it by default ([job logs, custom collapsible sections](https://docs.gitlab.com/ci/jobs/job_logs/#custom-collapsible-sections)). Start and end carry timestamps, but the page does not say a duration or status is shown, nor whether sections nest. The `FF_SCRIPT_SECTIONS` sections say "Durations are not displayed" (same page).

**Buildkite: group (log heading).** `---` "Starts a collapsed group", `+++` "Starts an expanded group", `~~~` a de-emphasized group, `^^^ +++` "Expands the previous group, optionally updating its title" (used to open a failed group). "Output belongs to that group until the next heading", so groups are flat ([managing log output](https://buildkite.com/docs/pipelines/configure/managing-log-output)). No per-group status or time is documented; the title can be rewritten after the fact.

**Azure Pipelines: step (and stage, task), with group as a log fold.** "A step is the smallest building block of a pipeline. By default, steps run one after another in a job. A step can either be a script or a task." A stage "is a logical boundary in a pipeline ... Each stage contains one or more jobs." A task "is a prepackaged script or procedure" ([key concepts](https://learn.microsoft.com/en-us/azure/devops/pipelines/get-started/key-pipelines-concepts?view=azure-devops)); "Steps are a linear sequence of operations that make up a job" ([steps schema](https://learn.microsoft.com/en-us/azure/devops/pipelines/yaml-schema/steps?view=azure-pipelines)). Log formatting commands `##[group]` / `##[endgroup]` mark "collapsible sections"; `##[section]` is a separate highlighted line ([logging commands](https://learn.microsoft.com/en-us/azure/devops/pipelines/scripts/logging-commands)). Timeline records (`task.logdetail`) carry `starttime`, `finishtime`, `result` and nest via `parentid`, and are used "to report about steps, jobs, and stages" (same page).

**Jenkins: stage containing steps.** `stages` holds "a sequence of one or more stage directives"; "all of the real work done by a Pipeline will be wrapped in one or more stage directives"; `steps` "defines a series of one or more steps to be executed in a given stage". A stage nests: it has "one and only one of steps, stages, parallel, or matrix" ([pipeline syntax](https://www.jenkins.io/doc/book/pipeline/syntax/)). The syntax page does not describe the status/time display, so that column is left unsourced.

## Build tools and task runners

**Gradle: task.** "A task represents some independent unit of work that a build performs", with outcomes `EXECUTED`, `UP-TO-DATE`, `FROM-CACHE`, `SKIPPED`, `NO-SOURCE` ([more about tasks](https://docs.gradle.org/current/userguide/more_about_tasks.html)). Tasks depend on each other but do not nest.

**Bazel: target and action.** An action is "A command to run during the build"; a target is "An object that is defined in a BUILD file and identified by a label" ([glossary](https://bazel.build/reference/glossary)). No source read for per-action progress lines.

**Nx: task.** "Each node is a task, which is a specific target invoked for a project, such as `myapp:build`" ([run tasks](https://nx.dev/docs/features/run-tasks)).

**Turborepo: task.** "A task is a script that Turborepo runs" ([configuring tasks](https://turborepo.dev/docs/crafting-your-repository/configuring-tasks)). `--log-order grouped` will "Group output by task", the default in CI; `--output-logs errors-only` will "Only show logs from task failures" ([run reference](https://turborepo.dev/docs/reference/run)).

**just: recipe.** "Commands, called recipes, are stored in a file called `justfile`" ([just manual](https://just.systems/man/en/)).

**Make: target and recipe.** "A recipe is an action that make carries out" ([GNU make, rule introduction](https://www.gnu.org/software/make/manual/html_node/Rule-Introduction.html)).

**Task (taskfile.dev): task, with a group output mode.** `output: group` buffers each task's output; `group.begin: '::group::{{.TASK}}'` and `end: '::endgroup::'` "add the markers a CI system uses for collapsible logs"; `error_only: true` shows buffered output "only when a command fails" ([output guide](https://taskfile.dev/docs/guide/output)). Here "group" is the output style, the unit is still the task.

**invoke: task.** Functions decorated with `@task`; "Invoke encapsulates state in explicit Context objects, handed to tasks when they execute", and commands run "via the run function" (`c.run`) ([getting started](https://docs.pyinvoke.org/en/stable/getting-started.html)).

**nox: session.** "The order that sessions are executed is the order that they appear in the Noxfile" ([usage](https://nox.thea.codes/en/stable/usage.html)). Each session ends with a status and time: "was successful" + " in {time}", or "{status}: {reason} (took {time})"; several sessions get a summary `* {name}: {status}, took {time}` ([sessions.py](https://github.com/wntrblm/nox/blob/5d779cad6587928171d5d762fc5750aa1c1fa93a/nox/sessions.py#L1320-L1335), [tasks.py](https://github.com/wntrblm/nox/blob/5d779cad6587928171d5d762fc5750aa1c1fa93a/nox/tasks.py#L479-L496)).

**tox: environment (env).** Summary lines `  {name}: OK ({duration} seconds)` or `FAIL code N`, then `congratulations :)` or `evaluation failed :(` with the total ([run/common.py](https://github.com/tox-dev/tox/blob/b3c8a717912530266821ec4a417c240cb686eba4/src/tox/session/cmd/run/common.py#L701-L738)).

**Earthly: target and recipe.** "Earthfiles are comprised of a series of target declarations and recipe definitions"; "Each recipe contains a series of commands" ([Earthfile reference](https://github.com/earthly/earthly/blob/main/docs/earthfile/earthfile.md)). The docs site now redirects away; the repo copy is the source.

**Dagger: span (OpenTelemetry), with "steps" used loosely.** "Each Dagger Function call is represented as an OpenTelemetry trace. The operations performed by the Dagger Function are represented as OpenTelemetry spans." The TUI "represents Dagger API calls as OpenTelemetry spans"; `-v` "keeps spans visible after they complete", `-vv` "reveals internal and encapsulated spans", `-vvv` "reveals sub-100ms spans". The same page calls the effects of a span "two distinct steps (effects)" and shows "status and duration metadata" per trace in Dagger Cloud ([observability docs source](https://github.com/dagger/dagger/blob/83d17218e8a44912145bb6cc63c7b1534f4cda42/docs/versioned_docs/version-0.21/introduction/features/observability.mdx#L115-L173)).

**Docker BuildKit: build step (vertex in code).** Docs: `plain` "displays build steps sequentially in simple text format" ([build variables, BUILDKIT_PROGRESS](https://docs.docker.com/build/building/variables/)). The plain printer writes `#N name`, then `#N DONE <time>`, `#N CACHED`, `#N ERROR: ...` or `#N CANCELED` per vertex ([printer.go](https://github.com/moby/buildkit/blob/ad25d4b2af8e4e3230ec3178ea0d121129e8650d/util/progress/progressui/printer.go#L180-L205)). Steps do not nest in the output.

**Ansible: play and task (block groups tasks).** "Each play executes part of the overall goal of the playbook, running one or more tasks"; "Each task calls an Ansible module" ([playbooks intro](https://docs.ansible.com/ansible/latest/playbook_guide/playbooks_intro.html)). "Blocks create logical groups of tasks", with `rescue` and `always`, and can nest ([blocks](https://docs.ansible.com/ansible/latest/playbook_guide/playbooks_blocks.html)). Output banner `TASK [name]` with per-host `ok:` / `changed:` / `fatal: ... FAILED!`, then `PLAY RECAP` ([default callback](https://github.com/ansible/ansible/blob/8b4c729ef790728aac342fbdbab07a9f4d46e1e5/lib/ansible/plugins/callback/default.py#L171-L197)). Time is opt-in: `profile_tasks` "adds time information to tasks" ([profile_tasks](https://docs.ansible.com/ansible/latest/collections/ansible/posix/profile_tasks_callback.html)).

**Homebrew: headline (`ohai`).** `ohai(title)` prints `Formatter.headline`, which is `arrow`, prefix `==>` ([output.rb](https://github.com/Homebrew/brew/blob/230c0449ababe9e2ad1dc341e979e86d03b976d0/Library/Homebrew/utils/output.rb#L50-L80), [formatter.rb](https://github.com/Homebrew/brew/blob/230c0449ababe9e2ad1dc341e979e86d03b976d0/Library/Homebrew/utils/formatter.rb#L15-L26)). A heading only: no close line, status or time.

**cargo: status line.** `Shell::status` is a "Shortcut to right-align and color green a status message" ([shell.rs](https://github.com/rust-lang/cargo/blob/bacfe73724adf95a569f35da844a5be2a2e911da/crates/cargo-util-terminal/src/shell.rs#L164-L170)); the build ends `Finished ... target(s) in {time_elapsed}` ([job_queue/mod.rs](https://github.com/rust-lang/cargo/blob/bacfe73724adf95a569f35da844a5be2a2e911da/src/compiler/job_queue/mod.rs#L886-L917)). Verbs, not a named unit.

## Console libraries

**Rich: status.** "Rich can display a status message with a 'spinner' animation"; `console.status()` returns "a context manager which starts and stops the status display around a block of code". It prints no result line. `rule()` divides output "into sections" ([console docs](https://rich.readthedocs.io/en/stable/console.html)).

**listr2: task (with subtasks).** "A single task is an object with the given properties", a `title` and a `task` function; "A subtask must be created through the helper function of `task.newListr`" ([task docs](https://listr2.kilic.dev/task/task.html)). Per-task timer via `rendererOptions: { timer: PRESET_TIMER }` ([example](https://github.com/listr2/listr2/blob/ead1e3c4446b37050eb61761fa35c71b5734f30c/examples/task-timer.example.ts)); `collapseSubtasks` collapses subtasks after the task completes ([renderer.interface.ts](https://github.com/listr2/listr2/blob/ead1e3c4446b37050eb61761fa35c71b5734f30c/packages/listr2/src/renderer/default/renderer.interface.ts#L72-L76)).

**ora: spinner.** "Elegant terminal spinner"; `.succeed(text)` and `.fail(text)` persist a `✔` or `✖` line; "Ora is designed to display a single spinner at a time" ([readme](https://github.com/sindresorhus/ora/blob/main/readme.md)). No nesting.

**@clack/prompts: spinner, tasks, taskLog (with groups), log.step.** `spinner()` "surfaces a pending action"; `tasks([{ title, task }])` will "Execute multiple tasks in spinners"; `log.step('Step!')` is one styled log line; `group()` groups prompts, not output ([README](https://github.com/bombshell-dev/clack/blob/9ab99dec7fd9093203e8316dbd39e382420e7ec4/packages/prompts/README.md#L261-L400)). The closest match to the bakefile unit is `taskLog({ title, limit, retainLog })`, which "Renders a log which clears on success and remains on failure", with `.success(msg)` / `.error(msg)`; inside it, `taskLog.group(name)` opens a named sub-buffer with its own `success` / `error` ([task-log.ts](https://github.com/bombshell-dev/clack/blob/9ab99dec7fd9093203e8316dbd39e382420e7ec4/packages/prompts/src/task-log.ts#L14-L212)). The spinner has an `indicator: 'timer'` option ([spinner.ts](https://github.com/bombshell-dev/clack/blob/9ab99dec7fd9093203e8316dbd39e382420e7ec4/packages/prompts/src/spinner.ts#L16)).

## Observability

**OpenTelemetry: span.** "A span represents a unit of work or operation"; "Spans can be nested ... child spans represent sub-operations"; status `Unset`, `Ok` or `Error`; start and end timestamps ([traces concepts](https://opentelemetry.io/docs/concepts/signals/traces/)).

**structlog: no such unit.** `bound_contextvars()` is a context manager that binds key-value pairs for log entries inside a block; the page has no step, span or timing concept ([contextvars](https://www.structlog.org/en/stable/contextvars.html)).

## Skipped

Textual, uv, Pulumi: no primary source read that names a wrapper unit of this kind. Terraform reports per resource, not a named wrapper (`Creating...`, `Still creating... [30s elapsed]`, `Creation complete after 0s`, [machine-readable UI](https://developer.hashicorp.com/terraform/internals/machine-readable-ui)), so it is left out of the table.

## Table

| Tool            | Term (API / output)                    | Nests                     | Status / time                                 |
| --------------- | -------------------------------------- | ------------------------- | --------------------------------------------- |
| GitHub Actions  | step (`steps:`)                        | no                        | outcome yes; time not in docs                 |
| GitHub Actions  | group (`::group::`)                    | not documented            | no                                            |
| GitLab CI       | collapsible section (`section_start`)  | not documented            | timestamps in markers; display not documented |
| Buildkite       | group (`---`, `+++`, `~~~`)            | no (next heading ends it) | no (title can be rewritten)                   |
| Azure Pipelines | step; stage; task                      | stage > job > step        | timeline records: result, start, finish       |
| Azure Pipelines | group (`##[group]`)                    | not documented            | no                                            |
| Jenkins         | stage (holds steps)                    | yes                       | not in syntax docs                            |
| Gradle          | task                                   | no (dependencies)         | outcome labels                                |
| Bazel           | target, action                         | no                        | not sourced                                   |
| Nx, Turborepo   | task                                   | no (graph)                | Turbo: failures filter; grouped logs per task |
| just, Make      | recipe (Make: target)                  | no                        | no                                            |
| Task            | task (`output: group` is a log style)  | calls tasks               | `error_only`                                  |
| invoke          | task (`@task`, `c.run`)                | pre-tasks                 | no                                            |
| nox             | session                                | no                        | yes: status + time                            |
| tox             | env                                    | no                        | yes: OK/FAIL + seconds                        |
| Earthly         | target, recipe                         | no                        | not sourced                                   |
| Dagger          | span (docs also say "steps")           | yes                       | yes (verbosity, status, duration)             |
| BuildKit        | build step (`#N`, vertex)              | no                        | yes: DONE time, CACHED, ERROR                 |
| Ansible         | play, task; block groups tasks         | blocks nest               | ok/changed/failed; time via callback          |
| Homebrew        | headline (`ohai`, `==>`)               | no                        | no                                            |
| cargo           | status verb (`Finished`)               | no                        | summary time                                  |
| Rich            | status (`console.status()`)            | no                        | spinner only                                  |
| listr2          | task (subtasks)                        | yes                       | yes: check/cross, timer                       |
| ora             | spinner                                | no                        | succeed/fail mark                             |
| @clack/prompts  | taskLog (+ `group`), tasks, `log.step` | taskLog groups            | success/error; spinner timer                  |
| OpenTelemetry   | span                                   | yes                       | status + timestamps                           |
| structlog       | none (bound context)                   | n/a                       | n/a                                           |

## Analysis

For a named, timed, pass/fail unit that wraps commands, tools split by layer:

- Build graphs and runners say **task** (Gradle, Nx, Turborepo, Task, invoke, Ansible, listr2, clack `tasks`/`taskLog`).
- CI pipelines and Docker say **step** for the smallest named unit with a result (GitHub Actions, Azure Pipelines, Jenkins inside a stage, BuildKit "build steps"); **stage** is the coarser container (Jenkins, Azure).
- Tracing says **span** (OpenTelemetry, Dagger), the closest semantic fit (nests, status, timestamps) but jargon for a console.

**Group** and **section** are the fold layer: GitHub, Azure, Buildkite and GitLab use them for a collapsible log region with no result and no time, and Task and Turborepo use "group" for the output style, not the unit. The one library where a group carries success/error is clack, and only as a sub-buffer inside a `taskLog`. No surveyed tool names its timed, pass/fail unit "phase".

GitHub itself uses both words for different things: a step is the unit with a conclusion, `::group::` is how arbitrary output is folded. The bakefile unit is the first kind (it closes with `✓`/`✗`, `exit N` and a time) that happens to render as the second in GitHub Actions.

## Recommendation

Use **`step`** (`console.step`, `ctx.step`).

- It is the term the closest prior art uses for a named unit with a result inside a larger run (GitHub, Azure, Jenkins, BuildKit), and it reads naturally in output (`✗ Setting up project  exit 1`).
- `task` is taken by bake commands; `group` is taken by `@command(group_name=...)` and is on the GLOSSARY Avoid list for zerv flow sections; `stage` is on the same Avoid list and means a coarse container elsewhere; `span` is tracing jargon; `phase` has no precedent here.
- It matches what bakelib already says: `fast_option` help reads "Skip steps (repeat to skip more)" (`src/bake/_params.py`), and the steps skipped are the blocks `ctx.step` will wrap.

Tradeoff against `group`:

- For `group`: it names exactly what GitHub Actions shows (`::group::`, and `script_block` already prints one, `src/bake/ui/console.py`), "nested groups" reads naturally, and the collapse mode is a fold.
- Against `group`: in every CI system surveyed a group has no pass/fail or time, so `group` undersells the `✓`/`✗` close and the re-raise; it collides with `group_name` (CLI help groups) and the GLOSSARY Avoid entry; and the GitHub rendering applies only to the outermost one.
- Cost of `step`: GitHub Actions steps do not nest, so "nested steps" is a mild stretch (Jenkins stages and OTel spans do nest). The GLOSSARY should add a **Step** entry (Avoid: group, stage, section, task) and note that a **Migration** is described as "a one-off step", which may need rewording to avoid two meanings.
