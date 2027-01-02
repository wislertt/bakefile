# Bakebook pattern and API

Coding rules live in `CODING_STANDARDS.md`. The principles for designing a bakebook class are in [`src/bakelib/spaces/README.md`](../../bakelib/spaces/README.md#principles).

## Bakebook Pattern

### User's bakefile.py

Users define their bakebook using the `Bakebook` class with commands as methods:

```python
from bake import Bakebook
from bake.ui import console

bakebook = Bakebook()


@bakebook.command()
def build(
    prod: bool = False,
):
    """Build the project."""
    console.success(f"Building{' (prod)' if prod else ''}...")
    # Access context via self.ctx in class-based bakebooks
    # For standalone commands, ctx is available through the command context


@bakebook.command()
def test(
    coverage: bool = False,
):
    """Run tests."""
    console.echo("Running tests...")
    if coverage:
        bakebook.ctx.run("pytest --cov")


@bakebook.command()
def lint():
    """Run linters."""
    console.echo("Running linters...")
    bakebook.ctx.run("ruff check .")
```

### Environment Variables with Bakebook

The `Bakebook` class extends `BaseSettings`, allowing you to define environment variables:

```python
from bake import Bakebook


class MyBakebook(Bakebook):
    # Environment variables (auto-loaded from .env)
    database_url: str
    debug: bool = False
    workers: int = 4

    def get_connection(self):
        return connect(self.database_url)


bakebook = MyBakebook()

# Access env vars directly
url = bakebook.database_url
```

### Init steps

A bakebook that computes values from its fields declares that work as init steps, returned by `get_init_steps()`: a `Steps` collection (ADR 0013) with the phases `set`, `resolve` and `validate` and no steps. Each layer calls `super()` and edits the collection by name with `add`, `extend` (insert after), `replace` and `remove`; a wrong name raises `StepsError`.

```python
from bake import Bakebook, InitStep, Steps, unwrap


class ArtifactRegistryUtils(Bakebook):
    image_name: str | None = None
    artifact_name: str | None = None

    def get_init_steps(self) -> Steps[InitStep]:
        return (
            super()
            .get_init_steps()
            .add(
                {
                    "ar_set": InitStep(self._set_image, at="set"),
                    "ar_artifact": InitStep(self._set_artifact, at="set"),
                    "ar_validate": InitStep(lambda: unwrap(self.artifact_name), at="validate"),
                }
            )
        )


class CloudRunUtils(ArtifactRegistryUtils):
    def get_init_steps(self) -> Steps[InitStep]:
        steps = super().get_init_steps()
        steps.add({"cloud_run_defaults": InitStep(self._set_run_defaults, at="set")})
        # the parent's set reads the image name, so the child's defaults run first
        steps.extend("ar_set", after="cloud_run_defaults")
        return steps.replace("ar_artifact", run=self._set_run_artifact)
```

- Init steps run one at a time when the bakebook is constructed, after its fields load and its commands register: every layer's `set` before any `resolve`, every `resolve` before any `validate`, declared order inside a phase unless `after=` says otherwise (ADR 0024).
- They run for every env an EnvBakebook group builds, so a bad config in any env fails at load. Keep them cheap; heavy work goes in `lazy_init()`.
- A step passes or raises, and its exception comes out of construction unchanged. Returning `Skip` or `Warn` raises `StepsError` naming the step.
- `InitStep` declares both init steps and lazy-init steps. It holds a function, `at=` and `after=`. Setting `tier`, `parallel`, `machine_lock`, `interactive`, `fold` or `nested_rows` raises at declaration; a plain `Step` with one of them raises when the bakebook is constructed.
- Init steps print nothing. A class that does not override `get_init_steps()` never loads the step engine (`bake.steps`).

### Lazy-init steps

Heavy or side-effect set-up (auth, a client, quieting a noisy library) goes in lazy-init steps, returned by `get_lazy_init_steps()`: a `Steps` collection that holds one step, `lazy_setup_logging`, which calls the bakebook's `setup_logging()`. `lazy_init()` runs the collection, so the steps run once, at the bakebook's first command (see "When `lazy_init()` runs" below). A child edits the collection by name as it edits init steps; a wrong name raises `StepsError`.

```python
from bake import Bakebook, InitStep, Skip, Steps, Warn


class GcpUtils(Bakebook):
    def get_lazy_init_steps(self) -> Steps[InitStep]:
        steps = super().get_lazy_init_steps()
        steps.add(
            {
                "quiet_stdout": InitStep(self._quiet_stdout),
                "gcp_auth": InitStep(self._check_auth),
            }
        )
        # quiet_stdout must run before logging is set up; gcp_auth runs after it by declared order
        return steps.extend("lazy_setup_logging", after="quiet_stdout")

    def _check_auth(self) -> Warn | Skip | None:
        if not self.project_id:
            return Skip("no project")
        if self._token_expires_soon():
            return Warn("the gcloud token expires in under an hour")
        return None
```

- A step added with `add` runs after `lazy_setup_logging`, so it can log. A step placed before it with `extend("lazy_setup_logging", after=...)` runs before logging is set up. The collection has no phases; a child may add them.
- A step that returns `Warn` adds `! Lazy-init step 'name': message` (then its hint and output) to the run summary, which prints after the command's output, and the next step runs. When `lazy_init()` runs outside a `bake` command there is no run summary, so the warning prints at once through `console.warning`. `Skip` is quiet. An exception fails the command and leaves the `lazy_init` guard unset.
- A lazy-init step is an `InitStep` too, usually with no `at=`. A plain `Step` that sets a run-only field raises when `lazy_init()` runs.
- A class that overrides `lazy_init()` without calling `super()` runs no lazy-init steps, its own code only. A class that does not override `get_lazy_init_steps()` never loads the step engine: `lazy_init()` calls `setup_logging()` directly.

### Class Methods as Commands

Users can define methods as commands with `@bake.command()`:

```python
from bake import Bakebook, command
from bake.ui import console


class MyBakebook(Bakebook):
    database_url: str = "sqlite:///default.db"
    debug: bool = False

    @command()
    def migrate(self):
        """Run migrations - has access to self.database_url and self.ctx"""
        console.echo(f"Migrating {self.database_url}")
        # Use self.ctx to run commands
        self.ctx.run("alembic upgrade head")

    @command(name="deploy-prod")
    def deploy(self):
        """Deploy the application"""
        if self.debug:
            console.echo("Debug mode - skipping deployment")
        else:
            console.echo("Deploying...")
            self.ctx.run("kubectl apply -f deployment.yaml")

    def helper_method(self):
        """Internal helper - NOT a command"""
        return "internal"


bakebook = MyBakebook()
```

**Key points:**

- Methods decorated with `@bake.command()` become CLI commands
- Methods have full access to `self` (instance properties, helper methods)
- Use `self.ctx` to access CLI context (run commands, dry_run mode, verbosity)
- Use `@command(name="custom")` for custom command names
- Undecorated methods remain as helper methods (not exposed as commands)

**Undecorated overrides of a wrapping decorator:**

A decorator that sets `BAKE_REDECORATE` (`bake/utils/constants.py`) on its function, as `@stepped_command` (`bake/bakebook/stepped.py`) does with its settings, has every undecorated override of that method wrapped the same way when the bakebook registers its commands (`_wrap_undecorated_overrides` in `bakebook.py`). The wrap happens on the class that wrote the override, so `super()` meets a wrapped method at every level of the MRO. A mixin's override is wrapped once, by the first bakebook that registers it; a later bakebook that puts it over a parent with other settings fails with a `BakebookError`. A plain `@command` override is left alone and ends the wrapping above it.

**Excluding inherited commands:**

A subclass drops inherited commands by listing their method names (not command names) in `__exclude_command_methods__`. The list replaces the parent's; extend it with `[*Parent.__exclude_command_methods__, ...]`. An entry that matches no command method fails at load with a `BakebookError` naming it, so a typo such as `test-all` for `test_all` cannot leave the command showing.

```python
from typing import ClassVar

from bakelib import BaseSpace


class MySpace(BaseSpace):
    # No tests in this repo: the test commands disappear and check-setup-dev skips its test step
    __exclude_command_methods__: ClassVar[list[str]] = [
        "test",
        "test_all",
        "test_integration",
        "test_e2e",
    ]
```

**Hybrid API:**

Both standalone functions and class methods work:

```python
from bake import Bakebook, command

# Old way: standalone functions (still works)
bakebook = Bakebook()


@bakebook.command()
def standalone_task():
    """This still works - use bakebook.ctx to access context."""
    # Access context via bakebook instance
    bakebook.ctx.run("echo 'Hello'")


# New way: class methods (recommended for context access)
class MyBakebook(Bakebook):
    @command()
    def method_task(self):
        """This is new - use self.ctx for direct context access."""
        # Direct context access via self
        self.ctx.run("echo 'Hello'")
```

### Running Commands

Without `-C`, `bake` walks up from the current directory to the nearest `bakefile.py`, else falls back to the Global `bakefile.py`; `-g` always uses the global one (ADR 0005, `docs/reference/architecture.md`). Commands run in the `bakefile.py`'s directory.

```bash
# List all commands (shows help); -C means exactly this directory
bake -C /path/to/project

# Run a specific command
bake -C /path/to/project build --prod

# Use the Global bakefile.py, or another file in the global directory
bake -g sync-dotfiles
bake -g -f mac.py setup

# With custom bakefile name
bake -f custom_tasks.py test

# With custom bakebook variable name
bake -b my_tasks build
```

### Running Commands Across bakefile.py Files

One run of `bake` loads one `bakefile.py` (ADR 0005). To run a command in several, a root `bakefile.py` uses bakelib's `MetaBakebook`, which declares its SubBakebooks and starts one `bake -C <dir>` process per SubBakebook through `ParallelCliTaskRunner` or `SequentialCliTaskRunner` (both take `fail_fast=True` to start no task after a failure). The `foreach` command group (one subcommand per entry of the `foreach_commands` table, built when the bakebook registers its commands) only forwards its flags to the protected `_foreach` step, which other commands of a subclass call directly. `_foreach` applies the `foreach_commands` table (a command's default arguments and concurrency) and gives each process its share of the concurrency budget in `_BAKE_CONCURRENCY_BUDGET`. When the MetaBakebook's `env_var_name` variable (default `ENV`) is set, an entry whose `envs` lacks its value gives each of its tasks a `skip` reason (`no Env <env>`), so the runner never starts them; the run fails before any task when every selected task has one. The filter runs after `--include`, `--exclude` and a Foreach command's own `sub_bakebooks`. User docs: `docs/site/bakelib/meta-bakebook.mdx`.

```python
from bakelib import MetaBakebook, SubBakebook

bakebook = MetaBakebook(sub_bakebooks=["services/*", SubBakebook("infra", env_vars={"ENV": "dev"})])
```

```bash
bake foreach -c 1 --exclude 'services/legacy' lint --fix
```

### Bakebook Evolution

| Phase        | bakebook Type    | Description                        |
| ------------ | ---------------- | ---------------------------------- |
| v0 (past)    | `str`            | Temporary placeholder              |
| v1 (past)    | `typer.Typer`    | Commands only                      |
| v2 (current) | `Bakebook` class | OOP with commands + env validation |

### Space Version (bakelib)

`BaseSpace` backs `bake version` with `_get_version()` and `_set_version()`. The default `_get_version()` reads every version source from the cooperative hook `_get_version_sources()`, a dict of source name to reader. Each Space puts its own entry first and spreads `super()` after it, like `_get_mise_tools`: `PythonSpace` adds `pyproject.toml`, `RustSpace` adds `Cargo.toml`.

```python
def _get_version_sources(self) -> dict[str, Callable[[], str]]:
    return {"VERSION": self._read_version_file, **super()._get_version_sources()}
```

All sources must agree after semver normalization (`1.2.3a1` and `1.2.3-alpha.1` agree); on a mismatch it raises `ValueError` naming each source and its value. When they agree it returns the raw value of the first source in the MRO. With no source it reads git through zerv with the Space's `_version_schema` (never a voter); with no reachable tag in a new repo it counts from `0.0.0` (zerv's `fallback_tag_version`); a shallow clone with no visible tag raises zerv's `ShallowRepository` error, so CI checks out with `fetch-depth: 0`; outside a git repo it raises. `_set_version()` is a no-op terminal: overrides call `super()._set_version(value)` and then write their own file, so a composed Space writes every source. `_get_consistent_version(sources)` remains for an explicit class list but is no longer needed for Python plus Rust. User docs: `docs/site/bakelib/spaces.mdx` (Version).

### Bakebook Class API

The `Bakebook` class combines Pydantic's `BaseSettings` with Typer's CLI functionality.

**Import:**

```python
from bake import Bakebook
```

**Public Methods:**

| Method                     | Purpose                                |
| -------------------------- | -------------------------------------- |
| `command(*args, **kwargs)` | Register commands (delegates to Typer) |
| `setup_logging()`          | Set up logging from bakebook fields    |
| `lazy_init()`              | Heavy set-up, run once (see below)     |

**When `lazy_init()` runs (ADR 0025):**

`lazy_init()` is lazy: deferred until needed, and run once. Construction and `get_bakebook()` never run it. Under `bake` it runs just before the first command body of that bakebook: `_register_command` and `command()` register a wrapper that calls `lazy_init()` and then the command, so `--help`, tab completion and listing never run it, and calling a command method from Python does not either. From Python without the CLI, call `lazy_init()` yourself. `__init_subclass__` wraps every `lazy_init` override in a per-instance guard (`Bakebook._guard_lazy_init`), so a second call, a nested or chained command does nothing, with or without `super()`. While `lazy_init` runs, a parent's `lazy_init` reached through `super()` runs, and a call to `self.lazy_init()` (from an override, a lazy-init step, or a command a step runs) does nothing. A call that raises leaves the guard unset. With EnvBakebooks only the selected env runs a command, so only it runs `lazy_init()`.

**Logging order under `bake`:** the CLI arms `bootstrap_logging` before the bakefile loads, so load errors are logged; init steps run at construction; at the first command, `lazy_init()` runs its `lazy_setup_logging` step, which calls `setup_logging()`, which replaces the bootstrap through the `lazy_setup_logging` logger function. An override of `setup_logging()` (a custom JSON sink) therefore applies under `bake`. Where no command of a bakebook runs (a `bakefile` CLI command, a missing bakefile), the bootstrap stays in force. See `src/bake/ui/logger/README.md`.

**Environment Variable Configuration:**

The `Bakebook` class uses Pydantic's `SettingsConfigDict`:

```python
model_config = SettingsConfigDict(
    env_file=".env",  # Load from .env file
    env_file_encoding="utf-8",  # File encoding
    extra="ignore",  # Ignore extra fields
)
```

**Environment Variable Priority (highest to lowest):**

1. Keyword arguments: `MyBakebook(database_url="...")`
2. Environment variables: `DATABASE_URL=...`
3. `.env` file values
4. Field defaults

**Type Hints:**

```python
from bake import Bakebook


def process_bakebook(bakebook: Bakebook) -> None:
    """Process a bakebook instance."""
    pass
```

**Public Properties:**

| Property        | Purpose                                                                    |
| --------------- | -------------------------------------------------------------------------- |
| `ctx`           | Access CLI context (run, dry_run, etc.)                                    |
| `bake_log_dict` | Parsed `bake_log` as `dict[str, int]` (e.g., `{"": INFO, "myapp": DEBUG}`) |

### Bakebook Context Property

The `Bakebook` class provides a `.ctx` property that gives commands access to the CLI context. This means you **do NOT need to pass `ctx` as an argument** to your commands.

```python
from bake import Bakebook


class MyBakebook(Bakebook):
    @command()
    def build(self):
        """Build the project - has access to self.ctx"""
        # Run shell commands
        self.ctx.run("cargo build")

        # Check dry_run mode
        if self.ctx.dry_run:
            console.echo("Dry run mode - skipping deployment")

        # Access verbosity level
        if self.ctx.verbosity >= 2:
            console.echo("Verbose output enabled")


bakebook = MyBakebook()
```

**Key points:**

- `self.ctx` is only available within command execution (raises `ContextNotAvailableError` otherwise)
- Access context features: `ctx.run()`, `ctx.dry_run`, `ctx.verbosity`, `ctx.bakebook`, `ctx.invocation_dir`, `ctx.platform`, `ctx.summary`
- The current context is kept per thread: code run on a worker thread reads `self.ctx` only inside `with ctx.in_thread():`, entered in that thread (the step runner does this for parallel steps)
- No need to pass `ctx: Context` as a parameter in your command functions

**Context API:**

```python
# Run commands
self.ctx.run("cargo test")
self.ctx.run("bun install", check=False)

# With timeout (raises subprocess.TimeoutExpired if exceeded)
self.ctx.run("rustup update", timeout=60)

# Dry run mode
if self.ctx.dry_run:
    # Handle dry run behavior
    pass

# Override dry run temporarily
with self.ctx.override_dry_run(True):
    # Commands in this block respect the override
    self.ctx.run("echo 'This is a dry run'")

# Verbosity level
self.ctx.verbosity  # 0=silent, 1=WARNING, 2=INFO, 3=DEBUG

# Invocation directory: where `bake` was called from (commands run in the bakefile.py's directory)
self.ctx.invocation_dir

# Platform bake runs on: "macos", "linux", "windows" or "other"
self.ctx.platform

# Run summary: set a message aside; bake prints all entries together as the last output of the run
self.ctx.summary.warning(
    "2 packages held back"
)  # also .success, .info, .error; markup=False for raw text
```

A warning added while a step runs also marks that step's row, and the rows of the steps around it, as warned (`! name`). The summary never reads the step itself: `warning(..., under=name)` sets `SummaryEntry.under`, and `print()` moves the entry under the first later tally that counts `name`. The stepped runner passes the step's name when it reports a `Warn`; a warning a step adds itself stays in order. `warning(..., output=lines)` keeps command output apart from the message (`SummaryEntry.output`), colour codes included, to print dimmed and, on a terminal, cut at the edge.

The run summary lives on the `BakefileObject` of one bake invocation (`ctx.obj.summary`, a `RunSummary` from `bake/ui/summary.py`), so nested and chained commands share it and a mock context starts empty. `bake`'s `main()` prints it in a `finally`, to stderr, after one blank line; it prints the traceback of an unhandled exception itself first, so the summary stays last. Read `ctx.summary.entries` in a test.

A bake process that finds the internal variable `_BAKE_RUN_SUMMARY_FILE` set prints no summary: it writes its entries (with their `under` and output) and the step results of its tallies to that file as JSON at exit (`RunSummary.write`), and the bake that started it takes them into its own summary (`RunSummary.absorb`). `bake update` does this with `post-update`, and `bake foreach` with each SubBakebook, naming each absorbed entry after its path (`absorb(path, source=...)`). An absorbed warning marks the running step warned, as `warning()` does; inside a step, `_foreach` also marks it warned when a SubBakebook reports a warned step, since it adds no tally there. A stepped command adds its tally with `summary.tally(message, steps)`, which keeps the `StepsResult` on the entry for that handover.

### Hooks bakelib Spaces extend

bakelib's `BaseSpace` gathers what a project needs through methods each Space extends with `super()`, so the order of bases does not matter. Every Space has the gitignore, git hook and managed file methods; what they return reaches the managed files only while the bakebook sets `bake_manage_content = True`, and declared git hooks reach the repo only through the hook tool it lists (`PreCommitSpace`):

| Method                            | Returns                                                                                        | Example                                                                                                                                                                                                                                                                                                                       |
| --------------------------------- | ---------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `_get_mise_tools()`               | mise tool specs                                                                                | `DvcSpace` adds `pipx:dvc`                                                                                                                                                                                                                                                                                                    |
| `_get_gitignore_templates()`      | github/gitignore template paths                                                                | `RustSpace` adds `Rust`                                                                                                                                                                                                                                                                                                       |
| `_get_gitignore_lines()`          | `.gitignore` patterns                                                                          | `RustSpace` adds `rust-project.json`                                                                                                                                                                                                                                                                                          |
| `_get_local_files()`              | gitignored files `bake clean` keeps and new worktrees receive, in `.gitignore` syntax          | a repo adds `sub/.env`; `BaseSpace` writes the list to `.worktreeinclude`                                                                                                                                                                                                                                                     |
| `_get_git_hooks()`                | hook id to a `GitHook` (command and git stages, run once on the whole repo)                    | `BaseSpace` declares `lint` at pre-commit; the hook tool renders each into its config and installs its stages                                                                                                                                                                                                                 |
| `_get_managed_files()`            | project path to `ManagedFile`, each with a `location`: `REPO_ROOT` (default) or `BAKEBOOK_DIR` | `RenovateSpace` adds `.github/renovate.json5` (repo root); a service Space passes `location=BAKEBOOK_DIR` (also to `ManagedFile.from_text()`) for a file a non-root bakebook writes too                                                                                                                                       |
| `_get_action_pin_sources()`       | files and folders whose action pins `bake update` bumps                                        | on `GitHubActionsSpace`: empty by default, and a bakebook adds the folder that holds its job text                                                                                                                                                                                                                             |
| `_action_min_age_days()`          | days an action version must be old before `bake update` takes it                               | on `GitHubActionsSpace`: `release_age_days` (1 by default), or 3 when it is `None`; a bakebook overrides it to give GitHub Actions another delay                                                                                                                                                                              |
| `_get_release_age_files(days)`    | the config files that hold the release age delay, each with the line it needs                  | not called when `release_age_days` is `None`; `RustSpace` adds `.cargo/config.toml`                                                                                                                                                                                                                                           |
| `_get_registry_jobs()`            | Registry name to a `RegistryJob`: how that Registry's generated deploy jobs look               | `PythonLibSpace` adds `pypi` and `test-pypi`, `RustLibSpace` adds `crates`, `NodeLibSpace` adds `npm` and `local-npm`; `ZervFlowGitHubActionsSpace` reads it for each `DeployJob`, and a Registry no Space brings fails sync                                                                                                  |
| `_get_zerv_flow_jobs()`           | a `ZervFlowJobs` that is the caller's to change                                                | on `ZervFlowGitHubActionsSpace` only: the default returns a deep copy of the `zerv_flow` class attribute (`ZERV_FLOW_BASE` unless a kind is picked, such as the shipped `ZERV_FLOW` or `ZERV_FLOW_PYTHON_LIB`) with the shared `test.yml` and `lint.yml` filled from the stack methods, and a company Space adds a job on top |
| `_writes_ci_tests()`              | whether bake writes the workflow that runs the tests                                           | `False` by default; `ZervFlowGitHubActionsSpace` returns whether its `zerv_flow` has bakelib's `test.yml`, and `CodecovSpace` and `SonarQubeSpace` fail at load without it                                                                                                                                                    |
| `_get_ci_uploads_waited(content)` | how many test runs upload coverage before a result is due, or `None` when bake does not know   | `None` by default; `ZervFlowGitHubActionsSpace` counts the matrix of `test.yml`, and `CodecovSpace` writes the number to `.codecov.yml`                                                                                                                                                                                       |

```python
from bakelib import BaseSpace, GitHook


class TypecheckSpace(BaseSpace):
    def _get_git_hooks(self) -> dict[str, GitHook]:
        return {**super()._get_git_hooks(), "typecheck": GitHook("bake typecheck", ("pre-commit",))}
```

A non-root bakebook (a `bakefile.py` below the git root) leaves out every `REPO_ROOT` file: sync, drift, lock and refresh see only its `BAKEBOOK_DIR` files, it adds no managed-content step and writes no `bake.lock` when it has none, and `setup-dev` and `update` print `repo-level managed content is left to the root bakebook at <git root>` (`mc sync`, `mc lock` and `lint` print no such line). A Space made only for the repo root sets `repo_root_only = True` and fails at load in a non-root bakebook.

`_get_deploy_jobs()` lists the `DeployJob`s `ZervFlowGitHubActionsSpace` renders; besides the workflow and Registry, a `DeployJob` takes `after` (Registries whose release the job waits for in the same workflow) and `dry_run` (check the upload, upload nothing), and the `ci_build` ClassVar (`"with-cd"`, the default, `"with-deploys"` or `"always"`) says whether ci renders the `build` job on every run. A Registry whose `RegistryJob` names a `publish_step` gets an upload job that runs the Publisher's `publish_command` without bake, and a check job that runs the rest (ADR 0026); any other gets one job that runs `bake deploy` and `bake check-deploy`. "Deploy jobs" in `docs/site/bakelib/managed-content.mdx` holds the rendered jobs, when they read the version, the dry-run rules and the sync errors.

See `docs/site/bakelib/managed-content.mdx` for the `.pre-commit-config.yaml` `PreCommitSpace` manages. See its "Root and non-root bakebooks" section for the full rule.

---

### Deployable commands (bakelib)

A Bakebook that builds and deploys something (a Deployable) takes its commands from bakelib's tree, picking the class by whether a version flows through `bd` (`src/bakelib/spaces/base/deployable.py`):

- `_DeployableSpace`, on `_DeployUnitSpace` (`service_name` and `_get_own_deploy_units()`, which it shares with `RootDeployEventsSpace` so its override wins in any base order), is the private base of both: `build`, `deploy`, `bd` and `check-deploy` declared as stepped commands with no steps, and `destroy` as a plain stub. The two below are siblings on it, not parent and child, because their builders take different required arguments: a subclass that required one its parent's builder does not take would break substitution.
- `BaseDeployableSpace`: the commands with no `--version`, grown through `_get_build_steps`, `_get_deploy_steps` and `_get_check_deploy_steps`, which take nothing.
- `BaseVersionedDeployableSpace`: `build`, `deploy`, `bd` and `check-deploy` take `--version`. The build and check-deploy builders take the version as their first argument, and the deploy builder by keyword (it may be `None`). `build` and `check-deploy` resolve a missing version through zerv (`_determine_new_version`); `bd` resolves it once in its body and passes it to both members; `deploy` renders a given version the same way, through `_resolve_deploy_version`, so `build` and `deploy` with one `--version` get the same value. It passes a missing one on as `None`.
- `BaseLibSpace` (`src/bakelib/spaces/lib/space.py`), on `BaseVersionedDeployableSpace`: `deploy` takes `--version` first, as the base does, then `--registry`, `--token` and `--dry-run`, and passes them all to the deploy builder; `bd` passes the version it resolves to both `build` and `deploy`. `publish` is a deprecated alias of `bd` with the same options, until its `replace-bake-publish` Migration (`ReplaceBakePublish`, which rewrites `bake publish` in `.github/workflows/`) expires. `--registry` defaults to `None`, which `_resolve_registry` turns into the Space's `_default_registry()` (`test-pypi` on `PythonLibSpace`, `crates` on `RustLibSpace`; the base returns `None`, and `_resolve_registry` fails with "No default registry"), then checks through `get_publisher`. The Library Spaces override none of the four commands, so a Space that combines several needs no override either. What differs by Registry sits on its `Publisher` class: `version_format` (`pep440` on `PyPIPublisher`, `semver` by default) and `needs_version` (`True` on `CratesPublisher`: `deploy` resolves a missing version only for such a Registry); a generated deploy job reads the same two ClassVars from its `RegistryJob.publisher`). `deploy` renders a given version in the Registry's `version_format`, as `build` does, so `--version v1.0.0` matches the `1.0.0` wheel `build --version v1.0.0` wrote. `check-deploy` resolves its version in the Registry's `version_format`. The options' help is static and names no Space's Registries. `get_publish_registries()` and `get_publisher(registry)` compose through `super()`: each Library Space adds its own values and returns its own upload class, and the base fails with "Invalid registry". A Library Space's deploy builder adds its upload step only for a registry it owns. `PythonLibSpace`'s build is `clean-dist` and `uv-build` inside the `build-version` context; its `uv-publish` step fails on a `dist/` with no wheel, except under `--dry-run`, where a `build-if-needed` step first runs `build` (at `--version`, else resolved from git) when `dist/` has no wheel. With a version, its `dist-has-version` step fails before the upload when a wheel or sdist in `dist/` has another version; without one, `deploy` uploads `dist/` unchecked. The upload (`_upload`) takes `--token`, else `BAKE_PUBLISH_TOKEN`, else uses trusted publishing, which it allows only in GitHub Actions (`bake_settings.github_actions`); `--dry-run` runs the upload class's check command with no token. Under `bake -n` it only prints, and reads neither `--token` nor `BAKE_PUBLISH_TOKEN`. `publish` warns from its first step, `publish-deprecated`, so `--plan` prints no warning. No token is cached: `BaseLibSpace` is not a `SecretUtils`. `check-deploy` takes `--registry`; a Library Space adds its `registry-has-version` step only for a registry it owns. The commands pass the builders a resolved registry; the builders take `registry` as optional, and with `None` no Library Space adds its upload or check step. The step reads the package name from the Space's own manifest (`pyproject.toml` or `Cargo.toml`), not `_package_name`, which a combined Space has only one of; override `_get_package_name_from_pyproject_toml` or `_get_package_name_from_cargo_toml` to change it. It gets the version's files through `lookup_release(registry, package, version)` in `src/bakelib/spaces/lib/registry.py`, the one network call, which tests replace with a fake. `deploy` adds the same lookup as a `registry-has-version` step in `post-deploy`, except under `--dry-run`. Both pass a `Retry`: while the Registry lacks the version or a `dist/` file, it asks again every 15 seconds for up to 3 minutes (a Registry's API can serve a stale copy right after an upload), also after a lookup that failed with HTTP 5xx or 429, a connection error or a timeout. Tests replace the wait (`_sleep`) too.
- `RustLibSpace` (`src/bakelib/spaces/rust/lib.py`): its build builder takes `target` and adds the `rust-target` step through `RustSpace._with_rust_target(steps, target)`. `RustSpace` is not a Deployable, so it has no builder of its own; a wheel Space on `RustSpace` and `PythonLibSpace` calls the same helper in its builder.

Rules the tree keeps:

- `bd` is `Steps.join(self.build(...), self.deploy(...))`, never `check-deploy`.
- `fail_fast` is on for `build`, `deploy` and `bd`, off for `check-deploy`. `deploy` has the tiers `pre-deploy`, `deploy` and `post-deploy`, filled from its phases of the same names (`_DeploySteps` in `src/bakelib/spaces/base/deployable.py`), and `bd` takes them; `build` and `check-deploy` have none.
- `check-deploy` with no steps gets a `no-checks` step that prints "No checks for this project." and passes. It is a step, not a print in the body, because the body also runs at `--plan` and inside a join.
- The base builders on each sibling take only what they know, with no `**options`; a Space's builder ends in `**options` and relays them to `super()`, so an unknown option fails with `unexpected keyword argument`. A builder adds only optional parameters over its parent's, so no override needs `# ty: ignore[incompatible-method-override]`: `SteppedOptions` is a closed TypedDict (PEP 728), the deploy builder's `version`, `BaseLibSpace`'s `registry` and its build builder's `target` default to `None` (`PythonLibSpace` and `RustLibSpace` both declare `target`, so either can come first in a combined Space), and `deploy`, `bd` and `check-deploy` take `version` first, as their base does.

```python
from functools import partial

from bake import Step, Steps
from bakelib import BaseVersionedDeployableSpace, PythonSpace


class WheelApiSpace(PythonSpace, BaseVersionedDeployableSpace):
    def _get_build_steps(self, version: str, **options: object) -> Steps[Step]:
        steps = super()._get_build_steps(version, **options)
        steps.add({"image-build": Step(lambda: self.ctx.run(f"docker build -t api:{version} ."))})
        # bd writes no manifest; a Space whose artifact reads one wraps its steps in the bump
        return steps.add_context("build-version", partial(self._version_bump_context, version))
```
