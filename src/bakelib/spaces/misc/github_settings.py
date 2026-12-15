import json
from typing import ClassVar

from bakelib.managed_content import ManagedFile
from bakelib.spaces.base import BaseSpace, GitHubLabel, GitHubRepositorySetting

_SETTINGS = ".github/settings.yml"


def _scalar(text: str) -> str:
    # pre-3.15-lazy
    import yaml

    # plain where YAML reads the text back unchanged, else a double-quoted string
    try:
        plain = "\n" not in text and yaml.safe_load(text) == text
    except yaml.YAMLError:
        plain = False
    return text if plain else json.dumps(text, ensure_ascii=False)


def _value(value: bool | str | int) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    return _scalar(value)


def _label_text(label: GitHubLabel) -> str:
    return (
        f"- name: {_scalar(label.name)}\n"
        f'  color: "{label.color}"\n'
        f"  description: {_scalar(label.description)}\n"
    )


def _setting_text(setting: GitHubRepositorySetting) -> str:
    return f"{setting.key}: {_value(setting.value)}\n"


def _unique_labels(labels: list[GitHubLabel]) -> list[GitHubLabel]:
    unique: dict[tuple[str, str, str], GitHubLabel] = {}
    for label in sorted(labels, key=lambda label: (label.name.casefold(), label.name)):
        # GitHub keeps one label per name regardless of case
        unique.setdefault((label.name.casefold(), label.color, label.description), label)
    return list(unique.values())


def _unique_settings(settings: list[GitHubRepositorySetting]) -> list[GitHubRepositorySetting]:
    unique: dict[tuple[str, type, bool | str | int], GitHubRepositorySetting] = {}
    for setting in sorted(settings, key=lambda setting: setting.key):
        # keyed by type too, since True == 1
        unique.setdefault((setting.key, type(setting.value), setting.value), setting)
    return list(unique.values())


class GitHubSettingsSpace(BaseSpace):
    files_only: ClassVar[bool] = True
    repo_root_only: ClassVar[bool] = True

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {**super()._get_managed_files(), _SETTINGS: self._github_settings()}

    def _github_settings(self) -> ManagedFile:
        settings = ManagedFile(__package__, "github-settings.yml")
        # sorted, so the file does not depend on base order
        for setting in _unique_settings(self._get_github_repository_settings()):
            settings = settings.insert("github_repository_settings", _setting_text(setting))
        for label in _unique_labels(self._get_github_labels()):
            settings = settings.insert("github_labels", _label_text(label))
        return settings


class SquashMergeGitHubSettingsSpace(GitHubSettingsSpace):
    def _get_github_repository_settings(self) -> list[GitHubRepositorySetting]:
        return [
            *super()._get_github_repository_settings(),
            GitHubRepositorySetting("allow_squash_merge", True),
            GitHubRepositorySetting("allow_merge_commit", False),
            GitHubRepositorySetting("allow_rebase_merge", False),
            GitHubRepositorySetting("squash_merge_commit_title", "PR_TITLE"),
            GitHubRepositorySetting("squash_merge_commit_message", "COMMIT_MESSAGES"),
        ]
