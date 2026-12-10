# `Steps.join`

Type: task
Status: ready-for-agent
Blocked by: 15, 16

[Joining stepped commands](03-joining-stepped-commands.md), with the shared-step and shared-context answers of [A step or context shared by two member commands](11-shared-step-or-context-in-a-join.md). Prototypes: `join.py` and the trials `_join.py`, `_shape_infra.py` on `prototype/stepped-commands`. The glossary term Join already exists; "joined command" and "member command" are plain prose words, not glossary terms.

## What to build

`bake bd FLAGS` runs exactly the steps `bake build FLAGS` then `bake deploy FLAGS` would, in one plan and one tally, on a test bakebook in the suite and in the prototype's shape.

```python
@stepped_command(help="Build, then deploy", fail_fast=True)
def bd(self, version: VersionOption = None, registry: RegistryOption = "pypi") -> Steps[Step]:
    version = self._resolve_version(version)
    return Steps.join(self.build(version), self.deploy(version, registry))
```

(from the prototype trial; the shape encodes the call-while-building rule)

- `Steps.join` is a classmethod next to `add` and `replace`. The decorator records the command name on the `Steps` a member command returns; `Steps.join` refuses a collection that came straight from a builder, with a line saying to call the command.
- The result is an ordinary `Steps`: the verbs, `add_phase`, `add_tier` and `set_default_tier` work on it, and a joined command can be a member command.
- One tier list: member commands that have tiers must share the list and the default, and the joined command takes them; a member with none contributes steps that take the first tier, which `-f` never drops. Differing lists fail before any step runs, naming each list; the author then states `tiers=` and `default_tier=`, and a step on a tier outside the stated list fails by name. Lists are never merged.
- Phases: a member command with none becomes one phase named after it; one with phases keeps them, prefixed (`build:prepare`). A joined command used as a member command is prefixed again (`bd:build:prepare`).
- Step names are unprefixed. A name in two member commands is an error naming both, exit code 2, when the joined command runs or plans (never at bakebook load).
- The joined command's body runs at `--plan`; resolving a shared value there must change nothing. A value that needs a step to compute is passed unresolved to each member command, and the computed value lives on `self`. The docs state both forms.
- `fail_fast`: the command that was run decides. The same member command twice is an error.
- A plain command is never a member command: its method is used as a step, and the plain command stays. A part with parts of its own is a stepped command even of one step; a join of one member is allowed (`deploy:apply`).
- A child changes a member command through that member's builder, and every joined command that has it follows; it changes the joined result by overriding the joined command.
- The rename rule for shared steps and contexts, the guard on `self`, and the early-return line are stated in the docs next to the values-on-`self` convention.
- A test bakebook that plans every stepped command catches a clash, which only shows when the joined command runs or plans.

## Acceptance criteria

- [ ] A joined command on a test bakebook plans and runs with prefixed phases, one tally and the flag rule above
- [ ] The tier-list rules hold: shared list taken, differing lists refused naming both, stated list honoured, member-without-none takes the first tier and `-f` keeps it
- [ ] The step-name clash, the same member twice and the builder-collection refusal each fail with the spec's lines and exit codes
- [ ] A joined command works as a member command (double prefix) and accepts the verbs after the join
- [ ] The bakebook-plans-every-command test exists and catches a clash
