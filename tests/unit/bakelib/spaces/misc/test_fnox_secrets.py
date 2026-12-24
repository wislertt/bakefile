import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, ClassVar, Generic, TypeVar

import pytest
from typer.testing import CliRunner

from bake import Bakebook
from bake.cli.common.context import context
from bake.steps.init import InitStep, base_init_steps
from bake.steps.steps import Steps
from bake.ui.logger import strip_ansi
from bake.utils.exceptions import BakebookError
from bakelib import DvcSpace, FnoxSpace, PreCommitSpace, SecretUtils
from bakelib.refreshable_cache import FetchFn, FnoxCache, KeyringCache, MemoryCache

runner = CliRunner()


class FakeFnox:
    def __init__(self, remote: dict[str, str]) -> None:
        self.remote = remote
        self.fetched: list[str] = []
        self.store: dict[str, str] = {}

    def __call__(
        self, argv: list[str], *, input: str | None = None, **_kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        if argv[1:] == ["config-files"]:
            return self._answer(argv, "")
        args = argv[2:]
        if args[0] == "get":
            self.fetched.append(args[1])
            return self._answer(argv, self.remote.get(args[1]))
        _config, _file, verb, key, *_flags = args
        if verb == "set":
            assert input is not None
            self.store[key] = input
            return self._answer(argv, "")
        if verb == "remove":
            return self._answer(argv, self.store.pop(key, None))
        return self._answer(argv, self.store.get(key))

    @staticmethod
    def _answer(argv: list[str], value: str | None) -> subprocess.CompletedProcess[str]:
        if value is None:
            return subprocess.CompletedProcess(argv, 1, "", "Error: fnox::secret::not_found")
        return subprocess.CompletedProcess(argv, 0, value, "")


@pytest.fixture
def fnox(monkeypatch: pytest.MonkeyPatch, scratch_machine: None) -> FakeFnox:
    _ = scratch_machine
    monkeypatch.setattr(MemoryCache, "_storage", {})
    fake = FakeFnox({"API_KEY": "fake-api", "DB_KEY": "fake-db"})
    monkeypatch.setattr("bakelib.refreshable_cache.fnox.run", fake)
    return fake


def _run(bakebook: SecretUtils, *args: str) -> str:
    result = runner.invoke(bakebook._app, ["secret", *args], obj=context().obj)
    assert result.exit_code == 0, result.output
    return strip_ansi(result.stdout)


def _tracked(bakebook: SecretUtils) -> set[str]:
    return set(bakebook.vault().list_cache_keys())


class DataOnly(FnoxSpace):
    fnox_secrets = ("API_KEY", "DB_KEY")
    fnox_seed_secrets: ClassVar[Mapping[str, str]] = {"FNOX_X_TOKEN": "Tok"}


def test_a_data_only_bakebook_lists_and_gets_its_secrets(fnox: FakeFnox) -> None:
    listed = _run(DataOnly(), "list")
    assert [line.split(maxsplit=2)[1:] for line in listed.splitlines()] == [
        ["API_KEY", "not saved yet, bake fetches it on first use"],
        ["DB_KEY", "not saved yet, bake fetches it on first use"],
        ["FNOX_X_TOKEN", "not saved, run `bake setup-fnox`"],
    ]
    assert _run(DataOnly(), "get", "API_KEY").strip() == "fake-api"
    assert _run(DataOnly(), "get", "API_KEY").strip() == "fake-api"
    assert fnox.fetched == ["API_KEY"]
    assert list(fnox.store) == ["bakebook__API_KEY"]


@pytest.mark.parametrize("stored", ["null", "123"])
def test_a_stored_value_that_is_not_text_is_fetched_again(fnox: FakeFnox, stored: str) -> None:
    fnox.store["bakebook__API_KEY"] = f'{{"value": {stored}, "timestamp": 1.0}}'
    assert _run(DataOnly(), "get", "API_KEY").strip() == "fake-api"
    assert fnox.fetched == ["API_KEY"]


@dataclass(frozen=True)
class OwnFetch(FetchFn[str]):
    def __call__(self) -> str:
        return f"own-{self.key}"


def test_own_fetch_functions_are_tracked_beside_the_declared_secrets(fnox: FakeFnox) -> None:
    class Own(DataOnly):
        def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
            return (*super().get_secret_fetch_fns(), OwnFetch("OWN_KEY"))

    assert Own().get_secret("OWN_KEY") == "own-OWN_KEY"
    assert Own().get_secret("API_KEY") == "fake-api"
    assert fnox.fetched == ["API_KEY"]


@pytest.mark.usefixtures("fnox")
def test_a_subclass_replaces_its_parents_fnox_secrets() -> None:
    class Child(DataOnly):
        fnox_secrets = ("OTHER_KEY",)

    assert _tracked(Child()) == {"OTHER_KEY", "FNOX_X_TOKEN"}
    assert _tracked(DataOnly()) == {"API_KEY", "DB_KEY", "FNOX_X_TOKEN"}


class OwnDvc(DvcSpace):
    bake_manage_content = True
    dvc_remote_name = "origin"
    dvc_remote_url = "s3://test-bucket/path"
    dvc_secret_keys = ("DB_KEY", "DVC_OWN")

    def get_secret_fetch_fns(self) -> tuple[FetchFn[str | None], ...]:
        return (*super().get_secret_fetch_fns(), OwnFetch("DVC_OWN"))


class FnoxFirst(DataOnly, OwnDvc, PreCommitSpace):
    pass


class DvcFirst(OwnDvc, DataOnly, PreCommitSpace):
    pass


@pytest.mark.parametrize("book", [FnoxFirst, DvcFirst])
def test_fnox_with_dvc_tracks_the_secrets_of_both(
    book: type[FnoxFirst | DvcFirst], fnox: FakeFnox
) -> None:
    bakebook = book()
    assert _tracked(bakebook) == {"API_KEY", "DB_KEY", "FNOX_X_TOKEN", "DVC_OWN"}
    assert bakebook.vault().backends == [MemoryCache, FnoxCache]
    env = bakebook._dvc_env()
    assert (env["DB_KEY"], env["DVC_OWN"]) == ("fake-db", "own-DVC_OWN")
    assert set(fnox.store) == {"bakebook__DB_KEY", "bakebook__DVC_OWN"}


@pytest.mark.parametrize("book", [FnoxFirst, DvcFirst])
def test_the_vault_is_built_once_per_bakebook(
    book: type[FnoxFirst | DvcFirst], fnox: FakeFnox, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("FNOX_X_TOKEN", raising=False)
    first, second = book(), book()
    assert first.vault() is first.vault()
    assert first.vault() is not second.vault()
    first.get_secret("API_KEY")
    first.get_secret("API_KEY")
    assert fnox.fetched == ["API_KEY"]


def test_a_bakebook_without_fnox_stores_in_the_keyring(fnox: FakeFnox) -> None:
    class KeyringOnly(OwnDvc, PreCommitSpace):
        pass

    bakebook = KeyringOnly()
    assert bakebook.vault().backends == [MemoryCache, KeyringCache]
    assert bakebook.get_secret("DVC_OWN") == "own-DVC_OWN"
    assert fnox.store == {}


class Registry:
    pass


@pytest.mark.parametrize("base", [SecretUtils, FnoxSpace])
@pytest.mark.parametrize("form", ["bare", "annotated", "classvar", "mixin"])
def test_a_class_that_sets_the_removed_registry_class_is_refused(
    base: type[SecretUtils], form: str
) -> None:
    namespace: dict[str, Any] = {"_cache_registry_cls": Registry}
    bases: tuple[type, ...] = (base,)
    if form == "annotated":
        namespace["__annotations__"] = {"_cache_registry_cls": type}
    elif form == "classvar":
        namespace["__annotations__"] = {"_cache_registry_cls": ClassVar[type]}
    elif form == "mixin":
        bases, namespace = (type("Mixin", (), namespace), base), {}
    with pytest.raises(BakebookError) as raised:
        type("OldBook", bases, {"__module__": __name__, **namespace})
    message = str(raised.value)
    assert "OldBook" in message
    assert "_cache_registry_cls" in message
    assert "mix in `FnoxSpace`" in message
    assert "PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring" in message


Own = TypeVar("Own")


@pytest.mark.parametrize("base", [SecretUtils, FnoxSpace])
@pytest.mark.parametrize("parameter", [str, str | None, Own], ids=str)
def test_the_removed_type_parameter_is_refused_with_the_fix(
    base: type[SecretUtils], parameter: Any
) -> None:
    with pytest.raises(BakebookError) as raised:
        base[parameter]
    message = str(raised.value)
    assert f"`{base.__name__}` no longer takes a type parameter" in message
    assert f"`class MyBakebook({base.__name__})`" in message


class GenericSecrets(SecretUtils, Generic[Own]):
    pass


class GenericFnox(FnoxSpace, Generic[Own]):
    pass


@pytest.mark.parametrize("base", [GenericSecrets[int], GenericFnox[int]])
def test_a_subclass_with_its_own_type_parameter_still_takes_one(base: type[SecretUtils]) -> None:
    book = type("Book", (base,), {"__module__": __name__})
    assert not book().vault().list_cache_keys()


@pytest.mark.parametrize("bases", [(FnoxSpace,), (OwnDvc, FnoxSpace)])
def test_a_providers_fallback_variable_is_refused_as_a_seed(bases: tuple[type, ...]) -> None:
    seeds = {"BWS_ACCESS_TOKEN": "Bitwarden token"}
    with pytest.raises(BakebookError) as raised:
        type("FallbackBook", bases, {"__module__": __name__, "fnox_seed_secrets": seeds})
    message = str(raised.value)
    assert "FallbackBook" in message
    assert "`BWS_ACCESS_TOKEN`" in message
    assert "Declare `FNOX_BWS_ACCESS_TOKEN` instead" in message


class OwnMixin(Bakebook):
    pass


class OwnSecrets(SecretUtils):
    pass


@pytest.mark.parametrize("first", [OwnSecrets, OwnMixin])
def test_a_space_is_checked_whatever_base_comes_first(first: type[Bakebook]) -> None:
    book = type("NoHookTool", (first, OwnDvc), {})
    with pytest.raises(BakebookError, match="hook tool"):
        book()


@pytest.mark.parametrize("bases", [(DataOnly, OwnDvc), (OwnDvc, DataOnly)])
def test_fnox_with_dvc_is_checked_in_both_base_orders(bases: tuple[type, ...]) -> None:
    with pytest.raises(BakebookError, match="hook tool"):
        type("NoHookTool", bases, {})()


@pytest.mark.parametrize("bases", [(DataOnly, OwnDvc), (OwnDvc, DataOnly)])
def test_an_empty_dvc_remote_url_is_refused_in_both_base_orders(bases: tuple[type, ...]) -> None:
    with pytest.raises(ValueError, match="dvc_remote_url empty"):
        type("NoRemote", (*bases, PreCommitSpace), {"dvc_remote_url": ""})()


def _own_init_steps(_self: Bakebook) -> Steps[InitStep]:
    return base_init_steps()


def _own_post_init(_self: Bakebook, _context: Any, /) -> None:
    pass


@pytest.mark.parametrize(
    ("hook", "override"),
    [("get_init_steps", _own_init_steps), ("model_post_init", _own_post_init)],
)
def test_a_hook_overridden_without_super_keeps_the_dvc_remote_checks(
    hook: str, override: Callable[..., Any]
) -> None:
    with pytest.raises(ValueError, match="dvc_remote_url empty"):
        type("NoRemote", (OwnDvc, PreCommitSpace), {"dvc_remote_url": "", hook: override})()
