import posixpath
import re
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import unquote

from bakelib.utils._checks import gitignored, report_problems, tracked

from .steering_check import READMES

ADRS = ":(glob)docs/adr/*.md"
_CODE = re.compile(
    r"^[ \t]*(?P<fence>`{3,}|~{3,}).*?^[ \t]*(?P=fence)"
    r"|(?P<ticks>`+)(?!`)[^\n]*?(?<!`)(?P=ticks)(?!`)",
    re.MULTILINE | re.DOTALL,
)
_LINK = re.compile(
    r"\]\(\s*(?:<(?P<angled>[^>\n]*)>|(?P<inline>(?:[^()\s]|\([^()\s]*\))+))"
    r"|^ {0,3}\[[^\]^][^\]]*\]:[ \t]+(?P<reference>\S+)",
    re.MULTILINE,
)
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
    text = _CODE.sub(_blank, file.read_text(encoding="utf-8", errors="replace"))
    for match in _LINK.finditer(text):
        link = match["angled"] or match["inline"] or match["reference"] or ""
        path = _repo_path(doc, link.strip("<>"))
        if path and not (root / path).exists():
            yield text.count("\n", 0, match.end()) + 1, link, path


def _blank(code: re.Match[str]) -> str:
    return "\n" * code[0].count("\n")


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
