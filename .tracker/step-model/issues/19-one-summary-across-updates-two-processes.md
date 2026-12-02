# 19: One summary across update's two processes

Spec: [step model](../spec.md). Decision detail: [Run summary](08-run-summary.md).

**What to build:** `bake update` prints one run summary and one tally (`update  14 passed in 41s`) although it runs as two processes.

**Blocked by:** 13, 18

**Status:** resolved

- [x] The parent names a temp file in `_BAKE_RUN_SUMMARY_FILE` and passes it explicitly to `post-update`.
- [x] A bake process that sees the variable writes its entries (severity, message, markup flag) and its step results to that file as JSON at exit and prints no summary.
- [x] The parent appends the child's entries after its own and merges the step results into one tally.
- [x] If the child dies without writing, the parent tallies its own steps and adds an error entry for `post-update`.
- [x] A `bake` started by a step, or by foreach, does not see the variable.
- [x] One integration test with a temporary fixture project runs `update` through a real `post-update` process and asserts one merged tally.

## Comments

- The handover lives in `RunSummary` (`src/bake/ui/summary.py`): `write(path)` writes `{"entries": [...], "step_results": [...]}`, and `absorb(path)` appends the entries and returns the step results, or `None` when the file is missing, empty or cut short. `main()` of `src/bake/cli/bake/main.py` calls `write` in place of `print` when it sees `_BAKE_RUN_SUMMARY_FILE`; if the file cannot be written it prints as usual, so nothing is lost.
- A tally is still an ordinary entry, added with the new `summary.tally(message, steps)`, which takes the severity from the steps and keeps the `StepsResult` on the entry (`SummaryEntry.steps`, left out of equality). In the file a tally goes as its step results and not as an entry, so the parent words the one merged tally. `StepsResult` moved to `bake/ui/summary.py` for this and `step_runner` still exports it.
- `update` now calls `run_steps` and `add_tally` itself (`run_stepped_command` is unchanged and still used by `--plan`, `post-update`, lint and setup-dev). `_start_post_update(result, ...)` names the file in a temporary folder, passes it in `env=`, runs `post-update` with `check=False`, merges through `_merge_post_update` and returns whether the process failed.
- The three tally gaps of ticket 18 are closed: a step failed in `post-update` makes the one tally an error, the steps at `POST` count as skipped after a fail-fast stop (and after Ctrl-C in the parent), and the tally is added by `update` itself.
- The tally's time is the parent's steps plus the wall time of the `post-update` process, start-up included, not the sum of the two step times.
- Beyond the ticket: when `post-update` exits non-zero although none of its reported steps failed (an exception outside a step), the parent adds the error entry `post-update failed (exit N)` and exits 1, since the tally alone would read as a pass. When it ends without reporting, the entry is `post-update ended without reporting its steps (exit N)`. A `post-update` that exits 0 without writing (an older bake after a downgrade) gets that entry too, and `bake update` still exits 0, since entries never change the exit code.
- "A `bake` started by a step, or by foreach, does not see the variable" is met by the strip in `_prepare_subprocess_env`, which every command bake runs goes through, foreach's runners included. The run_cli test now sets `_BAKE_RUN_SUMMARY_FILE` too, and the integration test starts a real `bake` from a step at `POST` and reads what it saw. There is no separate foreach test for this variable.
- The integration test is `tests/integration/fixtures/bakelib/test_update_handover.py`: a temporary project whose `_get_update_steps` returns only its own five steps (echo, a summary entry, a nested `bake`), none of the built-in ones.
- Unit tests play the second process with `PostUpdateProcess` in `tests/utils/post_update.py`, a stand-in for `ctx.run` that writes the file named in `env`. A test that replaces `ctx.run` and reaches the handover must use it (or return a completed process and write the file), since `update` now reads the exit code and the file: four tests outside `test_update_stepped.py` changed for this. No unit test starts a real `post-update`, and the `no_real_platform_tools` guard is unchanged.
