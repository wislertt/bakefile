from dataclasses import fields
from datetime import date, datetime, time
from enum import Enum
from typing import Any

from bake.utils.json_text import to_json_text


def to_log_json(value: Any) -> str:
    return to_json_text(_plain(value))


def _plain(value: Any) -> Any:
    if isinstance(value, Enum):
        return _plain(value.value)
    if value is None or isinstance(value, (str, int)) or type(value) is float:
        return value
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, list) or type(value) is tuple:
        return [_plain(item) for item in value]
    if type(value) in (datetime, date, time):
        return value.isoformat()
    if "__dataclass_fields__" in vars(type(value)):
        return {
            name: _plain(item)
            for name, item in _dataclass_items(value).items()
            if not name.startswith("_")
        }
    return str(value)


def _dataclass_items(value: Any) -> dict[str, Any]:
    # a slotted dataclass with an unslotted base has a __dict__ without its fields
    if "__slots__" in vars(type(value)):
        return {field.name: getattr(value, field.name) for field in fields(value)}
    return vars(value)
