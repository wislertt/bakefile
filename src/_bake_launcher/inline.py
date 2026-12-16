import re
import tomllib
from pathlib import Path
from typing import Any

_INLINE_REGEX = r"(?m)^# /// (?P<type>[a-zA-Z0-9-]+)$\s(?P<content>(^#(| .*)$\s)+)^# ///$"


class InvalidInlineMetadataError(ValueError):
    pass


def read_inline(bakefile_path: Path) -> dict[str, Any] | None:
    script = bakefile_path.read_text(encoding="utf-8")
    name = "script"
    matches = [m for m in re.finditer(_INLINE_REGEX, script) if m.group("type") == name]

    if len(matches) > 1:
        raise ValueError(f"Multiple {name} blocks found")
    if len(matches) == 1:
        content = "".join(
            line[2:] if line.startswith("# ") else line[1:]
            for line in matches[0].group("content").splitlines(keepends=True)
        )
        return tomllib.loads(content)
    return None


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
