import json
import shutil
from pathlib import Path
from typing import ClassVar

from bake import Skip, Warn
from bake.utils.settings import bake_settings
from bakelib.managed_content import ManagedFile
from bakelib.spaces.base import (
    BaseSpace,
    GitHubLabel,
    GitHubRepositorySetting,
    SetupDevStep,
    SetupDevSteps,
)

_SETTINGS = ".github/settings.yml"
_APP_INSTALL = "https://github.com/apps/settings"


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


def _listed_label_names() -> set[str] | None:
    # pre-3.15-lazy
    import yaml

    try:
        settings = yaml.safe_load(Path(_SETTINGS).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return None
    labels = settings.get("labels") if isinstance(settings, dict) else None
    # a null list makes the app change no label
    if not isinstance(labels, list):
        return None
    return {
        label["name"]
        for label in labels
        if isinstance(label, dict) and isinstance(label.get("name"), str)
    }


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
        if listed is None:
            return None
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
        on_github = {label["name"] for label in json.loads(result.stdout)}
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
