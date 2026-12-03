# 05: `bake foreach -v`

Spec: [foreach commands](../spec.md). Decision record: ADR 0014.

**What to build:** `bake foreach -v` shows each SubBakebook's output, passing ones included. A foreach command declared `verbose` also gets `-v` appended, so its steps unfold inside each SubBakebook; an undeclared one does not, so `bake foreach -v hello` does not fail with "No such option". `bake update -v` unfolds the SubBakebook output of the foreach run its examples step starts.

**Blocked by:** 01, 04

**Status:** ready-for-agent

- [ ] `foreach` takes `-v`/`--verbose`; with it the runner shows passing output.
- [ ] `ForeachCommand` takes `verbose` (default false); `-v` is appended to the child command only when it is set.
- [ ] A foreach run inside a step of a stepped command run with `-v` shows passing output.
- [ ] The root bakefile declares `update` verbose.
- [ ] The MetaBakebook docs describe `-v` and `verbose`.
