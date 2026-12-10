# Joining stepped commands

Type: prototype
Status: resolved
Blocked by: 01

## Question

How does one stepped command take its steps from others, so `bd` is `build` then `deploy`, and a `build` can itself be made of smaller parts?

Flattening is decided (see the map). Build the join on `prototype/stepped-commands` and answer:

- **The rule**: recommended is that `bake bd FLAGS` runs exactly the steps `bake build FLAGS` then `bake deploy FLAGS` would, in one plan and one tally.
- **Tiers**: under that rule they resolve per member, so `-s` reaches one tier higher in each. What `--tier NAME` means when only one member has that tier.
- **Checkpoints**: recommended is that a member with none becomes one checkpoint named after it (`build`), and a member with its own keeps them, prefixed (`build:prepare`).
- **Step names**: recommended is unprefixed, with a clash between members an error at load, so `--include upload` means the same step in `bd` and in `deploy`.
- **Parameters**: `bd` resolves a shared one (the version) once and passes it to each member's builder.
- **Depth**: recommended is that a joined command can itself be a member. A plain command is never a member: its method is used as a step, and the plain command stays as a one-line entry (a Terraform `plan` beside a `build` made of clean, init and plan).
- **Children**: a child changes a member through that member's builder, and the joined command follows.
- The name of the operation and of the thing it makes, for the glossary.

## Answer

Resolved on 2026-12-09 with the developer. A joined command calls its member commands while it builds and passes what they return to `Steps.join`:

```python
@stepped_command(help="Build, then deploy", fail_fast=True)
def bd(self, version: VersionOption = None, registry: RegistryOption = "pypi") -> Steps[Step]:
    version = self._resolve_version(version)
    return Steps.join(self.build(version), self.deploy(version, registry))
```

The prototype is on the branch `prototype/stepped-commands`, in `scripts/prototype/stepped_commands/`: `join.py` (the join, and a runner with the additive `--include` and `--no-tiers`) and the trial `_join.py` (books `bakebook`, `child`, `infra`, `clash`). Run one with `bake -C scripts/prototype/stepped_commands -f _join.py [-b <book>] <command>`. The prototype has a free function `join(...)` only because it cannot add to `src/`.

### Decisions

- **The build-time rule is how a join takes its members' steps.** `self.build(version)` inside `bd` only builds, so `bd` gets whatever a child did to `build`, through the builder or through an undecorated override. A member command's name comes from the `Steps` it returned: the decorator records the command name on it. `Steps.join` refuses a collection that came straight from a builder (`_get_build_steps(...)`), with a line saying to call the command.
- **The result is an ordinary `Steps`**, so `add`, `replace`, `remove`, `extend`, `add_checkpoint`, `add_tier` and `set_default_tier` work on a joined command as on any other, and a joined command can be a member command.
- **One tier list.** This overrules the question's recommendation that tiers resolve per member: two lists moved by one `-s` were hard to follow. The rule:
    - Member commands that have tiers must have the same list and the same default, and the joined command takes them.
    - When they differ, the join fails before any step runs and names each list. The author then states them: `Steps.join(..., tiers=..., default_tier=...)`. A step on a tier outside the stated list fails by name. Lists are never merged automatically.
    - In a joined command with tiers, the steps of a member command with no tiers take the first tier. `-f` never drops the first tier, so `bd -f` still deploys.
    - `--tier NAME` is then the plain rule: it names a tier of the joined command and runs only that tier.
- **The rule for flags**: `bake bd FLAGS` runs the steps `bake build FLAGS` then `bake deploy FLAGS` would, in one plan and one tally, when the member commands share their tiers. When the author states the tiers, the joined command's own list and default decide.
- **Checkpoints**: a member command with none becomes one checkpoint named after it (`build`). One with its own keeps them, prefixed (`build:prepare`). A joined command used as a member command is prefixed again (`bd:build:prepare`): the outer name is kept.
- **Step names** are unprefixed, so `--include upload` means the same step in `bd` and in `deploy`. A name in two member commands is an error that names both. It shows when the joined command runs or plans, exit code 2, before any step runs. It cannot show at bakebook load: builders take parameters, so no step exists until then.
- **Parameters**: the joined command declares the parameters it passes on, resolves a shared one once in its own body and passes it to each member command. Nothing merges signatures.
- **`fail_fast`**: the command that was run decides. `bd` declares `fail_fast=True`, so a failed build step stops before deploy. The member commands' own defaults play no part, and the join has no rule of its own.
- **A plain command is never a member command.** Its method is used as a step (`Step(self.plan)`), and the plain command stays (the `infra` book: `build` is clean, init, plan).
- **Children**: a child changes a member command through that member's builder, and every joined command that has it follows. A child changes the joined result by overriding the joined command: a step in a member's checkpoint (`at="deploy"`), a checkpoint between member commands (`add_checkpoint("gate", after="build:check")`), a tier of its own (`add_tier("release", after="slow")`, then `replace("tag", tier="release")`).
- **The same member command twice** is an error.
- **Names**: the operation is a **join**, what it makes is a **joined command**, and each stepped command it takes steps from is a **member command**. All three are in `docs/reference/GLOSSARY.md`.

### What the spec must carry

- `Steps.join` is a classmethod on `Steps`, next to `add` and `replace`.
- A clash of step names shows only when the joined command runs. A child that adds a step to `deploy` can break `bd` and see it only there. A test of a bakebook that plans every stepped command would catch it.
- A stated tier list is brittle to a child's new tier: a child that adds `release` to `bd` breaks a `ship` that lists its tiers by hand, with the "is no tier" error. Accepted. Member commands that share tiers do not meet it, so bakelib's own `build`, `deploy` and `assert-deploy` should share one tier list by convention. Corrected on 2026-12-09 from [Whether `bd` carries a verify member](07-verify-member-of-bd.md): this said `verify`, and the convention is now "share one list, or have none".
- A stated list can change what runs by default: with default `slow`, a step that a plain `bd` leaves out runs in a plain `ship`. `--plan` shows it.
- Renaming or dropping a member command's tier has no short form: `tiers=` on the join, then `replace(step, tier=...)` per step. No helper unless [Three real shapes on the prototype](05-three-real-shapes.md) needs one.
- The joined command's body runs at `--plan`, so resolving the shared version there must change nothing.
- Added on 2026-12-09 from [Three real shapes on the prototype](05-three-real-shapes.md): a shared value is resolved in the joined command's body only when that needs no step. When it does (a version tool that a step builds), the joined command passes the unresolved value to each member command, and the computed one lives on `self`. The spec states both forms. That ticket also found that no helper for renaming a member command's tier is needed.
- Added on 2026-12-09 from [A step or context shared by two member commands](11-shared-step-or-context-in-a-join.md): the clash of step names stays an error, also for the same function. The rename is the rule, and shared work guards itself on `self`.
- Work a member command does around its run (hooks from [Moving lint, setup-dev and update onto the decorator](06-moving-lint-setup-dev-update.md), a context from [A context that spans steps](04-context-that-spans-steps.md)) does not come along through the build-time rule by itself. Those tickets decide how it joins.

### Left to other tickets

- Whether "checkpoint" should become "phase" everywhere: [Checkpoint or phase](10-checkpoint-or-phase.md). This answer uses "checkpoint".
- Where a step's member command shows in the plan beyond the checkpoint prefix: [Step descriptions in the plan](09-step-descriptions-in-the-plan.md).
