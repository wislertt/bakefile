import pytest
from typer.testing import CliRunner, Result

from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bakelib.bakebooks.secret.secret import SecretUtils
from bakelib.refreshable_cache import CallableFetchFn, FetchFn, NullFetchFn

TYPED = "DEMO_TYPED"
FETCHED = "DEMO_FETCHED"


class _Book(SecretUtils):
    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return (
            NullFetchFn[str | None](TYPED),
            CallableFetchFn[str | None](FETCHED, fetch=lambda: "fake-remote"),
        )


def _full_book() -> _Book:
    bakebook = _Book()
    for key in (TYPED, FETCHED):
        bakebook.vault().set(key, "fake-stored")
    return bakebook


def _del(bakebook: SecretUtils, *args: str) -> Result:
    return CliRunner().invoke(bakebook._app, ["secret", "del", *args], obj=context().obj)


def _text(output: str) -> str:
    return " ".join(strip_ansi(output).replace("│", " ").split())


@pytest.mark.parametrize("args", [(), (TYPED, "--all"), ("--all", TYPED)])
def test_del_without_one_clear_target_exits_2_and_deletes_nothing(args: tuple[str, ...]) -> None:
    bakebook = _full_book()

    result = _del(bakebook, *args)

    assert result.exit_code == 2
    assert "`bake secret del KEY`" in _text(result.stderr)
    assert "`bake secret del --all`" in _text(result.stderr)
    assert result.stdout == ""
    for key in (TYPED, FETCHED):
        assert bakebook.vault().get(key) == "fake-stored"


def test_del_all_deletes_every_local_copy_and_says_so() -> None:
    bakebook = _full_book()

    result = _del(bakebook, "--all")

    assert result.exit_code == 0, result.output
    assert "All tracked secrets deleted (namespace: bakebook)." in _text(result.output)
    assert "Only the copies on this machine are gone" in _text(result.output)
    for key in (TYPED, FETCHED):
        assert not bakebook.vault().has_value(key)


def test_del_of_a_stored_key_says_deleted_and_a_second_one_says_nothing_was_stored() -> None:
    bakebook = _full_book()

    first = _del(bakebook, TYPED)
    second = _del(bakebook, TYPED)

    assert (first.exit_code, second.exit_code) == (0, 0)
    assert f"Secret '{TYPED}' deleted." in _text(first.output)
    assert f"Nothing to delete: the system keyring holds no {TYPED}." in _text(second.output)
    assert "deleted." not in _text(second.output)
