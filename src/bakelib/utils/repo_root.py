from pathlib import Path

GIT_ENTRY = ".git"


def find_git_root(directory: Path) -> Path | None:
    # a .git file marks a worktree or submodule root as well as a .git directory does
    return next(
        (path for path in (directory, *directory.parents) if (path / GIT_ENTRY).exists()), None
    )


def is_non_root_bakebook_dir(directory: Path) -> bool:
    git_root = find_git_root(directory)
    return git_root is not None and git_root != directory


def folder_in_repo(directory: Path) -> str:
    directory = directory.resolve()
    git_root = find_git_root(directory)
    if git_root is None or git_root == directory:
        return ""
    return directory.relative_to(git_root).as_posix()
