# Parallel runs clean up fully only on Ctrl-C or SIGTERM

Status: needs-triage

Label: Coding standards. Sightings: 2026-12-24, twice. Found by reading the code, not reproduced.

`_run_captured` (`src/bake/ui/run/batch.py`) and `_run_together` (`src/bake/steps/runner.py`) cancel their queue only on `KeyboardInterrupt`, which SIGTERM also raises:

- `_run_captured` starts the queued commands after one command cannot start.
- `_run_together` does not cancel the queued steps on `SystemExit`.

Both run their work on a `ThreadPoolExecutor`, whose threads Python joins at exit with no limit. When a child cannot be killed, the process exit can hang in either.

Two more starts can leave a command running after SIGTERM:

- `run_lines` called directly on the main thread, when SIGTERM arrives while the command starts. Reproduced by forcing the order; nothing in `src/` calls it that way.
- An interactive command, when SIGTERM arrives between its timeout and `proc.kill()`. Not reproduced.

## To decide

`ParallelCliTaskRunner` in `batch.py` avoids the hang with daemon threads. In `_run_together` a daemon thread could cut off a step's own Python cleanup, so choose how long exit waits for it.
