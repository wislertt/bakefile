import pytest

from bake._typer_compat import Abort
from bakelib.refreshable_cache.utils import ask_hidden
from tests.utils.fake_fnox import FakeFnox


def test_on_windows_the_prompt_goes_to_stderr(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("bakelib.refreshable_cache.utils.sys.platform", "win32")
    monkeypatch.setattr("getpass.getpass", lambda _prompt: "fake-one")

    assert ask_hidden("DEMO_TOKEN", "Value of DEMO_TOKEN") == "fake-one"

    shown = capsys.readouterr()
    assert shown.out == ""
    assert "Value of DEMO_TOKEN" in shown.err


@pytest.mark.parametrize(
    ("pressed", "raised"),
    [(KeyboardInterrupt, KeyboardInterrupt), (EOFError, Abort)],
    ids=["ctrl-c", "end-of-input"],
)
def test_on_windows_only_ctrl_c_at_the_prompt_is_an_interrupt(
    monkeypatch: pytest.MonkeyPatch,
    pressed: type[BaseException],
    raised: type[BaseException],
) -> None:
    def stop(_prompt: str) -> str:
        raise pressed

    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", FakeFnox())
    monkeypatch.setattr("bakelib.refreshable_cache.utils.sys.platform", "win32")
    monkeypatch.setattr("getpass.getpass", stop)

    with pytest.raises(raised):
        ask_hidden("DEMO_TOKEN", "Value of DEMO_TOKEN")
