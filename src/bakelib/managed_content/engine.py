import hashlib
import json
import re
import textwrap
import tomllib
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from functools import cache, cached_property
from importlib import import_module
from importlib.metadata import distributions, packages_distributions
from importlib.resources import files
from itertools import pairwise
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Literal, NamedTuple, Self, cast
from urllib.parse import urlparse

HEADER = "managed by bakefile; run `bake mc view <path>` to see what you may edit"
LOCK_FILE = "bake.lock"
REPO_KEY = "repo"
LOCK_VERSION = 1
LOCK_REVISION = 2
NEAREST_BLOCKS = 3
LOCK_HINT = f"run `bake mc lock` to rebuild {LOCK_FILE} from the files"
FORCE_HINT = "run `bake mc sync --force` to overwrite it (git diff shows what is dropped)"
FORCE_OR_DETACH_HINT = (
    f"{FORCE_HINT}, or to keep it as is, call `.detach()` on its entry "
    "in `_get_managed_files()` in bakefile.py"
)

_HASH_COMMENT_SUFFIXES = {".yaml", ".yml", ".toml", ".py", ".sh"}
_SLASH_COMMENT_SUFFIXES = {".ts", ".js", ".mjs", ".cjs", ".json5", ".jsonc"}
_HASH_COMMENT_NAME = re.compile(r"\.[\w-]*ignore|\.gitkeep|\.worktreeinclude")
_NAME = r"[a-z_][a-z0-9_]*"
_OPEN = re.compile(rf"\{{% editable (?P<name>{_NAME}) %\}}")
_CLOSE = re.compile(rf"\{{% endeditable(?: (?P<name>{_NAME}))? %\}}")
_VALUE = re.compile(rf"\{{\{{ bakefile\.(?P<name>{_NAME}) \}}\}}")
_HOOK = re.compile(rf"^(?P<indent>[ \t]*)\{{% hook (?P<name>{_NAME}) %\}}\n", re.MULTILINE)
_KEY_LINE = re.compile(r"^(?P<indent> *)(?P<name>[\w-]+):", re.MULTILINE)
_BLOCK_TAG_LINE = re.compile(rf"\{{% (?:editable {_NAME}|endeditable(?: {_NAME})?) %\}}\n")
_TAG_START = re.compile(r"\{%|\{\{-?\s*bakefile\b")
_RAW = "{% raw %}"
_END_RAW = "{% endraw %}"
_GAP = "\x00gap"
_INLINE = "\x01"
_BLANK_LINE = re.escape("\n")
_MARKER_LINE = re.compile(r"[ \t]*(?:#|//|<!--)[ \t]*\(editable\)[^\n]*")

Location = Literal["repo_root", "bakebook_dir"]
REPO_ROOT: Location = "repo_root"
BAKEBOOK_DIR: Location = "bakebook_dir"


class ManagedContentError(Exception):
    pass


@dataclass(frozen=True)
class ManagedFile:
    package: str | None
    name: str
    detached: bool = False
    location: Location = field(default=REPO_ROOT, kw_only=True)
    hand_takeover: bool = field(default=False, kw_only=True)
    takeover_block: str | None = field(default=None, kw_only=True)
    takeover_until: str | None = field(default=None, kw_only=True)
    hand_file_hint: str = field(default=FORCE_OR_DETACH_HINT, kw_only=True)
    # pairs, not a dict: the frozen file is a dict key in the template suite
    moved_blocks: tuple[tuple[str, str], ...] = field(default=(), kw_only=True)
    text: str | None = field(default=None, init=False)
    edited_text: str | None = field(default=None, init=False)

    @classmethod
    def from_text(
        cls,
        text: str,
        *,
        package: str | None = None,
        name: str | None = None,
        location: Location = REPO_ROOT,
    ) -> Self:
        if (package is None) != (name is None):
            raise ManagedContentError(
                "ManagedFile.from_text: give both package and name, or neither"
            )
        return cls(package, name or "", location=location)._with(text=normalise(text))

    @property
    def is_repo_template(self) -> bool:
        return self.package is None and self.text is not None

    @property
    def key(self) -> str:
        if self.is_repo_template:
            return REPO_KEY
        return f"{self._package}:{self.name}"

    def key_for(self, path: str) -> str:
        return f"{REPO_KEY}:{path}" if self.is_repo_template else self.key

    @property
    def _package(self) -> str:
        if not self.package:
            raise ManagedContentError(
                f"template {self.name}: give ManagedFile a package, or use ManagedFile.from_text"
            )
        return self.package

    def read_template(self) -> str:
        if self.edited_text is not None:
            return self.edited_text
        if self.text is not None:
            return self.text
        try:
            resource = files(self._package) / "managed" / self.name
        except ModuleNotFoundError as e:
            raise ManagedContentError(
                f"template {self.key}: package {self._package!r} cannot be imported"
            ) from e
        try:
            return normalise(resource.read_text(encoding="utf-8"))
        except FileNotFoundError as e:
            raise ManagedContentError(
                f"template {self.name}: not found in {self._package}/managed/"
            ) from e

    def insert(self, hook: str, text: str) -> Self:
        source = self.read_template()
        found = template_hooks(self.key, source)
        if hook not in found:
            raise ManagedContentError(f"template {self.key}: there is no template hook {hook!r}")
        text = normalise(text)
        if taken := sorted(set(template_blocks(text)) & set(template_blocks(source))):
            raise ManagedContentError(
                f"template {self.key}: an insert at template hook {hook!r} adds editable block "
                f"{taken[0]!r}, which the template already has"
            )
        marker = found[hook]
        indented = "".join(
            # block tags stay at column 0, where the grammar expects them
            line if _BLOCK_TAG_LINE.fullmatch(line) else _indent_lines(line, marker["indent"])
            for line in text.splitlines(keepends=True)
        )
        # above the marker, so a later insert at the same hook lands after this one
        return self._edited(source[: marker.start()] + indented + source[marker.start() :])

    def set_default(self, block: str, text: str) -> Self:
        source = self.read_template()
        opened = [m for m in _OPEN.finditer(source) if m["name"] == block]
        if len(opened) != 1:
            raise ManagedContentError(f"template {self.key}: there is no editable block {block!r}")
        start = opened[0].end()
        closed = _CLOSE.search(source, start)
        if closed is None:
            raise _unclosed_block(self.key, block)
        if hook := _HOOK.search(source[start : closed.start()]):
            raise ManagedContentError(
                f"template {self.key}: editable block {block!r} holds template hook "
                f"{hook['name']!r}, so insert there instead of replacing its default"
            )
        if source[start : start + 1] == "\n":
            start, text = start + 1, normalise(text)
        elif "\n" in text.removesuffix("\n"):
            raise ManagedContentError(
                f"template {self.key}: editable block {block!r} is inline, so its default must "
                f"be one line"
            )
        else:
            text = text.removesuffix("\n")
        return self._edited(source[:start] + text + source[closed.start() :])

    def detach(self) -> Self:
        return self._with(detached=True)

    def take_over_hand_file(self, into: str | None = None, *, until: str | None = None) -> Self:
        if into is not None and into not in template_blocks(self.read_template()):
            raise ManagedContentError(f"template {self.key}: there is no editable block {into!r}")
        if until is not None and into is None:
            raise ManagedContentError(
                f"template {self.key}: takeover `until` needs an editable block in `into`"
            )
        return self._with(hand_takeover=True, takeover_block=into, takeover_until=until)

    def move_block(self, old: str, into: str) -> Self:
        # a renamed block keeps the edits stored under the old name, instead of dropping them
        if into not in template_blocks(self.read_template()):
            raise ManagedContentError(f"template {self.key}: there is no editable block {into!r}")
        return self._with(moved_blocks=((old, into),))

    def _edited(self, source: str) -> Self:
        template_hooks(self.key, source)
        return self._with(edited_text=source)

    def _with(
        self,
        *,
        detached: bool = False,
        hand_takeover: bool = False,
        takeover_block: str | None = None,
        takeover_until: str | None = None,
        moved_blocks: tuple[tuple[str, str], ...] | None = None,
        text: str | None = None,
        edited_text: str | None = None,
    ) -> Self:
        # text and edited_text are not init fields, so replace() alone would drop them
        copy = replace(
            self,
            detached=detached or self.detached,
            hand_takeover=hand_takeover or self.hand_takeover,
            takeover_block=takeover_block or self.takeover_block,
            takeover_until=takeover_until or self.takeover_until,
            moved_blocks=(*self.moved_blocks, *(moved_blocks or ())),
        )
        object.__setattr__(copy, "text", self.text if text is None else text)
        object.__setattr__(
            copy, "edited_text", self.edited_text if edited_text is None else edited_text
        )
        return copy


def template_hooks(key: str, source: str) -> dict[str, re.Match[str]]:
    found: dict[str, re.Match[str]] = {}
    for match in _HOOK.finditer(source):
        if match["name"] in found:
            raise ManagedContentError(
                f"template {key}: template hook {match['name']!r} appears twice"
            )
        found[match["name"]] = match
    return found


def template_blocks(source: str) -> list[str]:
    return [m["name"] for m in _OPEN.finditer(source)]


@cache
def _distribution(package: str) -> str:
    top = package.split(".", 1)[0]
    if found := packages_distributions().get(top):
        return found[0]
    try:
        module = import_module(top)
    except ImportError:
        return top
    # editable installs list no module files, so match the install's source directory
    module_file = getattr(module, "__file__", None)
    if module_file is not None:
        for dist in distributions():
            source = _editable_source(dist.read_text("direct_url.json"))
            if source is not None and Path(module_file).resolve().is_relative_to(source):
                return dist.metadata["Name"]
    return top


def _editable_source(direct_url: str | None) -> Path | None:
    # pre-3.15-lazy
    from urllib.request import url2pathname

    if not direct_url:
        return None
    data = json.loads(direct_url)
    if not data.get("dir_info", {}).get("editable"):
        return None
    url = urlparse(data.get("url", ""))
    return Path(url2pathname(url.path)).resolve() if url.scheme == "file" else None


def comment_header(path: str) -> str:
    pure = PurePosixPath(path)
    if pure.suffix in _HASH_COMMENT_SUFFIXES or _HASH_COMMENT_NAME.fullmatch(pure.name):
        return f"# {HEADER}\n"
    if pure.suffix in _SLASH_COMMENT_SUFFIXES:
        return f"// {HEADER}\n"
    if pure.suffix == ".md":
        # an HTML comment is its own Markdown block, and formatters put a blank line after it
        return f"<!-- {HEADER} -->\n\n"
    if pure.suffix == ".json":
        raise ManagedContentError(
            f"{path}: plain .json has no comments for the managed header, use .json5 or .jsonc"
        )
    raise ManagedContentError(f"{path}: unsupported file type for a managed file")


def normalise(text: str) -> str:
    text = text.removeprefix("\ufeff").replace("\r\n", "\n")
    if text and not text.endswith("\n"):
        text += "\n"
    return text


def content_hash(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


def default_hash(default: str) -> str:
    return content_hash(normalise(default))[:23]


@dataclass(frozen=True)
class EditableBlock:
    name: str
    default: str
    inline: bool


@dataclass(frozen=True)
class BakefileValue:
    name: str
    text: str
    inline: bool


Part = str | EditableBlock | BakefileValue


class Mismatch(NamedTuple):
    line: int
    text: str


class Extent(NamedTuple):
    start: int
    end: int


@dataclass(frozen=True)
class BlockSpan:
    name: str
    start: int
    end: int
    first: int
    last: int
    inline_after: str | None = None

    @classmethod
    def at(cls, text: str, block: EditableBlock, start: int, end: int) -> Self:
        first = text.count("\n", 0, start) + 1
        if block.inline:
            before = text[text.rfind("\n", 0, start) + 1 : start].strip()
            return cls(block.name, start, end, first, first, inline_after=before)
        return cls(block.name, start, end, first, text.count("\n", 0, end))

    @property
    def inline(self) -> bool:
        return self.inline_after is not None

    @property
    def empty(self) -> bool:
        return self.start == self.end

    def content(self, text: str) -> str:
        return text[self.start : self.end]

    def describe(self) -> str:
        if self.inline_after is not None:
            after = f", after `{self.inline_after}`" if self.inline_after else ""
            return f"line {self.first}{after} ({self.name})"
        if self.last < self.first:
            return f"new lines after line {self.last} ({self.name}, empty)"
        where = (
            f"line {self.first}" if self.last == self.first else f"lines {self.first}-{self.last}"
        )
        return f"{where} ({self.name})"

    def distance(self, line: int) -> int:
        if self.first <= line <= self.last:
            return 0
        return min(abs(line - self.first), abs(line - self.last))


@dataclass(frozen=True)
class Reading:
    editable: dict[str, str]
    changed_values: tuple[str, ...]
    spans: tuple[BlockSpan, ...]


def _describe(part: EditableBlock | BakefileValue) -> str:
    kind = "editable block" if isinstance(part, EditableBlock) else "bakefile value"
    return f"{kind} {part.name!r}"


@dataclass(frozen=True)
class Template:
    key: str
    parts: tuple[Part, ...]
    hand_takeover: bool = False
    takeover_block: str | None = None
    takeover_until: str | None = None
    hand_file_hint: str = FORCE_OR_DETACH_HINT
    moved_blocks: tuple[tuple[str, str], ...] = ()

    @cached_property
    def header(self) -> str:
        first = self.parts[0]
        assert isinstance(first, str)
        return first.split("\n", 1)[0]

    def check_takeover(self) -> None:
        # `until` marks a fixed line, so a takeover reaches past a line the hand file repeats
        if self.takeover_until is None:
            return
        if self.takeover_block is None:
            raise ManagedContentError(f"template {self.key}: takeover `until` needs `into`")
        if self.takeover_until not in self._fixed_lines_after(self.takeover_block):
            raise ManagedContentError(
                f"template {self.key}: {self.takeover_until!r} is not a fixed line after "
                f"editable block {self.takeover_block!r}"
            )

    @cached_property
    def blocks(self) -> dict[str, EditableBlock]:
        return {p.name: p for p in self.parts if isinstance(p, EditableBlock)}

    @cached_property
    def defaults(self) -> dict[str, str]:
        return {name: e.default for name, e in self.blocks.items()}

    @cached_property
    def _pattern(self) -> re.Pattern[str]:
        return self._compile(markers_optional=False)

    @cached_property
    def _patterns_without_markers(self) -> tuple[re.Pattern[str], re.Pattern[str]]:
        return (
            self._compile(markers_optional=True),
            self._compile(markers_optional=True, greedy=True),
        )

    def _compile(self, *, markers_optional: bool, greedy: bool = False) -> re.Pattern[str]:
        pieces: list[str] = []
        for index, p in enumerate(self.parts):
            if isinstance(p, str):
                fixed = _fixed_text(
                    p, starts_line=self._starts_line(index), markers_optional=markers_optional
                )
                pieces.append(fixed)
                continue
            group = f"e_{p.name}" if isinstance(p, EditableBlock) else f"v{index}"
            body = r"[^\n]*" if p.inline else r"(?:[^\n]*\n)*"
            pieces.append(f"(?P<{group}>{body}{'' if greedy else '?'})")
        return re.compile("".join(pieces))

    def _starts_line(self, index: int) -> bool:
        if index == 0:
            return True
        previous = self.parts[index - 1]
        return isinstance(previous, str) or not previous.inline

    def read(self, text: str) -> Reading | None:
        return self._reading(self._pattern.fullmatch(text), text)

    def read_without_markers(self, text: str) -> Reading | None:
        lazy, greedy = (pattern.fullmatch(text) for pattern in self._patterns_without_markers)
        # without the markers, two blocks with only a marker between them could split anywhere
        if lazy is None or greedy is None or lazy.groupdict() != greedy.groupdict():
            return None
        return self._reading(lazy, text)

    def _reading(self, match: re.Match[str] | None, text: str) -> Reading | None:
        if match is None:
            return None
        return Reading(
            editable={name: match[f"e_{name}"] for name in self.blocks},
            changed_values=tuple(
                p.name
                for index, p in enumerate(self.parts)
                if isinstance(p, BakefileValue) and match[f"v{index}"] != p.text
            ),
            spans=tuple(
                BlockSpan.at(text, block, *match.span(f"e_{name}"))
                for name, block in self.blocks.items()
            ),
        )

    def find_blocks(self, text: str) -> tuple[BlockSpan, ...]:
        spans: list[BlockSpan] = []
        for index, part in enumerate(self.parts):
            if not isinstance(part, EditableBlock):
                continue
            start = self._block_start(index, text)
            if start is None:
                continue
            if part.inline:
                end = self._inline_block_end(index, start, text)
            else:
                end = self._multi_line_block_end(index, text)
            if end is not None and end >= start:
                spans.append(BlockSpan.at(text, part, start, end))
        overlap = any(after.start < before.end for before, after in pairwise(spans))
        return () if overlap else tuple(spans)

    def _block_start(self, index: int, text: str) -> int | None:
        lines = cast("str", self.parts[index - 1]).splitlines(keepends=True)
        whole_lines = lines if self._starts_line(index - 1) else lines[1:]
        endings = ("".join(whole_lines[n:]) for n in reversed(range(len(whole_lines))))
        above = _first_found_once(text, endings)
        return above.end if above else None

    def _inline_block_end(self, index: int, start: int, text: str) -> int | None:
        rest, newline, _ = cast("str", self.parts[index + 1]).partition("\n")
        line_end = text.index("\n", start)
        if not newline or not text[start:line_end].endswith(rest):
            return None
        return line_end - len(rest)

    def _multi_line_block_end(self, index: int, text: str) -> int | None:
        fixed = cast("str", self.parts[index + 1])
        lines = fixed.splitlines(keepends=True)
        below = _first_found_once(text, ("".join(lines[: n + 1]) for n in range(len(lines))))
        if below is not None:
            return below.start
        ends_file = index + 2 == len(self.parts) and text.endswith(fixed)
        return len(text) - len(fixed) if ends_file else None

    def render(self, contents: Mapping[str, str]) -> str:
        return "".join(text for _, text in self._rendered(contents))

    def _rendered(self, contents: Mapping[str, str]) -> Iterator[tuple[Part, str]]:
        for part in self.parts:
            if isinstance(part, str):
                yield part, part
                continue
            if isinstance(part, BakefileValue):
                yield part, part.text
                continue
            content = contents.get(part.name, part.default)
            if not part.inline and content and not content.endswith("\n"):
                content += "\n"
            yield part, content

    def render_with_spans(self, contents: Mapping[str, str]) -> tuple[str, tuple[BlockSpan, ...]]:
        text = self.render(contents)
        spans: list[BlockSpan] = []
        at = 0
        for part, written in self._rendered(contents):
            if isinstance(part, EditableBlock):
                spans.append(BlockSpan.at(text, part, at, at + len(written)))
            at += len(written)
        return text, tuple(spans)

    def equals_defaults_without_header(self, text: str) -> bool:
        # the header may be followed by a blank line, which a hand file would not start with
        body = self.render({}).removeprefix(self.header + "\n")
        return text.lstrip("\n") == body.lstrip("\n")

    def read_without_header(self, text: str) -> dict[str, str] | None:
        first = self.parts[0]
        assert isinstance(first, str)
        rest = first.removeprefix(self.header + "\n")
        # the header may be followed by a blank line, which a hand file would not start with
        blank = rest[: len(rest) - len(rest.lstrip("\n"))]
        with_header = f"{self.header}\n{blank}" + text.lstrip("\n")
        reading = self.read(with_header)
        # a hand file never has the (editable) marker lines, which bake adds on writing
        if reading is None and self.hand_takeover:
            reading = self.read_without_markers(with_header)
        if reading is None or reading.changed_values:
            return None
        return reading.editable

    def taken_over_into_block(self, text: str) -> dict[str, str] | None:
        if self.takeover_block is None:
            return None
        lines = text.lstrip("\n").splitlines(keepends=True)
        # the hand file's own copy of what bake writes around the block is not kept twice
        before = self._fixed_lines_before(self.takeover_block)
        start = next(
            (n for n, line in enumerate(lines) if line.strip() and line.rstrip("\n") not in before),
            len(lines),
        )
        # until marks where bake's own tail begins, when the hand file repeats a line of it
        after = self.takeover_until or self._first_fixed_line_after(self.takeover_block)
        end = next(
            (n for n, line in enumerate(lines[start:], start) if line.rstrip("\n") == after),
            len(lines),
        )
        return {self.takeover_block: "".join(lines[start:end]).rstrip("\n") + "\n"}

    def _block_index(self, block: str) -> int:
        return next(n for n, p in enumerate(self.parts) if self.blocks.get(block) is p)

    def _fixed_lines_before(self, block: str) -> set[str]:
        fixed: set[str] = set()
        for part in reversed(self.parts[: self._block_index(block)]):
            # a block with no default text leaves the fixed text on its two sides reading as one
            if isinstance(part, EditableBlock) and not part.default:
                continue
            if not isinstance(part, str):
                break
            fixed.update(line for line in _text_lines(part) if line != self.header)
        return fixed

    def _fixed_lines_after(self, block: str) -> set[str]:
        fixed: set[str] = set()
        for part in self.parts[self._block_index(block) + 1 :]:
            if isinstance(part, str):
                fixed.update(line for line in _text_lines(part) if line != self.header)
        return fixed

    def _first_fixed_line_after(self, block: str) -> str | None:
        index = self._block_index(block)
        for part in self.parts[index + 1 :]:
            if not isinstance(part, str):
                return None
            if line := next(_text_lines(part), None):
                return line
        return None

    def changed(self, contents: Mapping[str, str]) -> dict[str, str]:
        return {
            name: value
            for name, value in contents.items()
            if name in self.blocks and normalise(value) != normalise(self.defaults[name])
        }

    def names_of(self, block: str) -> list[str]:
        moved = [old for old, into in self.moved_blocks if into == block and old not in self.blocks]
        return [block, *moved]

    def first_mismatch(self, actual: str) -> Mismatch:
        skeleton = "".join(
            p if isinstance(p, str) else _INLINE if p.inline else f"{_GAP}\n" for p in self.parts
        )
        defaults = iter(
            p.default if isinstance(p, EditableBlock) else p.text
            for p in self.parts
            if not isinstance(p, str) and p.inline
        )
        actual_lines = actual.split("\n")[:-1]
        at, gap = 0, False
        for want in skeleton.split("\n")[:-1]:
            if want == _GAP:
                gap = True
                continue
            pattern = re.compile("[^\n]*?".join(re.escape(piece) for piece in want.split(_INLINE)))
            shown = re.sub(_INLINE, lambda _: next(defaults), want)
            found = _find_line(actual_lines, pattern, at, gap)
            if found is None:
                text = f"expected '{shown}', but {_describe_line(actual_lines, at)}"
                return Mismatch(min(at + 1, len(actual_lines)), text)
            at, gap = found + 1, False
        if gap or at >= len(actual_lines):  # pragma: no cover
            return Mismatch(at, "the file does not match its template")
        return Mismatch(
            at + 1, f"expected the end of the file, but line {at + 1} is '{actual_lines[at]}'"
        )


def _first_found_once(text: str, candidates: Iterable[str]) -> Extent | None:
    for fixed in candidates:
        found = list(re.finditer(f"^(?={re.escape(fixed)})", text, re.MULTILINE))
        if fixed.strip() and len(found) == 1:
            return Extent(found[0].start(), found[0].start() + len(fixed))
    return None


def _text_lines(fixed: str) -> Iterator[str]:
    return (line for line in fixed.split("\n") if line.strip() and not _MARKER_LINE.fullmatch(line))


def _fixed_text(text: str, *, starts_line: bool, markers_optional: bool) -> str:
    if not markers_optional:
        return re.escape(text)
    # each line ends in its newline; the last piece is a partial line or empty
    lines = text.splitlines(keepends=True)
    pieces: list[str] = []
    at = 0
    while at < len(lines):
        line = lines[at]
        whole = (at > 0 or starts_line) and line.endswith("\n")
        if not (whole and _MARKER_LINE.fullmatch(line.removesuffix("\n"))):
            pieces.append(re.escape(line))
            at += 1
            continue
        at = _append_optional_marker(lines, at, pieces)
    return "".join(pieces)


def _append_optional_marker(lines: list[str], at: int, pieces: list[str]) -> int:
    # a marker takes its blank lines (below, or above on its block): a file without it matches
    end = at + 1
    while end < len(lines) and lines[end] == "\n":
        end += 1
    start = at
    if end == at + 1:
        while start > 0 and lines[start - 1] == "\n" and pieces[-1:] == [_BLANK_LINE]:
            pieces.pop()
            start -= 1
    pieces.append(f"(?:{re.escape(''.join(lines[start:end]))})?")
    return end


def _find_line(lines: list[str], pattern: re.Pattern[str], at: int, gap: bool) -> int | None:
    end = len(lines) if gap else min(at + 1, len(lines))
    return next((n for n in range(at, end) if pattern.fullmatch(lines[n])), None)


def _describe_line(lines: list[str], at: int) -> str:
    if at >= len(lines):
        return f"the file ends at line {at}"
    return f"line {at + 1} is '{lines[at]}'"


def parse_template(
    key: str, header: str, source: str, values: Mapping[str, object]
) -> tuple[Part, ...]:
    return _TemplateParser(key=key, source=source, values=values, literal=header).parse()


@dataclass
class _TemplateParser:
    key: str
    source: str
    values: Mapping[str, object]
    literal: str
    parts: list[Part] = field(default_factory=list)
    default: str = ""
    opened: re.Match[str] | None = None
    at: int = 0

    def parse(self) -> tuple[Part, ...]:
        while tag := _TAG_START.search(self.source, self.at):
            start = tag.start()
            self._add_text(self.source[self.at : start])
            if self.source.startswith(_RAW, start):
                self._raw(start)
            elif value := _VALUE.match(self.source, start):
                self._bakefile_value(value)
            elif self.opened is None:
                self._open(start)
            else:
                self._close(start, self.opened)
        if self.opened is not None:
            raise _unclosed_block(self.key, self.opened["name"])
        self.parts.append(self.literal + self.source[self.at :])
        _check_parts(self.key, self.parts)
        return tuple(self.parts)

    def _add_text(self, text: str) -> None:
        if self.opened is None:
            self.literal += text
        else:
            self.default += text

    def _raw(self, start: int) -> None:
        end = self.source.find(_END_RAW, start)
        if end == -1:
            raise ManagedContentError(f"template {self.key}: `{_RAW}` needs `{_END_RAW}`")
        self._add_text(self.source[start + len(_RAW) : end])
        self.at = end + len(_END_RAW)

    def _bakefile_value(self, value: re.Match[str]) -> None:
        source, start, name = self.source, value.start(), value["name"]
        given = _value(self.key, self.values, name)
        indent = source[source.rfind("\n", 0, start) + 1 : start]
        alone = indent.strip() == "" and source[value.end() :][:1] in ("\n", "")
        if alone:
            text = _indent_lines(given, indent)
            self.at = value.end() + 1
        else:
            text = given.removesuffix("\n")
            if "\n" in text:
                raise ManagedContentError(
                    f"template {self.key}: bakefile value {name!r} has more than one line, "
                    f"so its tag must sit alone on its line"
                )
            self.at = value.end()
        if self.opened is not None:
            self.default = (self.default.removesuffix(indent) if alone else self.default) + text
            return
        if alone:
            self.literal = self.literal.removesuffix(indent)
        self.parts += [self.literal, BakefileValue(name=name, text=text, inline=not alone)]
        self.literal = ""

    def _open(self, start: int) -> None:
        if (block_open := _OPEN.match(self.source, start)) is None:
            raise ManagedContentError(
                f"template {self.key}: malformed tag {_near(self.source, start)}"
            )
        self.opened, self.default, self.at = block_open, "", block_open.end()

    def _close(self, start: int, opened: re.Match[str]) -> None:
        source, name = self.source, opened["name"]
        closed = _CLOSE.match(source, start)
        if closed is None or closed["name"] not in (None, name):
            if closed is None and _OPEN.match(source, start) is None:
                raise ManagedContentError(
                    f"template {self.key}: malformed tag {_near(source, start)}"
                )
            raise _unclosed_block(self.key, name)
        block = (
            source[opened.start() - 1 : opened.start()] in ("\n", "")
            and source[opened.end()] == "\n"
            and source[closed.start() - 1] == "\n"
            and source[closed.end() :][:1] in ("\n", "")
        )
        if block:
            self.default = self.default[1:]
            self.at = closed.end() + 1
        elif "\n" in self.default:
            raise ManagedContentError(
                f"template {self.key}: editable block {name!r} must have both tags on their own "
                f"lines (block) or on one line (inline)"
            )
        else:
            self.at = closed.end()
        self.parts += [
            self.literal,
            EditableBlock(name=name, default=self.default, inline=not block),
        ]
        self.literal, self.opened = "", None


def _unclosed_block(key: str, name: str) -> ManagedContentError:
    return ManagedContentError(
        f"template {key}: editable block {name!r} needs `{{% endeditable %}}` to close it"
    )


def _indent_lines(text: str, indent: str) -> str:
    return "".join(f"{indent}{line}\n" if line.strip() else "\n" for line in text.splitlines())


def _near(source: str, start: int) -> str:
    return f"near {source[start : start + 40]!r}"


def _check_parts(key: str, parts: list[Part]) -> None:
    blocks = [p for p in parts if isinstance(p, EditableBlock)]
    # parts alternate fixed text and captures, starting with the header
    for index in range(2, len(parts) - 1, 2):
        between = cast("str", parts[index])
        if not between.strip():
            before = cast("EditableBlock | BakefileValue", parts[index - 1])
            after = cast("EditableBlock | BakefileValue", parts[index + 1])
            needed = "fixed text that is not blank" if between else "fixed text"
            both_blocks = isinstance(before, EditableBlock) and isinstance(after, EditableBlock)
            combine = "combine the two into one editable block, or " if both_blocks else ""
            raise ManagedContentError(
                f"template {key}: {_describe(after)} needs {needed} between it "
                f"and the {_describe(before)} before it: "
                f"{combine}add a fixed line between them"
            )
    names = [b.name for b in blocks]
    if duplicates := sorted({n for n in names if names.count(n) > 1}):
        raise ManagedContentError(f"template {key}: editable block {duplicates[0]!r} appears twice")


def _value(key: str, values: Mapping[str, object], name: str) -> str:
    if name not in values:
        raise ManagedContentError(
            f"template {key}: bakefile value {name!r} is not among the values the Bakebook gives"
        )
    value = values[name]
    if not isinstance(value, str):
        raise ManagedContentError(
            f"template {key}: bakefile value {name!r} must be text, got {type(value).__name__}"
        )
    return value


def load_templates(
    managed_files: Mapping[str, ManagedFile], values: Mapping[str, object]
) -> dict[str, Template]:
    templates: dict[str, Template] = {}
    for path, managed_file in sorted(managed_files.items()):
        if managed_file.detached:
            continue
        key = managed_file.key_for(path)
        header = comment_header(path)
        source = managed_file.read_template()
        template_hooks(key, source)
        source = _HOOK.sub("", source)
        parts = parse_template(key, header, source, values)
        templates[path] = template = Template(
            key=key,
            parts=parts,
            hand_takeover=managed_file.hand_takeover,
            takeover_block=managed_file.takeover_block,
            takeover_until=managed_file.takeover_until,
            hand_file_hint=managed_file.hand_file_hint,
            moved_blocks=managed_file.moved_blocks,
        )
        template.check_takeover()
    return templates


def repo_written_text(
    path: str, managed_file: ManagedFile, values: Mapping[str, object], text: str
) -> str:
    # bake's own text is not the repo's to fix, so a managed file yields its changed blocks
    if managed_file.detached or not text.startswith(comment_header(path)):
        return text
    template = load_templates({path: managed_file}, values)[path]
    reading = template.read(text)
    if reading is None:
        return ""
    return "".join(template.changed(reading.editable).values())


@dataclass
class LockEntry:
    template: str
    hash: str
    editable: dict[str, str] = field(default_factory=dict)
    follows: dict[str, str] = field(default_factory=dict)

    def matches(self, text: str) -> bool:
        return self.hash == content_hash(text)


def read_lock(root: Path) -> dict[str, LockEntry]:
    lock_path = root / LOCK_FILE
    if not lock_path.is_file():
        return {}
    try:
        data = tomllib.loads(normalise(lock_path.read_bytes().decode("utf-8")))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise ManagedContentError(f"{LOCK_FILE} does not parse ({e}); {LOCK_HINT}") from e
    if data.get("version") != LOCK_VERSION:
        raise ManagedContentError(
            f"{LOCK_FILE}: unsupported version {data.get('version')!r}; {LOCK_HINT}"
        )
    table = data.get("managed-content", {})
    if not isinstance(table, dict):
        raise ManagedContentError(f"{LOCK_FILE}: `managed-content` is not a table; {LOCK_HINT}")
    entries: dict[str, LockEntry] = {}
    for path, entry in table.items():
        if not (
            isinstance(entry, dict)
            and isinstance(entry.get("template"), str)
            and isinstance(entry.get("hash"), str)
        ):
            raise ManagedContentError(
                f"{LOCK_FILE}: entry {path!r} needs string `template` and `hash`; {LOCK_HINT}"
            )
        editable, follows = (_block_texts(path, entry, key) for key in ("editable", "follows"))
        if not _is_project_path(path):
            raise ManagedContentError(f"{LOCK_FILE}: {path!r} is outside the project; {LOCK_HINT}")
        entries[path] = LockEntry(entry["template"], entry["hash"], editable, follows)
    return entries


def _block_texts(path: str, entry: Mapping[str, object], key: str) -> dict[str, str]:
    blocks = entry.get(key, {})
    if not (isinstance(blocks, dict) and all(isinstance(v, str) for v in blocks.values())):
        raise ManagedContentError(
            f"{LOCK_FILE}: entry {path!r} needs string `{key}` values; {LOCK_HINT}"
        )
    return cast("dict[str, str]", blocks)


def _is_project_path(path: str) -> bool:
    pure = PurePosixPath(path)
    return not (
        pure.is_absolute() or ".." in pure.parts or "\\" in path or PureWindowsPath(path).drive
    )


def _toml_string(value: str) -> str:
    # JSON string escapes are valid TOML basic strings, except DEL must be escaped too
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")


def dump_lock(entries: Mapping[str, LockEntry]) -> str:
    lines = [f"version = {LOCK_VERSION}", f"revision = {LOCK_REVISION}"]
    for path in sorted(entries):
        entry = entries[path]
        lines += [
            "",
            f"[managed-content.{_toml_string(path)}]",
            f"template = {_toml_string(entry.template)}",
            f"hash = {_toml_string(entry.hash)}",
        ]
        lines += [
            f"{key}.{name} = {_toml_string(value)}"
            for key, blocks in (("editable", entry.editable), ("follows", entry.follows))
            for name, value in sorted(blocks.items())
        ]
    return "\n".join(lines) + "\n"


def drop_detached(
    lock: Mapping[str, LockEntry], managed_files: Mapping[str, ManagedFile]
) -> tuple[dict[str, LockEntry], list[str]]:
    detached = {path for path, managed_file in managed_files.items() if managed_file.detached}
    notes = [
        f"{path}: detached, bake no longer manages it; its {LOCK_FILE} entry is dropped"
        for path in sorted(detached & set(lock))
    ]
    return {path: entry for path, entry in lock.items() if path not in detached}, notes


def read_file(root: Path, path: str) -> str | None:
    file_path = root / path
    if not file_path.is_file():
        return None
    try:
        return normalise(file_path.read_bytes().decode("utf-8"))
    except UnicodeDecodeError as e:
        raise ManagedContentError(f"{path}: not UTF-8 text") from e


def _lock_entry(
    template: Template, text: str, editable: dict[str, str], contents: Mapping[str, str]
) -> LockEntry:
    follows = {name: default_hash(c) for name, c in contents.items() if name not in editable}
    return LockEntry(template.key, content_hash(text), editable, follows)


def _repo_blocks(
    template: Template, contents: Mapping[str, str], entry: LockEntry
) -> tuple[dict[str, str], list[str]]:
    owned: dict[str, str] = {}
    unknown: list[str] = []
    for name, content in contents.items():
        names = template.names_of(name)
        stored = any(n in entry.editable for n in names)
        recorded = [entry.follows[n] for n in names if n in entry.follows]
        followed = recorded or [default_hash(template.defaults[name])]
        if stored or default_hash(content) not in followed:
            owned[name] = content
            if not stored and not recorded:
                unknown.append(name)
    return owned, unknown


def _dropped_text(
    template: Template, current: str, reading: Reading, entry: LockEntry
) -> tuple[str, bool] | None:
    names = {name: template.names_of(name) for name in template.blocks}
    dropped = sorted({*entry.editable, *entry.follows}.difference(*names.values()))
    owned, _ = _repo_blocks(template, reading.editable, entry)
    # a multi-line block reads on to the next fixed line, over the text of a block dropped there
    holders = [
        name
        for name, content in owned.items()
        if not template.blocks[name].inline
        and content not in [entry.editable.get(n) for n in names[name]]
    ]
    if not (dropped and holders):
        return None
    as_locked = current
    for span in reversed([span for span in reading.spans if span.inline]):
        stored = [entry.editable[n] for n in names[span.name] if n in entry.editable]
        locked = stored[0] if stored else template.defaults[span.name]
        as_locked = as_locked[: span.start] + locked + as_locked[span.end :]
    found = (
        f"the file changed since {LOCK_FILE} was written, and the template no longer has the "
        f"editable blocks {', '.join(dropped)}. The text that went with them may now be in "
        f"{', '.join(holders)}"
    )
    return found, entry.matches(as_locked)


def _unknown_note(path: str, unknown: list[str]) -> str:
    return (
        f"{path}: {LOCK_FILE} does not say whether you changed {', '.join(unknown)}, so bake keeps "
        f"the text as yours; to follow the template's default again, delete the block's "
        f"`editable.` line in {LOCK_FILE} and run `bake mc sync`"
    )


def relock(
    root: Path, templates: Mapping[str, Template], lock: Mapping[str, LockEntry]
) -> tuple[dict[str, LockEntry], list[str]]:
    entries = dict(lock)
    notes: list[str] = []
    for path, template in templates.items():
        current = read_file(root, path)
        if current is None:
            continue
        entry = lock.get(path) or LockEntry(template.key, "")
        if entry.matches(current):
            continue
        reading = template.read(current)
        if reading is None:
            continue
        if dropped := _dropped_text(template, current, reading, entry):
            found, is_bakes = dropped
            if is_bakes:
                continue
            notes.append(f"{path}: {found}, which bake keeps as yours; delete what is not")
        owned, unknown = _repo_blocks(template, reading.editable, entry)
        entries[path] = _lock_entry(template, current, owned, reading.editable)
        if unknown:
            notes.append(_unknown_note(path, unknown))
    return entries, notes


@dataclass(frozen=True)
class WrittenFile:
    text: str
    spans: tuple[BlockSpan, ...]
    # False when the template changed since the lock: the text is what bake would write next
    last_written: bool

    @property
    def wrote(self) -> str:
        return "last wrote" if self.last_written else "would write"


def written_from_lock(template: Template, entry: LockEntry | None) -> WrittenFile:
    contents, _ = _carry_over(template, entry.editable if entry else {})
    text, spans = template.render_with_spans(contents)
    # the hash is of the file as locked, so another text means the template changed since
    return WrittenFile(text, spans, last_written=entry is not None and entry.matches(text))


@dataclass
class Plan:
    writes: dict[str, str] = field(default_factory=dict)
    deletes: list[str] = field(default_factory=list)
    lock: dict[str, LockEntry] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    relock_notes: list[str] = field(default_factory=list)
    # set when a block check fails: these edits may not read under the template that fixes it
    relocked: dict[str, LockEntry] = field(default_factory=dict)

    @property
    def changes(self) -> list[str]:
        return sorted([*self.writes, *self.deletes])


BlockCheck = Callable[[Mapping[str, str], str], None]


def plan_sync(
    root: Path,
    templates: Mapping[str, Template],
    lock: Mapping[str, LockEntry],
    *,
    force: bool,
    checks: Mapping[str, BlockCheck] | None = None,
) -> Plan:
    lock, unknown_notes = relock(root, templates, lock)
    plan = Plan(lock=dict(lock), notes=[*unknown_notes], relock_notes=unknown_notes)
    for path, template in templates.items():
        current = read_file(root, path)
        plan.notes += [f"{path}: {note}" for note in _value_notes(template, current)]
        try:
            found, notes = _block_contents(path, template, current, lock.get(path), force=force)
        except ManagedContentError as e:
            plan.errors.append(f"{path}: {e}")
            continue
        contents, carry_notes = _carry_over(
            template, found, _unlocked_text(current, lock.get(path))
        )
        plan.notes += [f"{path}: {note}" for note in [*notes, *carry_notes]]
        text = template.render(contents)
        if (check := (checks or {}).get(path)) is not None:
            try:
                check({**template.defaults, **contents}, text)
            except ManagedContentError as e:
                plan.errors.append(f"{path}: {e}")
                plan.relocked = dict(lock)
                continue
        plan.lock[path] = _lock_entry(template, text, contents, template.defaults)
        if current != text:
            plan.writes[path] = text
    _plan_dropped_files(root, plan, lock, dropped=set(lock) - set(templates))
    return plan


def _plan_dropped_files(
    root: Path, plan: Plan, lock: Mapping[str, LockEntry], *, dropped: set[str]
) -> None:
    for path in sorted(dropped):
        del plan.lock[path]
        if not (root / path).is_file():
            continue
        if _unchanged_since_locked(root, path, lock[path]):
            plan.deletes.append(path)
            for name, content in sorted(lock[path].editable.items()):
                notes = _dropped_note(name, "goes with the file", content)
                plan.notes += [f"{path}: {note}" for note in notes]
        else:
            plan.notes.append(
                f"{path}: kept, changed since bake wrote it and no Space produces it any more; "
                "it is now a hand file"
            )


def _unchanged_since_locked(root: Path, path: str, entry: LockEntry) -> bool:
    try:
        current = read_file(root, path)
    except ManagedContentError:
        return False
    return current is not None and entry.matches(current)


def _value_notes(template: Template, current: str | None) -> list[str]:
    reading = template.read(current) if current is not None else None
    if reading is None:
        return []
    return [
        f"bakefile value {name!r} differs from what the Bakebook gives now, rewritten "
        f"(hand edits inside it are not kept)"
        for name in dict.fromkeys(reading.changed_values)
    ]


def _block_contents(
    path: str, template: Template, current: str | None, entry: LockEntry | None, *, force: bool
) -> tuple[dict[str, str], list[str]]:
    locked = dict(entry.editable) if entry else {}
    if current is None:
        return locked, []
    if entry is not None and (proven := proven_blocks(template, current, entry)) is not None:
        return proven, []
    if not current.startswith(template.header + "\n"):
        return _take_over(template, current, entry, force=force)
    if force:
        return locked, []
    reading = template.read(current)
    if entry and reading and (dropped := _dropped_text(template, current, reading, entry)):
        raise ManagedContentError(
            f"{dropped[0]}.\nTo keep your edits, put back what you removed in "
            f"bakefile.py, run `bake mc lock`, remove it again and sync; or {FORCE_HINT}.\n"
            f"{_upgrade_hint(entry)} and run `bake mc lock` first."
        )
    raise ManagedContentError(_outside_a_block(path, template, current, entry))


def proven_blocks(template: Template, current: str, entry: LockEntry) -> dict[str, str] | None:
    if entry.matches(current):
        # unchanged since locked, so the lock holds every changed block: also the upgrade path
        return dict(entry.editable)
    if not current.startswith(template.header + "\n"):
        return None
    edited = [
        span
        for span in template.find_blocks(current)
        if span.name in entry.editable and span.content(current) != entry.editable[span.name]
    ]
    as_locked = current
    for span in reversed(edited):
        as_locked = as_locked[: span.start] + entry.editable[span.name] + as_locked[span.end :]
    if not entry.matches(as_locked):
        return None
    if not all(
        _is_surely_the_locked_block(span, current, entry.editable[span.name], as_locked)
        for span in edited
    ):
        return None
    return {**entry.editable, **{span.name: span.content(current) for span in edited}}


def _is_surely_the_locked_block(span: BlockSpan, current: str, locked: str, as_locked: str) -> bool:
    content = span.content(current)
    only_place = as_locked.find(locked) == as_locked.rfind(locked)
    same_kind = not content or content.endswith("\n") == locked.endswith("\n")
    return only_place and same_kind and not _may_end_sooner(content, current[span.end :])


def _may_end_sooner(content: str, below: str) -> bool:
    least_fixed_text = below[: len(below) - len(below.lstrip()) + 1]
    if not least_fixed_text.strip():
        return False
    if content.endswith("\n"):
        return f"\n{least_fixed_text}" in f"\n{content}"
    return least_fixed_text in content


def _outside_a_block(path: str, template: Template, current: str, entry: LockEntry | None) -> str:
    mismatch = template.first_mismatch(current)
    written = written_from_lock(template, entry)
    changed = f"; the file changed since {LOCK_FILE} was written" if entry is not None else ""
    lines = [f"{mismatch.text}{changed}."]
    if written.spans:
        near = _nearest_spans(written.spans, mismatch.line)
        subject = (
            "You may edit"
            if len(near) == len(written.spans)
            else f"The {len(near)} of its {len(written.spans)} editable blocks nearest that line"
        )
        lines.append(f"{subject}, by line of the file as bake {written.wrote} it:")
        lines += [f"    {span.describe()}" for span in near]
        lines.append(f"`bake mc view {path}` draws the file with every editable block marked.")
    else:
        lines.append("The file has no editable block.")
    lines.append(f"To change another line, override it in bakefile.py; or {FORCE_OR_DETACH_HINT}.")
    if entry is not None and not written.last_written:
        lines.append(f"{_upgrade_hint(entry)} and run `bake mc lock` first.")
    return "\n".join(lines)


def _nearest_spans(spans: tuple[BlockSpan, ...], line: int) -> list[BlockSpan]:
    nearest = sorted(spans, key=lambda span: span.distance(line))[:NEAREST_BLOCKS]
    return [span for span in spans if span in nearest]


def _take_over(
    template: Template, current: str, entry: LockEntry | None, *, force: bool
) -> tuple[dict[str, str], list[str]]:
    if entry is not None:
        if force and template.takeover_block is not None:
            # a hand file put where bake wrote one is kept like any other hand file
            return _taken_over_by_force(template, current)
        if force:
            return dict(entry.editable), []
        raise ManagedContentError(
            f"managed header missing on a file {LOCK_FILE} manages; {FORCE_HINT}"
        )
    if template.equals_defaults_without_header(current):
        return {}, ["taken over, it already equals what bake writes"]
    if (found := template.read_without_header(current)) is not None:
        return template.changed(found), ["taken over, its editable blocks kept"]
    if force:
        return _taken_over_by_force(template, current)
    raise ManagedContentError(f"exists without the managed header; {template.hand_file_hint}")


def _taken_over_by_force(template: Template, current: str) -> tuple[dict[str, str], list[str]]:
    if (found := template.read_without_header(current)) is not None:
        return template.changed(found), ["taken over, its editable blocks kept"]
    if (kept := template.taken_over_into_block(current)) is not None:
        return kept, [f"taken over, its text kept in editable block {template.takeover_block!r}"]
    return {}, []


def _upgrade_hint(entry: LockEntry) -> str:
    owner = entry.template.split(":", 1)[0]
    if owner == REPO_KEY:
        return "If its template in bakefile.py changed since, restore the previous one"
    dist = _distribution(owner)
    return f"If {dist} was upgraded since, reinstall the previous {dist}"


def _unlocked_text(current: str | None, entry: LockEntry | None) -> str:
    return "" if current is None or entry is None or entry.matches(current) else current


# a hand change can shift where a block goes, so its note names where the text was
def _had_it_in(content: str, text: str) -> str:
    if not content.strip() or text.count(content) != 1:
        return ""
    above = text[: text.index(content)]
    line = text[above.rfind("\n") + 1 :]
    indent = len(line) - len(line.lstrip(" "))
    keys: list[str] = []
    for key in reversed([*_KEY_LINE.finditer(above)]):
        if len(key["indent"]) < indent:
            indent = len(key["indent"])
            keys.insert(0, key["name"])
    return f" (the file had it in {'.'.join(keys)})" if keys else ""


def _carry_over(
    template: Template, found: Mapping[str, str], text: str = ""
) -> tuple[dict[str, str], list[str]]:
    contents: dict[str, str] = {}
    notes: list[str] = []
    for name, content in sorted(found.items()):
        block = template.blocks.get(name)
        if block is None:
            moved = [
                into
                for old, into in template.moved_blocks
                if old == name and into not in found and into not in contents
            ]
            if moved:
                contents |= dict.fromkeys(moved, content)
                targets = ", ".join(map(repr, moved))
                notes.append(
                    f"editable block {name!r} moved to {targets}, its content kept there"
                    f"{_had_it_in(content, text)}"
                )
                continue
            notes += _dropped_note(
                name, "is no longer in the template", content, _had_it_in(content, text)
            )
            continue
        if block.inline:
            content = content.removesuffix("\n")
            if "\n" in content:
                notes += _dropped_note(name, "is now inline", content)
                continue
        contents[name] = content
    return contents, notes


def _dropped_note(name: str, reason: str, content: str, had_it_in: str = "") -> list[str]:
    if not content.strip():
        return []
    text = textwrap.indent(content.rstrip("\n"), "    ")
    return [
        f"editable block {name!r} {reason}, its content is dropped{had_it_in}; "
        f"move it if you need it:\n{text}"
    ]


def apply_plan(root: Path, plan: Plan) -> None:
    for path, text in plan.writes.items():
        file_path = root / path
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_bytes(text.encode())
    for path in plan.deletes:
        (root / path).unlink()


def write_lock(root: Path, entries: Mapping[str, LockEntry]) -> bool:
    lock_path = root / LOCK_FILE
    text = dump_lock(entries)
    old = read_file(root, LOCK_FILE)
    if old == text or (old is None and not entries):
        return False
    lock_path.write_bytes(text.encode())
    return True
