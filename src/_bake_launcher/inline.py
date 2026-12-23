import re
import tomllib
from pathlib import Path
from typing import Any

_INLINE_REGEX = r"(?m)^# /// (?P<type>[a-zA-Z0-9-]+)$\s(?P<content>(^#(| .*)$\s)+)^# ///$"


class InvalidInlineMetadataError(ValueError):
    pass


def find_inline(script: str) -> re.Match[str] | None:
    name = "script"
    matches = [m for m in re.finditer(_INLINE_REGEX, script) if m.group("type") == name]

    if len(matches) > 1:
        raise ValueError(f"Multiple {name} blocks found")
    return matches[0] if matches else None


def inline_toml(block: re.Match[str]) -> str:
    return "".join(
        line[2:] if line.startswith("# ") else line[1:]
        for line in block.group("content").splitlines(keepends=True)
    )


def read_inline(bakefile_path: Path) -> dict[str, Any] | None:
    block = find_inline(bakefile_path.read_text(encoding="utf-8"))
    return None if block is None else tomllib.loads(inline_toml(block))


def is_standalone_bakefile(bakefile_path: Path) -> bool:
    inline_metadata = read_inline(bakefile_path)
    if inline_metadata is None:
        return False

    dependencies = inline_metadata.get("dependencies", [])
    if not any(dep.startswith("bakefile") for dep in dependencies):
        raise InvalidInlineMetadataError(
            f"Invalid inline metadata in {bakefile_path}: "
            f"PEP 723 metadata exists but 'bakefile' dependency is missing"
        )
    return True
