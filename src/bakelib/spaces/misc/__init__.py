from bakelib.spaces.base.deployable import BaseDeployableSpace, BaseVersionedDeployableSpace

from .fnox import FnoxSpace
from .mintlify import MintlifySpace
from .quick_test import QuickTestSpace
from .renovate import RenovateSpace
from .submodules import SubmodulesSpace
from .trivy import TrivySpace

__all__ = [
    "BaseDeployableSpace",
    "BaseVersionedDeployableSpace",
    "FnoxSpace",
    "MintlifySpace",
    "QuickTestSpace",
    "RenovateSpace",
    "SubmodulesSpace",
    "TrivySpace",
]
