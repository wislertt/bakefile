import re
from dataclasses import dataclass

import pytest
from typer.testing import CliRunner

from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bakelib.bakebooks.secret.secret import SECRET_GROUP, SecretUtils
from bakelib.refreshable_cache import FetchDeclinedError, FetchFn, NullFetchFn, SecretError

runner = CliRunner()

NAMESPACE = "test-secret"
KEY_1 = "test-key-1"
KEY_2 = "test-key-2"
GROUP_HELP = "Secrets saved on this machine. bake never changes a remote."


def _text(output: str) -> str:
    return " ".join(strip_ansi(output).replace("│", " ").split())


class _SecretUtils(SecretUtils):
    """Test subclass with declared keys and custom namespace."""

    def get_secret_namespace(self) -> str:
        return NAMESPACE

    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return (NullFetchFn[str | None](KEY_1), NullFetchFn[str | None](KEY_2))


class TestSecretUtilsInit:
    def test_creates_secret_group(self) -> None:
        bakebook = SecretUtils()
        assert SECRET_GROUP in bakebook._command_groups

    def test_get_group_kwargs_returns_secret_config(self) -> None:
        bakebook = SecretUtils()
        group_kwargs = bakebook.get_group_kwargs()
        assert SECRET_GROUP in group_kwargs
        assert group_kwargs[SECRET_GROUP].help == GROUP_HELP

    def test_group_help_shows_in_cli(self) -> None:
        result = runner.invoke(SecretUtils()._app, ["--help"])
        assert "secret" in result.output
        assert GROUP_HELP in _text(result.output)

    @pytest.mark.parametrize(
        ("command", "text"),
        [
            ((), GROUP_HELP),
            (("set",), "Save a value on this machine only. The remote is never changed."),
            (("del",), "Delete from this machine's store. The remote is never changed."),
            (("refresh",), "Fetch again from the remote and replace the local copy."),
            (("get",), "Print the exact value of a secret, from the store or freshly fetched."),
        ],
    )
    def test_help_says_what_changes_on_this_machine(
        self, command: tuple[str, ...], text: str
    ) -> None:
        output = _text(runner.invoke(SecretUtils()._app, ["secret", *command, "--help"]).output)
        assert text in output
        assert "cache" not in output

    def test_vault_namespace_defaults_to_bakebook(self) -> None:
        bakebook = SecretUtils()
        assert bakebook.vault().namespace == "bakebook"

    def test_vault_registers_declared_keys(self) -> None:
        bakebook = _SecretUtils()
        assert KEY_1 in bakebook.vault()
        assert KEY_2 in bakebook.vault()

    def test_vault_is_lazy(self) -> None:
        bakebook = _SecretUtils()
        v1 = bakebook.vault()
        v2 = bakebook.vault()
        assert v1 is v2


class TestSecretUtilsDuplicateKeys:
    def test_vault_raises_on_duplicate_fetch_fn_keys(self) -> None:
        class DupSecretUtils(_SecretUtils):
            def get_secret_namespace(self) -> str:
                return "test-secret-dup"

            def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
                return (NullFetchFn[str | None](KEY_1), NullFetchFn[str | None](KEY_1))

        bakebook = DupSecretUtils()
        with pytest.raises(ValueError, match="already registered"):
            bakebook.vault()


class TestSecretList:
    def test_list_shows_no_secrets_message(self) -> None:
        result = runner.invoke(SecretUtils()._app, ["secret", "list"])
        assert result.exit_code == 0
        assert "No tracked secrets" in result.stdout

    def test_list_shows_tracked_secrets(self) -> None:
        bakebook = _SecretUtils()
        result = runner.invoke(bakebook._app, ["secret", "list"])
        stdout = strip_ansi(result.stdout)

        assert result.exit_code == 0
        assert KEY_1 in stdout
        assert KEY_2 in stdout
        for key in (KEY_1, KEY_2):
            assert re.search(rf"{key} +not saved, run `bake secret set {key}`", stdout)

    def test_list_shows_a_value_as_saved_after_set(self) -> None:
        bakebook = _SecretUtils()
        bakebook.vault().set(KEY_1, "my-value")

        result = runner.invoke(bakebook._app, ["secret", "list"])
        stdout = strip_ansi(result.stdout)

        assert result.exit_code == 0
        assert re.search(rf"{KEY_1} +saved on this machine, set by you", stdout)


class TestSecretGet:
    def test_get_returns_value(self) -> None:
        bakebook = _SecretUtils()
        bakebook.vault().set(KEY_1, "my-secret-value")

        result = runner.invoke(bakebook._app, ["secret", "get", KEY_1], obj=context().obj)
        assert result.exit_code == 0
        assert "my-secret-value" in result.stdout

    def test_get_errors_when_not_found(self) -> None:
        class FreshSecretUtils(_SecretUtils):
            def get_secret_namespace(self) -> str:
                return "test-secret-get-errors"

        bakebook = FreshSecretUtils()
        result = runner.invoke(bakebook._app, ["secret", "get", KEY_1], obj=context().obj)
        assert result.exit_code == 1

    def test_get_raises_for_undeclared_key(self) -> None:
        bakebook = SecretUtils()
        with pytest.raises(SecretError, match="not tracked"):
            bakebook.get_secret(KEY_1)

    def test_get_untracked_key_exits_cleanly(self) -> None:
        result = runner.invoke(SecretUtils()._app, ["secret", "get", "unknown-key"])
        output = strip_ansi(result.output)

        assert result.exit_code == 1
        assert "not tracked" in output
        assert "Traceback" not in output


class TestSecretSet:
    def test_set_stores_value(self) -> None:
        bakebook = _SecretUtils()
        result = runner.invoke(
            bakebook._app, ["secret", "set", KEY_1], input="my-value", obj=context().obj
        )
        assert result.exit_code == 0
        assert bakebook.get_secret(KEY_1) == "my-value"

    def test_set_untracked_key_exits_cleanly(self) -> None:
        result = runner.invoke(
            SecretUtils()._app, ["secret", "set", "unknown-key"], input="v", obj=context().obj
        )
        output = strip_ansi(result.output)

        assert result.exit_code == 1
        assert "not tracked" in output
        assert "Traceback" not in output


class TestSecretDel:
    def test_del_removes_single_key(self) -> None:
        bakebook = _SecretUtils()
        bakebook.vault().set(KEY_1, "value-to-delete")

        result = runner.invoke(bakebook._app, ["secret", "del", KEY_1], obj=context().obj)
        assert result.exit_code == 0
        assert bakebook.get_secret(KEY_1) is None

    def test_del_all_deletes_all(self) -> None:
        bakebook = _SecretUtils()
        bakebook.vault().set(KEY_1, "value-1")
        bakebook.vault().set(KEY_2, "value-2")

        result = runner.invoke(bakebook._app, ["secret", "del", "--all"], obj=context().obj)
        assert result.exit_code == 0
        assert bakebook.get_secret(KEY_1) is None
        assert bakebook.get_secret(KEY_2) is None

    def test_del_untracked_key_exits_cleanly(self) -> None:
        result = runner.invoke(
            SecretUtils()._app, ["secret", "del", "unknown-key"], obj=context().obj
        )
        output = strip_ansi(result.output)

        assert result.exit_code == 1
        assert "not tracked" in output
        assert "Traceback" not in output


class TestSecretDelVsRefresh:
    def test_del_vs_refresh_behavior(self) -> None:
        @dataclass(frozen=True)
        class FetchedKey(FetchFn[str | None]):
            def __call__(self) -> str | None:
                return f"fetched-{self.key}"

        class SecretsWithFetchFn(_SecretUtils):
            def get_secret_fetch_fns(self) -> tuple[FetchedKey, ...]:
                return (FetchedKey(KEY_1), FetchedKey(KEY_2))

        bakebook = SecretsWithFetchFn()
        bakebook.vault().set(KEY_1, "original-value")

        bakebook.vault().delete(KEY_1)
        assert not bakebook.vault().has_value(KEY_1)

        bakebook.vault().set(KEY_2, "original-value")
        bakebook.vault().refresh(KEY_2)
        assert bakebook.vault().get_cache(KEY_2).get() == f"fetched-{KEY_2}"


class TestSecretRefresh:
    def test_refresh_of_a_typed_key_keeps_its_value(self) -> None:
        bakebook = _SecretUtils()
        bakebook.vault().set(KEY_1, "value-to-refresh")

        result = runner.invoke(bakebook._app, ["secret", "refresh", KEY_1], obj=context().obj)
        assert result.exit_code == 1
        assert "not refreshed" in result.output
        assert bakebook.get_secret(KEY_1) == "value-to-refresh"

    def test_refresh_no_args_refreshes_all(self) -> None:
        class AllFetched(_SecretUtils):
            def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
                return tuple(GCPSecretFetchFn(key, "proj-bake", key) for key in (KEY_1, KEY_2))

        bakebook = AllFetched()
        bakebook.vault().set(KEY_1, "value-1")
        bakebook.vault().set(KEY_2, "value-2")

        result = runner.invoke(bakebook._app, ["secret", "refresh"], obj=context().obj)
        assert result.exit_code == 0
        assert "refresh  2 refreshed" in strip_ansi(result.output)
        assert bakebook.get_secret(KEY_1) == f"proj-bake/{KEY_1}"
        assert bakebook.get_secret(KEY_2) == f"proj-bake/{KEY_2}"

    def test_refresh_untracked_key_exits_cleanly(self) -> None:
        result = runner.invoke(
            SecretUtils()._app, ["secret", "refresh", "unknown-key"], obj=context().obj
        )
        output = strip_ansi(result.output)

        assert result.exit_code == 1
        assert "not tracked" in output
        assert "Traceback" not in output


@dataclass(frozen=True)
class _DecliningFetch(FetchFn[str | None]):
    def __call__(self) -> str | None:
        raise FetchDeclinedError(self.key)


class _DecliningSecretUtils(SecretUtils):
    def get_secret_namespace(self) -> str:
        return "test-secret-declining"

    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return (_DecliningFetch(KEY_1),)


class TestDecliningSource:
    def test_refresh_keeps_stored_value(self) -> None:
        bakebook = _DecliningSecretUtils()
        bakebook.vault().set(KEY_1, "kept")
        try:
            result = runner.invoke(bakebook._app, ["secret", "refresh", KEY_1], obj=context().obj)
            assert result.exit_code == 1
            assert bakebook.get_secret(KEY_1) == "kept"
        finally:
            bakebook.vault().delete(KEY_1)

    @pytest.mark.parametrize("args", [["get", KEY_1], ["refresh", KEY_1]])
    def test_nothing_stored_exits_cleanly(self, args: list[str]) -> None:
        bakebook = _DecliningSecretUtils()
        bakebook.vault().delete(KEY_1)
        result = runner.invoke(bakebook._app, ["secret", *args], obj=context().obj)
        output = strip_ansi(result.output)
        assert result.exit_code == 1
        assert "Traceback" not in output
        assert not isinstance(result.exception, FetchDeclinedError)


class TestCatchRefresh:
    def test_catch_refresh_as_decorator(self) -> None:
        call_count = 0

        bakebook = _SecretUtils()
        bakebook.vault().set(KEY_1, "cached-token")
        cache = bakebook.vault().get_cache(KEY_1)

        @cache.catch_refresh
        def api_call(should_fail_first: bool = False) -> str:
            nonlocal call_count
            call_count += 1
            token = cache.get()
            if should_fail_first and call_count == 1:
                raise cache.RefreshNeededError("Token expired")
            return f"success-{token}"

        result = api_call(should_fail_first=True)
        assert call_count == 2
        assert "success-" in result

    def test_catch_refresh_no_error(self) -> None:
        call_count = 0

        bakebook = _SecretUtils()
        bakebook.vault().set(KEY_1, "my-token")
        cache = bakebook.vault().get_cache(KEY_1)

        @cache.catch_refresh
        def api_call() -> str:
            nonlocal call_count
            call_count += 1
            return f"success-{cache.get()}"

        result = api_call()
        assert result == "success-my-token"
        assert call_count == 1

    def test_catch_refresh_deletes_cache_on_error(self) -> None:
        bakebook = _SecretUtils()
        bakebook.vault().set(KEY_1, "cached-token")
        cache = bakebook.vault().get_cache(KEY_1)

        @cache.catch_refresh
        def api_call() -> str:
            raise cache.RefreshNeededError("Token expired")

        with pytest.raises(cache.RefreshNeededError):
            api_call()

        assert not cache.has_value()

    def test_catch_refresh_in_subclass_method(self) -> None:
        class MySecrets(_SecretUtils):
            call_count: int = 0

            def fetch_data(self, should_fail_first: bool = False) -> str:
                cache = self.vault().get_cache(KEY_1)

                @cache.catch_refresh
                def _do_fetch() -> str:
                    self.call_count += 1
                    token = cache.get()
                    if should_fail_first and self.call_count == 1:
                        raise cache.RefreshNeededError("Token expired")
                    return f"data-with-{token}"

                return _do_fetch()

        bakebook = MySecrets()
        bakebook.vault().set(KEY_1, "my-token")

        result = bakebook.fetch_data(should_fail_first=True)
        assert bakebook.call_count == 2
        assert "data-with-" in result


@dataclass(frozen=True)
class GCPSecretFetchFn(FetchFn[str | None]):
    project_id: str
    secret_id: str

    def __call__(self) -> str | None:
        return f"{self.project_id}/{self.secret_id}"


class _ProjectSecretUtils(_SecretUtils):
    def get_secret_namespace(self) -> str:
        return "test-secret-project"

    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return (
            GCPSecretFetchFn(KEY_1, "proj-bake", f"secret-{KEY_1}"),
            NullFetchFn[str | None](KEY_2),
        )


class TestSecretUtilsProjectSecretFetch:
    def test_get_auto_fetches_with_project_and_secret_id(self) -> None:
        bakebook = _ProjectSecretUtils()
        assert bakebook.get_secret(KEY_1) == f"proj-bake/secret-{KEY_1}"

    def test_refresh_fetches_with_project_and_secret_id(self) -> None:
        bakebook = _ProjectSecretUtils()
        bakebook.vault().refresh(KEY_1)
        assert bakebook.get_secret(KEY_1) == f"proj-bake/secret-{KEY_1}"

    def test_cli_get_after_refresh_shows_fetched_value(self) -> None:
        bakebook = _ProjectSecretUtils()
        bakebook.vault().refresh(KEY_1)
        result = runner.invoke(bakebook._app, ["secret", "get", KEY_1], obj=context().obj)
        assert result.exit_code == 0
        assert f"proj-bake/secret-{KEY_1}" in strip_ansi(result.stdout)

    def test_set_overrides_fetched_value(self) -> None:
        bakebook = _ProjectSecretUtils()
        bakebook.vault().refresh(KEY_1)
        bakebook.vault().set(KEY_1, "manual")
        assert bakebook.get_secret(KEY_1) == "manual"

    def test_keys_use_mixed_fetch_sources(self) -> None:
        bakebook = _ProjectSecretUtils()
        bakebook.vault().refresh(KEY_1)
        assert bakebook.get_secret(KEY_1) == f"proj-bake/secret-{KEY_1}"
        assert bakebook.get_secret(KEY_2) is None
