from dataclasses import dataclass
from pathlib import Path
from typing import Literal

ResolvedBy = Literal["exact", "walk_up", "global", "global_fallback"]


class TargetDirError(Exception):
    pass


@dataclass(frozen=True)
class BakefileResolution:
    path: Path
    resolved_by: ResolvedBy
    searched: tuple[Path, ...]
    found: bool
    global_path: Path

    @property
    def is_global(self) -> bool:
        return self.resolved_by in ("global", "global_fallback")

    def not_found_message(self) -> str:
        file_name = self.path.name
        if self.resolved_by == "global":
            return (
                f"Global {file_name} not found: {self.path}\nRun `bakefile -g init` to create it."
            )
        if self.resolved_by == "exact":
            searched = f"Searched in: {self.searched[0]}"
        else:
            searched = f"Searched in: {self.searched[0]} and parent directories"
        global_state = "exists" if self.global_path.is_file() else "not found"
        return f"{file_name} not found.\n{searched}\nGlobal: {self.global_path} ({global_state})"


def global_bake_dir(bake_config_dir: Path | None, xdg_config_home: Path | None) -> Path:
    if bake_config_dir is not None:
        return bake_config_dir.expanduser()
    # The XDG Base Directory spec says to ignore relative paths
    if xdg_config_home is not None and xdg_config_home.expanduser().is_absolute():
        return xdg_config_home.expanduser() / "bake"
    return Path.home() / ".config" / "bake"


def target_dir_path(chdir: Path) -> Path:
    if not chdir.exists():
        raise TargetDirError(f"Directory not found: {chdir}")
    if not chdir.is_dir():
        raise TargetDirError(f"Not a directory: {chdir}")
    return chdir.resolve()


def resolve_bakefile_path(
    chdir: Path | None, file_name: str, use_global: bool, global_dir: Path
) -> BakefileResolution:
    global_path = global_dir / file_name
    if use_global:
        return BakefileResolution(
            path=global_path,
            resolved_by="global",
            searched=(global_path.parent,),
            found=global_path.is_file(),
            global_path=global_path,
        )
    if chdir is not None:
        target_dir = target_dir_path(chdir)
        bakefile_path = target_dir / file_name
        return BakefileResolution(
            path=bakefile_path,
            resolved_by="exact",
            searched=(target_dir,),
            found=bakefile_path.is_file(),
            global_path=global_path,
        )
    return _walk_up(start=Path.cwd().resolve(), global_path=global_path)


def _walk_up(start: Path, global_path: Path) -> BakefileResolution:
    file_name = global_path.name
    searched: list[Path] = []
    for directory in (start, *start.parents):
        searched.append(directory)
        candidate = directory / file_name
        if candidate.is_file():
            return BakefileResolution(
                path=candidate,
                resolved_by="walk_up",
                searched=tuple(searched),
                found=True,
                global_path=global_path,
            )
    if global_path.is_file():
        return BakefileResolution(
            path=global_path,
            resolved_by="global_fallback",
            searched=(*searched, global_path.parent),
            found=True,
            global_path=global_path,
        )
    return BakefileResolution(
        path=start / file_name,
        resolved_by="walk_up",
        searched=tuple(searched),
        found=False,
        global_path=global_path,
    )
