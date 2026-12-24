from pathlib import Path

import pytest

from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bakelib.utils.dry_run import echo_would_remove, echo_would_set_version


class TestEchoWouldRemove:
    def test_names_an_existing_path(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        (tmp_path / "target" / "package").mkdir(parents=True)
        monkeypatch.chdir(tmp_path)

        echo_would_remove(Path("target") / "package")

        captured = capsys.readouterr()
        assert strip_ansi(captured.err) == f"{MARKS.start} Would remove target/package\n"
        assert captured.out == ""

    def test_says_nothing_for_a_missing_path(
        self, tmp_path: Path, capsys: pytest.CaptureFixture
    ) -> None:
        echo_would_remove(tmp_path / "dist")

        captured = capsys.readouterr()
        assert (captured.out, captured.err) == ("", "")


def test_echo_would_set_version_names_the_file(capsys: pytest.CaptureFixture) -> None:
    echo_would_set_version("1.2.3", Path("[bold]") / "Cargo.toml")

    said = f"{MARKS.start} Would set version 1.2.3 in [bold]/Cargo.toml\n"
    captured = capsys.readouterr()
    assert (captured.out, strip_ansi(captured.err)) == ("", said)
