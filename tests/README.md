# Tests

This directory contains the test suite for the bakefile project.

## Directory Structure

```
tests/
├── unit/              # Fast unit tests
│   ├── _bake_launcher/  # Launcher tests (mocked, no subprocess)
│   ├── bake/         # Bake-specific tests
│   │   ├── bakebook/
│   │   ├── cli/
│   │   ├── manage/
│   │   ├── steps/
│   │   └── ui/
│   └── bakelib/      # Bakelib tests
│       ├── bakebooks/
│       ├── managed_content/
│       ├── spaces/
│       └── utils/
├── integration/      # Slow integration tests
│   ├── examples/     # Tests against @examples/
│   ├── fixtures/     # Tests using temp fixture folders
│   └── startup/      # Startup trace and import budget tests (installed wrappers, fresh interpreters)
├── e2e/              # Slow end-to-end startup tests (real wrappers, real environments)
│   └── startup/
├── utils/            # Shared test utilities
└── conftest.py       # Shared fixtures
```

## Test Types

### Unit Tests (`tests/unit/`)

**Characteristics:**

- Use mocks to avoid subprocess calls
- Test logic in isolation
- No external dependencies

**When to write unit tests:**

- Testing individual functions or methods
- Testing class behavior in isolation
- Testing business logic without external dependencies
- Default choice for new tests

**Examples:**

```python
# Unit test with mocked subprocess
def test_reinvoke_with_detected_python(subprocess_mock, monkeypatch):
    # Mock subprocess.run to prevent real execution
    monkeypatch.setattr("subprocess.run", fake_run)
    _reinvoke_with_detected_python(Path("bakefile.py"))
    assert len(subprocess_mock) == 1
```

### Integration Tests (`tests/integration/`)

**Characteristics:**

- Slow (15-30+ seconds per test)
- Run real subprocess commands
- Test end-to-end behavior
- Use actual example projects or temporary fixtures

**Three categories:**

1. **`tests/integration/examples/`** - Tests against real examples
    - Test actual example projects in `@examples/`
    - Verify bake commands work against real code
    - Example: Testing `bake hello` against `examples/simple/`

2. **`tests/integration/fixtures/`** - Tests with temporary fixtures
    - Create fresh project folders per test via fixtures
    - Test CLI behavior in isolated environments
    - Example: Testing Python reinvocation with UV project

3. **`tests/integration/startup/`** - Startup trace and import budget tests
    - Run the installed `bake` and `bakefile` wrappers, or a fresh interpreter, with the startup trace on, against the repo's own environment
    - Check which process ran what, the launcher's fast path, and the modules each command loads
    - Example: `bake --help` in the repo runs in one process and never loads `loguru`
    - A budget for a hand-written cut runs with `EAGER_IMPORTS` (PEP 810 lazy imports off), so it checks on 3.15 what 3.11 to 3.14 get; `test_lazy_imports.py` checks the lazy budget itself, that a `bakefile.py` stays eager with lazy imports on and forced off, the filter's allowlist against the installed dependencies, and the `# pre-3.15-lazy` reminder; `test_lazy_imports_bootstrap.py` runs the bootstrap source with `-c` in a fresh interpreter, as the re-invocation does, and checks its exit codes

If a re-invoked script environment runs old code, uv reused a stale build of the local package: run `uv cache clean bakefile`.

**When to write integration tests:**

- Testing real subprocess behavior
- Testing end-to-end flows that can't be mocked
- Testing against actual example projects
- Verifying CLI commands work as expected

**Examples:**

```python
# Integration test with real subprocess
def test_reinvocation_actually_switches_python(
    uv_project_folder_with_deps: Path,
):
    # Runs actual bake command via subprocess
    result = run(["bake", "-vv", "test-dep"], check=False, cwd=uv_project_folder_with_deps)
    assert result.returncode == 0
```

### End-to-end startup tests (`tests/e2e/`)

They run the installed `bake`, `bakefile` and `bf` wrappers (the ones `[project.scripts]` generates, not `python -m bake.cli.bake`) against real environments with the startup trace on, and assert on exit code, output and the trace: which `bakefile.py` resolved, which interpreter ran the command, and how many subprocesses started before it. They never assert wall time; the run prints it per cell in the "startup wall time" summary instead. CI runs them in their own `test-e2e` job: every supported Python on Ubuntu, macOS and Windows. `test-integration` uses the same matrix.

The harness is `tests/utils/startup_e2e.py`, wired in by `tests/e2e/conftest.py`:

- `sandbox` (module scope) is a temp folder with its own uv cache and global config folder. Every cell runs with them, so a cell never reads or writes your real uv cache or script environments.
- Build each environment kind once per module, in a module-scoped fixture on `sandbox` (for example `build_project_level(sandbox, "project")`). Under pytest-xdist each worker that runs a cell of the module builds its own copy.
- `run_cell(["bake", "hello"], cwd=project)` runs one cell and returns a `TracedRun` (`tests/utils/startup_trace.py`). `env=` adds variables for that cell only (for example `many_script_envs(sandbox)`, since the root conftest turns the warning off). A cell that changes its environment (gutted, a dependency dropped) builds its own in the `own_sandbox` fixture and passes `sandbox=own_sandbox`, never changing the shared one.
- `build_project_level` and `build_inline` build a Project-level or Bakefile-level `bakefile.py`; `MATRIX_BAKEFILE` adds a failing task, a task to interrupt (`interrupt_cell`, POSIX only) and a nested `bake`. `gut`, `drop_package`, `script_env_of` and `venv_command` set up and read the environment states.
- `@ubuntu_only` on a cell keeps it to Ubuntu, for the full matrix; unmarked cells are the subset every OS runs. `STARTUP_E2E_FULL=1` runs the full matrix on any OS.

- Version pairs (`test_version_pairs.py`) run the checkout against the last release both ways round. The last release is the newest `vX.Y.Z` tag reachable from `HEAD` that is on PyPI, so a release moves it with no edit; it needs tags fetched. A tag pushed before its publish finishes (PyPI answers 404) falls back to the next older one. The `last_release_wheel` fixture downloads that wheel from PyPI once per run, shared by every xdist worker, and `wheel_version()` reads its version back; `build_project_level(..., requirement=wheel)` puts it in a script environment and `build_release_wrappers` installs its `bake` and `bakefile` as the first process.

The matrix, one module per area: `test_inline.py` and `test_project_states.py` (fresh, healthy, gutted, missing a dependency, stale lock), `test_bakefile_selection.py` (`-C`, `--chdir=`, `-C=`, `--file-name`, `-g`, the global fallback), `test_no_bakefile.py`, `test_exit_codes.py` (a failing task, Ctrl+C), `test_output.py` (a crashing task's rich traceback, log output silent and with `-vv`), `test_nested.py` (a nested `bake` from a task) and `test_version_pairs.py`.

```bash
bake test-e2e
uv run pytest tests/e2e/startup/test_project_level.py -v
STARTUP_E2E_FULL=1 uv run pytest tests/e2e/ -n auto
# on Python 3.15+, the same matrix with PEP 810 lazy imports forced off
PYTHON_LAZY_IMPORTS=normal STARTUP_E2E_FULL=1 uv run pytest tests/e2e/ -n auto
```

Each module's uv cache starts empty, so its environments always build the checkout as it is.

## Running Tests

### Quick Reference

```bash
# Run all unit tests (fast, default)
bake test

# Run all integration tests (slow)
bake test-integration

# Run the end-to-end tests (slow)
bake test-e2e

# Run everything with coverage
bake test-all
```

### Running Specific Tests

**Unit tests:**

```bash
# Run specific unit test file
uv run pytest tests/unit/bakelib/spaces/base/test_base_space.py -v

# Run specific unit test
uv run pytest tests/unit/bakelib/spaces/base/test_base_space.py::test_recipe_with_bakebook_succeeds -v

# Run all unit tests in a directory
uv run pytest tests/unit/bakelib/ -v

# Run all unit tests (same as bake test)
uv run pytest tests/unit/ --cov=src --cov-report=html
```

**Integration tests:**

```bash
# Run specific integration test
uv run pytest tests/integration/fixtures/bake/test_reinvocation.py -v

# Run all integration tests in a category
uv run pytest tests/integration/fixtures/ -v

# Run all integration tests (same as bake test-integration)
uv run pytest tests/integration/ -v
```

### During Development

**For fast feedback, run specific tests:**

```bash
# After modifying a specific file
uv run pytest tests/unit/path/to/modified_file.py -v

# After modifying a specific function
uv run pytest tests/unit/path/to/file.py::test_specific_function -v

# Run all tests in a module
uv run pytest tests/unit/bakelib/spaces/ -v
```

**Before committing:**

```bash
# Run full unit test suite
bake test

# Run linting
bake lint
```

### Managed Content Templates

Every template in a `managed/` folder anywhere under `src/` has an expected output in `tests/unit/bakelib/managed_content/expected/`, at the template's path relative to `src/` plus an `.expected` suffix (so formatters and config discovery ignore it). For example, `src/bakelib/spaces/base/managed/oxfmt-config.ts` maps to `expected/bakelib/spaces/base/managed/oxfmt-config.ts.expected`. Its content is the file as `bake mc sync` writes it from the Space defaults. A child Space that changes a parent's template (`insert`, `set_default`) gets its own expected file, `<template>@<Space>.expected`. Python modules in `managed/` hold template strings and need no expected file. Beside it, `<template>.blocks.expected` lists the template's editable block names, one per line. Block names are the keys in `bake.lock`, so a rename drops every repo's edits to that block; the snapshot makes a rename fail until it is accepted in review. After adding or changing a template, rewrite the expected files and snapshots and review their diff:

```bash
BAKE_UPDATE_EXPECTED=1 uv run pytest tests/unit/bakelib/managed_content/test_templates.py
```

In this repo, `bake update-expected` runs that, then `bake mc sync`.

The checks live in `bakelib.managed_content.testing.TemplateSuite`, so a package that ships its own Spaces and `managed/` folders reuses them with its own package names and expected folder. `test_templates.py` is the example to copy. `assert_no_editable_comment` fails when a rendered file has an `(editable)` comment, which no shipped template writes above a block.

Unit tests never fetch github/gitignore templates from the network. An autouse fixture in `tests/unit/conftest.py` patches `BaseSpace._get_gitignore_upstream()` to `STAND_IN_GITIGNORE` (`bakelib.managed_content.testing`), which writes one line per template, so Space commands that sync a `.gitignore` stay offline. `TemplateSuite` uses the same stand-in unless it is given `gitignore_upstream`. `test_templates.py` passes one that reads a snapshot of the templates `BaseSpace` lists (the three `Global/` ones and `Python`) in `github_gitignore/`, so the expected `.gitignore` shows real content; refresh the snapshot by hand when you want newer upstream text. In a test project with managed content on, `.gitignore` is managed (a hand edit is drift), so a test that needs a gitignored path runs `git init` and writes it to `info/exclude` in that project's git folder.

Managed content is off unless a Space sets `bake_manage_content = True`, so a lint test of a Space checks no managed content drift by default. A test of managed content sets the switch on its own test Space; `TemplateSuite` sets it on every Space it renders.

### Stepped commands

The step runner (`bake/steps/runner.py`) has no test file of its own, on purpose. Its tests call `lint`, `setup_dev` or `update` on a small test Space and assert on what a user sees: the commands that ran, their order, the rows, the tally and the exit code (`test_lint_stepped.py`, `test_lint_parallel.py`, `test_lint_phases.py`, `test_lint_machine_lock.py`, `test_setup_dev_stepped.py`, `test_update_stepped.py` in `tests/unit/bakelib/spaces/base/`). So the runner can be rewritten without touching them. `Steps` (`test_steps.py` in `tests/unit/bakelib/spaces/base/`, and `test_phases.py`, `test_steps_join.py` and `test_steps_contexts.py` in `tests/unit/bake/steps/`) and the machine lock (`test_machine_lock.py` in `tests/unit/bake/steps/`) are tested on their own. `test_own_stepped_command.py` (`tests/unit/bake/steps/`) runs a plain bakebook's own stepped command through the internal `run_stepped`. `test_stepped_command.py` (`tests/unit/bake/bakebook/`) runs commands declared with `@stepped_command` (the builder, the flags, the build-time rule), `test_stepped_contexts.py` and `test_stepped_join.py` (`tests/unit/bake/steps/`) run its contexts and joins, and `test_stepped_command_registration.py` (`tests/unit/bakelib/spaces/base/`) defines and registers bakebook classes: the name clash, the wrapping of undecorated overrides, two unrelated overrides of one command and the signature comparisons. `test_option_relay.py` passes an option through builders that relay it (`**options`), including every shipped lint builder.

With the `mock_ctx` fixture, assert on captured stderr (`capsys`) instead of patching `ctx.run`. Dry-run prints every command, so output shows what would run and in what order. Patch only for error paths that would end the test, external services, or complex dependencies. The one exception is a test that runs `bake update` and needs what `post-update` reports back (`test_update_stepped.py`, and update tests in `test_managed_content.py`, `test_github.py` and `test_zerv_flow.py`): it patches `ctx.run` with `PostUpdateProcess.run` (`tests/utils/post_update.py`). That is a stand-in for the second bake process, which no unit test may start, not a way to capture commands.

## Trying a Space for real (`bakebook2` pattern)

Unit tests mock commands; real UX needs a real `bake` run. Add a temporary second bakebook at the bottom of `bakefile.py`, a subclass of the Space under test that exposes its private steps:

```python
# TEMP: try <Space> for real (remove after evaluation)
class Trybook(SomeSpace[str | None]):
    @command(name="foo-setup", help="Run only the foo part of setup-dev")
    def foo_setup(self) -> None:
        self._ensure_foo()


bakebook2 = Trybook()
```

Run it with `bake -b bakebook2 foo-setup` (or any `bakebook2` command, e.g. `bake -b bakebook2 setup-dev -ff`). Remove the TEMP block after evaluation.

## Test Utilities

The modules of `tests/utils/` whose use the name does not show:

- `design_doc.py` - `design_doc_differences`: the managed files, Editable blocks and Template hooks that differ between the parts tables of the Factory design doc (`src/bakelib/factories/README.md`) and a set of managed files. A row or a file heading marked "(planned)" is skipped. `list_under`: the items of the list below a heading, which the check of the "Which home for which content" list compares
- `markdown.py` - `section`: the text of one `## ` section of a Markdown file
- `misc.py` - `mock_ctx`, the `flaky_on_macos_ci` and `flaky_on_windows_ci` marks, and `xfail_on_local_failure`
- `names.py` - `canonical_name`: a distribution name normalised as PEP 503 says
- `runs.py` - `Run` and `record_runs`: patch `Context.run` to record each command with its `cwd`, which a dry run does not print; the `runs` fixture in `tests/unit/bakelib/spaces/conftest.py` wraps it for the Project folder tests
- `post_update.py` - `PostUpdateProcess`, which stands in for the second bake process of `bake update` (see [Stepped commands](#stepped-commands))
- `bakefiles/run_summary.py` - The `bakefile.py` the run summary tests copy into a temp project and run through `run_cli`
- `startup_trace.py` - `run_traced`, `TracedRun` and `installed_command`: run an installed command with the startup trace on and read the trace
- `startup_e2e.py` - The end-to-end startup harness: `sandbox`, `own_sandbox`, `run_cell`, `interrupt_cell`, the builders and environment-state helpers, `ubuntu_only`, the version pair helpers (`release_versions`, `last_release_wheel`, `wheel_version`, `build_release_wrappers`) and the wall time summary
- `stepped.py` - What the stepped command tests share: the test Spaces (`SteppedSpace` with echo-only lint, setup-dev and update steps, `MarkerSpace` with `MarkerFirst`, `MarkerAfterStack` and the `BOTH_ORDERS` parametrisation for both base orders, `ManagedSpace` and `ManagedPythonSpace` (managed content on), `PlatformSpace`, `ConfiguredDvcSpace`), the readers of what a run printed (`commands_ran`, `step_rows`, `padded_step_rows`, `plain_text`), and `failing`, `invoke`, `standalone_bakefile` and `NoLive`

## Shared Fixtures

Available in `tests/conftest.py`:

- `run_cli` - Run CLI commands for testing
- `empty_project_folder` - Empty temporary project folder
- `uv_project_folder` - UV project with bakefile
- `uv_project_folder_with_deps` - UV project with dependencies
- `examples_simple_dir` - Path to examples/simple/
- `isolate_virtual_env` - Isolate from virtual environment
- `prevent_reinvocation` - Prevent bake from reinvoking
- `isolate_global_config_dir` (autouse) - Point `BAKE_CONFIG_DIR` and `XDG_CONFIG_HOME` (env vars and the already-loaded `bake_settings` fields) at an empty temp directory
- `isolate_github_actions` (autouse) - Run every test as outside GitHub Actions, as on a dev machine: unset `GITHUB_ACTIONS` (so a `bake` the test starts prints the local output too), set `bake_settings.github_actions` to False, and undo the terminal that `console.out`, `console.err` and typer's help force in GitHub Actions at import. A test of the GitHub Actions output sets `bake_settings.github_actions` itself
- `remove_test_script_envs` (autouse) - At teardown, delete the uv script environment of any standalone `bakefile.py` in the test's `tmp_path` (or one level below), so tests do not leak `environments-v2/bakefile-*` folders into the real uv cache
- `no_rustup_temp_cleanup` (autouse, `tests/unit/conftest.py`) - Stub `_cleanup_rustup_temp_dirs`, so unit tests that reach `rustup update` never delete the real `~/.rustup/tmp` and `~/.rustup/downloads`
- `isolate_machine_locks` (autouse, `tests/unit/conftest.py`) - Point `machine_locks_dir()` at a temp folder, so a step with a machine lock never waits on, or blocks, a real bake on this machine
- `pin_platform` (autouse, `tests/unit/conftest.py`) - Set `bake_settings.platform` to `"macos"`, the one supported platform, so setup-dev and update plans get no unsupported-platform rows on Linux or Windows hosts. A test of another platform patches `bake_settings.platform` itself
- `real_ctx`, `log_console` (`tests/unit/conftest.py`), `terminal`, `platform_space` (`tests/unit/bakelib/spaces/base/conftest.py`) - For the stepped command tests: a context that is not dry in `tmp_path`, a console that is neither interactive nor in GitHub Actions (the log shape, which `real_ctx` and `terminal` build on), an interactive terminal captured in a buffer with no live redraw, and a fresh `PlatformSpace`
- `no_real_platform_tools` (autouse, `tests/unit/conftest.py`) - Outside a dry run, refuse `setup_mise`, `install_mise_tools` and any `ctx.run` of a command that changes the machine or the project's dependencies (`brew`, `rustup`, `mise upgrade`, `uv sync`, `bake ... post-update` and the rest of its list), and fail the test at teardown if one was reached. Never weaken it: give the test Space its own steps, or use `mock_ctx`
- `UV_EXCLUDE_NEWER=1 hour` (set in `pytest_configure`, `tests/conftest.py`) - uv skips files uploaded in the last hour, so a dependency mid-release with wheels for only some platforms cannot fail the suite. The cutoff applies per file, so `UV_NO_BUILD_PACKAGE=zerv-version` stops uv building zerv from an sdist whose wheel is still too new: it takes the previous release instead. Set before any fixture runs, so module and session scoped builds get it too. With it set, any uv command run in the repo rewrites the repo's `uv.lock`, so `pytest_sessionfinish` fails the run if `uv.lock` changed: run uv in a temp project, or keep a test Space's lint and setup-dev to the steps it checks

## Guidelines

### Writing New Tests

1. **Default to unit tests** - They're fast and reliable
2. **Use integration tests sparingly** - Only when real subprocess behavior is essential
3. **Mock subprocess calls** - In unit tests, use `unittest.mock.patch` or fixture-based mocks
4. **Use descriptive test names** - `test_<what>_<expected_outcome>` format
5. **Keep tests focused** - One assertion per test when possible

### Test Organization

- Place tests in `tests/unit/` mirroring the `src/` structure
- Place integration tests in `tests/integration/examples/` or `tests/integration/fixtures/`
- Use shared fixtures from `tests/conftest.py` when available
- Add new utilities to `tests/utils/` when they're needed by both unit and integration tests

### Common Patterns

**Unit test with mocks:**

```python
from unittest.mock import patch


def test_my_function(monkeypatch):
    # Mock external dependencies
    monkeypatch.setattr("module.subprocess.run", fake_run)

    # Test the function
    result = my_function()
    assert result == expected
```

**Integration test with real subprocess:**

```python
from bake.ui import run


def test_real_command(uv_project_folder: Path):
    # Run actual command
    result = run(["bake", "command"], check=False, cwd=uv_project_folder)

    # Verify real behavior
    assert result.returncode == 0
    assert "expected output" in result.stdout
```

## Coverage Goals

- Unit tests should cover core logic paths
- Integration tests cover critical user workflows
- Coverage reports are generated in `htmlcov/` after running `bake test` or `bake test-all`
- Target: Maintain >90% coverage for core modules
