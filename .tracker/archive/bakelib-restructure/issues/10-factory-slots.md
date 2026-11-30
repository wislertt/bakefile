# 10: Factory slots: how variants plug in

Type: prototype

Status: resolved

Blocked by: None

## Question

How does a variant of a factory slot plug into `FactorySpace`, so a user can extend the factory to their own stack?

From [Which new Spaces bakelib will ship](05-new-spaces-in-bakelib.md): `FactorySpace` is built on `BaseSpace` only, independent of GitHub Actions. Its slots follow the course's parts (`cohort-005-project/course/software-factories-for-real-engineers/08-*/01-what-infrastructure-do-i-need.md`): ticket tracker, git host, runner, orchestrator, observability, harness and model, factory tasks. bakelib ships only the user's variants (v1: the local-markdown tracker); the concept must still generalize.

Two mechanisms to prototype, each with the tracker slot and two variants (local markdown plus a fake second tracker), to judge the effort of adding a variant:

- **Slot Spaces through inheritance**: e.g. `GitHubActionsFactorySpace(FactorySpace, GitHubActionsSpace)`. Simple, but classes multiply across slots.
- **Slot objects set as fields**: e.g. `tracker = LocalMarkdownTracker()`; `FactorySpace` hooks ask each slot for managed files, tools and secrets. No class explosion, but slot objects add no bake commands, and a GitHub Actions orchestrator still needs `GitHubActionsSpace`.

Also decide:

- Whether `Factory` becomes a class-name suffix and a named sub-kind of Space (the user's preference, expecting many `XxxFactory` classes). That reopens "no sub-kinds" from [Baseline](01-baseline-decisions.md) and needs an amendment to ADR 0010; it pays off mainly if slot Spaces win.
- Glossary entries for **factory task** and **factory slot**.
- How a language Space contributes setup steps to a factory task's workflow; the same problem as stack jobs in the zerv flow's `ci.yml` ([Zerv flow Space](08-zerv-flow-space.md)).

## Answer

Resolved with a prototype (2026-11-28): `src/bakelib/space/PROTOTYPE_factory_slots.py` on the throwaway branch `prototype/factory-slots` (local, never merged), both mechanisms with the tracker slot (local markdown plus a fake Jira), a GitHub Actions orchestrator and a Python Space feeding task setup steps. Run it with `uv run python src/bakelib/space/PROTOTYPE_factory_slots.py`.

**Slot variants plug in through inheritance.** Each variant is one class the user lists as a base, one per slot: `class MyBakebook(PythonLibSpace, LocalMarkdownTrackerFactory, BaseFactory)`. bakelib ships one class per variant and no pre-built combinations, so classes do not multiply in bakelib. Same pattern as `BaseNodeSpace` plus `BunSpace` or `NpmSpace` ([Which new Spaces bakelib will ship](05-new-spaces-in-bakelib.md)).

- Why not slot objects as fields: a variant cannot add bake commands (a GitHub tracker's labels command), and a GitHub Actions orchestrator needs both the field and `GitHubActionsSpace` mixed in; forgetting the Space still renders the workflow, with no actionlint and no error. Fields also become pydantic settings, overridable from env (inference, not prototyped).
- Cost of inheritance, seen in the prototype: two tracker variants merge silently (files from one, tools and commands from the other), and a missing one fails only at render. So `BaseFactory` checks that each required slot is filled exactly once.

**`Factory` is a named sub-kind of Space, with its own suffix.** A class that is the core of a factory or fills one slot with one variant is built on `BaseSpace` and ends in `Factory`: `BaseFactory` (core; `Base` because it does nothing until a tracker is mixed in), `LocalMarkdownTrackerFactory`, later `GitHubIssuesTrackerFactory`, `GitHubActionsOrchestratorFactory(GitHubActionsSpace, ...)`. Variant names read `<Variant><Slot>Factory`. Replaces `FactorySpace`. Amends "no sub-kinds" from [Baseline](01-baseline-decisions.md); recorded in ADR 0010.

**Language Spaces feed factory tasks through a `BaseSpace` hook**, `_get_factory_task_setup_steps()`: a stack Space returns its setup steps (`setup-uv`, `uv sync`) and the orchestrator variant writes them into each task's workflow. Independent of the slot mechanism; parallel to, not shared with, `_get_github_actions_jobs()` in the zerv flow.

**Glossary:** `Factory` suffix, **factory slot** and **factory task** added to `GLOSSARY.md`.

## Comments

- 2026-11-28: from [Orchestrator Space](07-orchestrator-space.md): the multi-project runner is named `MetaBakebook`, so "orchestrator" stays free for the factory slot.
- 2026-11-28: from [Zerv flow Space](08-zerv-flow-space.md): stack jobs reach the zerv flow as flow job names on `_get_github_actions_jobs()`, resolved by the flow's catalog. Factory tasks do not share that mechanism; how a language Space contributes setup steps stays here.
