from dataclasses import fields, is_dataclass
from datetime import date, datetime, time
from enum import Enum
from typing import Any

from bake.utils.json_text import to_json_text


def to_log_json(value: Any) -> str:
    return to_json_text(_plain(value))


def _plain(value: Any) -> Any:
    if isinstance(value, Enum):
        return _plain(value.value)
    # a float subclass (numpy.float64) is logged as text
    if value is None or isinstance(value, (str, int)) or type(value) is float:
        return value
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    # a namedtuple is logged as text
    if isinstance(value, list) or type(value) is tuple:
        return [_plain(item) for item in value]
    # loguru's own datetime subclass is logged by str, with a space for the T
    if type(value) in (datetime, date, time):
        return value.isoformat()
    if is_dataclass(value) and not isinstance(value, type):
        return {
            name: _plain(item)
            for name, item in _dataclass_items(value).items()
            if not name.startswith("_")
        }
    return str(value)


def _dataclass_items(value: Any) -> dict[str, Any]:
    if hasattr(value, "__dict__"):
        return vars(value)
    return {field.name: getattr(value, field.name) for field in fields(value)}
