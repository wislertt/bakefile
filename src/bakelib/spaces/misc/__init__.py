from bakelib.spaces.base.deployable import BaseDeployableSpace, BaseVersionedDeployableSpace

from .fnox import FnoxSpace
from .mintlify import MintlifySpace
from .renovate import RenovateSpace
from .submodules import SubmodulesSpace
from .trivy import TrivySpace

__all__ = [
    "BaseDeployableSpace",
    "BaseVersionedDeployableSpace",
    "FnoxSpace",
    "MintlifySpace",
    "RenovateSpace",
    "SubmodulesSpace",
    "TrivySpace",
]
