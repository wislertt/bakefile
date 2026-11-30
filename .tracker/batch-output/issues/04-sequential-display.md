# 04: Sequential batch in the new look

Status: ready-for-agent

Blocked by: 03

Spec: [dogfood MetaBakebook and a modern batch display](../spec.md), stories 32 to 35.

**What to build:** A sequential batch (`foreach -c 1`) streams each entry's raw output untouched between a header line and a result line in the new look.

- [ ] Before each entry: `● name  $ command`. After it: `✓ name  time` or `✗ name  exit N  time`
- [ ] The entry's output goes straight to the terminal, not captured and not changed, so prompts, colours and progress bars of the command still work
- [ ] A failed entry's output is not printed a second time
- [ ] No rules and no `[START]`, `✅ [SUCCESS]` or `❌ [ERROR]` lines come from the batch runner. A child `bake` process prints its own lines, in whatever look ticket 06 has reached
- [ ] The summary, the skipped count after a fail-fast stop and the dry run lines are the same as for a parallel batch
- [ ] Unit tests at the runner seam cover the header, the result lines, fail-fast and the dry run
- [ ] The result lines reuse the shared result line from ticket 03
- [ ] A `sequential` scene added to the `console-demo` group
- [ ] `bake console-demo sequential` and `bake foreach -c 1` run for real over a temp fixture or the examples, with the output pasted under Comments

## Comments
