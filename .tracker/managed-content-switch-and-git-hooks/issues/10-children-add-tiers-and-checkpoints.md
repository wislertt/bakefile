# 10: Children add tiers and checkpoints before or after existing ones

**What to build:** A project can add a **tier** to a **stepped command** before or after an existing one (a `medium` lint tier after `fast`), add a **checkpoint** before an existing one as well as after, and give a lint, setup-dev or update step a tier it added. `-s`, `-f`, `--tier`, `--plan` and the **default tier** all work with the added tier. Removing, renaming or reordering tiers and checkpoints stays a rebuild of the collection from the parent's steps (spec: Shaping stepped commands).

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] `add_tier(name, before=..., after=...)` adds a tier next to an existing one, including before the first
- [ ] `add_checkpoint` takes `before=` as well as `after=`, including before the first checkpoint
- [ ] Both or neither of `before=` and `after=` is an error, for tiers and checkpoints
- [ ] An unknown neighbour or a repeated name is an error that suggests the closest name and lists the existing ones
- [ ] Lint, setup-dev and update steps accept any tier name without a type checker error; the collection still rejects a name that is not one of its tiers
- [ ] A step on an added tier is selected by `-s`, `-f` and `--tier` by its place in the order, and `set_default_tier` accepts an added tier
- [ ] `--plan` shows an added tier in the tier line and the table
- [ ] A rebuilt collection that drops a tier or checkpoint a parent step uses fails with that step's name
