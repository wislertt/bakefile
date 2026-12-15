from bakelib.spaces.base.deployable import BaseDeployableSpace, BaseVersionedDeployableSpace

from .fnox import FnoxSpace
from .github_settings import GitHubSettingsSpace
from .mintlify import MintlifySpace
from .renovate import RenovateSpace
from .submodules import SubmodulesSpace
from .trivy import TrivySpace

__all__ = [
    "BaseDeployableSpace",
    "BaseVersionedDeployableSpace",
    "FnoxSpace",
    "GitHubSettingsSpace",
    "MintlifySpace",
    "RenovateSpace",
    "SubmodulesSpace",
    "TrivySpace",
]
