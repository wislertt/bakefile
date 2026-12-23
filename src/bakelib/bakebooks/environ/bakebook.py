from typing import Any, Generic, TypeVar

from pydantic_settings import BaseSettings, PydanticBaseSettingsSource

from bake.bakebook.bakebook import Bakebook
from bakelib._settings_sources import ExcludeFieldSource
from bakelib.bakebooks.environ.base import BaseEnv

E = TypeVar("E", bound=BaseEnv)


def _get_expected_env_type(cls: type) -> type | None:
    for base in cls.__bases__:
        metadata = getattr(base, "__pydantic_generic_metadata__", None)
        if metadata is not None and metadata.get("origin") is EnvBakebook:
            args = metadata.get("args", ())
            if args:
                return args[0]
    return None


class EnvBakebook(Bakebook, Generic[E]):
    env: E

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        expected_env_type = _get_expected_env_type(cls)
        if expected_env_type is None:
            return

        env_annotation = cls.__annotations__.get("env")
        if env_annotation is not None and not issubclass(env_annotation, expected_env_type):
            raise TypeError(
                f"'{cls.__name__}.env' annotation is "
                f"{env_annotation.__name__}, "
                f"expected {expected_env_type.__name__}"
            )

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:

        if env_settings is not None:
            env_settings = ExcludeFieldSource(env_settings, "env")
        if dotenv_settings is not None:
            dotenv_settings = ExcludeFieldSource(dotenv_settings, "env")
        if file_secret_settings is not None:
            file_secret_settings = ExcludeFieldSource(file_secret_settings, "env")

        return super().settings_customise_sources(
            settings_cls=settings_cls,
            init_settings=init_settings,
            env_settings=env_settings,
            dotenv_settings=dotenv_settings,
            file_secret_settings=file_secret_settings,
        )


class DevEnvBakebook(Bakebook):
    env: BaseEnv = BaseEnv("dev")


class StagingEnvBakebook(Bakebook):
    env: BaseEnv = BaseEnv("staging")


class ProdEnvBakebook(Bakebook):
    env: BaseEnv = BaseEnv("prod")
