import shutil
import sys
from pathlib import Path
from typing import Annotated

import typer

from bake import Bakebook, command, console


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


def remove_git_clean_candidates(
    git_clean_dry_run_output: str,
    exclude_patterns: set[str],
    dry_run: bool,
    keep_running_env: bool = False,
) -> None:
    # pre-3.15-lazy
    import pathspec
    from pathspec.patterns.gitignore.basic import GitIgnoreBasicPattern

    spec = pathspec.PathSpec.from_lines(
        GitIgnoreBasicPattern,
        exclude_patterns,
    )

    for line in git_clean_dry_run_output.splitlines():
        line = line.strip()
        if not line.startswith("Would remove "):
            continue

        rel_path = line.removeprefix("Would remove ").strip()
        path = Path(rel_path)

        if spec.match_file(rel_path):
            _skip_msg(path, "", dry_run)
            continue

        if path.is_dir() and (path / ".git").exists():
            _skip_msg(path, "git repository ", dry_run)
            continue

        # removing the venv bake runs from breaks every later step's imports
        if keep_running_env and Path(sys.prefix).resolve().is_relative_to(path.resolve()):
            _skip_msg(path, "running environment ", dry_run)
            continue

        _should_remove_path(path, dry_run)


class CleanUtils(Bakebook):
    def _get_default_exclude_patterns(self) -> set[str]:
        return {".env", ".scratch", ".local", "*.local", "*.local.*"}

    def _clean(
        self,
        exclude_patterns: list[str] | None,
        default_excludes: bool,
        keep_running_env: bool,
    ):
        results = self.ctx.run(
            "git clean -fdX -n",
            stream=False,
            echo=True,
            capture_output=True,
            clean_capture_output=False,  # output is parsed as path lines
        )

        exclude_patterns: set[str] = set(exclude_patterns if exclude_patterns else [])

        if default_excludes:
            exclude_patterns |= self._get_default_exclude_patterns()

        console.err.print(f"Exclude patterns: {exclude_patterns}")

        remove_git_clean_candidates(
            git_clean_dry_run_output=results.stdout,
            exclude_patterns=exclude_patterns,
            dry_run=self.ctx.dry_run,
            keep_running_env=keep_running_env,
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
        default_excludes: Annotated[
            bool,
            typer.Option(
                help="Apply default exclude patterns "
                "(.env, .cache, .scratch, .local, *.local, *.local.*)"
            ),
        ] = True,
        keep_running_env: Annotated[
            bool,
            typer.Option(help="Keep the virtualenv bake runs from"),
        ] = False,
    ) -> None:
        self._clean(
            exclude_patterns=exclude_patterns,
            default_excludes=default_excludes,
            keep_running_env=keep_running_env,
        )

    @command(help="Clean all gitignored files")
    def clean_all(self) -> None:
        self.ctx.run("git clean -fdX")
