import re
import tomllib


def exclude_args(untracked: list[str], pyproject_text: str) -> list[str]:
    # a glob also matches from inside src, so a root new.py would hide src/new.py
    paths = [path for path in untracked if path.startswith("src/")]
    if not paths:
        return []
    config = tomllib.loads(pyproject_text).get("tool", {}).get("complexipy", {})
    # no working escape for a glob character in a path, so "?" stands for each
    globs = [
        re.sub(r"[^A-Za-z0-9._/-]", "?", path) + ("**" if path.endswith("/") else "")
        for path in paths
    ]
    # --exclude on the command line replaces the list in pyproject.toml
    return [f"--exclude={glob}" for glob in [*config.get("exclude", []), *globs]]
