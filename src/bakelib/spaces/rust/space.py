import re
import shutil
import subprocess
import tomllib
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

import typer

from bake import Context, StrOrNoneCompletedProcess, console, style
from bakelib.spaces.base import (
    BaseSpace,
    LintSteps,
    SetupDevStep,
    SetupDevSteps,
    UpdateStep,
    UpdateSteps,
)
from bakelib.spaces.base.machine_lock import RUSTUP_MACHINE_LOCK

if TYPE_CHECKING:
    from tenacity import RetryCallState

_RUSTUP_ERROR_66 = "os error 66"
CARGO_TOML = "Cargo.toml"


def check_rust_version_matches_stable(ctx: Context):
    current_rust = ctx.run(
        "rustc --version",
        echo=False,
        stream=False,
        capture_output=True,
        clean_capture_output=False,  # outputs are compared byte-for-byte below
    )
    stable_rust = ctx.run(
        "rustup run stable rustc --version",
        echo=False,
        stream=False,
        capture_output=True,
        clean_capture_output=False,
    )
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


def _cleanup_rustup_temp_dirs() -> None:
    rustup_dir = Path.home() / ".rustup"
    for dir_path in (rustup_dir / "tmp", rustup_dir / "downloads"):
        if not dir_path.exists():
            continue
        try:
            shutil.rmtree(dir_path)
        except FileNotFoundError:
            # another xdist worker's rmtree won the race between
            # exists() and ours on the same real dirs (CI flake)
            continue
        console.echo(f"Removed {dir_path}", highlight=False)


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
) -> None:
    # bulk-clean stale extraction dirs first: rustup's own startup cleanup
    # walks them file-by-file and can stall for minutes
    _cleanup_rustup_temp_dirs()

    def _attempt() -> StrOrNoneCompletedProcess:
        return run_fn(
            "rustup update",
            timeout=timeout,
            stream=False,
            capture_output=True,
            check=False,
        )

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
    if stderr:
        console.echo(stderr, highlight=False)
    raise typer.Exit(result.returncode)


class RustSpace(BaseSpace):
    def _get_gitignore_templates(self) -> set[str]:
        return super()._get_gitignore_templates() | {"Rust"}

    def _get_gitignore_lines(self) -> set[str]:
        # rust-analyzer's project file, which github/gitignore's Rust template leaves out
        return super()._get_gitignore_lines() | {"rust-project.json"}

    def _get_mise_tools(self) -> set[str]:
        return super()._get_mise_tools() | {
            "aqua:cargo-bins/cargo-binstall",
            "aqua:rust-lang/rustup",
            "cargo:cargo-audit",
            "cargo:cargo-sort",
            "cargo:cargo-tarpaulin",
        }

    def _get_required_cli_tools(self) -> dict[str, set[Path] | None]:
        tools = super()._get_required_cli_tools()
        tools["rustup"] = None
        tools["rustc"] = None
        tools["cargo"] = None
        tools["cargo-audit"] = None
        tools["cargo-binstall"] = None
        tools["cargo-tarpaulin"] = None
        return tools

    def _get_setup_dev_steps(self) -> SetupDevSteps:
        # rustup races on a concurrent run in another bake process
        rustup = SetupDevStep(
            self._setup_rustup,
            tier="tools",
            at="tools",
            parallel=True,
            machine_lock=RUSTUP_MACHINE_LOCK,
        )
        return super()._get_setup_dev_steps().add({"rustup": rustup})

    def _setup_rustup(self) -> None:
        run_rustup_update(self.ctx.run)
        self.ctx.run("rustup install stable")

    def _get_ci_cache_paths(self) -> set[str]:
        return super()._get_ci_cache_paths() | {
            "~/.cargo/registry/index",
            "~/.cargo/registry/cache",
            "~/.cargo/git/db",
            "target",
        }

    def _get_ci_cache_key_files(self) -> set[str]:
        return super()._get_ci_cache_key_files() | {"Cargo.lock"}

    def _get_lint_steps(self) -> LintSteps:
        formatter = partial(self._command_lint_step, tier="fast", at="format")
        return (
            super()
            ._get_lint_steps()
            .add(
                {
                    "cargo-sort": formatter("cargo sort"),
                    "cargo-fmt": formatter(
                        "cargo +nightly fmt -- --check || (cargo +nightly fmt && exit 1)"
                    ),
                    "clippy": self._command_lint_step(
                        "cargo +nightly clippy --all-targets --all-features -- -D warnings",
                        at="check",
                        parallel=True,
                    ),
                }
            )
        )

    def _get_update_steps(self) -> UpdateSteps:
        project = partial(UpdateStep, at="project", parallel=True)
        steps = (
            super()
            ._get_update_steps()
            .add(
                {
                    # at a checkpoint before project, so rust-version-check reads the new toolchain
                    "rustup": UpdateStep(
                        lambda: run_rustup_update(self.ctx.run),
                        tier="tools",
                        at="tools",
                        machine_lock=RUSTUP_MACHINE_LOCK,
                    ),
                    "cargo-update": project(lambda: self.ctx.run("cargo update")),
                    "rust-version-check": project(
                        lambda: check_rust_version_matches_stable(self.ctx)
                    ),
                }
            )
        )
        # right after mise-upgrade, which provides rustup, and before the uv tools batch
        for name in ("uv-python-upgrade", "uv-tool-upgrade"):
            steps.extend(name, after="rustup")
        return steps

    def _get_cargo(self) -> dict[str, Any]:
        cargo_toml = Path(CARGO_TOML)
        return tomllib.loads(cargo_toml.read_text())

    def _get_version_from_cargo_toml(self) -> str:
        return self._get_cargo()["package"]["version"]

    def _get_package_name_from_cargo_toml(self) -> str:
        return self._get_cargo()["package"]["name"]

    @property
    def _package_name(self) -> str:
        return self._get_package_name_from_cargo_toml()

    def _get_version_sources(self) -> dict[str, Callable[[], str]]:
        return {CARGO_TOML: self._get_version_from_cargo_toml, **super()._get_version_sources()}

    def _set_version(self, value: str) -> None:
        super()._set_version(value)
        self._set_version_in_cargo_toml(value)

    def _set_version_in_cargo_toml(self, version: str) -> None:
        # pre-3.15-lazy
        import zerv

        version = zerv.render(version=version, output_format="semver")
        cargo_toml = Path(CARGO_TOML)
        original_version = self._get_version_from_cargo_toml()
        content = cargo_toml.read_text()
        content = re.sub(
            r'(^version\s*=\s*)"[^"]*"',
            rf'\1"{version}"',
            content,
            count=1,
            flags=re.MULTILINE,
        )
        cargo_toml.write_text(content)
        console.echo(
            f"Cargo.toml: update [bold cyan]{self._package_name}[/bold cyan] "
            f"version {original_version} => {version}",
            highlight=False,
        )
