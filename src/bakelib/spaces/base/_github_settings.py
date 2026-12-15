import re
from dataclasses import dataclass

from ._managed_content import _ManagedContentSpace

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


@dataclass(frozen=True)
class GitHubRepositorySetting:
    key: str
    value: bool | str | int

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, GitHubRepositorySetting):
            return NotImplemented
        # Python has True == 1, but YAML and GitHub tell them apart
        return (self.key, type(self.value), self.value) == (
            other.key,
            type(other.value),
            other.value,
        )


class _GitHubSettingsSpace(_ManagedContentSpace):
    def _get_github_labels(self) -> list[GitHubLabel]:
        return []

    def _get_github_repository_settings(self) -> list[GitHubRepositorySetting]:
        return []
