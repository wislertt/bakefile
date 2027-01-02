# Tests

This directory contains the test suite for the bakefile project.

## Test Types

### Which suite a test belongs in

Pick the suite by what the test runs for real, not by the area it covers:

| Suite                | Runs for real                                                                                                                                                                                                                                                           | Time per test       | Where it runs                                  |
| -------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------- | ---------------------------------------------- |
| `tests/unit/`        | The code under test in the test process, with subprocesses mocked by default. A test may start a local tool (uv, mise, `bakefile`) on its own temp folder when that is only its setup or one step of the code it covers. No network beyond loopback                     | Well under a second | `bake test --tier unit`, every PR, full matrix |
| `tests/integration/` | Real `bake`, `bakefile` or Python processes, and local tools (uv, git) on a temp fixture or the repo's own environment                                                                                                                                                  | Under 10 seconds    | `bake test-integration`, every PR, full matrix |
| `tests/e2e/`         | A whole user workflow, or an environment built from an empty uv cache: an example project through `setup-dev` and `update` (mise tools, uv Python installs), a bare container set up with only git and mise, the built wheel's wrappers, a release downloaded from PyPI | Minutes are fine    | `bake test-e2e`, every PR, full matrix         |

- A test whose subject is what a real tool does (which environment uv builds, which keys `mise list` prints) belongs in integration. It stays in unit only when no other unit test covers a line of `src/` it runs, since only unit tests run under coverage.
- The `no_network` fixture refuses network access in the unit test process only. It cannot see a command the test starts, so a real `uv add` or `uv lock` there can still reach PyPI. Mock that command or move the test to integration, unless the coverage rule above keeps the test in unit.
- A test that needs more than about 10 seconds, or that changes machine-wide tools (brew, mise, rustup), belongs in e2e. Split it if only part of it is slow.
- A test that talks to a service we do not run (a package registry's upload endpoint) is e2e, and its assertions must show the service refused the request, so a test can never change anything there.
- All three suites run under pytest-xdist (`-n auto`, outside CI as many workers as CPUs are free, up to half of them), so each test works in its own `tmp_path` or sandbox and never in shared state.
- Moving a test to another suite never drops an assertion: the suites differ in what they run, not in how much they check.

### Integration Tests (`tests/integration/`)

**Two categories:**

1. **`tests/integration/fixtures/`** - Tests with temporary fixtures
    - Create fresh project folders per test via fixtures
    - Test CLI behavior in isolated environments
    - Example: Testing Python reinvocation with UV project

2. **`tests/integration/startup/`** - Startup trace and import budget tests
    - Run the installed `bake` and `bakefile` wrappers, or a fresh interpreter, with the startup trace on, against the repo's own environment
    - Check which process ran what, the launcher's fast path, and the modules each command loads
    - Example: `bake --help` in the repo runs in one process and never loads `loguru`
    - A budget for a hand-written cut runs with `EAGER_IMPORTS` (PEP 810 lazy imports off), so it checks on 3.15 what 3.11 to 3.14 get; `test_lazy_imports.py` checks the lazy budget itself, that a `bakefile.py` stays eager with lazy imports on and forced off, the filter's allowlist against the installed dependencies, and the `# pre-3.15-lazy` reminder; `test_lazy_imports_bootstrap.py` runs the bootstrap source with `-c` in a fresh interpreter, as the re-invocation does, and checks its exit codes

If a re-invoked script environment runs old code, uv reused a stale build of the local package: run `uv cache clean bakefile`.

### End-to-end tests (`tests/e2e/`)

Five areas, all against the wheel the release would publish: the `built_bakefile` fixture builds it from the checkout as it is once per run (version `0.0.0+checkout`, shared by every xdist worker) and installs its `bake`, `bakefile` and `bf` with `uv tool install`, outside the checkout.

- **`tests/e2e/startup/`** - The startup matrix, below
- **`tests/e2e/bakelib/`** - bakelib commands that need a real environment, below
- **`tests/e2e/examples/`** - `bake setup-dev`, `update` and `check-setup-dev` on a copy of `examples/python-package/` whose `bakefile[lib]` is the built wheel. `test_python_package.py` changes the machine's mise tools for real and runs no brew step. `test_clean_machine.py` starts from a bare Debian container (`clean_machine.Dockerfile`) with git, mise, what mise's installer needs and `libatomic1`: `mise trust` and `mise install` install the wheel's `bake` from the repo's own `.mise.toml`, which lists bakefile and `uv`, as the [installation page](/docs/site/getting-started/installation.mdx) tells a contributor. Then it runs plain `setup-dev`, `setup-dev -f`, plain `setup-dev` again through `mise exec` without the shims, `check-setup-dev`, and plain `update`, which upgrades the container's tools and runs no brew step. It turns mise's lockfiles off, since PyPI has no version of the built wheel to lock. Where Docker cannot run Linux containers, it fails on Linux CI and skips elsewhere, as on the macOS and Windows runners
- **`tests/e2e/registry/`** - `bake deploy` to test-pypi and crates.io with a rejected token, in a new project named `bake-auth-probe-<random>`. The registry refuses the upload, so nothing is published, but the package still leaves the machine: keep the git identity, absolute paths and compiled Python out of it. Each test builds the package first and stops before the upload when a file in it holds the sandbox path, the folder of the bakefile wheel, the home folder, or the git name or email (`refuse_leaks` in `tests/utils/package_leaks.py`). The tests assert the registry's own auth error and bake's "Authentication failed", which shows the token reached the tool. Without a token, bake stops before the upload with "No token", so a dropped token fails them. The test-pypi test skips when the server answers with an empty 406, which says nothing about the token. They need the network and `cargo` (the crates test skips without it), and run with `bake test-e2e` on every OS, since bake runs the tools through a PTY on POSIX and without one on Windows
- **`tests/e2e/run/`** - Commands that a real task runs, on a terminal and through pipes, below. POSIX only

#### Startup matrix

The startup tests run the built wheel's `bake`, `bakefile` and `bf` wrappers (the ones `[project.scripts]` generates, not `python -m bake.cli.bake`) against real environments with the startup trace on, and assert on exit code, output and the trace: which `bakefile.py` resolved, which interpreter ran the command, and how many subprocesses started before it. They never assert wall time; the run prints it per cell in the "startup wall time" summary instead. CI runs e2e in its own `test-e2e` job: every supported Python on Ubuntu, macOS and Windows. `test-integration` uses the same matrix.

The harness is `tests/utils/startup_e2e.py`, wired in by `tests/e2e/conftest.py`:

- `sandbox` (module scope) is a temp folder with its own uv cache and global config folder, and the built wheel's wrappers first on `PATH`. Every cell runs with them, so a cell never reads or writes your real uv cache or script environments. `sandbox.bakefile` is the `BuiltBakefile`: its `wheel`, `version` and `command("bake")`. `test_sandbox.py` checks a cell's `bake --version` reports `0.0.0+checkout` from outside the checkout.
- Build each environment kind once per module, in a module-scoped fixture on `sandbox` (for example `build_project_level(sandbox, "project")`). Under pytest-xdist each worker that runs a cell of the module builds its own copy.
- `run_cell(["bake", "hello"], cwd=project)` runs one cell and returns a `TracedRun` (`tests/utils/startup_trace.py`). `env=` adds variables for that cell only (for example `many_script_envs(sandbox)`, since the root conftest turns the warning off). A cell that changes its environment (gutted, a dependency dropped) builds its own in the `own_sandbox` fixture and passes `sandbox=own_sandbox`, never changing the shared one.
- `build_project_level` and `build_inline` build a Project-level or Bakefile-level `bakefile.py` that depends on the built wheel; `MATRIX_BAKEFILE` adds a failing task, a task to interrupt (`interrupt_cell`, POSIX only) and a nested `bake`. `gut`, `drop_package`, `script_env_of` and `venv_command` set up and read the environment states.
- `@ubuntu_only` on a cell keeps it to Ubuntu, for the full matrix; unmarked cells are the subset every OS runs. `STARTUP_E2E_FULL=1` runs the full matrix on any OS.

- Version pairs (`test_version_pairs.py`) run the built wheel against the last release both ways round. The last release is the newest `vX.Y.Z` tag reachable from `HEAD` that is on PyPI, so a release moves it with no edit; it needs tags fetched. A tag pushed before its publish finishes (PyPI answers 404) falls back to the next older one. The `last_release_wheel` fixture downloads that wheel from PyPI once per run, shared by every xdist worker, and `wheel_version()` reads its version back; `build_project_level(..., requirement=wheel)` puts it in a script environment and `build_release_wrappers` installs its `bake` and `bakefile` as the first process.

The matrix, one module per area: `test_inline.py` and `test_project_states.py` (fresh, healthy, gutted, missing a dependency, stale lock), `test_bakefile_selection.py` (`-C`, `--chdir=`, `-C=`, `--file-name`, `-g`, the global fallback), `test_no_bakefile.py`, `test_exit_codes.py` (a failing task, Ctrl+C), `test_output.py` (a crashing task's rich traceback, log output silent and with `-vv`), `test_nested.py` (a nested `bake` from a task) and `test_version_pairs.py`.

`tests/e2e/bakelib/` uses the same harness for bakelib commands that need a real environment: `test_clean.py` runs `bake clean` and `bake clean --all` in a Project-level `.venv`, which they remove while bake runs from it.

#### Commands of a task

`tests/e2e/run/` checks what needs the built wheel, a real terminal or a real signal. Each option of `run()` has its test in the integration suite.

- `test_run.py` runs one task that uses every way of running, then stops a `bake` by Ctrl-C, by SIGTERM and by a timeout.
- `test_run_stress.py` stops calls of `run()` at random moments, in each way of running, and looks for a process left, a wrong result or exit code, lost output, a hang, and a terminal or signal handler not put back. Each round is a program on a terminal of its own (`tests/utils/run_stress/`: `plan.py` draws it from its seed, `round.py` plays it, `judge.py` says what is right).

A failure starts with the seed of its round, for example `445531:step:sigterm:1`. The seed fixes what the round does, not how the machine schedules it, so repeat the round:

```bash
RUN_STRESS_SEED=445531:step:sigterm:1 RUN_STRESS_ROUNDS=20 uv run pytest tests/e2e/run/test_run_stress.py
# a long run: 30 rounds for each way and stop, from a seed of its own
RUN_STRESS_ROUNDS=30 uv run pytest tests/e2e/run/test_run_stress.py -n 2
```

A failed round is a fault in `run()` or in `judge.py`, so find out which: a retry or an `xfail` hides it. Of the four nested cases that the [run() page](/docs/site/usage/run.mdx) refuses, `plan.py` draws the worker thread only in a bake command, with the one stop that always ends clean (`_nest`), and `judge.py` excuses the commands left three programs deep (`excused_commands`). It also leaves out the worker thread in an interactive bake command on a screen that takes no output, which can hang. Nothing else is excused.

These rare failures are known. Report one that looks different, or one whose cause is unknown when you see it again:

- **Exit code -6, on Linux.** Python itself aborts when it exits while a thread still prints a traceback. It came in 1 of 300 runs, and no command was left. Look at it again when it appears outside the stress test, or when a command is left.
- **`release unlocked lock`, from Rich.** The cause is unknown. It came in 1 of 640 runs, and in none of about 500 on macOS.
- **A nested bake that hangs on Python 3.11 after a Ctrl-C while it starts.** The cause is unknown. It came once: the bake hung for over 6 minutes, until a SIGTERM, and had started no command.
- **A `run()` that hangs after an exception from a signal handler landed in an earlier one.** The exception lands in a log call and leaves the lock of `logging` held. The next `run()` that loads a window, or the first `run_script()` that prints its script, waits for that lock. Python 3.11, 3.12 and 3.14 can leave it held, 3.13 and 3.15 do not.

`test_an_exception_at_any_moment_leaves_nothing_running` in `test_run_stops.py` retries on that last hang only, up to 3 attempts, and warns each time. The cause is known, and the [run() page](/docs/site/usage/run.mdx#smaller-differences-from-subprocess-run) lists the limit. The retry can still hide a fault: a change that leaves the same lock held more often passes, with only more of these warnings. The test raises `KnownRunHangError` only when the program still holds the lock and its other checks pass. Any other failure fails at once.

A test that starts bake with `python -c "from bake.cli.bake.main import main; main()"` skips the launcher. When such a bake is blocked while it writes its summary to a full pipe, a Ctrl-C does not end it. The real `bake` ends with 130, so test that case with the real one.

```bash
bake test-e2e
uv run pytest tests/e2e/startup/test_project_level.py -v
STARTUP_E2E_FULL=1 uv run pytest tests/e2e/ -n auto
# on Python 3.15+, the same matrix with PEP 810 lazy imports forced off
PYTHON_LAZY_IMPORTS=normal STARTUP_E2E_FULL=1 uv run pytest tests/e2e/ -n auto
```

Each module's uv cache starts empty, and each run builds the wheel afresh, so its environments always hold the checkout as it is. `.agents/skills/verify-bakefile/` drives the same wheel in a clone of a downstream repo.

## Running Tests

Read `CONTRIBUTING.md` before running tests.

Plain `bake test` leaves out the unit tests marked `@pytest.mark.slow` and measures no coverage. After each pytest step, it warns about each test function whose cases together take over 0.5 seconds. Make such a test faster or mark it slow. `bake test --tier unit` runs them all, as CI does.

Marking single cases slow means rewriting a `parametrize` list, which can drop a case, and the tests still pass. Compare the test ids of `uv run pytest <path> --collect-only -q` from before and after the change.

## Topic guides

- Read `tests/_docs/managed-content.md` before adding or changing a managed-content template or its tests.
- Read `tests/_docs/stepped-commands.md` before writing or changing a test of a stepped command.
- Read `tests/_docs/try-a-space.md` before trying a Space with a real `bake` run.

## Test Utilities

The modules of `tests/utils/` whose use the name does not show:

- `fake_fnox.py` - `FakeFnox`: stands in for the `fnox` CLI with a store, a remote, the credentials that remote asks for and an error code to fail each verb with, plus the codes fnox reports for a missing entry and a lost age key, and `ERROR_FORMS`, the ways fnox prints an error
- `design_doc.py` - `design_doc_differences`: the managed files, Editable blocks and Template hooks that differ between the parts tables of the Factory design doc (`src/bakelib/factories/README.md` and the files it points to) and a set of managed files. A row or a file heading marked "(planned)" is skipped. `list_under`: the items of the list below a heading, which the check of the "Which home for which content" list compares
- `core.py` - for the tests of the core of `run()`: `Heard`, a display that notes what it is told, `sh` and `helper`, which build commands, and `running`, the processes whose arguments hold a mark
- `deploy_events.py` - `older_format`: a deploy event's JSON without its `unit`, the format bake no longer reads
- `markdown.py` - `section`: the text of one `## ` section of a Markdown file
- `interrupt.py` - `SecondCtrlC`: sends a second Ctrl-C at a chosen point after the first, so a test of a signal race needs no timing. `STOP_QUICKLY`: the first lines of a test's own script, which shorten the seconds `run()` waits before each further signal, as the `quick_stops` fixture does in the test process
- `misc.py` - the `mock_ctx` fixture (a dry-run context), the `flaky_on_macos_ci` and `flaky_on_windows_ci` marks, `retry_on` (retries on one exception class, with a warning each time), and `xfail_on_local_failure`
- `names.py` - `canonical_name`: a distribution name normalised as PEP 503 says
- `quick_cases.py` - `mark_slow_except`: mark every case slow but the ones named quick. It fails when a quick name matches no case
- `runs.py` - `Run` and `record_runs`: patch `Context.run` to record each command with its `cwd`, which a dry run does not print; the `runs` fixture in `tests/unit/bakelib/spaces/conftest.py` wraps it for the Project folder tests
- `real_home.py` - The guards that keep a test off the real fnox, age and keychain files, which the unit and integration `conftest.py` load: `isolate_home`, `no_fnox_in_the_checkout`, `isolate_keyring_backend`
- `package_leaks.py` - `refuse_leaks`: fail the test when a file in a built package holds one of the `private_values` (sandbox path, wheel folder, home folder, git name, git email). The message names the file and the kind, never the value. A git name or email that is not set is not searched for
- `post_update.py` - `PostUpdateProcess`, which stands in for the second bake process of `bake update` (see `tests/_docs/stepped-commands.md`)
- `bakefiles/run_summary.py` - The `bakefile.py` the run summary tests copy into a temp project and run through `run_cli`
- `text_encoding.py` - `calls_without_encoding`: the lines of a Python source that read or write text with no `encoding=`, which `tests/unit/test_text_encoding.py` runs over `src/`. `refuse_default_encoding_for_non_ascii`, on for every suite: `Path.read_text()` or `write_text()` with no `encoding=` fails a test when the text is not ASCII, since it would fail on Windows before Python 3.15. It sees calls in the test process only
- `sync.py` - `in_project`, `files_of` and `sync_error`: run a managed-content sync in a temp project, and read the error of one that must fail and change no file (only `bake.lock` with `records_edits=True`)
- `uv.py` - `synced` and `failed`: the result of a `uv sync` that names a script environment's Python, and of a uv command that fails, for a mocked `run_uv`
- `startup_trace.py` - `run_traced`, `TracedRun` and `installed_command`: run an installed command with the startup trace on and read the trace
- `startup_e2e.py` - The end-to-end startup harness: `sandbox`, `own_sandbox`, `run_cell`, `interrupt_cell`, the builders and environment-state helpers, `ubuntu_only`, the built wheel (`built_bakefile`, `build_bakefile`), the version pair helpers (`release_versions`, `last_release_wheel`, `wheel_version`, `build_release_wrappers`) and the wall time summary
- `session.py` - `Session`: a program on a terminal of its own, started as a shell starts it, with its output, exit code and terminal settings. `processes` and `left_running` find what it left
- `shipped_workflows.py` - `shipped_workflows`: every workflow snapshot and this repo's own workflows, parsed, for tests that check a rule across all of them. `top_level_split` and `unwrap` take an `if:` condition apart
- `stepped.py` - What the stepped command tests share: the test Spaces (`SteppedSpace` with echo-only lint, setup-dev and update steps, `MarkerSpace` with `MarkerFirst`, `MarkerAfterStack` and the `BOTH_ORDERS` parametrisation for both base orders, `ManagedSpace` and `ManagedPythonSpace` (managed content on), `PlatformSpace`, `ConfiguredDvcSpace`), the readers of what a run printed (`commands_ran`, `step_rows`, `padded_step_rows`, `plain_text`), and `failing`, `invoke`, `standalone_bakefile` and `NoLive`

## Shared Fixtures

The fixtures are in the `conftest.py` files and the `tests/utils/` modules they load; a comment there gives the reason for most autouse ones. Listed here is what a test must know that the code does not say:

- `default_sigint` - Give SIGINT its default handler for the test. A shell starts a background job with SIGINT ignored, and children inherit that, so a test that sends or simulates Ctrl+C uses it
- `disable_script_env_cleanup` (autouse, `tests/utils/fixtures.py`) - Turn off the removal of orphaned script environments in the test process, which would act on the real uv cache. A test of it takes `claim_script_env` and `remove_orphaned_script_envs` at import. It does not reach a command the test starts
- `isolate_home` (autouse, unit and integration `conftest.py`) - A new empty `HOME` per test, with the `FNOX_*` and `BWS_*` variables unset. The uv, mise, Rust and Cargo folders stay the real ones. A test that sets a key or cache path itself still points it at `tmp_path`
- `no_fnox_in_the_checkout` (autouse, unit and integration `conftest.py`) - Refuse bake's fnox runner in this checkout. It does not see a command the test starts
- `scratch_machine` (`tests/unit/bakelib/conftest.py`) - A bootstrapped `fnox.local.toml` in `tmp_path`
- `new_folder` (`tests/utils/fixtures.py`) - Make a new empty folder with a given name. An autouse fixture uses it in place of `tmp_path_factory.mktemp`, which lists every earlier folder on each call, and asks for `tmp_path` only when it needs one
- `pin_platform` (autouse, `tests/unit/conftest.py`) - Set `bake_settings.platform` to `"macos"`. A test of another platform patches `bake_settings.platform` itself
- `quick_stops` (`tests/unit/bake/ui/run/conftest.py`) - Shorten the seconds `run()` waits before each further signal to a command it stops. Use it in a test that waits for the SIGTERM or the SIGKILL, unless the test checks the real seconds
- `real_ctx`, `log_console`, `terminal` (`tests/unit/conftest.py`), `platform_space` (`tests/unit/bakelib/spaces/base/conftest.py`) - For the stepped command tests: a context that is not dry, a console that is neither interactive nor in GitHub Actions (the log shape, which `real_ctx` and `terminal` build on), an interactive terminal captured in a buffer with no live redraw, and a fresh `PlatformSpace`
    - `context(chdir=...)`, which `real_ctx` and `mock_ctx` use, does not move the process: `ctx.run` and relative paths still start from the current folder. A test that runs git in a repo, or a Migration's `apply`, in `tmp_path` also calls `monkeypatch.chdir`
    - `log_console` sets `bake_settings.github_actions` to False, so a fixture that sets it to True takes `log_console` as a parameter, which makes `log_console` run first
- `no_real_platform_tools` (autouse in unit and integration tests, `tests/utils/machine_guard.py`) - Outside a dry run, refuse `setup_mise`, `install_mise_tools` and any `ctx.run` of a command that changes the machine or the project's dependencies (`brew`, `rustup`, `mise upgrade`, `mise trust`, `uv sync`, `bake ... post-update` and the rest of its list), and fail the test at teardown if one was reached. Never weaken it: give the test Space its own steps, or use `mock_ctx`
    - It sees `ctx.run` in the test process only, not a `bake` the test starts or a direct `subprocess` call
    - `--include` on a stepped command adds a step to the selected tiers, unless `no_tiers=True` starts from none. To run one step, call `space._get_setup_dev_steps()["clean"].run()`
    - An integration test whose subject is such a command overrides the `allowed_machine_commands` fixture in its own file, as `test_release_age.py` does. The guard still refuses the command unless the command's folder and mise's data, cache, config and state folders are in `tmp_path`
- `UV_EXCLUDE_NEWER`, the last whole hour that is at least 1 hour ago (set in `pytest_configure`, `tests/conftest.py`) - uv skips files uploaded after it, so a dependency mid-release with wheels for only some platforms does not fail the suite. The cutoff applies per file, so one that falls between the uploads of a release makes uv lock that release without its later wheels and then fail with "no binary distribution". A moving "1 hour" crosses those uploads during a run; a whole hour does so only when a release was uploaded across it, and then every run fails until the next whole hour. `UV_NO_BUILD_PACKAGE=zerv-version` stops uv building zerv from an sdist whose wheel is still too new. Set before any fixture runs, so module and session scoped builds get it too. With it set, any uv command run in the repo rewrites the repo's `uv.lock`, so `pytest_sessionfinish` fails the run if `uv.lock` changed: run uv in a temp project, or keep a test Space's lint and setup-dev to the steps it checks

## Guidelines

### Writing New Tests

1. **Use integration tests sparingly** - Only when real subprocess behavior is essential; see "Which suite a test belongs in"
2. **Mock subprocess calls** - In unit tests, use `unittest.mock.patch` or fixture-based mocks. A fake of a wrapped tool returns what the real tool prints and raises (coloured or empty output, the exception the wrapper raises, the escaping its shell keeps), and one integration test runs the real tool on the same case
3. **Use descriptive test names** - `test_<what>_<expected_outcome>` format
4. **Build expected paths from `Path`** - `f"Kept {Path('.github/a.yml')}"`, not a `/` literal: Windows prints `\`, and only CI runs Windows
5. **Let a program that waits for a signal sleep in short slices** - `while True: time.sleep(0.1)`, not `time.sleep(60)`: Python can miss a signal that comes just before the sleep until that sleep ends

### Test Organization

- Place tests in `tests/unit/` mirroring the `src/` structure
- Place integration tests in `tests/integration/fixtures/` or `tests/integration/startup/`, and workflows on `@examples/` in `tests/e2e/examples/`
- Use shared fixtures from `tests/conftest.py` when available
- For a real git test with a local bare `origin`, start from `make_remote`, `clone` and `isolate_git_config` in `tests/integration/fixtures/bakelib/test_data_branch.py`
- Add new utilities to `tests/utils/` when they're needed by both unit and integration tests

## Coverage Goals

- Unit tests cover every line of `src/`. Only they run under coverage, and `bake test --tier unit` writes the report to `htmlcov/` and `coverage.xml`, the file Codecov and Sonar read.
- Integration and e2e tests cover critical user workflows, without coverage.
