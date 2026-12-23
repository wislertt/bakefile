import json
from unittest.mock import MagicMock, patch

import pytest

from bake import Context
from bake.ui.logger import strip_ansi
from bake.ui.look import MARKS
from bakelib.spaces.rust import RustSpace
from bakelib.spaces.rust._migrations import RemoveMiseRustup
from bakelib.utils._mise import local_mise_tools

RUSTUP = "aqua:rust-lang/rustup"
OTHER_RUST_TOOLS = ["aqua:cargo-bins/cargo-binstall", "cargo:cargo-sort", "rust"]


class TestRemoveMiseRustup:
    @pytest.fixture(autouse=True)
    def real_local_mise_tools(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("bakelib.spaces.rust._migrations.local_mise_tools", local_mise_tools)
        monkeypatch.setattr("bakelib.utils._mise.shutil.which", lambda name: f"/bin/{name}")

    @pytest.mark.parametrize(
        ("listed", "applies"),
        [([RUSTUP, *OTHER_RUST_TOOLS], True), (OTHER_RUST_TOOLS, False), ([], False)],
        ids=["rustup-listed", "already-removed", "no-tools"],
    )
    def test_applies_while_rustup_is_a_local_mise_tool(
        self, listed: list[str], applies: bool, mock_ctx: Context
    ) -> None:
        result = MagicMock(stdout=json.dumps({tool: [] for tool in listed}))
        with mock_ctx, patch.object(mock_ctx, "run", return_value=result) as run:
            assert RemoveMiseRustup().check(mock_ctx) is applies

        assert [call.args[0] for call in run.call_args_list] == [
            "mise list --local --current --json"
        ]

    def test_apply_removes_only_rustup(
        self, mock_ctx: Context, capsys: pytest.CaptureFixture
    ) -> None:
        with mock_ctx:
            RemoveMiseRustup().apply(mock_ctx)

        err = strip_ansi(capsys.readouterr().err)
        ran = [line.split(" ", 1)[1] for line in err.splitlines() if line.startswith(MARKS.cmd)]
        assert ran == ["mise unuse aqua:rust-lang/rustup"]


def test_a_rust_space_ships_the_migration() -> None:
    migrations = RustSpace().collect_migrations()

    assert isinstance(migrations["remove-mise-rustup"], RemoveMiseRustup)
    assert "migrate-prettier-config" in migrations
