import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer

from bake import Bakebook, Context, command, console
from bakelib.utils.clean_excludes import CleanExcludesHook

if TYPE_CHECKING:
    from pathspec import PathSpec

RUNNING_FILES_ARE_LOCKED = sys.platform == "win32"
# removed whole, so a file inside that matches a skip pattern goes too
REBUILDABLE_FOLDERS = frozenset({".venv", "node_modules", "target"})
_held_until_exit: list[int] = []

# stdlib only, run by the base Python: the venv it deletes may hold the running bake
_REMOVE_AFTER_EXIT = """\
import shutil, sys, time
from pathlib import Path
sys.stdin.buffer.read()
path = Path(sys.argv[1])
for _ in range(300):
    shutil.rmtree(path, ignore_errors=True)
    if not path.exists():
        break
    time.sleep(0.1)
"""


def _skip_msg(path: Path, suffix: str, dry_run: bool) -> None:
    verb = "Would skip" if dry_run else "Skipping"
    console.echo(f"[yellow]~[/yellow] {verb} {suffix}{path}")


def _remove_msg(path: Path, dry_run: bool) -> None:
    verb = "Would remove" if dry_run else "Removing"
    console.echo(f"[red]-[/red] [dim]{verb}[/dim] {path}")


def _should_remove_path(path: Path, dry_run: bool) -> None:
    _remove_msg(path, dry_run)
    if dry_run:
        return

    if path.is_symlink():
        path.unlink(missing_ok=True)
    elif path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def _is_link(path: Path) -> bool:
    # is_symlink() is False for a Windows junction, but one leading elsewhere has another parent
    return path.is_symlink() or path.resolve().parent != path.parent.resolve()


def _goes_or_stays_whole(path: Path) -> bool:
    return (
        not path.is_dir()
        or _is_link(path)
        or path.name in REBUILDABLE_FOLDERS
        or (path / ".git").exists()
        or path.resolve() == Path(sys.prefix).resolve()
    )


def _split_around_skipped(rel_path: str, spec: "PathSpec") -> list[str]:
    folder = Path(rel_path)
    if spec.match_file(rel_path) or _goes_or_stays_whole(folder):
        return [rel_path]
    parts = [
        part
        for child in sorted(folder.iterdir())
        for part in _split_around_skipped(
            f"{child.as_posix()}/" if child.is_dir() and not _is_link(child) else child.as_posix(),
            spec,
        )
    ]
    return parts if any(spec.match_file(part) for part in parts) else [rel_path]


def remove_git_clean_candidates(
    git_clean_dry_run_output: str,
    exclude_patterns: set[str],
    dry_run: bool,
    keep_running_venv: bool = False,
) -> None:
    # pre-3.15-lazy
    import pathspec
    from pathspec.patterns.gitignore.basic import GitIgnoreBasicPattern

    spec = pathspec.PathSpec.from_lines(
        GitIgnoreBasicPattern,
        exclude_patterns,
    )

    running_venv = Path(sys.prefix).resolve()
    removes_running_venv: Path | None = None

    candidates = [
        line.strip().removeprefix("Would remove ").strip()
        for line in git_clean_dry_run_output.splitlines()
        if line.strip().startswith("Would remove ")
    ]

    for rel_path in (part for path in candidates for part in _split_around_skipped(path, spec)):
        path = Path(rel_path)

        if spec.match_file(rel_path):
            _skip_msg(path, "", dry_run)
            continue

        if path.is_dir() and (path / ".git").exists():
            _skip_msg(path, "git repository ", dry_run)
            continue

        if running_venv.is_relative_to(path.resolve()):
            if keep_running_venv:
                _skip_msg(path, "running venv ", dry_run)
            else:
                removes_running_venv = path
            continue

        _should_remove_path(path, dry_run)

    if removes_running_venv is not None:
        _remove_running_venv(removes_running_venv, dry_run)


def _remove_running_venv(path: Path, dry_run: bool) -> None:
    # a symlink is unlinked, never followed, so the helper only gets a real venv
    if RUNNING_FILES_ARE_LOCKED and not dry_run and not path.is_symlink():
        _remove_msg(path, dry_run)
        _remove_after_exit(path)
        return
    _should_remove_path(path, dry_run)
    if not dry_run:
        _exit_without_running_venv()


def _remove_after_exit(path: Path) -> None:
    # the helper reads stdin to EOF, which comes once this process exits and closes the write end
    read_end, write_end = os.pipe()
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(
        [
            getattr(sys, "_base_executable", sys.executable),
            "-I",
            "-c",
            _REMOVE_AFTER_EXIT,
            str(path.resolve()),
        ],
        stdin=read_end,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
        start_new_session=sys.platform != "win32",
    )
    os.close(read_end)
    _held_until_exit.append(write_end)


def _exit_without_running_venv() -> None:
    sys.stdout.flush()
    sys.stderr.flush()
    # modules still unloaded (lazy imports on 3.15) are gone with the venv, so exit before any loads
    os._exit(0)


def list_git_clean_candidates(ctx: Context) -> str:
    # read-only: run even in dry-run so the preview lists each path
    # quotePath=false keeps non-ASCII names raw; git would octal-escape and quote them
    return ctx.run(
        "git -c core.quotePath=false clean -fdX -n",
        stream=False,
        echo=True,
        capture_output=True,
        clean_capture_output=False,  # output is parsed as path lines
        dry_run=False,
    ).stdout


class CleanUtils(Bakebook, CleanExcludesHook):
    def _get_local_files(self) -> set[str]:
        return {
            ".env",
            ".env.local",
            "*.local.toml",
            "*.local.md",
            # *.local.toml matches it too, but Orca copies only literal paths into a worktree
            "fnox.local.toml",
            ".claude/settings.local.json",
        }

    def _get_default_exclude_patterns(self) -> set[str]:
        return {
            *super()._get_default_exclude_patterns(),
            *self._get_local_files(),
            ".local",
            "*.local",
            "*.local.*",
            ".scratch",
            ".worktrees",
            ".claude/worktrees",
        }

    def _clean(
        self,
        exclude_patterns: list[str] | None,
        default_excludes: bool,
        keep_running_venv: bool,
    ):
        git_clean_dry_run_output = list_git_clean_candidates(self.ctx)

        exclude_patterns: set[str] = set(exclude_patterns if exclude_patterns else [])

        if default_excludes:
            exclude_patterns |= self._get_default_exclude_patterns()

        console.err.print(f"Exclude patterns: {exclude_patterns}")

        remove_git_clean_candidates(
            git_clean_dry_run_output=git_clean_dry_run_output,
            exclude_patterns=exclude_patterns,
            dry_run=self.ctx.dry_run,
            keep_running_venv=keep_running_venv,
        )

    @command(help="Clean gitignored files with optional exclusions")
    def clean(
        self,
        exclude_patterns: Annotated[
            list[str] | None,
            typer.Option(
                "--exclude-patterns",
                "-e",
                help="Patterns to exclude",
            ),
        ] = None,
        remove_all: Annotated[
            bool,
            typer.Option(
                "--all",
                "-a",
                help="Also remove the default excludes (printed as Exclude patterns)",
            ),
        ] = False,
    ) -> None:
        self._clean(
            exclude_patterns=exclude_patterns,
            default_excludes=not remove_all,
            keep_running_venv=False,
        )
