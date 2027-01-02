# Four kinds of reusable Bakebook, told apart by suffix

A reusable Bakebook's class name ends in its kind: `Space`, `Utils`, `Vars` or `EnvBakebook`, each as the glossary defines it; any other ends in `Bakebook`. The suffix is public API, so a class line shows what each base brings. One exception: `MetaBakebook` is a Utils by behaviour, but "Bakebook" in its name names what it runs (the Bakebooks of other `bakefile.py` files), not its kind. "Env" in a class name means deployment environment only.

The line between Space and the rest is `BaseSpace`, not whether a class has commands, because projects take the non-Space kinds à la carte: a company Terraform book composes the service contract, clean and secrets on bare `Bakebook`, and a sub-project may need CI detection without lint or versioning.

Factory is the one named sub-kind of Space, with its own suffix: a Space that sets up part of a Factory (`BaseFactory`, `LocalMarkdownTrackerFactory`, `ZervFlowFactory`) ends in `Factory`. Factory classes multiply (slot variants and parts), and a class line should show which bases make up the Factory. A project picks one variant per slot by listing its class as a base, and `BaseFactory` checks that each required slot is filled exactly once, since inheritance alone silently merges two variants.

Two more suffixes mark a base that is not a Bakebook itself. A `Mixin` extends `BakebookMixin` and only sets values that other classes declare, where a Vars declares its own. A `Hook` is a plain class that holds only the default of a hook, for classes that share no other base that could hold it (`SubDeployUnitsHook`, `CleanExcludesHook`). Two names end in no kind: `StorageBranchSetting`, a plain class that holds one shared setting, and `FactoryPart`, the Space that every Factory class builds on.

## Considered Options

- **No sub-kinds: factory classes end in `Space`.** Rejected: the variant classes are the ones that multiply, and `Space` on all of them hides which bases form the Factory.
- **Factory slots as objects set as fields** (`tracker = LocalMarkdownTracker()`). Rejected: a slot object cannot add bake commands.
- **Every reusable Bakebook is a Space.** Rejected: a two-field class or a capability used without `BaseSpace` is not a project concern, and calling it a Space hid that it lacks the lifecycle commands.
- **Utils means plain functions only, building blocks have no suffix** (`Clean`, `Secret`). Rejected: a bare name reads like a data class, and a suffix keeps every base in a class line identifiable.
- **`EnvVars` for the variables kind.** Rejected: every Bakebook field already reads environment variables, and "Env" also names deployment environments.
- **`Stage`, `Deployment`, `Target` or `Variant` for the Env Bakebook kind.** Rejected: "staging" is a stage, the book does more than deploy, "target" means a task in a Make alternative, and "variant" says nothing on its own. `EnvBakebook` pairs with the existing `EnvBakebooks`.
