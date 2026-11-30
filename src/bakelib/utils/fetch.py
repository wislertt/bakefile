from enum import Enum


class Fetch(Enum):
    NEVER = "never"
    WHEN_NEEDED = "when-needed"
    REFRESH = "refresh"
