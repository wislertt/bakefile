# 19: One summary across update's two processes

Spec: [step model](../spec.md). Decision detail: [Run summary](08-run-summary.md).

**What to build:** `bake update` prints one run summary and one tally (`update  14 passed in 41s`) although it runs as two processes.

**Blocked by:** 13, 18

**Status:** ready-for-agent

- [ ] The parent names a temp file in `_BAKE_RUN_SUMMARY_FILE` and passes it explicitly to `post-update`.
- [ ] A bake process that sees the variable writes its entries (severity, message, markup flag) and its step results to that file as JSON at exit and prints no summary.
- [ ] The parent appends the child's entries after its own and merges the step results into one tally.
- [ ] If the child dies without writing, the parent tallies its own steps and adds an error entry for `post-update`.
- [ ] A `bake` started by a step, or by foreach, does not see the variable.
- [ ] One integration test with a temporary fixture project runs `update` through a real `post-update` process and asserts one merged tally.
