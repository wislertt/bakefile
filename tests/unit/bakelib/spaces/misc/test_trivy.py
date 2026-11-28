import pytest

from bake import Context
from bake.ui.logger import strip_ansi
from bakelib import PythonSpace, TrivySpace


def _err(capsys: pytest.CaptureFixture) -> str:
    return strip_ansi(capsys.readouterr().err)


def test_scan_runs_trivy_on_the_project(mock_ctx: Context, capsys: pytest.CaptureFixture) -> None:
    with mock_ctx:
        TrivySpace().scan()

    assert "trivy fs --exit-code 1 ." in _err(capsys)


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


def test_manages_no_security_workflow() -> None:
    assert ".github/workflows/security.yml" not in TrivySpace()._get_managed_files()
