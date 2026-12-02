import keyring
import keyring.backend
import pytest

from bakelib.managed_content.testing import STAND_IN_GITIGNORE
from bakelib.spaces.base import ManagedContentSpace


class _InMemoryKeyring(keyring.backend.KeyringBackend):
    priority = 99

    def __init__(self) -> None:
        self._store: dict[tuple[str, str], str] = {}

    def set_password(self, service: str, username: str, password: str) -> None:
        self._store[(service, username)] = password

    def get_password(self, service: str, username: str) -> str | None:
        return self._store.get((service, username))

    def delete_password(self, service: str, username: str) -> None:
        self._store.pop((service, username), None)


@pytest.fixture(autouse=True)
def isolate_keyring_backend():
    # Unit tests must not touch the OS keychain: xdist workers race on shared entries
    original = keyring.get_keyring()
    keyring.set_keyring(_InMemoryKeyring())
    yield
    keyring.set_keyring(original)


@pytest.fixture(autouse=True)
def offline_gitignore_templates(monkeypatch: pytest.MonkeyPatch) -> None:
    # syncing a managed .gitignore fetches github/gitignore templates; unit tests stay offline
    monkeypatch.setattr(
        ManagedContentSpace, "_get_gitignore_upstream", lambda _self: STAND_IN_GITIGNORE
    )


@pytest.fixture
def no_managed_content_drift(monkeypatch: pytest.MonkeyPatch) -> None:
    # for lint tests of a Space that inherits ManagedContentSpace but checks other steps
    monkeypatch.setattr(ManagedContentSpace, "_check_managed_content_drift", lambda _self: None)


@pytest.fixture(autouse=True)
def no_local_mise_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    # Migrations check the real mise config otherwise, so lint results would depend on the repo
    monkeypatch.setattr("bakelib.spaces.github_actions.space.local_mise_tools", lambda _ctx: set())


@pytest.fixture(autouse=True)
def no_rustup_temp_cleanup(monkeypatch: pytest.MonkeyPatch) -> None:
    # the cleanup rmtrees the real ~/.rustup/tmp and downloads; xdist workers race on them
    monkeypatch.setattr("bakelib.spaces.rust.space._cleanup_rustup_temp_dirs", lambda: None)


@pytest.fixture(autouse=True)
def isolate_machine_locks(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    # a step with a machine lock must not wait on, or block, a real bake on this machine
    locks_dir = tmp_path_factory.mktemp("machine-locks")
    monkeypatch.setattr("bakelib.spaces.base.machine_lock.machine_locks_dir", lambda: locks_dir)
