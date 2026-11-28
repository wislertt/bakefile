import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
import zerv
from typer.testing import CliRunner

from bakelib import BaseSpace, RustSpace

runner = CliRunner()

NO_TAGS = RuntimeError("zerv command failed: Error: No version tags are reachable from HEAD\n")


class PlainSpace(BaseSpace):
    pass


class ContextSchemaSpace(BaseSpace):
    _version_schema: zerv.StandardSchema = "standard-base-prerelease-post-dev-context"


def _tagged_repo_flow(**kwargs: Any) -> str:
    return f"1.2.1-alpha.1.post.2 ({kwargs['schema']})"


def _untagged_repo_flow(**kwargs: Any) -> str:
    # zerv's git source fails with no reachable tag; only the override path succeeds.
    if kwargs.get("source") != "none":
        raise NO_TAGS
    dirty = "dirty" if kwargs.get("dirty") else "clean" if kwargs.get("no_dirty") else "?"
    return (
        f"{kwargs['tag_version']}+{kwargs['distance']}.{kwargs.get('bumped_branch')}."
        f"{kwargs['bumped_commit_hash']}.{dirty}.{kwargs['schema']}"
    )


def _fake_git(
    *, count: str, branch: str, status: str
) -> Callable[..., subprocess.CompletedProcess[str]]:
    outputs = {
        ("rev-list", "--count", "HEAD"): count,
        ("branch", "--show-current"): branch,
        ("rev-parse", "HEAD"): "abc1234def\n",
        ("status", "--porcelain"): status,
    }

    def run(cmd: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        assert cmd[0] == "git"
        return subprocess.CompletedProcess(cmd, 0, stdout=outputs[tuple(cmd[1:])], stderr="")

    return run


class TestGitVersionDefault:
    def test_version_reads_git_through_zerv_with_the_space_schema(self) -> None:
        with patch("bakelib.spaces.base._versioning.zerv.flow", side_effect=_tagged_repo_flow):
            result = runner.invoke(ContextSchemaSpace()._app, ["version"])

        assert result.exit_code == 0, result.output
        assert result.output.strip() == (
            "1.2.1-alpha.1.post.2 (standard-base-prerelease-post-dev-context)"
        )

    def test_version_outside_a_git_repo_raises_a_clear_error(self) -> None:
        outside_repo = RuntimeError(
            "zerv command failed: Error: VCS not found: Not in a git repository (--source git)\n"
        )
        with patch("bakelib.spaces.base._versioning.zerv.flow", side_effect=outside_repo):
            result = runner.invoke(PlainSpace()._app, ["version"])

        assert result.exit_code != 0
        assert isinstance(result.exception, RuntimeError)
        message = str(result.exception)
        assert "PlainSpace has no version" in message
        assert "not in a git repository" in message
        assert "_get_version()" in message

    @pytest.mark.parametrize(
        ("count", "branch", "status", "expected"),
        [
            pytest.param(
                "5\n",
                "feat/x\n",
                "",
                "0.0.0+5.feat/x.abc1234def.clean.standard-base-prerelease-post-dev",
                id="no-tags",
            ),
            pytest.param(
                "1\n",
                "\n",
                " M README.md\n",
                "0.0.0+1.None.abc1234def.dirty.standard-base-prerelease-post-dev",
                id="shallow-detached-ci-clone",
            ),
        ],
    )
    def test_version_without_a_reachable_tag_counts_from_0_0_0(
        self, count: str, branch: str, status: str, expected: str
    ) -> None:
        with (
            patch("bakelib.spaces.base._versioning.zerv.flow", side_effect=_untagged_repo_flow),
            patch(
                "bakelib.spaces.base._versioning.subprocess.run",
                side_effect=_fake_git(count=count, branch=branch, status=status),
            ),
        ):
            result = runner.invoke(PlainSpace()._app, ["version"])

        assert result.exit_code == 0, result.output
        assert result.output.strip() == expected

    def test_stack_space_version_source_wins_over_git(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "Cargo.toml").write_text('[package]\nname = "demo"\nversion = "3.4.5"\n')
        monkeypatch.chdir(tmp_path)

        with patch("bakelib.spaces.base._versioning.zerv.flow", side_effect=_tagged_repo_flow):
            result = runner.invoke(RustSpace()._app, ["version"])

        assert result.exit_code == 0, result.output
        assert result.output.strip() == "3.4.5"
