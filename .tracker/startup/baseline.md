# Startup baseline (before any optimisation)

Measured 2026-12-06 with `bake bench-startup` (ticket 03) on an Apple M1 Pro, macOS, Python 3.15, uv 0.13.13. Builds: `release` (bakefile 0.0.96 from PyPI) and `checkout` (the `startup` branch after tickets 01 and 02). 10 timed rounds per scenario, interleaved, after one warm-up round. The machine was busy (load average 6 to 9, other worktrees running test suites), so totals are high and p90 is wide: read the numbers as shares, not targets. The release build has no trace, so only its total shows; its totals match the checkout's within noise, as expected before any cut.

Reproduce:

```bash
bake bench-startup -s all -n 10 --importtime /tmp/bench-importtime
bake bench-startup --cache-poc -s project -s bakelib -n 20
```

## Reading the phases

A phase is named after the trace event that opens it and lasts until the next event, from any process of the run:

| Phase                                     | What the time is                                                                  |
| ----------------------------------------- | --------------------------------------------------------------------------------- |
| `start`                                   | First Python starts and imports `bake` (all of it: `bake/__init__.py`)            |
| `first main`, `first resolved`            | Option parsing through typer, `bakefile.py` resolution                            |
| `first uv`                                | `uv python find` (the call's own time)                                            |
| `first probe`                             | The `_can_find_package` probe on a script env (inline and Global only)            |
| `first reinvoke`                          | Re-invoked Python starts and imports `bake` again, up to its `main()`             |
| `reinvoked handover in_process`           | Loading `bakefile.py` (bakelib imports land here) and building the Typer app      |
| `reinvoked command_start`                 | The command itself, then exit (for `--help`, rendering the help)                  |
| `first command_start` (bakefile commands) | A `bakefile` command running in the first process, including any uv call it makes |

## `bake` scenarios (checkout, median ms)

| Scenario                        | Total | First process: Python + `import bake` | Resolve + uv + probe | Child: Python + `import bake` | Load `bakefile.py` | Command + exit |
| ------------------------------- | ----: | ------------------------------------: | -------------------: | ----------------------------: | -----------------: | -------------: |
| inline (`bake hello`, PEP 723)  |  1210 |                                   502 |                   69 |                           508 |                 10 |             91 |
| project-level (`bake hello`)    |  1066 |                                   422 |                   29 |                           481 |                 10 |             89 |
| Global (`bake -g hello`)        |  2822 |                                   753 |                  110 |                          1419 |                 19 |            103 |
| `bake --help`, bakelib fixture  |  2805 |                                   837 |                   54 |                          1293 |                488 |            211 |
| bakelib `bakefile.py` (`hello`) |  1899 |                                   727 |                   36 |                           511 |                378 |            109 |
| `bake --help` in this repo      |  2008 |                                   456 |                   34 |                           883 |                355 |            122 |

The Global and `--help` rows ran during the heaviest load; their first and child imports are the same work as in the project row.

Top costs per scenario:

- **Every `bake` scenario**: `bake` is imported twice, once per process, 420 to 840ms each, together 75 to 90% of a run without bakelib. The first import is wasted work (ticket 08's launcher). `uv python find` is only 18 to 36ms.
- **inline and Global**: the same two imports, plus the `_can_find_package` probe (38 to 57ms, one more Python start).
- **bakelib `bakefile.py`**: loading it costs 355 to 488ms, almost all of it bakelib's own imports (below).
- **`bake --help`**: also `rich.markdown` and `markdown_it` (68 to 145ms), loaded only to render help, and 120 to 210ms of rendering.
- **This repo's `bakefile.py`**: its own `scripts.demo` (77ms) and `scripts.locked_pins` (20ms, tomlkit 18ms) on top of bakelib. Up to the repo, not bake.

## `bakefile` commands (checkout, median ms)

| Command                      | Total | Python + `import bake` | Rest                                                                           |
| ---------------------------- | ----: | ---------------------: | ------------------------------------------------------------------------------ |
| `bakefile init`              |   536 |                    468 | 47 writing the file                                                            |
| `bakefile find-python`       |   575 |                    488 | 66 uv                                                                          |
| `bakefile lock` (inline)     |   631 |                    393 | 229 `uv lock --script`                                                         |
| `bakefile pip list` (inline) |   758 |                    453 | 20 uv find, 278 probe and `uv pip list`                                        |
| `bakefile add-inline`        |   760 |                    564 | 128 writing the header                                                         |
| `bakefile venv` (inline)     |   765 |                    588 | 34 uv find, 87 probe and symlink                                               |
| `bakefile sync` (inline)     |   840 |                    597 | 229 `uv sync --script`                                                         |
| `bakefile run this`          |   873 |                    544 | 293 uv find and the target Python                                              |
| `bakefile export`            |  1218 |                    467 | re-invokes: child 562, load and export 101                                     |
| `bakefile which`             |  1374 |                    584 | starts a second `bakefile` process (its own import and uv find), about 700     |
| `bakefile lint -b`           |  1685 |                    900 | 359 before ruff, 396 ruff and ty                                               |
| `bakefile env NAME`          |  3315 |                   1365 | re-invokes: child 1459, load 130 (ran under heavy load; same work as `export`) |

Top cost for every `bakefile` command: importing all of `bake` before a small job, 55 to 90% of the run for the commands that do not re-invoke (`init`, `find-python`, `add-inline`, `venv`, `lock`, `sync`, `pip`, `run`). `export` and `env` pay it twice. Ticket 12's cuts start here.

## What `import bake` and bakelib cost (`-X importtime`, cumulative, checkout)

First process of `bake hello` (project-level), `bake.cli` 458ms in all:

| Module              |  ms | Notes                                          |
| ------------------- | --: | ---------------------------------------------- |
| `pydantic_settings` | 106 | includes `asyncio` (50ms), imported at its top |
| `typer`             |  88 |                                                |
| `loguru`            |  38 | candidate for deferral (ticket 11)             |
| `rich.traceback`    |  23 | candidate for deferral (ticket 11)             |

Child loading a bakelib `bakefile.py` (bakelib fixture, `bake hello`), `bakelib` 203ms in all:

| Module                                    |     ms | Needed at load?                |
| ----------------------------------------- | -----: | ------------------------------ |
| `bakelib.spaces.base`                     |     59 | yes (the Space classes)        |
| `bakelib.bakebooks.secret`, of it keyring | 50, 24 | no, only when a secret is read |
| `bakelib.bakebooks.misc`, of it pathspec  | 25, 19 | no, only `clean`               |
| `filelock`                                |     24 | no, only machine-locked steps  |
| `tenacity`                                |     16 | no, only retried steps         |
| `bakelib.spaces.git_hooks`                |     15 | partly                         |
| `zerv`                                    |      3 | no                             |

keyring, pathspec, filelock and tenacity together are about 80ms here (about 90ms under `--help`), the cut for ticket 10. The repo's `bakefile.py` run showed the same set (keyring 20, pathspec 20, filelock 23, tenacity 17).

## Target-Python cache PoC

`.tracker/startup/poc/launcher.py` now reads `POC_CACHE`: a JSON file with the target Python and the mtimes of `bakefile.py`, `uv.lock` and the target's `pyvenv.cfg`. When every mtime matches, it uses the cached path and skips `uv python find`. Checked by running it with no `uv` on `PATH`: it still ran the command. `bake bench-startup --cache-poc` interleaves the checkout's `bake`, the PoC launcher, and the PoC launcher with the cache (20 rounds, median ms):

| Scenario      | `bake` (checkout) | PoC launcher | PoC launcher + cache |
| ------------- | ----------------: | -----------: | -------------------: |
| project-level |              1170 |          574 |                  609 |
| bakelib       |              1308 |          765 |                  710 |

What it would save: the `uv python find` call, 16 to 23ms by the trace (`first uv`) in a project; for an inline or Global `bakefile.py` also the probe, about 40 to 60ms more. In the PoC runs the difference (minus 35 to plus 55ms) is inside run-to-run noise. The launcher's own saving (about 0.5s here) is 20 times larger.

Recommendation: do not build the cache now. It saves 20ms per project run, against a stale-path risk (a venv recreated in place, a `uv python pin` change, a moved interpreter) that the mtime key does not fully cover. Revisit after tickets 08 to 12 if a script-env run (uv find plus probe, about 60ms) is then a large share of what is left.

## For tickets 10 to 12

- Ticket 08 (launcher) removes the `start` phase's import from every `bake` run that re-invokes: 420 to 840ms here, the largest single cut.
- Ticket 10 (bakelib): keyring, pathspec, filelock, tenacity, zerv into the functions that use them, about 80 to 90ms per bakelib run.
- Ticket 11 (`bake` deferrals): loguru (38ms), `rich.traceback` (23ms), and `rich.markdown` on `--help` paths only (68 to 145ms). `pydantic_settings` with `asyncio` stays (ADR 0019).
- Ticket 12 (`bakefile` commands): every command that does not re-invoke spends most of its time importing `bake`; `which` also starts a second full `bakefile` process.
