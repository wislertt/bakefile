import re
import shutil
import subprocess
import tomllib
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

import typer

from bake import Context, Step, Steps, StrOrNoneCompletedProcess, console, style
from bake.ui.run.result import exit_code
from bakelib.spaces.base import (
    BaseSpace,
    CiStep,
    LintStep,
    LintSteps,
    Migration,
    UpdateStep,
    UpdateSteps,
)
from bakelib.spaces.base.steps import MISE_MACHINE_LOCK, CiWorkflow
from bakelib.utils._mise import (
    RUST,
    add_missing_mise_tools,
    enable_mise_version_file,
    local_mise_tools,
    mise_file_listing,
    mise_reads_version_file,
    remove_mise_tool,
    run_mise,
)
from bakelib.utils._release_age import ReleaseAgeFile, TomlReleaseAge, in_days
from bakelib.utils.dry_run import echo_would_remove, echo_would_set_version
from bakelib.utils.project_dir import find_up, folder_and_parents, in_project_dir, project_cwd

from ._migrations import RemoveMiseRustup

if TYPE_CHECKING:
    from tenacity import RetryCallState

_RUSTUP_ERROR_66 = "os error 66"
CARGO_TOML = "Cargo.toml"
CARGO_LOCK = "Cargo.lock"
RUST_TOOLCHAIN = "rust-toolchain.toml"
LEGACY_RUST_TOOLCHAIN = "rust-toolchain"
TARGET = "target"
BUILD_ONLY: frozenset[CiWorkflow] = frozenset({"build"})
LINT_ONLY: frozenset[CiWorkflow] = frozenset({"lint"})
VERIFY_RUST_TOOLCHAIN = """\
- name: verify-rust-toolchain
  # rustup on Windows may leave a toolchain with no cargo (rust-lang/rustup#3104)
  run: |
      if ! cargo --version &>/dev/null; then
          TOOLCHAIN=$(rustup show active-toolchain | head -1 | cut -d' ' -f1)
          rustup toolchain uninstall "$TOOLCHAIN" || true
          rustup toolchain install "$TOOLCHAIN" --no-self-update
      fi
      cargo --version
"""

# rustup's own install on first use of +nightly leaves out rustfmt and clippy
INSTALL_NIGHTLY = """\
- name: install-nightly-toolchain
  run: >-
      rustup toolchain install nightly --profile minimal
      --component rustfmt --component clippy --no-self-update
"""

INSTALL_STABLE = "rustup toolchain install stable --no-update --no-self-update"


def check_rust_version_matches_stable(ctx: Context, *, cwd: str | None = None):
    current_rust = ctx.run(
        "rustc --version",
        cwd=cwd,
        echo=False,
        stream=False,
        capture_output=True,
    )
    stable_rust = ctx.run(
        "rustup run stable rustc --version",
        cwd=cwd,
        echo=False,
        stream=False,
        capture_output=True,
        check=False,
    )
    if stable_rust.returncode != 0:
        console.warning("Rust stable is not installed, so the project's Rust was not compared")
        return
    if current_rust.stdout == stable_rust.stdout:
        return

    current_match = re.search(r"rustc (\d+\.\d+\.\d+)", current_rust.stdout)
    stable_match = re.search(r"rustc (\d+\.\d+\.\d+)", stable_rust.stdout)

    if current_match and stable_match:
        current = current_match.group(1)
        stable = stable_match.group(1)
    else:
        current = current_rust.stdout.strip()
        stable = stable_rust.stdout.strip()

    console.warning(
        f"Current Rust version ({current}) differs from stable ({stable}). "
        f"Update rust-toolchain.toml to stable version."
    )


def _cleanup_rustup_temp_dirs(*, dry_run: bool = False) -> None:
    rustup_dir = Path.home() / ".rustup"
    for dir_path in (rustup_dir / "tmp", rustup_dir / "downloads"):
        if not dir_path.exists():
            continue
        if dry_run:
            echo_would_remove(dir_path)
            continue
        try:
            shutil.rmtree(dir_path)
        except FileNotFoundError:
            # another xdist worker's rmtree won the race between
            # exists() and ours on the same real dirs (CI flake)
            continue
        console.success(f"Removed {dir_path}", markup=False)


def _cleanup_rustup_temp(retry_state: "RetryCallState") -> None:
    _ = retry_state
    _cleanup_rustup_temp_dirs()


def _extract_last_syncing_toolchain(stderr: str) -> str | None:
    matches = re.findall(r"syncing channel updates for (\S+)", stderr)
    return matches[-1] if matches else None


def _repair_stale_toolchain(
    run_fn: Callable[..., StrOrNoneCompletedProcess], toolchain: str
) -> None:
    console.warning(
        f"{style.code('rustup update')} failed with 'Directory not empty "
        f"(os error 66)' while updating {style.code(toolchain)}; "
        "reinstalling the toolchain",
        highlight=False,
    )
    run_fn(f"rustup toolchain uninstall {toolchain}")
    run_fn(
        f"rustup toolchain install {toolchain} "
        "--profile minimal --component rustfmt --component clippy"
    )


def run_rustup_update(
    run_fn: Callable[..., StrOrNoneCompletedProcess],
    timeout: float = 30,
    max_attempts: int = 5,
    *,
    dry_run: bool = False,
) -> None:
    # bulk-clean stale extraction dirs first: rustup's own startup cleanup
    # walks them file-by-file and can stall for minutes
    _cleanup_rustup_temp_dirs(dry_run=dry_run)

    def _attempt() -> StrOrNoneCompletedProcess:
        return run_fn(
            "rustup update",
            timeout=timeout,
            stream=False,
            capture_output=True,
            check=False,
        )

    if dry_run:
        _attempt()
        return

    # pre-3.15-lazy
    from tenacity import retry, retry_if_exception_type, stop_after_attempt

    def _timed_out_warning() -> None:
        console.warning(
            f"{style.code('rustup update')} timed out after {max_attempts} attempts, skipping",
            highlight=False,
        )

    @retry(
        stop=stop_after_attempt(max_attempts),
        retry=retry_if_exception_type(subprocess.TimeoutExpired),
        reraise=True,
        before_sleep=_cleanup_rustup_temp,
    )
    def _run() -> StrOrNoneCompletedProcess:
        return _attempt()

    try:
        result = _run()
    except subprocess.TimeoutExpired:
        _timed_out_warning()
        return

    if result is None or result.returncode == 0:
        return

    stderr = result.stderr or ""
    toolchain = _extract_last_syncing_toolchain(stderr) if _RUSTUP_ERROR_66 in stderr else None
    if toolchain:
        _repair_stale_toolchain(run_fn, toolchain)
        try:
            result = _attempt()
        except subprocess.TimeoutExpired:
            _timed_out_warning()
            return

    if result is None or result.returncode == 0:
        return

    console.error(
        f"{style.code('rustup update')} failed with exit code {result.returncode}",
        highlight=False,
    )
    console.details(stderr)
    raise typer.Exit(exit_code(result.returncode))


def _pinned_channel(pin: Path) -> str | None:
    try:
        tables = tomllib.loads(pin.read_text(encoding="utf-8"))
    except (FileNotFoundError, tomllib.TOMLDecodeError):
        return None
    return tables.get("toolchain", {}).get("channel")


def _listed_rust(config: Path) -> dict[str, object]:
    # mise may also name rust-toolchain.toml itself, or a .tool-versions, which is not TOML
    if config.suffix != ".toml":
        return {}
    tools = tomllib.loads(config.read_text(encoding="utf-8")).get("tools", {})
    return {key: tools[key] for key in (RUST, f"core:{RUST}") if key in tools}


class RustSpace(BaseSpace):
    rust_project_dir: ClassVar[str] = "."

    def _rust_run(self, cmd: str, **kwargs: Any) -> StrOrNoneCompletedProcess:
        return self.ctx.run(cmd, cwd=project_cwd(self.rust_project_dir), **kwargs)

    def _relock_cargo(self) -> None:
        self._rust_run("cargo update --workspace")

    def _cargo_toml(self) -> Path:
        return Path(in_project_dir(self.rust_project_dir, CARGO_TOML))

    def _cargo_root(self) -> Path:
        # cargo run at the workspace root does not read a member's .cargo/config.toml
        folders = folder_and_parents(self.rust_project_dir)
        return next(
            (root for root in folders if _declares_cargo_workspace(root / CARGO_TOML)), folders[0]
        )

    def _get_gitignore_templates(self) -> set[str]:
        return super()._get_gitignore_templates() | {"Rust"}

    def _get_gitignore_lines(self) -> set[str]:
        # rust-analyzer's project file, which github/gitignore's Rust template leaves out
        return super()._get_gitignore_lines() | {"rust-project.json"}

    def _get_migrations(self) -> dict[str, Migration]:
        return {**super()._get_migrations(), "remove-mise-rustup": RemoveMiseRustup()}

    def _get_mise_tools(self) -> set[str]:
        return super()._get_mise_tools() | {
            "aqua:cargo-bins/cargo-binstall",
            "cargo:cargo-audit",
            "cargo:cargo-sort",
            "cargo:cargo-tarpaulin",
            RUST,
        }

    def _add_mise_tools(self) -> None:
        tools = self._get_mise_tools()
        pinned = mise_reads_version_file(self.ctx, RUST, cwd=project_cwd(self.rust_project_dir))
        self._let_the_pin_choose_rust()
        self._warn_about_a_legacy_pin()
        enable_mise_version_file(self.ctx, RUST)
        if pinned:
            # mise use cargo:<tool> fails while the pinned rust is not installed
            self._install_from_project_dir()
            tools -= {RUST}
        add_missing_mise_tools(self.ctx, tools)

    def _let_the_pin_choose_rust(self) -> None:
        # mise takes a rust its config lists over the one rust-toolchain.toml pins
        pin = Path(find_up(self.rust_project_dir, RUST_TOOLCHAIN))
        channel = _pinned_channel(pin)
        if channel is None:
            return
        cleared: set[Path] = set()
        # mise names one file at a time; a dry run keeps naming the first
        while (config := mise_file_listing(self.ctx, RUST)) and config not in cleared:
            listed = _listed_rust(config)
            if not listed:
                return
            for key, version in listed.items():
                # what setup-dev adds while there is no pin
                if version == "latest":
                    continue
                console.error(
                    f"{config} lists {key} = {version!r}, which mise uses over the {channel!r} "
                    f"that {pin.as_posix()} pins: remove {key} from {config}, or remove the pin",
                    markup=False,
                )
                raise typer.Exit(1)
            remove_mise_tool(self.ctx, RUST, config)
            cleared.add(config)

    def _warn_about_a_legacy_pin(self) -> None:
        pin = Path(find_up(self.rust_project_dir, RUST_TOOLCHAIN))
        legacy = Path(find_up(self.rust_project_dir, LEGACY_RUST_TOOLCHAIN))
        if pin.exists() or not legacy.is_file():
            return
        console.warning(
            f"mise does not read {legacy.as_posix()}, so the Rust it installs may not be the one "
            f"pinned there: rename the file to {RUST_TOOLCHAIN}, with the version as "
            'channel = "..." under [toolchain]',
            markup=False,
        )

    def _install_from_project_dir(self) -> None:
        run_mise(self.ctx, "install", cwd=project_cwd(self.rust_project_dir))

    def _install_mise_tools(self) -> None:
        super()._install_mise_tools()
        self._lock_subfolder_pin()

    def _upgrade_mise_tools(self) -> None:
        super()._upgrade_mise_tools()
        self._lock_subfolder_pin()

    def _migrate_after_update(self) -> None:
        self._apply_pending_migrations()
        self._lock_subfolder_pin()

    def _write_release_age(self) -> None:
        super()._write_release_age()
        self._lock_subfolder_pin()

    def _lock_subfolder_pin(self) -> None:
        cwd = project_cwd(self.rust_project_dir)
        # mise run at the root drops a subfolder's rust from mise.lock
        if cwd is not None and RUST in local_mise_tools(self.ctx, cwd=cwd):
            # a plain mise install leaves the lock alone once rust is installed
            run_mise(self.ctx, f"install {RUST}", cwd=cwd)

    def _get_required_cli_tools(self) -> dict[str, set[Path] | None]:
        tools = super()._get_required_cli_tools()
        tools["rustup"] = None
        tools["rustc"] = None
        tools["cargo"] = None
        tools["cargo-audit"] = None
        tools["cargo-binstall"] = None
        tools["cargo-tarpaulin"] = None
        return tools

    def _get_release_age_files(self, days: int) -> list[ReleaseAgeFile]:
        # cargo reads the older name first and ignores config.toml beside it
        legacy = self._cargo_root() / ".cargo/config"
        return [
            *super()._get_release_age_files(days),
            TomlReleaseAge(
                legacy if legacy.is_file() else legacy.with_name("config.toml"),
                in_days(days),
                relock=self._relock_cargo,
                locks=lambda: [self._cargo_root() / CARGO_LOCK],
                table=("registry",),
                name="global-min-publish-age",
            ),
        ]

    def _update_rustup(self) -> None:
        run_rustup_update(self._rust_run, dry_run=self.ctx.dry_run)
        # rust-version-check compares with stable, which a pinned repo's setup-dev leaves out
        self._rust_run(INSTALL_STABLE)

    def _get_ci_cache_paths(self) -> set[str]:
        return super()._get_ci_cache_paths() | self._cargo_cache_paths()

    def _cargo_cache_paths(self) -> set[str]:
        # cargo builds a workspace into target/ beside its Cargo.lock
        lock_dir = Path(find_up(self.rust_project_dir, CARGO_LOCK)).parent.as_posix()
        return {
            "~/.cargo/registry/index",
            "~/.cargo/registry/cache",
            "~/.cargo/git/db",
            in_project_dir(lock_dir, TARGET),
        }

    def _get_ci_steps(self) -> dict[str, CiStep]:
        paths = "".join(f"          {path}\n" for path in sorted(self._cargo_cache_paths()))
        lock = find_up(self.rust_project_dir, CARGO_LOCK)
        cache = (
            "- name: cache-cargo\n"
            "  env:\n"
            "      CACHE_KEY_PREFIX: cargo-${{ github.workflow }}-${{ github.job }}-"
            "${{ runner.os }}-${{ matrix.target }}\n"
            f"      CACHE_KEY_DEPS: ${{{{ hashFiles('{lock}') }}}}\n"
            "  uses: actions/cache@55cc8345863c7cc4c66a329aec7e433d2d1c52a9 # v6.1.0\n"
            "  with:\n"
            "      path: |\n"
            f"{paths}"
            "      key: ${{ env.CACHE_KEY_PREFIX }}-${{ env.CACHE_KEY_DEPS }}-"
            "${{ github.run_id }}-${{ github.run_attempt }}\n"
            "      restore-keys: |\n"
            "          ${{ env.CACHE_KEY_PREFIX }}-${{ env.CACHE_KEY_DEPS }}-"
            "${{ github.run_id }}-\n"
            "          ${{ env.CACHE_KEY_PREFIX }}-${{ env.CACHE_KEY_DEPS }}-\n"
            "          ${{ env.CACHE_KEY_PREFIX }}-\n"
        )
        return {
            **super()._get_ci_steps(),
            "verify-rust-toolchain": CiStep("install", VERIFY_RUST_TOOLCHAIN, BUILD_ONLY),
            "cache-cargo": CiStep("install", cache, BUILD_ONLY),
            "install-nightly-toolchain": CiStep("after_install", INSTALL_NIGHTLY, LINT_ONLY),
        }

    def _get_ci_cache_key_files(self) -> set[str]:
        return super()._get_ci_cache_key_files() | {find_up(self.rust_project_dir, CARGO_LOCK)}

    def _get_lint_steps(self, **options: object) -> LintSteps:
        cwd = project_cwd(self.rust_project_dir)
        formatter = partial(LintStep, tier="fast", at="format")
        return (
            super()
            ._get_lint_steps(**options)
            .add(
                {
                    "cargo-sort": formatter(
                        # --check alone passes a file that cargo sort would reformat
                        lambda: self._check_or_fix(
                            "cargo sort --check --check-format", "cargo sort", cwd=cwd
                        )
                    ),
                    "cargo-fmt": formatter(
                        lambda: self._check_or_fix(
                            "cargo +nightly fmt -- --check", "cargo +nightly fmt", cwd=cwd
                        )
                    ),
                    "clippy": self._command_lint_step(
                        "cargo +nightly clippy --all-targets --all-features -- -D warnings",
                        at="check",
                        parallel=True,
                        cwd=cwd,
                    ),
                }
            )
        )

    def _with_rust_target(self, steps: Steps[Step], target: str | None) -> Steps[Step]:
        if not target:
            return steps
        others = list(steps)
        steps.add(
            {
                "rust-target": Step(
                    lambda: self._rust_run(f"rustup target add {target}"),
                    help="Add the Rust target to the toolchain",
                )
            }
        )
        for name in others:
            steps.extend(name, after="rust-target")
        return steps

    def _get_update_steps(self, **options: object) -> UpdateSteps:
        project = partial(UpdateStep, at="project", parallel=True)
        steps = (
            super()
            ._get_update_steps(**options)
            .replace("apply-migrations", run=self._migrate_after_update)
            .add(
                {
                    # in a phase before project, so rust-version-check reads the new toolchain
                    "rustup": UpdateStep(
                        self._update_rustup,
                        tier="tools",
                        at="tools",
                        # mise installs Rust through rustup, and rustup races on a concurrent run
                        machine_lock=MISE_MACHINE_LOCK,
                    ),
                    "cargo-update": project(lambda: self._rust_run("cargo update")),
                    "rust-version-check": project(
                        lambda: check_rust_version_matches_stable(
                            self.ctx, cwd=project_cwd(self.rust_project_dir)
                        ),
                        help="Warn when the project's Rust differs from stable",
                    ),
                }
            )
        )
        # right after mise-upgrade, which provides rustup, and before the uv tools batch
        for name in ("uv-python-upgrade", "uv-tool-upgrade"):
            steps.extend(name, after="rustup")
        return steps

    def _get_cargo(self) -> dict[str, Any]:
        return tomllib.loads(self._cargo_toml().read_text(encoding="utf-8"))

    def _get_cargo_package(self) -> dict[str, Any]:
        package = self._get_cargo().get("package")
        if package is None:
            raise ValueError(
                f"{self._cargo_toml().as_posix()} has no [package]: point rust_project_dir "
                "at the crate's folder"
            )
        return package

    def _workspace_cargo_toml(self) -> Path:
        # cargo's own lookup: the nearest manifest at or above the crate that has [workspace]
        crate_dir = self._cargo_toml().resolve().parent
        for directory in folder_and_parents(crate_dir):
            manifest = directory / CARGO_TOML
            if _declares_cargo_workspace(manifest):
                return _relative_to_cwd(manifest)
        raise ValueError(
            f"{self._cargo_toml().as_posix()} inherits its version, but no Cargo.toml at or "
            "above it has [workspace]"
        )

    def _version_cargo_toml(self) -> tuple[Path, str]:
        version = self._get_cargo_package().get("version")
        if isinstance(version, dict) and version.get("workspace") is True:
            return self._workspace_cargo_toml(), "workspace.package"
        return self._cargo_toml(), "package"

    def _get_version_from_cargo_toml(self) -> str:
        manifest, section = self._version_cargo_toml()
        table: Any = tomllib.loads(manifest.read_text(encoding="utf-8"))
        for key in section.split("."):
            table = table.get(key, {})
        version = table.get("version")
        if not isinstance(version, str):
            raise ValueError(f"{manifest.as_posix()} sets no version in [{section}]")
        return version

    def _get_package_name_from_cargo_toml(self) -> str:
        return self._get_cargo_package()["name"]

    @property
    def _package_name(self) -> str:
        return self._get_package_name_from_cargo_toml()

    def _get_version_sources(self) -> dict[str, Callable[[], str]]:
        return {
            self._cargo_toml().as_posix(): self._get_version_from_cargo_toml,
            **super()._get_version_sources(),
        }

    def _set_version(self, value: str) -> None:
        super()._set_version(value)
        self._set_version_in_cargo_toml(value)
        # a build writes the version into Cargo.lock too, so the lock follows every change back
        if (self._cargo_root() / CARGO_LOCK).is_file():
            self._relock_cargo()

    def _set_version_in_cargo_toml(self, version: str) -> None:
        # pre-3.15-lazy
        import zerv

        version = zerv.render(version=version, output_format="semver")
        cargo_toml, section = self._version_cargo_toml()
        original_version = self._get_version_from_cargo_toml()
        content = _set_version_in_section(cargo_toml, section, version)
        if self.ctx.dry_run:
            echo_would_set_version(version, cargo_toml)
            return
        cargo_toml.write_text(content, encoding="utf-8")
        console.success(
            f"{cargo_toml.as_posix()}: update [bold]{self._package_name}[/bold] "
            f"version {original_version} => {version}",
            highlight=False,
        )


def _set_version_in_section(manifest: Path, section: str, version: str) -> str:
    content = manifest.read_text(encoding="utf-8")
    header = re.search(rf"^\[{re.escape(section)}\][ \t]*$", content, flags=re.MULTILINE)
    start = header.end() if header else len(content)
    next_header = re.search(r"^[ \t]*\[", content[start:], flags=re.MULTILINE)
    end = start + next_header.start() if next_header else len(content)
    body, count = re.subn(
        r'(^[ \t]*version[ \t]*=[ \t]*)"[^"]*"',
        rf'\g<1>"{version}"',
        content[start:end],
        count=1,
        flags=re.MULTILINE,
    )
    if count == 0:
        raise ValueError(f'{manifest.as_posix()} has no version = "..." line in [{section}]')
    return content[:start] + body + content[end:]


def _declares_cargo_workspace(manifest: Path) -> bool:
    return manifest.exists() and "workspace" in tomllib.loads(manifest.read_text(encoding="utf-8"))


def _relative_to_cwd(path: Path) -> Path:
    try:
        return path.relative_to(Path.cwd().resolve())
    except ValueError:
        return path
