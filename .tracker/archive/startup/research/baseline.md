# Startup baseline and before/after report

The first part is the before/after report (ticket 13), measured after tickets 01 to 12. The second part, from "Baseline (before any optimisation)" on, is ticket 03's original baseline, kept as it was.

## Before and after (ticket 13)

Measured 2026-12-06 with `bake bench-startup` on an Apple M1 Pro (8 cores), macOS 27.2.1, Python 3.15.2, uv 0.13.13, `VIRTUAL_ENV` unset. Two interleaved runs, every scenario, one warm-up round each:

| Run | Before build                                                               | After build                         | Rounds | Load average (1 min) during the run |
| --- | -------------------------------------------------------------------------- | ----------------------------------- | -----: | ----------------------------------- |
| A   | `ref:1fd56cb6`: the commit before any code ticket, the same code as 0.0.96 | `checkout`: `startup` at `d1a782ef` |     20 | 2.3 to 6.6 (sampled every 30s)      |
| B   | `ref:b9c7190e`: tickets 01 to 07 (trace and prefactor, no startup cut yet) | `checkout`: `startup` at `d1a782ef` |     15 | 3.2 to 5.1                          |

Run A is the headline: before is the code users have today. That build predates the trace, so it shows only a total. Run B gives the per-phase before, since `b9c7190e` writes the trace but behaves as before (ticket 01's marker fix and ticket 07's move change no timing). Other worktrees were idle or lightly busy: quieter than the baseline (load 6 to 9), still not a quiet machine, so p10 to p90 spans 200 to 900ms. Medians of the phases do not add up exactly to the median total.

Reproduce:

```bash
unset VIRTUAL_ENV
bake bench-startup -a ref:1fd56cb6 -b checkout -s all -n 20 --importtime /tmp/bench13-it
bake bench-startup -a ref:b9c7190e -b checkout -s all -n 15
```

The `repo-help` scenario's re-invoked process is always the repository's own `.venv`, which runs whatever code the main checkout has (here the pre-startup code, 701 modules in both builds). That row measures the launcher only.

### Totals, run A (median, p10, p90 in ms)

| Scenario                        | Before: median (p10 to p90) | After: median (p10 to p90) | Gain      |
| ------------------------------- | --------------------------: | -------------------------: | --------- |
| inline (`bake hello`, PEP 723)  |          1191 (812 to 1760) |           564 (415 to 863) | 627 (53%) |
| project-level (`bake hello`)    |          1491 (820 to 1815) |           765 (486 to 877) | 726 (49%) |
| Global (`bake -g hello`)        |         1755 (1083 to 1991) |          866 (709 to 1101) | 889 (51%) |
| `bake --help`, bakelib fixture  |         1983 (1414 to 2206) |         1103 (657 to 1274) | 880 (44%) |
| bakelib `bakefile.py` (`hello`) |         1725 (1487 to 2085) |         1000 (515 to 1155) | 725 (42%) |
| `bake --help` in this repo      |         2186 (1760 to 2654) |         1319 (953 to 1574) | 867 (40%) |
| `bakefile export`               |         1622 (1415 to 1800) |           768 (569 to 889) | 854 (53%) |
| `bakefile env NAME`             |          1391 (968 to 1736) |           705 (416 to 824) | 686 (49%) |
| `bakefile which`                |          1500 (931 to 1798) |        1492 (1110 to 1760) | 8 (1%)    |
| `bakefile find-python`          |            712 (534 to 798) |           708 (527 to 809) | 4 (1%)    |
| `bakefile run this`             |          1016 (947 to 1088) |         1010 (850 to 1142) | 6 (1%)    |
| `bakefile lint -b`              |         1393 (1271 to 1524) |        1317 (1190 to 1467) | 76 (5%)   |
| `bakefile sync` (inline)        |           993 (870 to 1147) |          916 (779 to 1089) | 77 (8%)   |
| `bakefile lock` (inline)        |           899 (714 to 1000) |           905 (651 to 981) | -6 (-1%)  |
| `bakefile pip list` (inline)    |          1017 (635 to 1107) |         1067 (601 to 1146) | -50 (-5%) |
| `bakefile venv` (inline)        |            821 (670 to 929) |           756 (647 to 870) | 65 (8%)   |
| `bakefile init`                 |            736 (392 to 937) |           668 (400 to 757) | 68 (9%)   |
| `bakefile add-inline`           |            728 (502 to 796) |           667 (423 to 750) | 61 (8%)   |

Every `bake` run and the two `bakefile` commands that re-invoke (`export`, `env`) are 40 to 53% faster: 0.6 to 0.9s per run. The `bakefile` commands that run in one process gain about 0.1 to 0.2s in their import phase (run B below), which run A's totals do not resolve from noise; run B's totals show 7 to 20% for the same commands (for example `init` 931 to 743, `add-inline` 1049 to 854, `pip list` 1322 to 1115, `find-python` 863 to 733). Deterministic, from `-X importtime`: those commands load 497 to 503 modules, down from 563.

### Per phase, `bake` scenarios, run B (median ms, before to after)

Phases grouped as in the baseline. "First process" is Python start plus `import bake`, typer parsing and resolution before; after, Python start plus the stdlib launcher (`start`, `first launcher`, `first launcher fast`, `first resolved`). "Re-invoked Python + `import bake`" is `first reinvoke` plus `reinvoked main` and `reinvoked resolved`. "Command + exit" adds `command_end` where the after build writes it.

| Scenario                        | Total        | First process | uv find + probe | Re-invoked Python + `import bake` | Load `bakefile.py` | Command + exit |
| ------------------------------- | ------------ | ------------- | --------------- | --------------------------------- | ------------------ | -------------- |
| inline (`bake hello`, PEP 723)  | 1241 to 591  | 472 to 93     | 63 to 46        | 505 to 385                        | 13 to 7            | 91 to 58       |
| project-level (`bake hello`)    | 1788 to 822  | 672 to 120    | 38 to 21        | 920 to 561                        | 29 to 13           | 117 to 85      |
| Global (`bake -g hello`)        | 2296 to 1061 | 793 to 116    | 130 to 57       | 1149 to 752                       | 32 to 28           | 128 to 108     |
| `bake --help`, bakelib fixture  | 2149 to 1174 | 627 to 130    | 25 to 23        | 882 to 572                        | 369 to 248         | 228 to 205     |
| bakelib `bakefile.py` (`hello`) | 2032 to 1074 | 600 to 123    | 42 to 23        | 842 to 578                        | 389 to 245         | 125 to 100     |
| `bake --help` in this repo      | 2178 to 1478 | 668 to 116    | 43 to 21        | 819 to 637                        | 375 to 373         | 282 to 278     |

- **First process** (ticket 08): 470 to 790ms to 93 to 130ms, of which about 40ms is importing the launcher itself (stdlib; `logging` is 13ms of it) and the rest Python start. The first process now loads 122 modules, all stdlib, down from 524.
- **Re-invoked `import bake`** (ticket 11): 120 to 400ms less. It loads 478 modules, down from 526 (loguru and `rich.traceback` with pygments gone).
- **Loading a bakelib `bakefile.py`** (ticket 10): 369 to 389ms to 245 to 248ms; the re-invoked process loads 573 modules, down from 729 (`bake hello`).
- **`uv python find` and probe**: unchanged work; the lower numbers are load.
- **`bake --help` in this repo**: only the first process changes (the re-invoked process is the repository's `.venv`, see above).

### Per phase, `bakefile` commands, run B (median ms, before to after)

The import phase is Python start plus `import bake` before (`start`); after, the launcher plus `import bake` (`start`, `first launcher`, `first launcher fast`).

| Command                      | Total        | Import phase | What else                                                                             |
| ---------------------------- | ------------ | ------------ | ------------------------------------------------------------------------------------- |
| `bakefile export`            | 1741 to 827  | 706 to 115   | re-invokes: re-invoked Python + `import bake` 896 to 560, load and export 152 to 137  |
| `bakefile env NAME`          | 1978 to 861  | 783 to 111   | re-invokes: re-invoked Python + `import bake` 939 to 582, load and command 149 to 146 |
| `bakefile which`             | 1940 to 1796 | 720 to 619   | the `<target> -m bake.cli.bake --version` probe 916 to 867 (a full `bake` process)    |
| `bakefile find-python`       | 863 to 733   | 696 to 544   | `uv python find` 118 to 50                                                            |
| `bakefile run this`          | 1118 to 1033 | 724 to 621   | uv find and the target Python 340 to 266                                              |
| `bakefile lint -b`           | 1443 to 1340 | 728 to 579   | before ruff 331 to 344, ruff and ty 364 to 323                                        |
| `bakefile sync` (inline)     | 1102 to 1025 | 795 to 692   | `uv sync --script` 296 to 191                                                         |
| `bakefile lock` (inline)     | 1112 to 1005 | 776 to 621   | `uv lock --script` 300 to 217                                                         |
| `bakefile pip list` (inline) | 1322 to 1115 | 788 to 593   | probe and `uv pip list` 370 to 285                                                    |
| `bakefile venv` (inline)     | 940 to 835   | 693 to 562   | probe and symlink 139 to 78                                                           |
| `bakefile init`              | 931 to 743   | 820 to 581   | writing the file 92 to 33 (the sample bakefile is now imported only here)             |
| `bakefile add-inline`        | 1049 to 854  | 858 to 634   | writing the header 164 to 131                                                         |

The import phase drops 100 to 240ms (tickets 11 and 12). The commands that do not re-invoke still spend 40 to 60% of the run importing `bake`.

### Largest remaining costs (after build)

From the trace (run A) and one `-X importtime` round per process (run A's `--importtime`; single rounds, so read as shares):

1. **The re-invoked process's Python start and `import bake`**: 335 to 529ms (`first reinvoke`), 55 to 62% of a `bake hello` run. `import bake` itself is 400 to 520ms under `-X importtime` (which inflates it), made of:
    - **pydantic_settings: 98ms of 399 in the project run (25%), 47 to 119ms across scenarios (20 to 26% of `import bake`, about 13% of a `bake hello` total)**. Of it, `asyncio` (imported at the top of `pydantic_settings.main`) 36 to 41ms and `pydantic_settings.sources` 48 to 54ms (the AWS provider alone 17ms). Over 21 isolated `python -X importtime -c "import bake"` runs in the after build's venv: median 92ms (min 58, max 194) of a median 469ms `import bake`, 22%. Wall time, interleaved, 30 and 40 rounds of `import pydantic, typer, rich.console, rich.text` with and without `import pydantic_settings`: 91 and 106ms more (load 2.4 to 8). That is about twice ADR 0019's 40 to 50ms warm, partly load; kept per [ADR 0019](../../../../docs/adr/0019-bakebook-stays-on-basesettings.md).
    - typer 46 to 59ms; pydantic 21 to 30ms plus pydantic_core 12 to 16ms.
    - **`bake.__version__`**: `bake/__init__.py` calls `importlib.metadata.version("bakefile")` at import, which parses the dist metadata and loads `email` (`importlib.metadata._adapters` 20 to 48ms). Not needed unless something reads the version.
2. **`bakefile which`'s version probe**: `<target> -m bake.cli.bake --version` is a full `bake` process, 742ms (462 to 872), 50% of the run.
3. **`import bake` for the `bakefile` commands that run in one process**: 407 to 473ms (`first launcher fast`), 40 to 60% of `init`, `add-inline`, `find-python`, `venv`. pydantic_settings is 47 to 62ms of it (26%).
4. **bakelib when `bakefile.py` uses it**: loading `bakefile.py` 234 to 262ms; `bakelib` cumulative 169 to 174ms, now spread with no large third-party import left: `bakelib.spaces.base` 34ms (`_git_hooks` and `_managed_content` 28 to 30ms of it), `bakelib.spaces.github_actions` 15 to 24ms (`zerv_flow` 19ms), `bakelib.managed_content` 18 to 23ms, `bakelib.bakebooks.meta` 16ms, `bakelib.spaces.misc` 14ms, `bakelib.bakebooks.secret` 13ms.
5. **Rendering `--help`**: `typer.rich_utils` 75ms (141ms in this repo), of it `rich.markdown` 61 to 118ms, loaded by typer after `command_start`; plus 224 to 240ms for the command phase. Typer's own.
6. **The first process**: 66 to 91ms (`start`), Python start plus about 40ms of launcher imports (`logging` 13ms, `subprocess`, `dataclasses`). The trace's launcher work after that is about 20ms plus `uv python find` (17 to 24ms) and, for script envs, the probe (24 to 29ms).

### Proposed targets (proposals, not gated in CI)

Medians for `bake bench-startup` on this machine at a load average of about 3 to 6, 20 rounds. A proposal stays a proposal until a follow-up adopts it; the "keep" column is the current after median plus about 10%, a level a change should not cross without a reason.

| Scenario                                                                             | After (run A) |  Keep below | Proposed target | What would get there                                                                                           |
| ------------------------------------------------------------------------------------ | ------------: | ----------: | --------------: | -------------------------------------------------------------------------------------------------------------- |
| inline, project-level `bake hello`                                                   |      564, 765 |    620, 840 |        500, 650 | lazy `bake.__version__` (20 to 48ms), stdlib-light launcher (no `logging`, about 10ms)                         |
| Global `bake -g hello`                                                               |           866 |         950 |             750 | the same                                                                                                       |
| bakelib `bake hello`                                                                 |          1000 |        1100 |             850 | trim `bakelib.spaces.base`, `github_actions.zerv_flow` and `managed_content` at load                           |
| `bake --help`, bakelib fixture                                                       |          1103 |        1200 |             950 | the same; help rendering stays typer's                                                                         |
| `bake --help` in this repo                                                           |          1319 |        1450 |               - | depends on the repo's own `bakefile.py` and `.venv`; track only                                                |
| `bakefile export`, `bakefile env NAME`                                               |      768, 705 |    850, 780 |        650, 600 | as `bake hello`                                                                                                |
| `bakefile which`                                                                     |          1492 |        1650 |             800 | a stdlib `importlib.metadata` version probe (see ticket 12's tradeoff)                                         |
| `bakefile` in one process (`init`, `add-inline`, `find-python`)                      |    667 to 708 |  740 to 780 |      550 to 600 | lazy `bake.__version__`; going further needs pydantic_settings off the `bakefile` path, which reopens ADR 0018 |
| `bakefile` in one process that run uv (`venv`, `sync`, `lock`, `pip`, `run`, `lint`) |   756 to 1317 | after + 10% |      after - 50 | the same; the rest is uv, ruff and ty                                                                          |

## Baseline (before any optimisation)

Measured 2026-12-06 with `bake bench-startup` (ticket 03) on an Apple M1 Pro, macOS, Python 3.15, uv 0.13.13. Builds: `release` (bakefile 0.0.96 from PyPI) and `checkout` (the `startup` branch after tickets 01 and 02). 10 timed rounds per scenario, interleaved, after one warm-up round. The machine was busy (load average 6 to 9, other worktrees running test suites), so totals are high and p90 is wide: read the numbers as shares, not targets. The release build has no trace, so only its total shows; its totals match the checkout's within noise, as expected before any cut.

Reproduce:

```bash
bake bench-startup -s all -n 10 --importtime /tmp/bench-importtime
bake bench-startup --cache-poc -s project -s bakelib -n 20
```

### Reading the phases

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

### `bake` scenarios (checkout, median ms)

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

### `bakefile` commands (checkout, median ms)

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

### What `import bake` and bakelib cost (`-X importtime`, cumulative, checkout)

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

### Target-Python cache PoC

`.tracker/startup/poc/launcher.py` now reads `POC_CACHE`: a JSON file with the target Python and the mtimes of `bakefile.py`, `uv.lock` and the target's `pyvenv.cfg`. When every mtime matches, it uses the cached path and skips `uv python find`. Checked by running it with no `uv` on `PATH`: it still ran the command. `bake bench-startup --cache-poc` interleaves the checkout's `bake`, the PoC launcher, and the PoC launcher with the cache (20 rounds, median ms):

| Scenario      | `bake` (checkout) | PoC launcher | PoC launcher + cache |
| ------------- | ----------------: | -----------: | -------------------: |
| project-level |              1170 |          574 |                  609 |
| bakelib       |              1308 |          765 |                  710 |

What it would save: the `uv python find` call, 16 to 23ms by the trace (`first uv`) in a project; for an inline or Global `bakefile.py` also the probe, about 40 to 60ms more. In the PoC runs the difference (minus 35 to plus 55ms) is inside run-to-run noise. The launcher's own saving (about 0.5s here) is 20 times larger.

Recommendation: do not build the cache now. It saves 20ms per project run, against a stale-path risk (a venv recreated in place, a `uv python pin` change, a moved interpreter) that the mtime key does not fully cover. Revisit after tickets 08 to 12 if a script-env run (uv find plus probe, about 60ms) is then a large share of what is left.

### For tickets 10 to 12

- Ticket 08 (launcher) removes the `start` phase's import from every `bake` run that re-invokes: 420 to 840ms here, the largest single cut.
- Ticket 10 (bakelib): keyring, pathspec, filelock, tenacity, zerv into the functions that use them, about 80 to 90ms per bakelib run.
- Ticket 11 (`bake` deferrals): loguru (38ms), `rich.traceback` (23ms), and `rich.markdown` on `--help` paths only (68 to 145ms). `pydantic_settings` with `asyncio` stays (ADR 0019).
- Ticket 12 (`bakefile` commands): every command that does not re-invoke spends most of its time importing `bake`; `which` also starts a second full `bakefile` process.
