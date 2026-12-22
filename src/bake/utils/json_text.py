from typing import Any

from pydantic_core import to_json


def to_json_text(value: Any, *, indent: int | None = None) -> str:
    return to_json(value, indent=indent, inf_nan_mode="null").decode()
