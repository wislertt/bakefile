from typing import TYPE_CHECKING, Any

from .ci import CiVars
from .clean import CleanUtils

if TYPE_CHECKING:
    from bakelib.spaces.misc.deployable import BaseServiceUtils

__all__ = ["BaseServiceUtils", "CiVars", "CleanUtils"]


# pre-3.15-lazy
def __getattr__(name: str) -> Any:
    # the deprecated path of BaseServiceUtils, until RenameBaseServiceUtils expires
    if name == "BaseServiceUtils":
        from bakelib.spaces.misc.deployable import BaseServiceUtils

        return BaseServiceUtils
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
