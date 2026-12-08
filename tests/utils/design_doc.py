import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from bakelib.managed_content import ManagedFile
from bakelib.managed_content.engine import template_blocks, template_hooks

PLANNED_MARK = "(planned)"
FILLED_BY = "Filled by"
_FILE_HEADING = re.compile(r"### `(?P<path>[^`]+)`(?P<rest>.*)")
_DOC_ITEM = re.compile(r"\b(?P<kind>block|hook) `(?P<name>[^`]+)`")
_KINDS = {"block": "Editable block", "hook": "Template hook"}
IN_DOC_ONLY = "is in the design doc, not in the code"
IN_CODE_ONLY = "is in the code, not in the design doc"


@dataclass
class _DocFile:
    planned: bool
    has_parts: bool = False
    built_names: dict[str, set[str]] = field(
        default_factory=lambda: {kind: set() for kind in _KINDS}
    )
    planned_names: dict[str, set[str]] = field(
        default_factory=lambda: {kind: set() for kind in _KINDS}
    )


def design_doc_differences(doc: str, managed_files: Mapping[str, ManagedFile]) -> list[str]:
    doc_files = _doc_files(doc)
    differences: list[str] = []
    for path in sorted(doc_files.keys() | managed_files.keys()):
        doc_file = doc_files.get(path)
        managed_file = managed_files.get(path)
        if doc_file is None:
            differences.append(f"{path}: managed file {IN_CODE_ONLY}")
        elif doc_file.planned:
            continue
        elif managed_file is None:
            differences.append(f"{path}: managed file {IN_DOC_ONLY}")
        else:
            differences += _part_differences(path, doc_file, managed_file)
    return differences


def _part_differences(path: str, doc_file: _DocFile, managed_file: ManagedFile) -> list[str]:
    source = managed_file.read_template()
    declared = {
        "block": template_blocks(source),
        "hook": list(template_hooks(managed_file.key_for(path), source)),
    }
    differences: list[str] = []
    for kind, label in _KINDS.items():
        built = doc_file.built_names[kind]
        planned = doc_file.planned_names[kind]
        differences += [
            f"{path}: {label} `{name}` {IN_DOC_ONLY}"
            for name in sorted(built - set(declared[kind]))
        ]
        differences += [
            f"{path}: {label} `{name}` {IN_CODE_ONLY}"
            for name in declared[kind]
            if name not in built | planned
        ]
    return differences


def _doc_files(doc: str) -> dict[str, _DocFile]:
    files: dict[str, _DocFile] = {}
    current: _DocFile | None = None
    filled_by: int | None = None
    for line in doc.splitlines():
        if line.startswith("#"):
            heading = _FILE_HEADING.fullmatch(line)
            current, filled_by = None, None
            if heading:
                current = _DocFile(planned=PLANNED_MARK in heading["rest"])
                files[heading["path"]] = current
            continue
        if current is None or not line.startswith("|"):
            filled_by = None
            continue
        cells = _cells(line)
        if FILLED_BY in cells:
            filled_by = cells.index(FILLED_BY)
            current.has_parts = True
        elif filled_by is not None and filled_by < len(cells):
            names = current.planned_names if PLANNED_MARK in line else current.built_names
            for item in _DOC_ITEM.finditer(cells[filled_by]):
                names[item["kind"]].add(item["name"])
    # a file heading with no parts table, such as the link `.claude/CLAUDE.md`, is not managed
    return {path: doc_file for path, doc_file in files.items() if doc_file.has_parts}


def table_under(text: str, heading: str) -> list[list[str]]:
    _, found, rest = f"\n{text}".partition(f"\n{heading}\n")
    assert found, f"no heading {heading!r}"
    rows: list[list[str]] = []
    for line in rest.lstrip("\n").splitlines():
        if not line.startswith("|"):
            break
        cells = _cells(line)
        if not all(set(cell) <= {"-", ":"} for cell in cells):
            rows.append(cells)
    return rows


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip("|").split("|")]
