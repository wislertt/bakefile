from bakelib.spaces.base.deployable import BaseDeployableSpace, BaseVersionedDeployableSpace

from .codecov import CodecovSpace
from .fnox import FnoxSpace
from .mintlify import MintlifySpace
from .quick_test import QuickTestSpace
from .renovate import RenovateSpace
from .sonarqube import SonarQubeSpace
from .submodules import SubmodulesSpace
from .trivy import TrivySpace

__all__ = [
    "BaseDeployableSpace",
    "BaseVersionedDeployableSpace",
    "CodecovSpace",
    "FnoxSpace",
    "MintlifySpace",
    "QuickTestSpace",
    "RenovateSpace",
    "SonarQubeSpace",
    "SubmodulesSpace",
    "TrivySpace",
]
