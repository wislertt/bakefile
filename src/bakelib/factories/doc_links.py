import posixpath
import re
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import unquote

from bakelib.utils._checks import gitignored, report_problems, tracked

from .steering_check import READMES

ADRS = ":(glob)docs/adr/*.md"
_LINE_BREAKS = ("softbreak", "hardbreak")
_ELSEWHERE = re.compile(r"[a-zA-Z][a-zA-Z0-9+.-]*:|//|#")


def check_doc_links() -> None:
    report_problems(_problems(Path.cwd()))


def _problems(root: Path) -> Iterator[str]:
    dead = [
        (f"{doc}:{line}", link, path)
        for doc in dict.fromkeys([*tracked(root, READMES), *tracked(root, ADRS)])
        for line, link, path in _dead_links(root, doc)
    ]
    ignored = gitignored(root, sorted({path for _, _, path in dead}))
    for where, link, path in dead:
        if path not in ignored:
            yield f"{where}: links to `{link}`, which does not exist; fix the link or drop it"


def _dead_links(root: Path, doc: str) -> Iterator[tuple[int, str, str]]:
    file = root / doc
    # git still lists a file deleted from disk, and a symlink's links are relative to its target
    if file.is_symlink() or not file.is_file():
        return
    for line, link in _links(file.read_text(encoding="utf-8", errors="replace")):
        path = _repo_path(doc, link)
        if path and not (root / path).exists():
            yield line, unquote(link), path


def _links(text: str) -> Iterator[tuple[int, str]]:
    # pre-3.15-lazy
    from rich.markdown import Markdown

    for block in Markdown(text).parsed:
        line = block.map[0] + 1 if block.map else 1
        parts = block.children or []
        for index, part in enumerate(parts):
            if part.type in _LINE_BREAKS:
                line += 1
            elif part.type == "link_open" and not _footnote(
                parts[index + 1].content, block.content
            ):
                yield line, str(part.attrs["href"])
            elif part.type == "image":
                yield line, str(part.attrs["src"])


# GitHub renders `[^1]` as a footnote, which CommonMark reads as a link
def _footnote(label: str, source: str) -> bool:
    return label.startswith("^") and f"[{label}](" not in source


def _repo_path(doc: str, link: str) -> str | None:
    target = unquote(re.split(r"[?#]", link, maxsplit=1)[0])
    if _ELSEWHERE.match(link) or not target:
        return None
    folder = "" if target.startswith("/") else posixpath.dirname(doc)
    path = posixpath.normpath(posixpath.join(folder, target.lstrip("/")))
    # above the root, such as `../../issues`, is a page of the git host
    if path.startswith(".."):
        return None
    return f"{path}/" if target.endswith("/") else path
