# 01: Baseline: naming, compatibility, BaseSpace split

Type: grilling

Status: resolved

Blocked by: None

## Question

What naming rule do Bakebook mixins in bakelib follow, how are renames shipped to downstream repos, and does `BaseSpace` stay one class?

## Answer

Resolved in the first grilling session (2026-11-28).

- **One term, one suffix.** Every Bakebook mixin in bakelib is a Space and ends in `Space`: `GitHubActionsTools`, `SubmodulesUtils`, `SecretUtils` and `CleanUtils` get renamed. "Utils" means plain functions only. There are no sub-kinds of Space (stack, role, tool) in the glossary: all are just Spaces. A Space is defined by how it plugs into a Bakebook (hooks such as `_get_managed_files`), not by having commands, so a Space that only manages files is still a Space.
- **Renames break immediately.** No deprecated aliases: bakefile has few users, so keep maintenance minimal. Downstream `bakefile.py` imports and `ManagedFile("bakelib.space", ...)` paths are fixed by hand.
- **`BaseSpace` stays one public class**, with its internals split into private modules by concern (versioning, tools and setup, lint, Migrations, managed content, gitignore). `dvc.py` gets the same treatment (the Space in one module, report and remedy helpers in another).
- **Non-Space concepts leave `space/`**: `Migration`, `Fetch` and the gitignore rendering, `space/params.py` (merges into `bakelib/_params.py`), the brew and mise helpers (private to `BaseSpace`). They go into grouped packages, not a flat `bakelib/*`; the grouping is decided in [Package layout](09-package-layout.md).

Fact found on the way: a template's key in `bake.lock` (`bakelib.space:ci.yml`) is provenance only and lock entries match by path (ADR 0006), so moving templates only rewrites `template =` lines on the next lock.

## Comments

- 2026-11-28: [Split GitHubActionsTools](03-split-github-actions.md) narrows "Space" to Bakebooks built on `BaseSpace` and adds the Utils, Vars and Env Bakebook kinds. "Every Bakebook mixin is a Space" and "Utils means plain functions only" no longer hold: `CleanUtils` and `SecretUtils` keep their names.
- 2026-11-28: [Factory slots](10-factory-slots.md) adds one named sub-kind: classes making up a factory end in `Factory` (`BaseFactory`, `LocalMarkdownTrackerFactory`). "No sub-kinds" holds for every other Space. ADR 0010 amended.
