from pathlib import Path

import pytest

from _bake_launcher.settings import (
    InvalidSettingsError,
    UnsupportedSettingsError,
    read_settings,
)
from bake.utils.settings import BakeSettings, _read_bake_settings


@pytest.mark.parametrize(("value", "expected"), [("true", True), ("TRUE", True), ("0", False)])
def test_github_actions_reads_like_a_pydantic_bool(
    value: str, expected: bool, tmp_path: Path
) -> None:
    settings = read_settings({"GITHUB_ACTIONS": value}, dotenv=tmp_path / ".env")

    assert settings.github_actions is expected


def test_global_dir_follows_bake_config_dir_in_any_case(tmp_path: Path) -> None:
    settings = read_settings({"bake_config_dir": str(tmp_path)}, dotenv=tmp_path / ".env")

    assert settings.global_dir == tmp_path.resolve()


def test_empty_values_count_as_unset(tmp_path: Path) -> None:
    settings = read_settings(
        {"BAKE_CONFIG_DIR": "", "XDG_CONFIG_HOME": str(tmp_path), "NO_COLOR": ""},
        dotenv=tmp_path / ".env",
    )

    assert settings.global_dir == (tmp_path / "bake").resolve()
    assert settings.colors_enabled
    assert settings.script_env_warn_limit == 35


@pytest.mark.parametrize(
    "environ",
    [
        {"_BAKE_REINVOKED": "1"},
        {"BAKE_LOG": "debug"},
        {"BAKE_LOG_VERBOSITY": "2"},
        {"BAKE_SCRIPT_ENV_WARN_LIMIT": "many"},
        {"GITHUB_ACTIONS": "maybe"},
    ],
)
def test_settings_the_launcher_leaves_to_bake(environ: dict[str, str], tmp_path: Path) -> None:
    with pytest.raises(UnsupportedSettingsError):
        read_settings(environ, dotenv=tmp_path / ".env")


@pytest.mark.parametrize(
    "variable",
    [name.upper() for name in BakeSettings.model_fields]
    + [field.alias for field in BakeSettings.model_fields.values() if field.alias],
)
def test_a_value_bake_refuses_never_reaches_a_reinvoked_process(
    variable: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(variable, "foo")
    try:
        _read_bake_settings()
    except InvalidSettingsError:
        with pytest.raises(UnsupportedSettingsError):
            read_settings({variable: "foo"}, dotenv=tmp_path / ".env")


def test_a_dotenv_setting_is_left_to_bake(tmp_path: Path) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text("OTHER=1\nexport bake_config_dir=/somewhere\n")

    with pytest.raises(UnsupportedSettingsError, match="dotenv"):
        read_settings({}, dotenv=dotenv)


def test_a_dotenv_without_bake_settings_keeps_the_fast_path(tmp_path: Path) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text("OTHER=1\n# BAKE_CONFIG_DIR is not set here\n")

    assert read_settings({}, dotenv=dotenv).colors_enabled


@pytest.mark.parametrize("unreadable", ["directory", "not_utf8"])
def test_a_dotenv_the_launcher_cannot_read_is_left_to_bake(unreadable: str, tmp_path: Path) -> None:
    dotenv = tmp_path / ".env"
    if unreadable == "directory":
        dotenv.mkdir()
    else:
        dotenv.write_bytes(b"BAKE_CONFIG_DIR=\xff\xfe\n")

    with pytest.raises(UnsupportedSettingsError, match="dotenv"):
        read_settings({}, dotenv=dotenv)
