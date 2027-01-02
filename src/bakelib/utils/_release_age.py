import re
import tomllib
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable
from contextlib import suppress
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, ClassVar

from _bake_launcher.inline import find_inline, inline_toml
from bake._typer_compat import ClickException

SECONDS_PER_DAY = 24 * 60 * 60
EXEMPTIONS = "exclude-newer-package"
MAX_NAMED_PACKAGES = 5
_NAME_SEPARATOR = re.compile(r"[-_.]+")
_NPM_KEY = "min-release-age"
_NPM_LINE = re.compile(rf"^[ \t]*{_NPM_KEY}[ \t]*=(?P<value>[^;#\n]*)", re.MULTILINE)
_NPM_SECTION = re.compile(r"^[ \t]*\[", re.MULTILINE)
_RENOVATE_KEY = "minimumReleaseAge"
# with the comment lines right above, which toml-sort moves along
_TOML_HEADER = re.compile(r"^(?:[ \t]*#[^\n]*\n)*\[+[ \t]*(?P<name>[\w-]+)", re.MULTILINE)
_TOML_KEY = re.compile(r"^(?:[ \t]*#[^\n]*\n)*(?P<name>[\w-]+)[ \t]*[.=]", re.MULTILINE)
_JSON5_TOKEN = re.compile(
    r"//[^\n]*|/\*.*?\*/"
    r"|(?P<open>[\[{])|(?P<close>[\]}])"
    r"""|(?P<text>"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|[\w$]+)(?P<colon>\s*:)?""",
    re.DOTALL,
)


def in_days(days: int) -> str:
    return "1 day" if days == 1 else f"{days} days"


@dataclass(frozen=True)
class ReleaseAgeFile(ABC):
    path: Path
    wanted: str | int

    encoding: ClassVar[str] = "utf-8"

    @property
    @abstractmethod
    def key(self) -> str: ...

    @property
    def added_by_setup_dev(self) -> bool:
        return True

    def waits_for(self) -> str | None:
        return None

    @abstractmethod
    def _value_in(self, text: str) -> object | None: ...

    def value(self) -> object | None:
        if not self.path.is_file():
            return None
        return self._value_in(self._read().replace("\r\n", "\n"))

    def _read(self) -> str:
        return self.path.read_bytes().decode(self.encoding)


@dataclass(frozen=True)
class WritableReleaseAgeFile(ReleaseAgeFile):
    relock: Callable[[], object]
    locks: Callable[[], Iterable[Path]]

    @abstractmethod
    def _with_line(self, text: str) -> str: ...

    def add_line(self) -> None:
        text = self._read() if self.path.is_file() else ""
        newline = "\r\n" if "\r\n" in text else "\n"
        written = self._with_line(text.replace("\r\n", "\n"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_bytes(written.replace("\n", newline).encode(self.encoding))

    def add_line_and_relock(self) -> None:
        links = {path: path.readlink() for path in self._paths() if path.is_symlink()}
        before = self._contents()
        try:
            self.add_line()
            self.relock()
        except BaseException:
            # a kept line would look done to the next run, which would then never re-lock
            self._restore(links, before)
            raise

    def _restore(self, links: dict[Path, Path], before: dict[Path, bytes]) -> None:
        for link, target in links.items():
            if not link.is_symlink() or link.readlink() != target:
                link.unlink(missing_ok=True)
                link.symlink_to(target)
        after = self._contents()
        for path in after.keys() - before.keys():
            (path.resolve() if path in links else path).unlink()
        for path, content in before.items():
            if after.get(path) != content:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)

    def _paths(self) -> list[Path]:
        return [self.path, *self.locks()]

    def _contents(self) -> dict[Path, bytes]:
        return {path: path.read_bytes() for path in self._paths() if path.is_file()}


@dataclass(frozen=True)
class TomlReleaseAge(WritableReleaseAgeFile):
    table: tuple[str, ...]
    name: str

    @property
    def key(self) -> str:
        return f"[{'.'.join(self.table)}] {self.name}" if self.table else self.name

    def _value_in(self, text: str) -> object | None:
        table: Any = tomllib.loads(text)
        for part in self.table:
            table = table.get(part, {})
        return table.get(self.name)

    def _with_line(self, text: str) -> str:
        try:
            # pre-3.15-lazy
            import tomlkit
        except ModuleNotFoundError as e:
            raise ClickException(
                f"cannot add {self.key} to {self.path.as_posix()}: the package tomlkit is not "
                "installed; add bakefile[lib] to this repo's dependencies, then run this again"
            ) from e

        in_place = self._in_sorted_place(text, tomlkit.item(self.wanted).as_string())
        if in_place is not None and self._only_adds_line(text, in_place):
            return in_place
        document = tomlkit.parse(text)
        table: Any = document
        for depth, part in enumerate(self.table, start=1):
            if part not in table:
                table[part] = tomlkit.table(is_super_table=depth < len(self.table))
            table = table[part]
        table[self.name] = self.wanted
        written = tomlkit.dumps(document)
        if not self._only_adds_line(text, written):
            raise ValueError(f"cannot add {self.key} to {self.path.as_posix()}: add it by hand")
        return written

    def _in_sorted_place(self, text: str, wanted: str) -> str | None:
        # at the end it would fail the next lint's toml-sort
        if len(self.table) != 1:
            return None
        (table,) = self.table
        added = f"{self.name} = {wanted}\n"
        headers = list(_TOML_HEADER.finditer(text))
        own = next((header for header in headers if header["name"] == table), None)
        if own is None:
            added = f"[{table}]\n{added}\n"
            later = [header for header in headers if header["name"] > table]
        else:
            end = next((h.start() for h in headers if h.start() > own.start()), len(text))
            keys = _TOML_KEY.finditer(text, own.end(), end)
            later = [key for key in keys if key["name"] > self.name]
        return f"{text[: later[0].start()]}{added}{text[later[0].start() :]}" if later else None

    def _only_adds_line(self, before: str, after: str) -> bool:
        expected: Any = tomllib.loads(before)
        table = expected
        for part in self.table:
            table = table.setdefault(part, {})
        table[self.name] = self.wanted
        try:
            return tomllib.loads(after) == expected
        except tomllib.TOMLDecodeError:
            return False


@dataclass(frozen=True)
class UvReleaseAge(TomlReleaseAge):
    days: int

    def waits_for(self) -> str | None:
        cutoff = datetime.now(UTC) - timedelta(days=self.days)
        untimed: list[str] = []
        for package in self._delayed_packages():
            files = [package.get("sdist", {}), *package.get("wheels", [])]
            uploads = [
                datetime.fromisoformat(file["upload-time"])
                for file in files
                if "upload-time" in file
            ]
            if not uploads:
                untimed.append(package["name"])
            elif package["name"] == "bakefile" and min(uploads) > cutoff:
                # with the line, uv would lock an older bakefile than the one that just ran
                return (
                    f"bakefile {package['version']} is younger than {self.wanted}. The next "
                    "`bake update` or `bake setup-dev` adds it once the release is old enough"
                )
        return self._untimed_reason(list(dict.fromkeys(untimed))) if untimed else None

    def _untimed_reason(self, names: list[str]) -> str:
        # uv refuses every version without a publish time once the line is there
        shown = names[:MAX_NAMED_PACKAGES]
        more = f" and {len(names) - len(shown)} more" if len(names) > len(shown) else ""
        entries = ", ".join(f"{name} = false" for name in shown)
        return (
            f"the lock has no publish time for {', '.join(shown)}{more}. If `bake update` does not "
            "fill it in, the package index gives none: add the line by hand, with "
            f"`{EXEMPTIONS} = {{ {entries} }}`"
        )

    def _delayed_packages(self) -> Iterable[dict[str, Any]]:
        entries: Any = replace(self, name=EXEMPTIONS).value() or {}
        exempt = {_NAME_SEPARATOR.sub("-", name).lower() for name in entries if not entries[name]}
        for package in self._locked_packages():
            if "registry" in package.get("source", {}) and package["name"] not in exempt:
                yield package

    def _locked_packages(self) -> Iterable[dict[str, Any]]:
        for lock in self.locks():
            # a lock that is missing or broken is uv's to report
            with suppress(FileNotFoundError, ValueError):
                yield from tomllib.loads(lock.read_text(encoding="utf-8")).get("package", [])


@dataclass(frozen=True)
class ScriptReleaseAge(UvReleaseAge):
    def _value_in(self, text: str) -> object | None:
        block = find_inline(text)
        return None if block is None else super()._value_in(inline_toml(block))

    def _with_line(self, text: str) -> str:
        block = find_inline(text)
        if block is None:
            raise ValueError(f"{self.path.as_posix()} has no PEP 723 block")
        lines = super()._with_line(inline_toml(block)).splitlines()
        commented = "".join(f"# {line}\n" if line else "#\n" for line in lines)
        start, end = block.span("content")
        return f"{text[:start]}{commented}{text[end:]}"


@dataclass(frozen=True)
class NpmrcReleaseAge(WritableReleaseAgeFile):
    # latin-1 reads any .npmrc back byte for byte, so no decode error can quote it
    encoding: ClassVar[str] = "latin-1"

    @property
    def key(self) -> str:
        return _NPM_KEY

    @staticmethod
    def _top_level_end(text: str) -> int:
        section = _NPM_SECTION.search(text)
        return len(text) if section is None else section.start()

    def _value_in(self, text: str) -> object | None:
        lines = _NPM_LINE.findall(text[: self._top_level_end(text)])
        return lines[-1].strip().strip("\"'") if lines else None

    def _with_line(self, text: str) -> str:
        end = self._top_level_end(text)
        top = text[:end]
        if top and not top.endswith("\n"):
            top += "\n"
        return f"{top}{_NPM_KEY}={self.wanted}\n{text[end:]}"


@dataclass(frozen=True)
class RenovateReleaseAge(ReleaseAgeFile):
    synced: bool

    @property
    def key(self) -> str:
        return _RENOVATE_KEY

    @property
    def added_by_setup_dev(self) -> bool:
        return self.synced

    def _value_in(self, text: str) -> object | None:
        # a package rule may hold its own delay, so only the top level counts
        depth = 0
        value: str | None = None
        after_key = False
        for token in _JSON5_TOKEN.finditer(text):
            if token["open"]:
                depth += 1
            elif token["close"]:
                depth -= 1
            elif token["text"]:
                name = token["text"].strip("\"'")
                if after_key:
                    value = name
                after_key = depth == 1 and bool(token["colon"]) and name == _RENOVATE_KEY
        return value
