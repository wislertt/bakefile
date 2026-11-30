import pytest

from bakelib import CiVars, PythonSpace


class CiFirstBook(CiVars, PythonSpace): ...


class SpaceFirstBook(PythonSpace, CiVars): ...


@pytest.mark.parametrize("book", [CiFirstBook, SpaceFirstBook], ids=lambda b: b.__name__)
def test_ci_vars_composed_with_python_space_reads_ci_from_env(
    book: type[CiVars], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CI", "true")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")

    instance = book()

    assert instance.ci is True
    assert instance.github_actions is True


def test_ci_vars_default_to_false_outside_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)

    assert CiVars().ci is False
