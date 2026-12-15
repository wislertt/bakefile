import json
import shutil
import textwrap
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any, ClassVar, TypeVar

from bake import Skip, Warn
from bake.utils.settings import bake_settings
from bakelib.managed_content import ManagedContent, ManagedContentError, ManagedFile
from bakelib.spaces.base import (
    BaseSpace,
    GitHubLabel,
    GitHubRepositorySetting,
    SetupDevStep,
    SetupDevSteps,
)
from bakelib.utils import Fetch

_SETTINGS = ".github/settings.yml"
_APP_INSTALL = "https://github.com/apps/settings"

_Entry = TypeVar("_Entry", GitHubLabel, GitHubRepositorySetting)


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


def _listed_label_names() -> set[str] | Skip | None:
    # pre-3.15-lazy
    import yaml

    try:
        settings = yaml.safe_load(Path(_SETTINGS).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Skip(f"{_SETTINGS} does not exist")
    except (OSError, UnicodeDecodeError):
        return Skip(f"{_SETTINGS} cannot be read")
    except yaml.YAMLError:
        return Skip(f"{_SETTINGS} is not valid YAML")
    labels = settings.get("labels") if isinstance(settings, dict) else settings
    # a null list makes the app change no label
    if labels is None:
        return None
    if not isinstance(labels, list):
        return Skip(f"{_SETTINGS} holds no list of labels")
    return {
        label["name"]
        for label in labels
        if isinstance(label, dict) and isinstance(label.get("name"), str)
    }


def _declarers(space: object, method: str) -> list[tuple[type, _Entry]]:
    # a class owns what its override returns minus what the next override returns
    overriders = [cls for cls in type(space).__mro__ if method in vars(cls)]
    returned: list[list[_Entry]] = [getattr(cls, method)(space) for cls in overriders]
    owned: list[tuple[type, _Entry]] = []
    for index, cls in enumerate(overriders):
        below = returned[index + 1] if index + 1 < len(returned) else []
        owned += [(cls, entry) for entry in returned[index] if entry not in below]
    return [pair for pair in owned if pair[1] in returned[0]] if returned else []


def _check_clashes(
    declared: Sequence[tuple[type, _Entry]],
    key: Callable[[_Entry], str],
    value: Callable[[_Entry], object],
    describe: Callable[[_Entry], str],
    kind: str,
    method: str,
) -> None:
    first: dict[str, tuple[type, _Entry]] = {}
    for cls, entry in declared:
        seen_cls, seen = first.setdefault(key(entry), (cls, entry))
        if value(seen) != value(entry):
            raise ManagedContentError(
                f"GitHub settings: {kind} {key(seen)!r} is declared by both "
                f"{seen_cls.__name__} as {describe(seen)} and {cls.__name__} as "
                f"{describe(entry)}; drop one of the two in `{method}`"
            )


def _describe_label(label: GitHubLabel) -> str:
    return f"{label.name!r} (color {label.color!r}, description {label.description!r})"


def _describe_setting(setting: GitHubRepositorySetting) -> str:
    return repr(setting.value)


def _block_yaml(blocks: Mapping[str, str], block: str) -> Any:
    # pre-3.15-lazy
    import yaml

    try:
        return yaml.safe_load(textwrap.dedent(blocks.get(block, "")))
    except yaml.YAMLError:
        # the app reports a broken file; this check only looks for clashes
        return None


def _check_blocks(
    labels: Mapping[str, type], settings: Mapping[str, type], blocks: Mapping[str, str]
) -> None:
    written = _block_yaml(blocks, "labels")
    for entry in written if isinstance(written, list) else []:
        name = entry.get("name") if isinstance(entry, dict) else None
        if isinstance(name, str) and name.casefold() in labels:
            raise ManagedContentError(
                f"GitHub settings: label {name!r} is written in the editable block 'labels' "
                f"and declared by {labels[name.casefold()].__name__}; a label appears once "
                f"(drop the declared one in `_get_github_labels()` in your bakebook to keep "
                f"the written one)"
            )
    written = _block_yaml(blocks, "repository")
    for key in written if isinstance(written, dict) else {}:
        if key in settings:
            raise ManagedContentError(
                f"GitHub settings: repository setting {key!r} is written in the editable block "
                f"'repository' and declared by {settings[key].__name__}; a setting appears once "
                f"(drop the declared one in `_get_github_repository_settings()` in your bakebook "
                f"to keep the written one)"
            )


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
        _check_clashes(
            _declarers(self, "_get_github_labels"),
            lambda label: label.name.casefold(),
            lambda label: (label.color, label.description),
            _describe_label,
            "label",
            "_get_github_labels()",
        )
        _check_clashes(
            _declarers(self, "_get_github_repository_settings"),
            lambda setting: setting.key,
            # typed, since True == 1
            lambda setting: (type(setting.value), setting.value),
            _describe_setting,
            "repository setting",
            "_get_github_repository_settings()",
        )
        settings = ManagedFile(__package__, "github-settings.yml")
        # sorted, so the file does not depend on base order
        for setting in _unique_settings(self._get_github_repository_settings()):
            settings = settings.insert("github_repository_settings", _setting_text(setting))
        for label in _unique_labels(self._get_github_labels()):
            settings = settings.insert("github_labels", _label_text(label))
        return settings

    def _managed_content(self, fetch: Fetch) -> ManagedContent:
        content = super()._managed_content(fetch)
        labels = {
            label.name.casefold(): cls
            for cls, label in reversed(_declarers(self, "_get_github_labels"))
        }
        settings = {
            setting.key: cls
            for cls, setting in reversed(_declarers(self, "_get_github_repository_settings"))
        }
        # the repo block is the app's catch-all, so it is not read
        check = partial(_check_blocks, labels, settings)
        return replace(content, checks={**content.checks, _SETTINGS: check})

    def _get_setup_dev_steps(self, **options: object) -> SetupDevSteps:
        # alone, after the install batch
        check = SetupDevStep(
            self._compare_github_labels,
            at="project",
            help="Warn when GitHub's labels differ from the file",
        )
        return super()._get_setup_dev_steps(**options).add({"github-settings": check})

    def _compare_github_labels(self) -> Skip | Warn | None:
        # CI makes no label API calls, so its token needs no extra permission
        if bake_settings.github_actions:
            return Skip("in GitHub Actions")
        if shutil.which("gh") is None:
            return Skip("gh is not on the path")
        listed = _listed_label_names()
        if not isinstance(listed, set):
            return listed
        result = self.ctx.run(
            ["gh", "label", "list", "--json", "name", "--limit", "1000"],
            capture_output=True,
            check=False,
            echo=False,
            stream=False,
            dry_run=False,
        )
        if result.returncode != 0:
            # logged out, offline or no GitHub remote: a check that cannot run never nags
            lines = (result.stderr or "").strip().splitlines()
            return Skip(lines[0] if lines else "gh label list failed")
        on_github = {label["name"] for label in json.loads(result.stdout or "[]")}
        # exact names, as the app compares them
        findings = []
        if missing := sorted(listed - on_github):
            findings.append(
                f"Labels in {_SETTINGS} missing on GitHub: {', '.join(missing)}. The Settings "
                "app applies the file only once it reaches the default branch; if it has, the "
                f"app is likely not installed: {_APP_INSTALL}"
            )
        if deleted := sorted(on_github - listed):
            findings.append(
                "Labels on GitHub the Settings app deletes on the next push to the default "
                f"branch: {', '.join(deleted)}. To keep one, add it to the `labels` block of "
                f"{_SETTINGS}."
            )
        return Warn("\n".join(findings)) if findings else None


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
