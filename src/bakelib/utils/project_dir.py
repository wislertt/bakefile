from pathlib import Path

ROOT_PROJECT_DIRS = ("", ".")


def in_project_dir(project_dir: str, name: str) -> str:
    if project_dir in ROOT_PROJECT_DIRS:
        return name
    return (Path(project_dir) / name).as_posix()


def project_cwd(project_dir: str) -> str | None:
    return None if project_dir in ROOT_PROJECT_DIRS else Path(project_dir).as_posix()


def folder_and_parents(folder: str | Path) -> list[Path]:
    directory = Path(folder or ".")
    return [directory, *directory.parents]


def find_up(project_dir: str, name: str) -> str:
    # a workspace keeps its lockfile, target/ and .venv at its root, above the member
    for candidate in folder_and_parents(project_dir):
        if (candidate / name).exists():
            return in_project_dir(candidate.as_posix(), name)
    return in_project_dir(project_dir, name)
