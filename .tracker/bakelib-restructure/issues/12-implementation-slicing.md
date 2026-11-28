# 12: Implementation slicing

Type: grilling

Status: open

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
