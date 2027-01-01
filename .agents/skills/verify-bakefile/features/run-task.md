# Run a task

`bake <task>` finds the `bakefile.py` (Project-level, in a uv project with its own `.venv`, or Bakefile-level, with PEP 723 inline metadata), re-invokes into that environment's Python when it is not the one running, and runs the task with its exit code passed through.

## Sub-features

- `task-project` runs a task of a Project-level `bakefile.py` in fresh, healthy, gutted and stale environments.
- `task-inline` runs a task of a Bakefile-level `bakefile.py` from its uv script environment.
- `task-orphaned-env` removes, in the background, the script environments whose folder no longer exists, on any `bake` or `bakefile` run but a dry run.
- `task-sync-restart` syncs a project environment that misses a package the `bakefile.py` imports, once, then restarts `bake` and runs the task. In a project nested in another, where only the parent has a `.venv`, the restart runs on the `.venv` the sync made, and a uv workspace member stays on the shared one. An import the sync cannot fix fails with exit code `1`.
- `task-selection` picks the file with `-C`, `--chdir`, `--file-name` and `-g` (the Global `bakefile.py`).
- `task-exit-codes` passes a failing task's code through. On Ctrl+C `bake` waits for the task to clean up and exits `130`; on SIGTERM it stops the task's command and exits `143`. A SIGTERM also ends a chain (`bake -c`), even when the task caught it. An interrupted step's row shows that same code. Started with SIGINT ignored (`nohup`), `bake` and the command keep ignoring it.
- `task-nested` runs a `bake` started from a task.
- `task-version-pair` runs a release's `bake` against this build's environment and the other way round.
- `version` prints `bake <version> from <path>` for the build that runs the task.
- `task-downstream` runs a real downstream's own task from its clone.

## How to get to it (user POV)

- `bake <task>` in the folder of a `bakefile.py` or below it.
- `bake -C <folder> <task>`, `bake -g <task>`.
- `bake --version`.

## Driving it with the sandbox shell

Preconditions:

- The Doctor passes in `$RUN/leetcode-py`.

- **Downstream task.** Run `bake tools > "$RUN/evidence/run-task-tools.log" 2>&1; echo "exit=$?" >> "$RUN/evidence/run-task-tools.log"`. Exit code `0`; the output lists the tools on the project's path, among them `bake`, `bakefile`, `bun`, `arbitre` and `pre-commit`.
- **Task list.** Run `bake --help`. The command list holds the Space commands (`setup-dev`, `update`, `lint`, `test`, `managed-content`) and leetcode-py's own (`p-gen`, `check-consistency`). `check-consistency` and `gen-all-problems` rewrite `leetcode/`, so the downstream task driven is `tools`.
- **Orphaned script environment.** Make one with `env="$(uv cache dir)/environments-v2/bakefile-orphan"; mkdir -p "$env"; printf %s "$RUN/gone/bakefile.py" > "$env/.bakefile-path"`. Run `bake -n --help`: `$env` is still there. Run `bake -vv --help > "$RUN/evidence/run-task-orphaned.log" 2>&1`: the log holds `Removing 1 orphaned script environment in the background`, and a few seconds later neither `$env` nor a `.bake-orphaned-*` folder is left beside it.
- **Restart after a sync.** In a fresh shell run `. "$RUN/env.sh" && mkdir "$RUN/restart" && cd "$RUN/restart" && uv init --bare --name restart && uv add "bakefile @ $(cat "$RUN/wheel.txt")" iniconfig`. Write a `bakefile.py` there that has `import iniconfig` on its own line, `bakebook = Bakebook()` and a `hello` command that prints `hello`.
    - Missing package: run `uv pip uninstall iniconfig`, then `bake hello > "$RUN/evidence/run-task-restart.log" 2>&1; echo "exit=$?" >> "$RUN/evidence/run-task-restart.log"`. The log holds one finished `uv sync --frozen --inexact --all-groups --all-extras`, one `hello` and `exit=0`.
    - Import the sync cannot fix: change `import iniconfig` to `import missing_package` and run `bake hello`. Exit code `1`, one `uv sync` and one `Failed to load bakebook after dependency sync`. Change the import back.
    - Nested project: run `mkdir inner && cd inner && uv init --no-workspace --package --name inner && uv add --no-sync "bakefile @ $(cat "$RUN/wheel.txt")"`. Write a `bakefile.py` there that has `import inner` on its own line, `import sys`, `bakebook = Bakebook()` and a `hello` command that prints `sys.prefix`. With no `inner/.venv` yet, `bake hello` runs one `uv sync` and prints the path of `inner/.venv` with exit code `0`. Go back with `cd ..`.
    - Downgrade: run `uv remove --no-sync bakefile && uv add --no-sync "bakefile==0.0.90" && uv pip uninstall iniconfig`, then `bake hello`. It prints `hello` once with exit code `0` and no traceback, and `uv pip list` shows `bakefile` `0.0.90`. Start it with the installed `bake` that `env.sh` puts on `PATH`, never `uv run bake`: the `bake` of the project's own `.venv` hides the fault.

## Gotchas

- A run can leave a background deletion of `.bake-orphaned-*` folders in uv's cache. `bake -vv` prints `Removing N orphaned script environment(s) in the background`. A folder still there after a later run is a defect.
- `bake --help` prints the `Using:` path of the `bakefile.py` it loaded; a path outside the clone means the wrong file.
