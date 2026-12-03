# 07: `warm` and `check` in the examples

Spec: [foreach commands](../spec.md). Glossary: **Machine lock**, **Parallel step**.

**What to build:** Each example gains a small stepped `warm` command: a first step holding the machine lock named `examples-cache` (about one second, then an echo), two parallel steps, and one step that runs alone. `bake foreach warm` then shows one SubBakebook waiting for the other's machine lock. Each example also gains `check`, which passes in `examples/simple` and fails in `examples/python-package` with a readable message.

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] Both examples have `warm` with the layout above; it reads as a real example of a stepped command.
- [ ] Both have `check`; the failing one has a one-line comment saying it fails on purpose for the foreach demo.
- [ ] The root bakefile declares `warm` (verbose) and `check`.
- [ ] One targeted integration test in the MetaBakebook fixtures: two SubBakebooks holding the same machine lock, run through `bake foreach`, where one reports waiting for the other. Run it alone, never the whole `bake test-integration`.
