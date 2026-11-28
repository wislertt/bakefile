---
status: accepted
---

# Four kinds of reusable Bakebook, told apart by suffix

bakelib ships reusable Bakebooks that a `bakefile.py` lists as bases, and their names had drifted (`Space`, `Tools`, `Utils`, `Mixin` for the same kind of class). Each class now belongs to one of four kinds, and its suffix says which: a **Space** (`...Space`) is built on `BaseSpace` and so carries the lifecycle commands (setup-dev, lint, test, update); a **Utils** (`...Utils`) adds one capability to any Bakebook without `BaseSpace` (`CleanUtils`, `SecretUtils`); a **Vars** (`...Vars`) holds variables only (`CiVars`); an **Env Bakebook** (`...EnvBakebook`) is bound to one deployment environment, and `EnvBakebooks` picks which one runs. A class that fits none of these ends in `Bakebook`. One exception: `MetaBakebook` is a Utils by behaviour, but "Bakebook" in its name names what it runs (the Bakebooks of other `bakefile.py` files), not its kind. "Env" in a class name means deployment environment only.

Factory is the one named sub-kind of Space, with its own suffix: a class that is the core of a factory (`BaseFactory`) or fills one factory slot with one variant (`LocalMarkdownTrackerFactory`, `GitHubActionsOrchestratorFactory`) is built on `BaseSpace` but ends in `Factory`. A project picks one variant per slot by listing its class as a base, the way it picks `BunSpace` or `NpmSpace`, and `BaseFactory` checks that each required slot is filled exactly once, since inheritance alone silently merges two variants. Factories get their own suffix because their classes multiply (variants times slots) and a class line should show which bases make up the factory.

The line between Space and the rest is `BaseSpace`, not whether a class has commands, because projects take the non-Space kinds à la carte: a company Terraform book composes the service contract, clean and secrets on bare `Bakebook`, and a sub-project may need CI detection without lint or versioning.

bakelib no longer uses `BakebookMixin`. It worked around [pydantic/pydantic#11700](https://github.com/pydantic/pydantic/issues/11700), which `Bakebook` now patches itself, so a fields-only `Bakebook` subclass composes in any base order. It stays in bake core for users.

## Considered Options

- **No sub-kinds: factory classes end in `Space`.** Rejected once factory slots chose inheritance: the variant classes are the ones that multiply, and `Space` on all of them hides which bases form the factory.
- **Factory slots as objects set as fields** (`tracker = LocalMarkdownTracker()`), no sub-kind needed. Rejected: a slot object cannot add bake commands, and a GitHub Actions orchestrator would still need `GitHubActionsSpace` mixed in beside the field, a mismatch nothing reports.

- **Every reusable Bakebook is a Space** (the first restructure decision). Rejected: a two-field class or a capability used without `BaseSpace` is not a project concern, and calling it a Space hid that it lacks the lifecycle commands.
- **Utils means plain functions only, building blocks have no suffix** (`Clean`, `Secret`). Rejected: a bare name reads like a data class, and a suffix keeps every base in a class line identifiable. Plain functions take a package name that does not say Utils.
- **`EnvVars` for the variables kind.** Rejected: every Bakebook field already reads environment variables, and "Env" also names deployment environments.
- **`Stage`, `Deployment`, `Target` or `Variant` for the Env Bakebook kind.** Rejected: "staging" is a stage, the book does more than deploy, "target" means a task in a Make alternative, and "variant" says nothing on its own. `EnvBakebook` pairs with the existing `EnvBakebooks`.
