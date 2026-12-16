import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import TypeVar

from bakelib.spaces.base import BaseSpace

# GitHub's own limit on a label description
_MAX_DESCRIPTION = 100
_COLOR = re.compile(r"[0-9a-fA-F]{6}")


@dataclass(frozen=True)
class GitHubLabel:
    name: str
    color: str
    description: str

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("GitHub label: give it a name")
        if self.color.startswith("#") and _COLOR.fullmatch(self.color[1:]):
            raise ValueError(
                f"GitHub label {self.name!r}: drop the leading '#' from colour {self.color!r}"
            )
        if not _COLOR.fullmatch(self.color):
            raise ValueError(
                f"GitHub label {self.name!r}: colour {self.color!r} is not six hex digits"
            )
        if len(self.description) > _MAX_DESCRIPTION:
            raise ValueError(
                f"GitHub label {self.name!r}: the description has {len(self.description)} "
                f"characters, over GitHub's limit of {_MAX_DESCRIPTION}"
            )
        object.__setattr__(self, "color", self.color.lower())


@dataclass(frozen=True)
class GitHubRepositorySetting:
    key: str
    value: bool | str | int

    def __eq__(self, other: object) -> bool:
        # Python has True == 1, but YAML and GitHub tell them apart
        return isinstance(other, GitHubRepositorySetting) and (
            (self.key, type(self.value), self.value) == (other.key, type(other.value), other.value)
        )


_Declarer = TypeVar("_Declarer")
_Entry = TypeVar("_Entry", GitHubLabel, GitHubRepositorySetting)


def entry_key(entry: GitHubLabel | GitHubRepositorySetting) -> str:
    # GitHub keeps one label per name regardless of case
    return entry.name.casefold() if isinstance(entry, GitHubLabel) else entry.key


def describe_entry(entry: GitHubLabel | GitHubRepositorySetting) -> str:
    if isinstance(entry, GitHubLabel):
        return f"{entry.name!r} (colour {entry.color!r}, description {entry.description!r})"
    return repr(entry.value)


def _differ(entry: GitHubLabel | GitHubRepositorySetting, other: object) -> bool:
    if isinstance(entry, GitHubLabel) and isinstance(other, GitHubLabel):
        return (entry.color, entry.description) != (other.color, other.description)
    return entry != other


def find_clash(
    declared: Iterable[tuple[_Declarer, _Entry]],
) -> tuple[tuple[_Declarer, _Entry], tuple[_Declarer, _Entry]] | None:
    first: dict[str, tuple[_Declarer, _Entry]] = {}
    for declarer, entry in declared:
        seen = first.setdefault(entry_key(entry), (declarer, entry))
        if _differ(entry, seen[1]):
            return seen, (declarer, entry)
    return None


class _GitHubDeclarationsSpace(BaseSpace):
    def _get_github_labels(self) -> list[GitHubLabel]:
        return []

    def _get_github_repository_settings(self) -> list[GitHubRepositorySetting]:
        return []

    def _check_github_declarations(self) -> None:
        # a hook: ends the super() chain; the Spaces that extend this one add the checks
        pass
