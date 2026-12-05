# 11: `--all-tiers` flag and tier-neutral help

**What to build:** Every stepped command takes `--all-tiers` (`-a`) to run every tier, however many a project added, and the zerv flow `lint` workflow runs `bake lint --all-tiers`, so CI never skips a tier a project added above the default. The `--tier`, `-s` and `-f` help no longer names tiers and points to `--plan` instead (spec: Shaping stepped commands, CI).

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] `bake lint`, `bake setup-dev`, `bake update` and a bakebook's own stepped command take `--all-tiers` and `-a`, selecting every tier
- [ ] `--all-tiers` with `-s`, `-f` or `--tier` is an error, ending the command like the other selection errors
- [ ] A step named by `--include` runs whatever its tier, with or without `--all-tiers`
- [ ] `--tier` help lists no tier names and says `--plan` shows them; `-s` and `-f` help on lint, setup-dev and update names no tier and points to `--plan`
- [ ] The managed zerv flow `lint.yml` runs `bake lint --all-tiers`, with and without a hook tool; expected files and this repo's synced workflow updated
- [ ] A foreach command or MetaBakebook that passes `-a` to SubBakebooks works like any other passed flag
