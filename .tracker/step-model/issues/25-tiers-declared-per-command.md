# 25: Tiers declared per command

Spec: [checkpoints and tiers](../spec-checkpoints.md). Decision record: ADR 0013. Prototype: branch `prototype/tier-priority-steps`.

**What to build:** A stepped command declares its tiers in order and a required default tier, and every stepped command selects tiers with the same flags: each `-s` adds one tier above the default, each `-f` drops one, `--tier` picks tiers exactly and may repeat, and a step named by `--include` runs whatever its tier. The user sees the selected tiers above the plan and the steps left out in the tally.

**Blocked by:** 24

**Status:** ready-for-agent

- [ ] `Steps` takes optional tiers and a default tier, required when tiers are given and one of them; duplicate tier names are an error.
- [ ] A step's tier must be one of the command's tiers; a command without tiers takes steps with no tier.
- [ ] Selection: up to the default, moved by `-s` and `-f`, clamped to the declared tiers; `-s -f` cancel out.
- [ ] `--tier` repeats, keeps declared order, counts a repeated tier once; with `-s` or `-f` it is an error; an unknown tier is an error listing the tiers with a closest-name suggestion; on a command without tiers it is an error. `-s` and `-f` do nothing on a command without tiers.
- [ ] With `--include`, the tier filter does not apply; `--exclude` applies after.
- [ ] `--plan` starts with a tier line (`TIERS  ● fast  ● medium  ○ slow`, `*`/`-` without Unicode); with `--include` it says include picks the steps. The table gains a TIER column when the command has tiers.
- [ ] The tally adds "N not run" for steps left out by tier (`✓ ship  7 passed, 4 not run in 2.2s`), and nothing when everything ran or `--include` picked the steps.
- [ ] `--help` lists the tier names for `--tier`.
- [ ] Seam 1 and seam 2 tests cover every case in the spec's tier list.
