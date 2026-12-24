import os
import shutil
import subprocess
import sys
import unicodedata
from collections.abc import Callable, Collection
from pathlib import Path
from typing import Annotated

import typer

from bake import Bakebook, Context, command, console
from bake.ui.look import result_line, start_line
from bake.ui.rows import echo_line
from bake.ui.run.waiting import waiting
from bakelib.utils.clean_excludes import CleanExcludesHook

RUNNING_FILES_ARE_LOCKED = sys.platform == "win32"
# removed whole, so a file inside that matches a skip pattern goes too
REBUILDABLE_FOLDERS = frozenset({".venv", "node_modules", "target"})
LIST_IGNORED_COMMAND = "git ls-files --others --ignored --exclude-standard --directory -z"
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


def _echo_kept(path: Path, reason: str = "") -> None:
    note = f"kept, {reason}" if reason else "kept"
    echo_line(result_line(str(path), status="skipped", note=note))


def _echo_removed(path: Path) -> None:
    echo_line(result_line(str(path), note="removed"))


def _should_remove_path(path: Path, dry_run: bool) -> None:
    if dry_run:
        echo_line(start_line(str(path), None, note="would remove"))
        return
    with waiting(str(path), start_row=False) as wait:
        wait.shows_row = False
        _remove(path)
    _echo_removed(path)


def _remove(path: Path) -> None:
    if path.is_symlink():
        path.unlink(missing_ok=True)
    elif path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def _is_link(path: Path) -> bool:
    # is_symlink() is False for a Windows junction, but one leading elsewhere has another parent
    return path.is_symlink() or path.resolve().parent != path.parent.resolve()


def _is_git_repository(path: Path) -> bool:
    return (path / ".git").exists() and not _is_link(path)


def _holds_git_repository(folder: Path) -> bool:
    return any(".git" in (*folders, *files) for _, folders, files in os.walk(folder))


def _goes_or_stays_whole(path: Path) -> bool:
    if not path.is_dir() or _is_link(path) or _is_git_repository(path):
        return True
    is_venv_or_rebuildable = (
        path.name in REBUILDABLE_FOLDERS or path.resolve() == Path(sys.prefix).resolve()
    )
    return is_venv_or_rebuildable and not _holds_git_repository(path)


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _split_around_skipped(rel_path: str, is_excluded: Callable[[str], bool]) -> list[str]:
    folder = Path(rel_path)
    if is_excluded(rel_path) or _goes_or_stays_whole(folder):
        return [rel_path]
    parts = [
        part
        for child in sorted(folder.iterdir())
        for part in _split_around_skipped(
            f"{child.as_posix()}/" if child.is_dir() and not _is_link(child) else child.as_posix(),
            is_excluded,
        )
    ]
    keeps_a_part = any(is_excluded(part) or _is_git_repository(Path(part)) for part in parts)
    return parts if keeps_a_part else [rel_path]


def _exclude_matcher(
    exclude_patterns: set[str], excluded_folders: Collection[str]
) -> Callable[[str], bool]:
    # pre-3.15-lazy
    import pathspec
    from pathspec.patterns.gitignore.basic import GitIgnoreBasicPattern

    # compared as paths: a folder's name can hold what gitignore syntax reads otherwise
    folders = tuple(f"{_nfc(folder)}/" for folder in excluded_folders)
    spec = pathspec.PathSpec.from_lines(GitIgnoreBasicPattern, map(_nfc, exclude_patterns))

    def is_excluded(rel_path: str) -> bool:
        path = _nfc(rel_path)
        return f"/{path}/".startswith(folders) or spec.match_file(path)

    return is_excluded


def remove_git_clean_candidates(
    candidates: list[str],
    exclude_patterns: set[str],
    dry_run: bool,
    keep_running_venv: bool = False,
    excluded_folders: Collection[str] = (),
) -> None:
    is_excluded = _exclude_matcher(exclude_patterns, excluded_folders)
    running_venv = Path(sys.prefix).resolve()
    removes_running_venv: Path | None = None

    for rel_path in (
        part for path in candidates for part in _split_around_skipped(path, is_excluded)
    ):
        path = Path(rel_path)

        if is_excluded(rel_path):
            _echo_kept(path)
            continue

        if path.is_dir() and (path / ".git").exists():
            _echo_kept(path, "git repository")
            continue

        holds_venv = running_venv.is_relative_to(path.resolve())
        in_venv = path.parent.resolve().is_relative_to(running_venv)
        if keep_running_venv and (holds_venv or in_venv):
            _echo_kept(path, "running venv")
            continue

        if holds_venv:
            removes_running_venv = path
            continue

        _should_remove_path(path, dry_run)

    if removes_running_venv is not None:
        _remove_running_venv(removes_running_venv, dry_run)


def _remove_running_venv(path: Path, dry_run: bool) -> None:
    if dry_run:
        _should_remove_path(path, dry_run)
        return
    # a symlink is unlinked, never followed, so the helper only gets a real venv
    if RUNNING_FILES_ARE_LOCKED and not path.is_symlink():
        echo_line(start_line(str(path), None, note="removed once bake exits"))
        _remove_after_exit(path)
        return
    # rendered first: rich may import a module, and those go with the venv
    with console.out.capture() as removed:
        _echo_removed(path)
    _remove(path)
    sys.stdout.write(removed.get())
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


def _as_stored(path: Path) -> list[Path]:
    if not os.path.lexists(path):
        return [path]
    # macOS and Windows open a file by another letter case of its name; hard links give several
    found = path.lstat()
    return [child for child in path.parent.iterdir() if os.path.samestat(child.lstat(), found)]


def _is_ignored_bakefile(ctx: Context, bakefile: Path) -> bool:
    # git refuses a path that goes through a symlinked folder
    paths = _as_stored(bakefile.parent.resolve() / bakefile.name)
    return bool(
        ctx.run(
            [
                *("git", "--literal-pathspecs", "ls-files"),
                *("--others", "--ignored", "--exclude-standard", "--", *map(str, paths)),
            ],
            stream=False,
            echo=False,
            capture_output=True,
            check=False,
            dry_run=False,
        ).stdout
    )


def _is_in_ignored_folder(ctx: Context) -> bool:
    # --no-index: a tracked file in the folder would hide that git ignores the rest
    return (
        ctx.run(
            # "." would match a contents pattern such as *; at a repo root git refuses ../name
            ["git", "check-ignore", "--quiet", "--no-index", f"../{Path.cwd().name}"],
            stream=False,
            echo=False,
            capture_output=True,
            check=False,
            dry_run=False,
        ).returncode
        == 0
    )


def list_git_clean_candidates(ctx: Context) -> list[str]:
    bakefile = ctx.obj.resolve_bakefile_path()
    if bakefile is not None and _is_ignored_bakefile(ctx, bakefile):
        console.skip(
            f"Skipping clean: git ignores {bakefile.name}, so it can ignore other source here too",
            stderr=False,
            **console.VERBATIM,
        )
        return []
    if _is_in_ignored_folder(ctx):
        console.skip(
            "Skipping clean: git ignores this whole folder, source included",
            stderr=False,
            **console.VERBATIM,
        )
        return []
    # read-only: run even in dry-run so the preview lists each path
    listing = ctx.run(
        LIST_IGNORED_COMMAND,
        stream=False,
        echo=True,
        capture_output=True,
        clean_capture_output=False,  # output is parsed as NUL-separated paths
        dry_run=False,
    ).stdout
    candidates: list[str] = []
    for path in filter(None, listing.split("\0")):
        # git lists the folder it runs in as ./ when all its files are ignored
        if Path(path) == Path():
            continue
        # git lists a folder that holds only ignored files, then each of those files
        if not (candidates and candidates[-1].endswith("/") and path.startswith(candidates[-1])):
            candidates.append(path)
    return candidates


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
        candidates = list_git_clean_candidates(self.ctx)

        typed = set(exclude_patterns or [])
        defaults = self._get_default_exclude_patterns() if default_excludes else set()
        # an override may have taken a folder out of the default excludes
        excluded_folders = self._get_excluded_folders() & defaults

        patterns = ", ".join(sorted(typed | defaults)) or "none"
        echo_line(start_line("Exclude patterns", None, note=patterns), stderr=True)

        remove_git_clean_candidates(
            candidates=candidates,
            exclude_patterns=typed | (defaults - excluded_folders),
            excluded_folders=excluded_folders,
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
