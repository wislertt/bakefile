# 12: Implementation slicing

Type: grilling

Status: resolved

Blocked by: 11

## Question

In what order do the decided changes land, and how are they cut into implementation tickets?

Known slices so far:

- The move to the new layout from [Package layout](09-package-layout.md) (`spaces`, `factories`, `bakebooks`, `utils`; `publisher` dissolved), with the renames from [Baseline](01-baseline-decisions.md), [Split GitHubActionsTools](03-split-github-actions.md) and [Library and service Space names](04-role-space-names.md).
- The git version default from [Slim BaseSpace](02-slim-basespace.md).
- Making the workflow templates pass jactionlint pedantic before the default flips ([Split GitHubActionsTools](03-split-github-actions.md)).
- The `_get_version_sources()` consistency check ([Library and service Space names](04-role-space-names.md)).
- `ZervFlowGitHubActionsSpace` and `_get_github_actions_jobs()` ([Zerv flow Space](08-zerv-flow-space.md)).
- The Factory glossary: `GlossaryContext`, `GlossaryTopic`, `GlossaryTerm`, the two hooks, managed `GLOSSARY.md` and `GLOSSARY-MAP.md` ([Shared glossary terms from Spaces](11-shared-glossary-terms.md)); needs `BaseFactory`.
- New Spaces: `TrivySpace`, `MintlifySpace`, the Node Spaces, `BaseFactory` with `LocalMarkdownTrackerFactory`, `MetaBakebook`.

To decide: whether the layout move goes first (every later slice then lands in its final home) or last, which slices can run in parallel, and where the slices stop for one release.

## Answer

Resolved in a grilling session (2026-11-28). One integration branch, one release.

**Release.** Every slice lands on the integration branch `refactor/bakelib-restructure`, which also carries this planning. The branch merges into `main` once, after every slice is done; that merge is the release, with a normal patch bump. Meanwhile `main` takes only urgent fixes unrelated to the restructure, and `main` is merged into the branch when one lands.

**Slices.**

| #   | Slice                                                                                                                                                                                          | Decided in                                                                                                                           |
| --- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| 1   | Layout and pure renames: new packages, `publisher` dissolved, `Space` suffix, the `GitHubActionsTools` split, `CiVars`, `*EnvBakebook`, no `BakebookMixin`, public `BaseLibSpace`, new exports | [Package layout](09-package-layout.md), [Baseline](01-baseline-decisions.md), [Split GitHubActionsTools](03-split-github-actions.md) |
| 2   | Service split: `BaseServiceUtils`, `BaseVersionedServiceSpace`, `bd(version)`                                                                                                                  | [Library and service Space names](04-role-space-names.md)                                                                            |
| 3   | Git version default through zerv                                                                                                                                                               | [Slim BaseSpace](02-slim-basespace.md)                                                                                               |
| 4   | `_get_version_sources()` consistency check; zerv drops its override                                                                                                                            | [Library and service Space names](04-role-space-names.md)                                                                            |
| 5   | BaseSpace fixes: an unmatched exclude entry fails at load; `assert-setup-dev` skips tests when `test` is excluded and fails on a missing tool                                                  | [Slim BaseSpace](02-slim-basespace.md)                                                                                               |
| 6   | Managed `.pre-commit-config.yaml` with a hook method for Spaces                                                                                                                                | [Slim BaseSpace](02-slim-basespace.md)                                                                                               |
| 7   | Workflow templates pass jactionlint pedantic, then the default flips                                                                                                                           | [Split GitHubActionsTools](03-split-github-actions.md)                                                                               |
| 8   | `ZervFlowGitHubActionsSpace`, `_get_github_actions_jobs()`, `space_jobs` catalog                                                                                                               | [Zerv flow Space](08-zerv-flow-space.md)                                                                                             |
| 9   | `BaseFactory` with `LocalMarkdownTrackerFactory` and the exactly-once slot check                                                                                                               | [Factory slots](10-factory-slots.md)                                                                                                 |
| 10  | Factory glossary: `GlossaryContext`, `GlossaryTopic`, `GlossaryTerm`, the two hooks, managed `GLOSSARY.md` and `GLOSSARY-MAP.md`                                                               | [Shared glossary terms from Spaces](11-shared-glossary-terms.md)                                                                     |
| 11  | `TrivySpace`                                                                                                                                                                                   | [Which new Spaces bakelib will ship](05-new-spaces-in-bakelib.md)                                                                    |
| 12  | `MintlifySpace`                                                                                                                                                                                | [Which new Spaces bakelib will ship](05-new-spaces-in-bakelib.md)                                                                    |
| 13  | `BaseNodeSpace`, `BunSpace`, `NpmSpace`                                                                                                                                                        | [Which new Spaces bakelib will ship](05-new-spaces-in-bakelib.md)                                                                    |
| 14  | `MetaBakebook` and `bake foreach`                                                                                                                                                              | [Orchestrator Space](07-orchestrator-space.md)                                                                                       |

`_get_factory_task_setup_steps()` is no slice: it waits for the orchestrator slot.

**Order.** 1 goes first, so every later slice lands in its final home and its diff shows behaviour only. Then 2, 3, 5, 6, 7, 9 and 11-14 run in parallel; 4 follows 3 (git is its fallback), 8 follows 7 (the flow rewrites `ci.yml` and `cd.yml`, which must pass pedantic), 10 follows 9.

**Docs travel with their slice**: each PR updates its glossary entry, docs-site Space page and bakebook README section; slice 1 renames every existing mention. No separate docs slice.

**Release gate**, all before the merge into `main`:

1. The branch's CI is green.
2. Every new or renamed Space is run for real with the `bakebook2` pattern.
3. bakefile's own `bakefile.py` runs on the new classes (zerv flow, Factory, managed `.pre-commit-config.yaml` and `GLOSSARY.md`).
4. zerv and one Node repo are upgraded against the branch through a git dependency, and their CI passes. Company repos are not part of the gate.

**Hand-off.** The implementation tickets become a separate effort, `.tracker/bakelib-implementation/`, one ticket per slice pointing back at the decision tickets, created when asked.
