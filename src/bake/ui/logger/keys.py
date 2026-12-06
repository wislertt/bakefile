from enum import Enum, StrEnum
from typing import Any, cast


class LogKeyMixin:
    @classmethod
    def _required_keys(
        cls, additional_classes: list[type["LogKeyMixin"]] | None = None
    ) -> frozenset[str]:
        # Cast to Enum to access __members__
        enum_cls = cast(type[Enum], cls)
        keys = {member.value for member in enum_cls.__members__.values()}
        if additional_classes:
            for additional_cls in additional_classes:
                keys.update(additional_cls.required_keys())
        return frozenset(keys)

    @classmethod
    def required_keys(cls) -> frozenset[str]:
        raise NotImplementedError


UNPARSABLE_LINE = "unparsable_line"
LogType = dict[str, Any]


class LogKey(LogKeyMixin, StrEnum):
    TIMESTAMP = "timestamp"
    LEVEL = "level"
    MESSAGE = "message"
    NAME = "name"
    PROCESS_NAME = "process_name"
    FILE_NAME = "file_name"
    FUNCTION_NAME = "function_name"
    LINE_NO = "line_no"
    MODULE = "module"
    THREAD_NAME = "thread_name"
    EXCEPTION = "exc_info"

    @classmethod
    def required_keys(cls) -> frozenset[str]:
        return cls._required_keys(None) - {cls.EXCEPTION.value}
