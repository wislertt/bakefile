from pathlib import Path

import pytest

from bake import Context
from bake.ui.logger import strip_ansi
from bakelib import ManagedContentSpace, PythonSpace, TrivySpace


def _err(capsys: pytest.CaptureFixture) -> str:
    return strip_ansi(capsys.readouterr().err)


def test_scan_runs_trivy_on_the_project(mock_ctx: Context, capsys: pytest.CaptureFixture) -> None:
    with mock_ctx:
        TrivySpace().scan()

    assert "trivy fs --exit-code 1 ." in _err(capsys)


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_scan_passes_the_yaml_ignorefile_when_it_exists(
    project: Path, mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    (project / ".trivyignore.yaml").write_text("vulnerabilities: []\n")

    with mock_ctx:
        TrivySpace().scan()

    assert "trivy fs --exit-code 1 --ignorefile .trivyignore.yaml ." in _err(capsys)


@pytest.mark.usefixtures("project")
def test_scan_passes_no_ignorefile_when_the_file_is_absent(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    with mock_ctx:
        TrivySpace().scan()

    err = _err(capsys)
    assert "trivy fs --exit-code 1 ." in err
    assert "--ignorefile" not in err


def test_scan_passes_a_custom_ignorefile(
    project: Path, mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    class MyBakebook(TrivySpace):
        trivyignore_file = "security/trivyignore.yaml"

    (project / "security").mkdir()
    (project / "security" / "trivyignore.yaml").write_text("vulnerabilities: []\n")
    (project / ".trivyignore.yaml").write_text("vulnerabilities: []\n")

    with mock_ctx:
        MyBakebook().scan()

    assert "trivy fs --exit-code 1 --ignorefile security/trivyignore.yaml ." in _err(capsys)


def test_scan_never_passes_an_ignorefile_when_set_to_none(
    project: Path, mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    class MyBakebook(TrivySpace):
        trivyignore_file = None

    (project / ".trivyignore.yaml").write_text("vulnerabilities: []\n")

    with mock_ctx:
        MyBakebook().scan()

    err = _err(capsys)
    assert "trivy fs --exit-code 1 ." in err
    assert "--ignorefile" not in err


def test_trivy_is_a_mise_tool() -> None:
    assert "trivy" in TrivySpace()._get_mise_tools()


def test_tools_lists_trivy(mock_ctx: Context, capsys: pytest.CaptureFixture) -> None:
    with mock_ctx:
        TrivySpace().tools()

    assert "trivy" in strip_ansi(capsys.readouterr().out).splitlines()


@pytest.mark.parametrize("slow", [0, 1])
def test_lint_does_not_run_trivy(
    mock_ctx: Context, capsys: pytest.CaptureFixture, slow: int
) -> None:
    with mock_ctx:
        TrivySpace().lint(slow=slow)

    err = _err(capsys)
    assert "oxfmt" in err
    assert "trivy" not in err


def test_scan_works_composed_with_a_language_space(
    mock_ctx: Context, capsys: pytest.CaptureFixture
) -> None:
    class MyBakebook(PythonSpace, TrivySpace):
        pass

    with mock_ctx:
        MyBakebook().scan()

    assert "trivy fs --exit-code 1 ." in _err(capsys)
    assert {"trivy", "uv"} <= MyBakebook()._get_mise_tools()


class ManagedTrivySpace(TrivySpace, ManagedContentSpace): ...


def test_manages_no_security_workflow() -> None:
    assert ".github/workflows/security.yml" not in ManagedTrivySpace()._get_managed_files()
