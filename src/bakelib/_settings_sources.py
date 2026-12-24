from typing import Any

from pydantic.fields import FieldInfo
from pydantic_settings import PydanticBaseSettingsSource


class ExcludeFieldSource(PydanticBaseSettingsSource):
    def __init__(self, source: PydanticBaseSettingsSource, excluded: str) -> None:
        super().__init__(source.settings_cls)
        self._source = source
        self._excluded = excluded

    def get_field_value(self, field: FieldInfo, field_name: str) -> tuple[Any, str, bool]:
        return self._source.get_field_value(field, field_name)

    def __call__(self) -> dict[str, Any]:
        return {name: value for name, value in self._source().items() if name != self._excluded}
