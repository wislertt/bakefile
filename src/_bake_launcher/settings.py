import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from _bake_launcher.resolution import global_bake_dir
from _bake_launcher.trace import ENV__BAKE_REINVOKED

DEFAULT_SCRIPT_ENV_WARN_LIMIT = 35

# the BakeSettings fields the launcher reads; pydantic-settings matches them in any case
_SETTINGS = frozenset(
    {"bake_config_dir", "xdg_config_home", "bake_script_env_warn_limit", "no_color"}
    | {"github_actions"}
    | {ENV__BAKE_REINVOKED.lower()}
)


class UnsupportedSettingsError(Exception):
    pass


@dataclass(frozen=True)
class LauncherSettings:
    global_dir: Path
    script_env_warn_limit: int
    colors_enabled: bool
    github_actions: bool = False


def read_settings(
    environ: Mapping[str, str] = os.environ, dotenv: Path = Path(".env")
) -> LauncherSettings:
    if _dotenv_sets_a_setting(dotenv):
        raise UnsupportedSettingsError("dotenv")
    # empty counts as unset, as in BakeSettings (env_ignore_empty) and click's envvar lookup
    settings = {k.lower(): v for k, v in environ.items() if k.lower() in _SETTINGS and v}
    if ENV__BAKE_REINVOKED.lower() in settings:
        raise UnsupportedSettingsError("reinvoked")
    if environ.get("BAKE_LOG"):
        raise UnsupportedSettingsError("bake_log")
    if environ.get("BAKE_LOG_VERBOSITY", "") not in ("", "0", "1"):
        raise UnsupportedSettingsError("verbosity")

    limit = settings.get("bake_script_env_warn_limit", str(DEFAULT_SCRIPT_ENV_WARN_LIMIT))
    if not limit.isdigit():
        raise UnsupportedSettingsError("script_env_warn_limit")
    github_actions = _bool(settings.get("github_actions", "false"))
    config_dir = settings.get("bake_config_dir")
    xdg_config_home = settings.get("xdg_config_home")
    global_dir = global_bake_dir(
        Path(config_dir) if config_dir else None,
        Path(xdg_config_home) if xdg_config_home else None,
    )
    return LauncherSettings(
        global_dir=global_dir.resolve(),
        script_env_warn_limit=int(limit),
        colors_enabled="no_color" not in settings,
        github_actions=github_actions,
    )


def _bool(value: str) -> bool:
    # pydantic's bool parsing; anything else fails validation in bake, so bake reports it
    value = value.lower()
    if value in ("1", "true", "t", "yes", "y", "on"):
        return True
    if value in ("0", "false", "f", "no", "n", "off"):
        return False
    raise UnsupportedSettingsError("bool")


def _dotenv_sets_a_setting(dotenv: Path) -> bool:
    try:
        text = dotenv.read_text(encoding="utf-8")
    except FileNotFoundError:
        return False
    except (OSError, UnicodeDecodeError):
        return True
    for line in text.splitlines():
        key = line.strip().removeprefix("export ").partition("=")[0]
        if key.strip().lower() in _SETTINGS:
            return True
    return False
