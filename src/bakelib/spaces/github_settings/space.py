import json
import shutil
import textwrap
from collections.abc import Iterable, Mapping
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any, ClassVar, TypeVar

from bake import Skip, Warn
from bake.utils.settings import bake_settings
from bakelib.managed_content import (
    ManagedContent,
    ManagedContentError,
    ManagedFile,
    exit_on_error,
)
from bakelib.spaces.base import SetupDevStep, SetupDevSteps
from bakelib.utils import Fetch

from ._declarations import (
    GitHubLabel,
    GitHubRepositorySetting,
    GitHubRuleset,
    _GitHubDeclarationsSpace,
    describe_entry,
    entry_key,
    find_clash,
)

_SETTINGS = ".github/settings.yml"
_APP_INSTALL = "https://github.com/apps/settings"

_Entry = TypeVar("_Entry", GitHubLabel, GitHubRepositorySetting, GitHubRuleset)
# GitHub's id for the repository admin role, the one actor that may bypass bake's rulesets
_ADMIN_ROLE = 5
_PULL_REQUEST_PARAMETERS = (
    "dismiss_stale_reviews_on_push",
    "require_code_owner_review",
    "require_last_push_approval",
    "required_review_thread_resolution",
)
# with deploy events a deploy job's token can write: it may push the storage branch, nothing else
DEFAULT_BRANCH_RULESET = GitHubRuleset(
    "bake-default-branch",
    "branch",
    ("~DEFAULT_BRANCH",),
    ("deletion", "non_fast_forward", "pull_request"),
)
# creation stays open for semantic-release, and a pre-release tag may move, as a re-run pre-release
# job force-pushes it
RELEASE_TAGS_RULESET = GitHubRuleset(
    "bake-release-tags",
    "tag",
    ("refs/tags/v*.*.*", "refs/tags/*@v*.*.*"),
    ("deletion", "update"),
    exclude=("refs/tags/v*.*.*-*", "refs/tags/*@v*.*.*-*"),
)


def _scalar(text: str) -> str:
    # always quoted: YAML readers disagree on text such as 1e3
    return json.dumps(text, ensure_ascii=False)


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


def _rule_text(rule: str) -> str:
    if rule != "pull_request":
        return f"- type: {rule}\n"
    parameters = [f"{name}: false" for name in _PULL_REQUEST_PARAMETERS]
    parameters.append("required_approving_review_count: 0")
    return "- type: pull_request\n  parameters:\n" + "".join(
        f"      {line}\n" for line in sorted(parameters)
    )


def _patterns_text(key: str, patterns: tuple[str, ...]) -> str:
    if not patterns:
        return f"          {key}: []\n"
    return f"          {key}:\n" + "".join(f"              - {_scalar(p)}\n" for p in patterns)


def _ruleset_text(ruleset: GitHubRuleset) -> str:
    rules = "".join(textwrap.indent(_rule_text(rule), "      ") for rule in ruleset.rules)
    return (
        f"- name: {_scalar(ruleset.name)}\n"
        f"  target: {ruleset.target}\n"
        "  enforcement: active\n"
        "  bypass_actors:\n"
        f"      - actor_id: {_ADMIN_ROLE}\n"
        "        actor_type: RepositoryRole\n"
        "        bypass_mode: always\n"
        "  conditions:\n"
        "      ref_name:\n"
        f"{_patterns_text('include', ruleset.include)}"
        f"{_patterns_text('exclude', ruleset.exclude)}"
        "  rules:\n"
        f"{rules}"
    )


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


def _declared_by_class(space: object, method: str) -> list[tuple[type, _Entry]]:
    overriders = [cls for cls in type(space).__mro__ if method in vars(cls)]
    returned: list[list[_Entry]] = [getattr(cls, method)(space) for cls in overriders]
    added: list[tuple[type, _Entry]] = []
    for index, cls in enumerate(overriders):
        inherited = returned[index + 1] if index + 1 < len(returned) else []
        added += [(cls, entry) for entry in returned[index] if entry not in inherited]
    return [pair for pair in added if pair[1] in returned[0]] if returned else []


def _class_by_key(space: object, method: str) -> dict[str, type]:
    return {entry_key(entry): cls for cls, entry in reversed(_declared_by_class(space, method))}


def _check_clashes(space: object, kind: str, method: str) -> None:
    if clash := find_clash(_declared_by_class(space, method)):
        (first_cls, first), (cls, entry) = clash
        raise ManagedContentError(
            f"GitHub settings: {kind} {entry_key(first)!r} is declared by both "
            f"{first_cls.__name__} as {describe_entry(first)} and {cls.__name__} as "
            f"{describe_entry(entry)}; drop one of the two in `{method}()`"
        )


def _block_yaml(blocks: Mapping[str, str], block: str) -> Any:
    # pre-3.15-lazy
    import yaml

    try:
        return yaml.safe_load(textwrap.dedent(blocks.get(block, "")))
    except yaml.YAMLError:
        # the app reports a broken file; this check only looks for clashes
        return None


def _check_blocks(
    labels: Mapping[str, type],
    settings: Mapping[str, type],
    rulesets: Mapping[str, type],
    blocks: Mapping[str, str],
) -> None:
    written = _block_yaml(blocks, "repo")
    if rulesets and isinstance(written, dict) and "rulesets" in written:
        declarers = sorted({cls.__name__ for cls in rulesets.values()})
        raise ManagedContentError(
            f"GitHub settings: `rulesets` is written in the editable block 'repo' and "
            f"{', '.join(declarers)} declares rulesets {sorted(rulesets)}; the file holds one "
            f"`rulesets` list (move yours to `_get_github_rulesets()` in your bakebook)"
        )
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


def _unique(entries: Iterable[_Entry]) -> list[_Entry]:
    unique: dict[str, _Entry] = {}
    for entry in entries:
        unique.setdefault(entry_key(entry), entry)
    return list(unique.values())


class GitHubSettingsSpace(_GitHubDeclarationsSpace):
    files_only: ClassVar[bool] = True
    repo_root_only: ClassVar[bool] = True

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        return {**super()._get_managed_files(), _SETTINGS: self._github_settings()}

    def _github_settings(self) -> ManagedFile:
        declared_settings = sorted(self._get_github_repository_settings(), key=entry_key)
        declared_labels = sorted(
            self._get_github_labels(), key=lambda label: (entry_key(label), label.name)
        )
        settings = ManagedFile(__package__, "github-settings.yml")
        for setting in _unique(declared_settings):
            settings = settings.insert("github_repository_settings", _setting_text(setting))
        for label in _unique(declared_labels):
            settings = settings.insert("github_labels", _label_text(label))
        rulesets = _unique(sorted(self._get_github_rulesets(), key=entry_key))
        if rulesets:
            # the app deletes every ruleset a listed `rulesets` leaves out, so none is written empty
            text = "".join(textwrap.indent(_ruleset_text(r), "    ") for r in rulesets)
            settings = settings.insert("github_rulesets", f"rulesets:\n{text}\n")
        return settings

    def _get_github_rulesets(self) -> list[GitHubRuleset]:
        bakes = (
            [DEFAULT_BRANCH_RULESET, RELEASE_TAGS_RULESET] if self._records_deploy_events() else []
        )
        return [*super()._get_github_rulesets(), *bakes]

    def _check_github_declarations(self) -> None:
        super()._check_github_declarations()
        _check_clashes(self, "label", "_get_github_labels")
        _check_clashes(self, "repository setting", "_get_github_repository_settings")
        _check_clashes(self, "ruleset", "_get_github_rulesets")

    def _managed_content(self, fetch: Fetch) -> ManagedContent:
        # not while the files are assembled: the migration steps do that too, and would fail first
        with exit_on_error():
            self._check_github_declarations()
        content = super()._managed_content(fetch)
        check = partial(
            _check_blocks,
            _class_by_key(self, "_get_github_labels"),
            _class_by_key(self, "_get_github_repository_settings"),
            _class_by_key(self, "_get_github_rulesets"),
        )
        return replace(content, checks={**content.checks, _SETTINGS: check})

    def _get_setup_dev_steps(self, **options: object) -> SetupDevSteps:
        check = SetupDevStep(
            self._compare_github_labels,
            at="project",
            help="Warn when GitHub's labels differ from the file",
        )
        return super()._get_setup_dev_steps(**options).add({"github-settings": check})

    def _compare_github_labels(self) -> Skip | Warn | None:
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
            color=False,
            dry_run=False,
        )
        if result.returncode != 0:
            lines = (result.stderr or "").strip().splitlines()
            return Skip(lines[0] if lines else "gh label list failed")
        on_github = {label["name"] for label in json.loads(result.stdout or "[]")}
        # exact names, as the app compares them
        missing, deleted = listed - on_github, on_github - listed
        wanted = {name.casefold(): name for name in missing}
        renames = {name: wanted[name.casefold()] for name in deleted if name.casefold() in wanted}
        findings = []
        if renames:
            pairs = ", ".join(f"{old} to {new}" for old, new in sorted(renames.items()))
            findings.append(
                f"Labels on GitHub that differ from {_SETTINGS} only by case, which the Settings "
                f"app deletes on the next push that changes the file on the default branch. To "
                f"keep one, rename it on GitHub: {pairs}."
            )
        if missing := sorted(missing - set(renames.values())):
            findings.append(
                f"Labels in {_SETTINGS} missing on GitHub: {', '.join(missing)}. The Settings "
                "app applies the file only once it reaches the default branch; if it has, the "
                f"app is likely not installed ({_APP_INSTALL}), or it was installed after the "
                "file was merged and waits for a push that changes the file."
            )
        if deleted := sorted(deleted - set(renames)):
            findings.append(
                "Labels on GitHub the Settings app deletes on the next push that changes "
                f"{_SETTINGS} on the default branch: {', '.join(deleted)}. To keep one, add it "
                "to the file's `labels` block."
            )
        return Warn("\n".join(findings)) if findings else None


class SquashMergeGitHubSettingsSpace(GitHubSettingsSpace):
    def _get_github_repository_settings(self) -> list[GitHubRepositorySetting]:
        # deploy events read the Regressed-in trailer the PR body carries to the default branch
        message = "PR_BODY" if self._records_deploy_events() else "COMMIT_MESSAGES"
        return [
            *super()._get_github_repository_settings(),
            GitHubRepositorySetting("allow_squash_merge", True),
            GitHubRepositorySetting("allow_merge_commit", False),
            GitHubRepositorySetting("allow_rebase_merge", False),
            GitHubRepositorySetting("squash_merge_commit_title", "PR_TITLE"),
            GitHubRepositorySetting("squash_merge_commit_message", message),
        ]
