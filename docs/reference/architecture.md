# Architecture

How `bake` and `bakefile` load and run. Not a review rule set; coding rules live in `CODING_STANDARDS.md`, vocabulary in `GLOSSARY.md` beside this file and the Shared glossary (both listed in `GLOSSARY-MAP.md`), decisions in `docs/adr/`.

## Load flow

`bake -C /path build --prod`:

0. The `bake` wrapper runs `_bake_launcher.cli:bake`, which uses the standard library only: it lives outside the `bake` package because `bake.cli.bake` loads pydantic_settings, typer, rich and every CLI module (about 0.5s; `import bake` alone loads none of them, since its public names load on first use), while this first process only resolves files and picks the Python to re-invoke. It parses the shared options with a small parser (`_bake_launcher/options.py`, kept equal to step 1 by a parity test), resolves the `bakefile.py` and finds the target Python. For a project it runs `uv python find`. For an inline header it runs `uv sync --script bakefile.py --frozen --inexact`. That sync runs on every start and takes about 10 ms when nothing changed. uv decides what to create, replace or install so the environment matches `bakefile.py.lock`, and its JSON output names the environment's Python. `--inexact` keeps packages added with `bakefile pip install`. With no lock, bake runs `uv lock --script` first. When the lock or the sync fails, the target Python lookup carries the error to `bake.cli.bake`, which prints it with the repair step and stops with uv's exit code. bake also stops when the environment is gone right after the sync (uv's `no-cache` setting, or another machine that shares uv's cache), or when the inline header does not list `bakefile`. So a task never runs on another Python. When the target Python is another interpreter, it prints any pre-run warning and re-invokes `<target Python> -P -c <bootstrap> bake.cli.bake <args>` with `_BAKE_REINVOKED=1` itself (the bootstrap first exits with code 86 when that Python has no `bake`, so the launcher prints a hint instead of a traceback; the rest is the source of `_bake_launcher/lazy_imports.py`: on 3.15+ it turns on PEP 810 lazy imports for bake, its dependencies and the standard library, then runs the module as `__main__`), then heals a broken script environment once on failure (`_bake_launcher/reinvoke.py`), running the command again only when the bootstrap signals with exit code 86 that the CLI failed before the bakefile loaded. While the re-invoked process runs, the launcher only waits for it. On Ctrl-C it exits with that process's code, or 130 when the signal ended it, and never heals or runs the command again. It does not forward SIGINT, because a terminal already sends it to both processes. A Ctrl-C that arrives before that process starts stops it, and the launcher exits 130. It forwards SIGTERM once, waits, and exits 143. Otherwise it turns on the same lazy imports and imports `bake` and calls `bake.cli.bake.main(handover=...)` in-process, passing the resolution and the target Python lookup, so uv runs once. While the launcher or the bootstrap imports bake's own modules (on 3.15+ without those that load only on first use), SIGINT keeps the system's default action (`SystemCtrlC` in `_bake_launcher/lazy_imports.py`), because Python can drop a `KeyboardInterrupt` inside its import code: a Ctrl-C there ends the process by the signal. Python's handler is back before the `bakefile.py` runs, and an ignored SIGINT stays ignored. Anything it does not handle (an option outside its set, `-vv` or more, `BAKE_LOG`, a `.env` that sets a bake setting, a bad `-C` or inline header, any error) takes the fallback: `bake.cli.bake.main()` exactly as before. The trace's `launcher` event records `fast` or `fallback`.
1. `get_bakefile_object()` parses the shared options (`-C`, `-g`, `--file-name`, `--book-name`, `--dry-run`, verbosity) into a `BakefileObject`, and records the Invocation directory (`Path.cwd()`) before anything changes directory.
2. `BakefileObject.get_bakebook()` resolves the path (`resolve_bakefile_path`, returning a `BakefileResolution`: with `-g` the Global `bakefile.py`, with `-C` that exact directory, else the nearest file walking up from the current directory, else the Global `bakefile.py` if it exists, ADR 0005), imports the file from its own directory (`load_module`), and extracts and validates a `Bakebook` instance (`bake/bakebook/get.py`). When a Project-level `bakefile.py` fails with an `ImportError`, bake runs `uv sync --frozen --inexact --all-groups --all-extras` once and re-invokes itself with `_BAKE_PROJECT_SYNCED` set to the real path of the `bakefile.py`'s directory, because this process may hold modules the sync replaced, bakelib included. It looks up the project's Python again for that restart, since in a project nested in another the first lookup finds the parent's `.venv` and the sync makes the project's own. When that marker names the same directory, an `ImportError` is final. A marker that names another directory is ignored: it leaked through a task run by an older bakefile, which does not remove it. A known limit: when the sync installs an older bakefile, the marker leaks into the task, so a newer `bake` that the task starts in the same directory takes an `ImportError` as final and does not sync. The next `bake` started outside that task syncs as usual. Resolution happens once per process; chained commands reuse it. The global bake directory is `bake_settings.global_bake_dir`, resolved through symlinks so commands run in the real directory.
3. The Bakebook's own Typer app runs `["build", "--prod"]` in the `bakefile.py`'s directory. Re-invocation under the `bakefile.py`'s Python runs the child from the Invocation directory, so it resolves the same file.

`bakefile` (management CLI) follows the same flow but loads the Bakebook optionally and does not warn when none is found. Before any subcommand other than `init` runs, the app callback prints `Using: <absolute path>` to stderr when a `bakefile.py` was found, since walk-up may have picked a parent's file. It is skipped for `--help` and in a re-invoked child, which would print it twice. The `bakefile` and `bf` wrappers run `_bake_launcher.cli:bakefile`: only `env` and `export` load the Bakebook, so only they go through the launcher's resolution and target Python lookup; it prints `Using:` itself (plain text off a terminal, rich styled like bake's console on one) before it re-invokes `bake.cli.bakefile` through the same bootstrap, and passes the lookup to `bake.cli.bakefile.main(handover=...)` when no re-invocation is needed. Every other command, and anything its parser does not handle (bake's fallback rules, plus `-c`, `--help` or `--version` anywhere, or a `--` or `env` among the options), calls `bake.cli.bakefile.main()` as before. `bakefile -g init` creates the global directory if it is missing.

## Removing orphaned script environments

uv names a Script environment by a hash of its `bakefile.py` path and never removes it. bake removes the orphaned ones, because uv has no command for it. Remove this feature once uv removes orphaned script environments itself.

Cleanup runs wherever the environment-count warning is checked, in both CLIs, with or without a `bakefile.py`: in the launcher on the fast path, otherwise in each CLI's `main` or, for an inline header, in `find_python_path`. A re-invoked process leaves it to its parent. A dry run skips it and prints nothing about it, and so does a Tab press.

1. For an inline header, `claim_script_env` (`_bake_launcher/script_env_cleanup.py`) takes a shared lock on the environment's folder after the sync and holds it until the process ends, so no other `bake` removes an environment in use, even after its folder is deleted. The re-invoked child inherits the lock, so it also holds when only the first process is killed. A process that a task leaves in the background, such as through `os.system("... &")`, can inherit it too and keep the environment locked after bake ends. Windows has no folder locks, but refuses to rename a folder with a file in use.
2. It writes the path of the `bakefile.py` to `.bakefile-path` in the environment when it is missing. An environment made by `bakefile sync` alone is recorded at the first `bake` run. The folder part is resolved through symlinks, as uv does before it hashes the path.
3. `remove_orphaned_script_envs` reads `.bakefile-path` of every environment in every `environments-v*` folder. When the folder that held that `bakefile.py` does not exist, it renames the environment to `.bake-orphaned-<random>` in the same place, so a new environment for the same path is never touched. Any error other than "does not exist" keeps the environment.
4. It starts `_bake_launcher/script_env_deletion.py` in its own session and does not wait. That process locks the `environments-v*` folder, so one deletion runs at a time, and deletes `.bakefile-path` last. A later run that finds a `.bake-orphaned-*` folder and no lock starts the deletion again.

On macOS and Linux, renaming and deleting hold a shared lock on uv's own cache lock (`<cache>/.lock`), because `uv cache prune` and `uv cache clean` fail when files disappear under them. When uv holds that lock, a later run does the work.

When the launcher cannot start the deletion, it takes the fallback, where `bake` tries once more and logs a warning.

Known limits:

- A `bakefile.py` that is deleted, renamed or moved while its folder stays keeps its environment until `uv cache prune`. A branch switch can remove the file for a while, and a wrong removal would lose packages added with `bakefile pip install`.
- A folder on an unmounted drive looks gone. The next run there rebuilds the environment, without the packages added with `bakefile pip install`.
- A container or second machine that shares the uv cache can lose environments in use, because its folders look gone from here. Give it its own `UV_CACHE_DIR`.
- A program other than `bake` holds no lock, so it can lose its environment once the folder is gone.
- Anything that stores the path of a script environment's Python stops working once its folder is gone and the next run removes the environment. `pre-commit install` stores it in the repo's git hooks, which all its worktrees share, so commits in the other checkouts, unless another `pre-commit` is on `PATH`, fail with "`pre-commit` not found. Did you forget to activate your virtualenv?". Running `pre-commit install` again fixes it.
- The check runs in the foreground, so a recorded path on a stalled network drive can block a run.
- An environment that cannot be fully deleted is tried again on every run.
- On Windows, cleanup does not take uv's lock, so `uv cache prune` may need a second try.

## Why `BakefileObject`

Both CLIs carry parsed options in one `BakefileObject` instead of threading arguments through every call. It is also the single source of truth for `dry_run`: `Context.dry_run` reads `self.obj.dry_run`. `get_bakefile_object()` parses args through a hidden Typer app, filtering out `--help` and `--version` so it cannot interfere with the real CLI.

## Context and circular imports

`Context` (a `typer.Context` subclass with typed `obj: BakefileObject`) is re-exported from `bake`. In `bake/cli/common/params.py` and `obj.py`, use `typer.Context`, not `Context`, to avoid circular imports. Everywhere else (user-facing CLI commands, tests), import `Context` from `bake`.

## Bakebook samples

`src/bake/samples/` modules use `__bakebook__` as the bakebook variable name. `init` rewrites it to the name the user chose.

## Module caching

`load_module` imports every bakefile.py under the fixed module name `bakefile` and stores it in `sys.modules`, so one Python process loads one bakebook. Load several with separate subprocesses.

## Python detection (two levels)

| Level          | Trigger                                | Environment                             |
| -------------- | -------------------------------------- | --------------------------------------- |
| Bakefile-level | PEP 723 inline metadata in bakefile.py | Script environment (`uv sync --script`) |
| Project-level  | no inline metadata                     | project `.venv` (`uv python find -v`)   |

`bakefile add/lock/sync` require inline metadata and inject `--script bakefile.py`; `bakefile pip` works at both levels and injects `--python <path>`. All of them forward arguments to uv unparsed, so new uv options work without changes.

## Maintaining the `locked` extra

Rationale in `docs/adr/0002-two-dependency-channels.md`. Mechanics:

- `scripts/bakefile/locked_pins.py` guard (run by `bake lint --all-tiers`) enforces: base set is a subset of locked set, every locked entry is exact `==`, pin >= floor, pin == `uv.lock` version, lock satisfies floors.
- `bake update` (`update_locked_pins` in `scripts/bakefile/locked_pins.py`): `relax_locked_pins`, then `uv lock --upgrade`, then `rewrite_locked_pins`, then `uv lock` so `uv.lock` records the exact pins instead of the relaxed floors. A crash between relax and rewrite leaves non-exact pins; the guard fails lint and rerunning `bake update` heals it.
- Hold a pin with a trailing `# hold` comment (regex `#\s*hold\b` on the rendered array, since tomlkit hides trailing comments). Release by deleting it and running `bake update`.
- bakelib's default mise tool is `pipx:bakefile[extras=locked]`. Existing bare `pipx:bakefile` installs count as satisfied and never gain the extras; one manual `mise use 'pipx:bakefile[extras=locked]'` migrates.
