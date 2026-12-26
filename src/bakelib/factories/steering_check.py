import re
from collections.abc import Callable, Collection, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

from bakelib.utils._checks import gitignored, report_problems, tracked

from .steering import (
    AGENTS_MD,
    AGENTS_POINTERS,
    AGENTS_RULES,
    CODING_STANDARDS_MD,
    DEBRIEF_LABELS,
    DEBRIEF_MD,
    GLOSSARY_MAP,
    RETIRED_DEBRIEF_LABELS,
    SECTION_HEADING,
    STEERING_MD,
    Load,
)

MAP_HEADING = "## Steering map"
DOC_SUFFIXES = (".md", ".mdx")
READ_LINE = "Read"
SET_LINE = "Set"
READMES = ":(glob)**/README.md"
SECTION_FIXES = {
    AGENTS_POINTERS: "a section of its own goes in a pointed doc, with one line here",
    AGENTS_RULES: "group rules with `###`, or move the section to a pointed doc",
}
_NOTE = re.compile(r"- \*\*(?P<label>[^*]+)\*\*: \S.*")
_LINK = re.compile(r"\]\(\./([^)\s#]+)")
_TABLE = re.compile(r"(?:^\|.*\n)+", re.MULTILINE)
_ROW = re.compile(r"^\|(?P<file>[^|]*)\|(?P<load>[^|]*)\|", re.MULTILINE)
_FENCE = re.compile(r"^(```|~~~).*?^\1", re.MULTILINE | re.DOTALL)
_PRINCIPLES = re.compile(r"^## Principles[ \t]*$", re.MULTILINE)
_SPAN = re.compile(r"`([^`\n]+)`")
# a placeholder, pattern, command or code expression, never a literal path
_NOT_A_PATH = re.compile(r"[\s<>*?{}\[\]$~|=:@…,;()'\"]")
_EXTENSIONS = frozenset(
    {
        "md",
        "mdx",
        "txt",
        "rst",
        "py",
        "pyi",
        "toml",
        "yaml",
        "yml",
        "json",
        "jsonc",
        "lock",
        "ini",
        "cfg",
        "env",
        "sh",
        "js",
        "mjs",
        "cjs",
        "ts",
        "tsx",
        "jsx",
        "css",
        "html",
        "sql",
        "rs",
        "go",
    }
)

_LOADS = {load.value: load for load in Load}

RepoText = Callable[[str, str], str]
BlockLines = tuple[int, str]


@dataclass(frozen=True)
class CharLimit:
    setting: str
    chars: int


@dataclass(frozen=True)
class MapRow:
    paths: tuple[str, ...]
    load: Load | None


def check_steering(
    root: Path,
    repo_text: RepoText,
    *,
    pushed_limit: CharLimit,
    standards_limit: CharLimit,
    debriefs: list[Path],
    blocks: Mapping[str, BlockLines],
    labels: Collection[str] = (),
) -> None:
    report_problems(
        [
            *_problems(root, repo_text, pushed_limit, standards_limit),
            *_section_problems(blocks),
            *(p for debrief in debriefs for p in _debrief_problems(root, debrief, labels)),
        ]
    )


def check_design_principles(root: Path, path: str, limit: CharLimit) -> None:
    report_problems(
        [*_char_limit_problems(root, {path: limit}), *_unreached_principles_problems(root)]
    )


def _unreached_principles_problems(root: Path) -> Iterator[str]:
    agents = root / AGENTS_MD
    text = agents.read_text(encoding="utf-8") if agents.is_file() else ""
    pointers = set(_doc_pointers(root, text))
    for readme in tracked(root, READMES):
        if readme not in pointers and _has_principles(root / readme):
            yield (
                f"{readme}: has a `## Principles` section and no pointer in {AGENTS_MD}; add a "
                f'line such as "Read `{readme}` before <case>" there'
            )


def _has_principles(readme: Path) -> bool:
    # git still lists a file deleted from disk
    if not readme.is_file():
        return False
    text = readme.read_text(encoding="utf-8", errors="replace")
    return bool(_PRINCIPLES.search(_FENCE.sub("", text)))


def _section_problems(blocks: Mapping[str, BlockLines]) -> Iterator[str]:
    # the repo adds no section of its own: a `##` heading inside a block fails
    for name, (first, text) in blocks.items():
        if name not in SECTION_FIXES:
            continue
        for offset, line in enumerate(text.splitlines()):
            if line.startswith(SECTION_HEADING):
                yield (
                    f"{AGENTS_MD}:{first + offset}: a `##` heading in block {name!r}; "
                    f"{SECTION_FIXES[name]}"
                )


def _problems(
    root: Path, repo_text: RepoText, pushed_limit: CharLimit, standards_limit: CharLimit
) -> Iterator[str]:
    steering = root / STEERING_MD
    steering_text = steering.read_text(encoding="utf-8") if steering.is_file() else ""
    rows = _rows(steering_text)
    pushed = {AGENTS_MD, *(p for row in rows if row.load is Load.PUSHED for p in row.paths)}
    limits = {**dict.fromkeys(sorted(pushed), pushed_limit), CODING_STANDARDS_MD: standards_limit}
    yield from _char_limit_problems(root, limits)
    mapped = [p for row in rows for p in row.paths]
    files = dict.fromkeys([AGENTS_MD, *(p for p in mapped if (root / p).is_file())])
    texts = {path: _read(root, path, repo_text) for path in files}
    yield from _dead_path_problems(root, texts)
    yield from _unmapped_problems(root, texts[AGENTS_MD], mapped)
    repo_rows = (
        texts[STEERING_MD] if STEERING_MD in texts else repo_text(STEERING_MD, steering_text)
    )
    yield from _unreachable_problems(root, _pointed(steering_text, repo_rows))


def _pointed(steering_text: str, repo_rows: str) -> list[str]:
    # bake's example repo row is checked only once the repo edits the block
    rows = [*_rows(_first_table_of_the_map(steering_text)), *_rows(repo_rows)]
    return list(dict.fromkeys(p for row in rows if row.load is Load.POINTED for p in row.paths))


def _first_table_of_the_map(steering_text: str) -> str:
    _, _, tables = steering_text.partition(f"\n{MAP_HEADING}\n")
    table = _TABLE.search(tables)
    return table[0] if table else ""


def _rows(text: str) -> list[MapRow]:
    head, found, table = text.partition(f"\n{MAP_HEADING}\n")
    table = table if found else head
    rows = []
    for match in _ROW.finditer(table):
        load = match["load"].strip()
        if load in ("Load", "") or set(load) == {"-"}:
            continue
        paths = tuple(span for span in _SPAN.findall(match["file"]) if not _NOT_A_PATH.search(span))
        rows.append(MapRow(paths, _LOADS.get(load)))
    return rows


def _char_limit_problems(root: Path, limits: dict[str, CharLimit]) -> Iterator[str]:
    for path, limit in limits.items():
        file = root / path
        if not file.is_file():
            continue
        size = len(file.read_text(encoding="utf-8"))
        if size > limit.chars:
            yield (
                f"{path}: {size:,} characters, over the limit of {limit.chars:,}; cut text or "
                f"move it to a pointed doc, or raise {limit.setting} in bakefile.py"
            )


def _read(root: Path, path: str, repo_text: RepoText) -> str:
    file = root / path
    return repo_text(path, file.read_text(encoding="utf-8")) if file.is_file() else ""


def _dead_path_problems(root: Path, texts: dict[str, str]) -> Iterator[str]:
    dead = {
        path: [
            p for p in _repo_paths(root, text, at_root=path == AGENTS_MD) if not (root / p).exists()
        ]
        for path, text in texts.items()
    }
    ignored = gitignored(root, sorted({p for paths in dead.values() for p in paths}))
    for path, paths in dead.items():
        for p in paths:
            if p not in ignored:
                yield f"{path}: `{p}` does not exist; fix the path or drop it"


def _repo_paths(root: Path, text: str, *, at_root: bool) -> list[str]:
    spans = _SPAN.findall(_FENCE.sub("", text))
    return list(dict.fromkeys(span for span in spans if _is_repo_path(root, span, at_root)))


def _is_repo_path(root: Path, span: str, at_root: bool) -> bool:
    if _NOT_A_PATH.search(span) or span.startswith(("/", "-")):
        return False
    first = span.split("/", 1)[0]
    if first in (".", ".."):
        return False
    if "/" in span and (root / first).exists():
        return True
    return at_root and (span.endswith("/") or _has_known_extension(span))


def _has_known_extension(span: str) -> bool:
    stem, dot, extension = span.rsplit("/", 1)[-1].rpartition(".")
    return bool(stem and dot) and extension in _EXTENSIONS


def _unmapped_problems(root: Path, agents: str, mapped: list[str]) -> Iterator[str]:
    covered = set(mapped)
    if GLOSSARY_MAP in covered and (root / GLOSSARY_MAP).is_file():
        covered.update(_LINK.findall((root / GLOSSARY_MAP).read_text(encoding="utf-8")))
    folders = tuple(path for path in covered if path.endswith("/"))
    for pointer in _doc_pointers(root, agents):
        if pointer not in covered and not pointer.startswith(folders):
            yield (
                f"{AGENTS_MD}: points to `{pointer}`, which has no row in the Steering map; add "
                f"one to this repo's own rows in {STEERING_MD}"
            )


def _unreachable_problems(root: Path, pointed: list[str]) -> Iterator[str]:
    if not pointed:
        return
    first = _names(root / AGENTS_MD)
    reached = set(first)
    for name in first:
        # the map names every row, so it would make every row reachable
        if name.endswith(DOC_SUFFIXES) and name != STEERING_MD:
            reached.update(_names(root / name))
    for path in pointed:
        if not any(
            name == path or (path.endswith("/") and name.startswith(path)) for name in reached
        ):
            yield (
                f"{STEERING_MD}: `{path}` is not reachable from {AGENTS_MD}; add a pointer in "
                f"{AGENTS_MD} or in a file it points to, or drop the row if nothing needs the file"
            )


def _names(file: Path) -> list[str]:
    if not file.is_file():
        return []
    return _SPAN.findall(_FENCE.sub("", file.read_text(encoding="utf-8")))


def _doc_pointers(root: Path, agents: str) -> Iterator[str]:
    for span in dict.fromkeys(_SPAN.findall(_FENCE.sub("", agents))):
        if span.endswith(DOC_SUFFIXES) and not _NOT_A_PATH.search(span) and (root / span).is_file():
            yield span


def _debrief_problems(root: Path, debrief: Path, labels: Collection[str]) -> Iterator[str]:
    name = debrief.relative_to(root).as_posix()
    lines = [
        (number, line)
        for number, line in enumerate(debrief.read_text(encoding="utf-8").splitlines(), 1)
        if line.strip()
    ]
    single = {
        kind: [number for number, line in lines if _label(line) == kind]
        for kind in (READ_LINE, SET_LINE)
    }
    for number in single[READ_LINE][1:]:
        yield f"{name}:{number}: a second `{READ_LINE}` line; list every file on one"
    for number in single[SET_LINE][1:]:
        yield f"{name}:{number}: a second `{SET_LINE}` line; keep one"
    skipped = {*single[READ_LINE], *single[SET_LINE]}
    facts = [(number, line) for number, line in lines if number not in skipped]
    for number, line in facts:
        where = f"{name}:{number}"
        label = _label(line)
        if label is None:
            yield f"{where}: not a `- **<Label>**: <fact>` line; rewrite it as one"
        elif label not in {*DEBRIEF_LABELS, *RETIRED_DEBRIEF_LABELS, *labels}:
            yield (
                f"{where}: unknown label `{label}`; use a label from the Labels list "
                f"in {DEBRIEF_MD}"
            )


def _label(line: str) -> str | None:
    match = _NOTE.fullmatch(line)
    return match["label"] if match else None
