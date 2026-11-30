# 01: `_foreach` step, and bakefile's own Bakebook becomes a MetaBakebook

Status: ready-for-agent

Blocked by: None (can start immediately)

Spec: [dogfood MetaBakebook and a modern batch display](../spec.md), stories 1 to 11 and 51.

**What to build:** `bake foreach <command>` runs a command in every example of this repo, and `bake update` updates the examples through a new `_foreach` step of `MetaBakebook`, with no second copy of the foreach logic in bakefile's own Bakebook.

- [ ] First, before any code: run an example the way `MetaBakebook` would (no `.venv/bin` of the example on `PATH`) and compare with today's run, which prepends it. Record what was found under Comments. If the SubBakebook picks up the wrong tools, fix it in `MetaBakebook`, not in bakefile's Bakebook
- [ ] `MetaBakebook` has a protected step `_foreach(args, *, include=None, exclude=None, concurrency=None, keep_going=False)` that does what the `foreach` command does today, including the dry run and the default concurrency of the class
- [ ] The `foreach` command only forwards its options to `_foreach`; its flags and behaviour are unchanged and the existing tests pass untouched
- [ ] A unit test at the composed-Bakebook seam (runners faked) calls `_foreach` from another command of a test Bakebook
- [ ] bakefile's own Bakebook has `MetaBakebook` among its bases and declares `examples/*` as its SubBakebooks
- [ ] `bake update` updates the examples with `_foreach(["update", "-ff"], keep_going=True)`: every example is tried and the run exits 1 if any failed. The helper that built the example tasks, and the imports only it used, are deleted
- [ ] `bake foreach --dry-run update -ff`, `bake foreach update -ff` and `bake update` run for real, with the output pasted under Comments
- [ ] The `MetaBakebook` page of the docs site shows `_foreach` used from a command

## Comments
