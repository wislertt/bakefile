# 10: Steps collection type

Type: grilling

Status: resolved

## Question

Should the step hooks (`_get_lint_steps`, `_get_setup_dev_steps`, `_get_update_steps`) return a named collection type instead of a bare `dict[str, Step]`, and if so what does it offer in the first release?

To settle: the type and its names, the documented way to extend a parent's steps (`|`, mutate and return, or the spread), whether explicit verbs (`add`, `replace`, `remove`, a positional insert) ship now or later, how a child changes an inherited step, whether anchor steps get their own rung, how priority follows a tier change, and whether an `--include` or `--exclude` name that matches no step fails.

## Found before this ticket (2026-12-02, after resolving rc release to PyPI)

A background agent read the tickets, the Spaces, the prototype branch and the downstream repos' override points; the typing points were then run with ty 1.0.0 and Python.

- **How often each operation occurs.** "Downstream" maps today's override points in the local clones onto step operations.

    | Operation                                     | Built-in Spaces and this repo                | Downstream today                              |
    | --------------------------------------------- | -------------------------------------------- | --------------------------------------------- |
    | Append after the parent                       | 37 steps (34 from child Spaces, 3 this repo) | about 22 sites                                |
    | Add at an earlier stage, no parent step named | 12 of those 37 set a stage or offset         | 3 sites (data-kit, glz-projects, leetcode-py) |
    | Replace                                       | 0                                            | 3, all dotfiles (`brew` twice, `mise-tools`)  |
    | Delete                                        | 0                                            | 5 (ai-coding-crash-course 3, dotfiles 2)      |
    | Change one attribute                          | 0                                            | 1, an obsolete staging override               |
    | Insert between two same-priority parent steps | 0                                            | 0                                             |

- **Ordering inside one stage** in Built-in step audit is always met by literal order in one Space, base before child, or a priority offset. None needs a positional insert. The old API could not express one, so its absence downstream is weak evidence.
- **The spread pattern is small today.** `_get_lint_steps` is not on `main`; there are 7 spread sites for it and 1 for the before-format hook, all on adopt-bakelib-next. No downstream repo overrides a step hook yet, and setup-dev and update as stepped commands removes the old override points, so every downstream override is rewritten once in this release whatever the shape.
- **A dict subclass cannot be added later for free** (run with ty 1.0.0):
    - an override still annotated `-> dict[str, LintStep]` under a base that returns the subclass fails with `incompatible-method-override`;
    - a spread returned where the subclass is expected fails with `invalid-explicit-return`, and at runtime `{**steps}` is a plain `dict`, so methods vanish at the first spread in a chain;
    - `super()._get_lint_steps() | {...}` with `__or__` returning `Self`, and mutate and return, both pass ty and keep the class.
- **Helper functions** (`insert_after(steps, ...)`) work on any dict and are always additive, but they are opt-in, a `replace` helper collides with `dataclasses.replace`, and an insert must fail when the new step's priority differs from its anchor's.
- **Hazard, fresh replacement:** replacing `brew` with a newly built step silently drops its `tier`, `machine_lock` and `interactive`. `replace(steps["brew"], run=...)` keeps them and raises on a missing name.
- **Hazard, tier change:** if a step's default priority is stored when it is built, `replace(step, tier=...)` keeps the old number and the step does not move, against setup-dev and update as stepped commands.
- **Precedent in this repo:** zerv flow jobs are a named ordered list where a subclass places, replaces or drops a job by name (ADR 0011), which rejected explicit-verb collections for jobs.
- **Options on the table:** bare dict; bare dict plus helper functions; a thin named dict subclass with no new verbs (the agent's recommendation); a non-dict collection with `add` / `replace` / `remove` that raise on a wrong name (runner-up).

## Answer

Resolved 2026-12-02 by grilling.

### The collection (amends Step model direction's "named step dict")

The three hooks return `Steps`, one generic class in `steps.py`, through three exported aliases used in annotations: `LintSteps = Steps[LintStep]`, `SetupDevSteps`, `UpdateSteps`.

- `Steps` reads like a mapping (lookup by name, iteration in order, `in`, `len`) and is not a `dict` subclass. It changes only through `add`, `replace` and `remove`, each of which returns the collection.
- **Why not a dict:** dict syntax cannot tell "add" from "replace" (`steps[name] = step` means both), so an add under an existing name, a replace under a misspelled name and a fresh replacement that drops attributes are all silent. Bending the syntax (`|` raising on an existing name) would look like a dict and behave differently.
- **Why now:** a named type cannot be added later without breaking every override's annotation (checked with ty 1.0.0, see above), and every downstream override is rewritten once in this release anyway.
- **Against ADR 0011**, which rejected a collection with `add`, `replace`, `remove` and `move` for zerv flow jobs: there a list already did the work. Here placement comes from priority and a dict cannot fail on a wrong name.

### The verbs

```python
# add: raises if a name already exists
return super()._get_lint_steps().add({"docs-check": LintStep(self.docs_check)})

# replace and remove: raise if the name is unknown
steps = super()._get_setup_dev_steps()
steps.replace("brew", run=self._brew_bundle)
steps.remove("mise")
return steps
```

- `add(steps, *, after=None, before=None)` takes a dict of name to step, several at once.
- `replace(name, **changes)` keeps every attribute not passed (`tier`, `machine_lock`, `interactive`). `replace(name, step)` restates the whole step. One form or the other per call.
- `remove(*names)` takes one or more names.
- Each error lists the existing names.
- A hook builds a new collection on every call and never returns a shared or cached one, so changing what `super()` returned is safe.
- The spread (`{**super()._get_lint_steps(), ...}`) goes from bakelib and the docs: 8 sites on adopt-bakelib-next.

### Adding in the middle

Two cases, two tools:

- **Between an anchor and the rest of its stage:** a priority, naming no parent step. Anchor steps sit five below their stage (amends Built-in step audit's tables): `mise-tools` in setup-dev at `TOOLS - 5`, `mise-upgrade` in update at `TOOLS - 5`, `clean` in setup-dev at `PROJECT - 5`, beside the audit's `rustup` and `action-pin-sources`. A child lands after the anchor with, say, `priority=SetupDevStage.TOOLS - 2`.
- **Between two steps of one priority:** `add({...}, after="name")` or `before="name"`, one of them, never both. It raises when the name is unknown, and when the new step's resolved priority differs from the anchor's (priority sorts before order, so the position would otherwise be ignored).

```python
steps.add({"vault-login": SetupDevStep(self._vault_login)}, after="fnox-age-key")
```

- This is not the DAG prototype's edge: an insert is resolved into the collection's order when `add` runs. If a deeper child later removes the anchor, the inserted step stays where it is.
- Docs guidance: prefer a priority, which survives a rename upstream. A Space does not name a sibling Space's step (it fails in a bakebook without that sibling); a repo's own bakebook may name anything it inherits.
- An alone step added between two parallel ones splits their batch: slower, correct, visible in `--plan`. A line in the docs, no warning at run time.

### Priority follows the tier

A step's priority is `None` unless set, and is resolved from its tier when the command runs. `replace("x", tier="tools")` therefore moves the step to the tools stage. An explicit priority wins and stays.

### Unmatched names fail

`--include NAME` or `--exclude NAME` fails when no step has that name, on the CLI and as Python arguments. Accepted cost: a root bakefile passing `--exclude docs-check` to every child through foreach fails in the children without that step; such a root filters by tier.

### A plain dict from a hook

The runner only reads the hook's result, so it uses whatever mapping comes back: no wrapping, no check. A child that calls `.add(...)` on a plain dict from its parent gets an `AttributeError`. Accepted: bakelib's hooks all return `Steps`, and ty flags the plain dict.

### Accepted risk

A step renamed or removed upstream now stops the command with an error in every repo whose hook names it, until the hook is fixed. Before, the hook would pass and do the wrong thing.

### Records

No glossary term: `Steps` is an implementation name and "step" is settled. No separate ADR: the step model ADR gets a paragraph on why the hooks return a named collection with verbs, and how that differs from ADR 0011.
