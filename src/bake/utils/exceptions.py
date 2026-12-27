"""Custom exceptions for bakefile."""


class BaseBakefileError(Exception):
    """Base exception for all bakefile errors."""


class BakebookError(BaseBakefileError):
    """Exception raised when bakebook cannot be loaded or validated (unexpected error)."""


class ProjectSyncedError(BakebookError):
    pass


class BakefileNotFoundError(BakebookError):
    """Exception raised when bakefile.py is not found (expected/suppressable error)."""


class PythonNotFoundError(BaseBakefileError):
    """Exception raised when Python executable cannot be found or created."""


class ContextNotAvailableError(BakebookError, RuntimeError):
    """Exception raised when accessing context outside of a bake command."""


class CommandConflictError(BakebookError):
    """Exception raised when a command or group name conflicts with an existing registration."""
