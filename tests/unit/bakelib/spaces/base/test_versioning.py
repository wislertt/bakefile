import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
import zerv
from typer.testing import CliRunner, Result

from bake.ui.logger import strip_ansi
from bakelib import BaseLibSpace, BaseSpace, PythonSpace, RustSpace
from bakelib.spaces.lib.publisher import Publisher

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
        assert strip_ansi(result.output).strip() == (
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

    def test_version_reraises_other_zerv_errors(self) -> None:
        other = RuntimeError("zerv command failed: Error: something else\n")
        with patch("bakelib.spaces.base._versioning.zerv.flow", side_effect=other):
            result = runner.invoke(PlainSpace()._app, ["version"])

        assert result.exit_code != 0
        assert result.exception is other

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
        assert strip_ansi(result.output).strip() == expected

    def test_stack_space_version_source_wins_over_git(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "Cargo.toml").write_text('[package]\nname = "demo"\nversion = "3.4.5"\n')
        monkeypatch.chdir(tmp_path)

        with patch("bakelib.spaces.base._versioning.zerv.flow", side_effect=_tagged_repo_flow):
            result = runner.invoke(RustSpace()._app, ["version"])

        assert result.exit_code == 0, result.output
        assert strip_ansi(result.output).strip() == "3.4.5"


class RustFirstSpace(RustSpace, PythonSpace):
    pass


class PythonFirstSpace(PythonSpace, RustSpace):
    pass


class RustPythonLibSpace(RustSpace, PythonSpace, BaseLibSpace):
    def get_publish_registries(self) -> set[str]:
        return set()

    def get_publisher(self, registry: str) -> Publisher:
        raise NotImplementedError(registry)


def _write_cargo_toml(path: Path, version: str) -> None:
    (path / "Cargo.toml").write_text(f'[package]\nname = "demo"\nversion = "{version}"\n')


def _invoke_version(space: BaseSpace, *, pyproject: str | None = None) -> Result:
    with (
        patch("bakelib.spaces.base._versioning.zerv.flow", side_effect=_tagged_repo_flow),
        patch.object(PythonSpace, "_uv_version", return_value=("demo", pyproject)),
    ):
        return runner.invoke(space._app, ["version"])


@pytest.fixture
def in_tmp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.mark.parametrize("space_cls", [RustFirstSpace, PythonFirstSpace])
class TestVersionSourcesInBothBaseOrders:
    def test_agreeing_sources_give_the_shared_version(
        self, space_cls: type[BaseSpace], in_tmp: Path
    ) -> None:
        _write_cargo_toml(in_tmp, "1.2.3-alpha.1")

        result = _invoke_version(space_cls(), pyproject="1.2.3a1")

        assert result.exit_code == 0, result.output
        assert strip_ansi(result.output).strip() in {"1.2.3-alpha.1", "1.2.3a1"}

    def test_disagreeing_sources_fail_naming_each_source_and_value(
        self, space_cls: type[BaseSpace], in_tmp: Path
    ) -> None:
        _write_cargo_toml(in_tmp, "1.2.3")

        result = _invoke_version(space_cls(), pyproject="1.3.0")

        assert result.exit_code != 0
        assert isinstance(result.exception, ValueError)
        message = str(result.exception)
        assert "Version mismatch" in message
        assert "Cargo.toml: 1.2.3" in message
        assert "pyproject.toml: 1.3.0" in message


class TestVersionSources:
    def test_one_source_gives_its_version(self) -> None:
        result = _invoke_version(PythonSpace(), pyproject="4.5.6")

        assert result.exit_code == 0, result.output
        assert strip_ansi(result.output).strip() == "4.5.6"

    def test_no_source_falls_back_to_git(self) -> None:
        result = _invoke_version(PlainSpace())

        assert result.exit_code == 0, result.output
        assert (
            strip_ansi(result.output).strip()
            == "1.2.1-alpha.1.post.2 (standard-base-prerelease-post-dev)"
        )

    def test_first_source_in_the_mro_gives_the_version_format(self, in_tmp: Path) -> None:
        _write_cargo_toml(in_tmp, "1.2.3-alpha.1")

        rust_first = _invoke_version(RustFirstSpace(), pyproject="1.2.3a1")
        python_first = _invoke_version(PythonFirstSpace(), pyproject="1.2.3a1")

        assert strip_ansi(rust_first.output).strip() == "1.2.3-alpha.1"
        assert strip_ansi(python_first.output).strip() == "1.2.3a1"

    def test_rust_python_lib_space_agrees_with_no_override(self, in_tmp: Path) -> None:
        _write_cargo_toml(in_tmp, "0.8.40")

        agreed = _invoke_version(RustPythonLibSpace(), pyproject="0.8.40")
        mismatch = _invoke_version(RustPythonLibSpace(), pyproject="0.8.41")

        assert agreed.exit_code == 0, agreed.output
        assert strip_ansi(agreed.output).strip() == "0.8.40"
        assert isinstance(mismatch.exception, ValueError)
