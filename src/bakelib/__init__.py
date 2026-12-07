from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from bakelib import _params as params
    from bakelib.bakebooks.environ import (
        BaseEnv,
        DevEnvBakebook,
        EnvBakebook,
        EnvBakebooks,
        GcpLandingZoneEnv,
        GcpLandingZoneSubEnv,
        ProdEnvBakebook,
        StagingEnvBakebook,
        get_bakebook,
    )
    from bakelib.bakebooks.meta import ForeachCommand, MetaBakebook, SubBakebook
    from bakelib.bakebooks.misc import BaseServiceUtils, CiVars, CleanUtils
    from bakelib.bakebooks.secret import SecretUtils
    from bakelib.factories import (
        BaseFactory,
        LocalMarkdownTrackerFactory,
        LocalMarkdownWithGitHubTrackerFactory,
    )
    from bakelib.managed_content import ManagedFile
    from bakelib.spaces.base import (
        LINT_CHECKPOINTS,
        LINT_DEFAULT_TIER,
        LINT_TIERS,
        PROJECT_CHECKPOINT,
        SETUP_DEV_CHECKPOINTS,
        SETUP_DEV_DEFAULT_TIER,
        SETUP_DEV_TIERS,
        UPDATE_CHECKPOINTS,
        UPDATE_DEFAULT_TIER,
        UPDATE_TIERS,
        BaseSpace,
        CiStep,
        GitHook,
        LintStep,
        LintSteps,
        Migration,
        SetupDevStep,
        SetupDevSteps,
        Skip,
        Step,
        StepOutcome,
        Steps,
        UpdateStep,
        UpdateSteps,
        Warn,
        run_stepped,
    )
    from bakelib.spaces.dvc import DvcSpace, MediaDvcSpace
    from bakelib.spaces.git_hooks import PreCommitSpace
    from bakelib.spaces.github_actions import (
        GitHubActionsSpace,
        SecurityGitHubActionsSpace,
        ZervFlowGitHubActionsSpace,
    )
    from bakelib.spaces.lib import BaseLibSpace
    from bakelib.spaces.misc import (
        BaseVersionedServiceSpace,
        FnoxSpace,
        MintlifySpace,
        RenovateSpace,
        SubmodulesSpace,
        TrivySpace,
    )
    from bakelib.spaces.node import BaseNodeSpace, BunSpace, NpmSpace
    from bakelib.spaces.python import PythonLibSpace, PythonSpace
    from bakelib.spaces.rust import RustLibSpace, RustSpace
    from bakelib.utils import suppress

    __version__: str

__all__ = [
    "LINT_CHECKPOINTS",
    "LINT_DEFAULT_TIER",
    "LINT_TIERS",
    "PROJECT_CHECKPOINT",
    "SETUP_DEV_CHECKPOINTS",
    "SETUP_DEV_DEFAULT_TIER",
    "SETUP_DEV_TIERS",
    "UPDATE_CHECKPOINTS",
    "UPDATE_DEFAULT_TIER",
    "UPDATE_TIERS",
    "BaseEnv",
    "BaseFactory",
    "BaseLibSpace",
    "BaseNodeSpace",
    "BaseServiceUtils",
    "BaseSpace",
    "BaseVersionedServiceSpace",
    "BunSpace",
    "CiStep",
    "CiVars",
    "CleanUtils",
    "DevEnvBakebook",
    "DvcSpace",
    "EnvBakebook",
    "EnvBakebooks",
    "FnoxSpace",
    "ForeachCommand",
    "GcpLandingZoneEnv",
    "GcpLandingZoneSubEnv",
    "GitHook",
    "GitHubActionsSpace",
    "LintStep",
    "LintSteps",
    "LocalMarkdownTrackerFactory",
    "LocalMarkdownWithGitHubTrackerFactory",
    "ManagedFile",
    "MediaDvcSpace",
    "MetaBakebook",
    "Migration",
    "MintlifySpace",
    "NpmSpace",
    "PreCommitSpace",
    "ProdEnvBakebook",
    "PythonLibSpace",
    "PythonSpace",
    "RenovateSpace",
    "RustLibSpace",
    "RustSpace",
    "SecretUtils",
    "SecurityGitHubActionsSpace",
    "SetupDevStep",
    "SetupDevSteps",
    "Skip",
    "StagingEnvBakebook",
    "Step",
    "StepOutcome",
    "Steps",
    "SubBakebook",
    "SubmodulesSpace",
    "TrivySpace",
    "UpdateStep",
    "UpdateSteps",
    "Warn",
    "ZervFlowGitHubActionsSpace",
    "__version__",
    "get_bakebook",
    "params",
    "run_stepped",
    "suppress",
]


# importing every Space and Bakebook up front loads modules a bakefile never uses (ADR 0022)
_SUBMODULES = {  # pre-3.15-lazy
    "params": "bakelib._params",
    "suppress": "bakelib.utils.suppress",
}
_EXPORTS_BY_MODULE = {  # pre-3.15-lazy
    "bakelib.bakebooks.environ": (
        "BaseEnv",
        "DevEnvBakebook",
        "EnvBakebook",
        "EnvBakebooks",
        "GcpLandingZoneEnv",
        "GcpLandingZoneSubEnv",
        "ProdEnvBakebook",
        "StagingEnvBakebook",
        "get_bakebook",
    ),
    "bakelib.bakebooks.meta": ("ForeachCommand", "MetaBakebook", "SubBakebook"),
    "bakelib.bakebooks.misc": ("BaseServiceUtils", "CiVars", "CleanUtils"),
    "bakelib.bakebooks.secret": ("SecretUtils",),
    "bakelib.factories": (
        "BaseFactory",
        "LocalMarkdownTrackerFactory",
        "LocalMarkdownWithGitHubTrackerFactory",
    ),
    "bakelib.managed_content": ("ManagedFile",),
    "bakelib.spaces.base": (
        "LINT_CHECKPOINTS",
        "LINT_DEFAULT_TIER",
        "LINT_TIERS",
        "PROJECT_CHECKPOINT",
        "SETUP_DEV_CHECKPOINTS",
        "SETUP_DEV_DEFAULT_TIER",
        "SETUP_DEV_TIERS",
        "UPDATE_CHECKPOINTS",
        "UPDATE_DEFAULT_TIER",
        "UPDATE_TIERS",
        "BaseSpace",
        "CiStep",
        "GitHook",
        "LintStep",
        "LintSteps",
        "Migration",
        "SetupDevStep",
        "SetupDevSteps",
        "Skip",
        "Step",
        "StepOutcome",
        "Steps",
        "UpdateStep",
        "UpdateSteps",
        "Warn",
        "run_stepped",
    ),
    "bakelib.spaces.dvc": ("DvcSpace", "MediaDvcSpace"),
    "bakelib.spaces.git_hooks": ("PreCommitSpace",),
    "bakelib.spaces.github_actions": (
        "GitHubActionsSpace",
        "SecurityGitHubActionsSpace",
        "ZervFlowGitHubActionsSpace",
    ),
    "bakelib.spaces.lib": ("BaseLibSpace",),
    "bakelib.spaces.misc": (
        "BaseVersionedServiceSpace",
        "FnoxSpace",
        "MintlifySpace",
        "RenovateSpace",
        "SubmodulesSpace",
        "TrivySpace",
    ),
    "bakelib.spaces.node": ("BaseNodeSpace", "BunSpace", "NpmSpace"),
    "bakelib.spaces.python": ("PythonLibSpace", "PythonSpace"),
    "bakelib.spaces.rust": ("RustLibSpace", "RustSpace"),
}
_EXPORTS = {name: module for module, names in _EXPORTS_BY_MODULE.items() for name in names}


# pre-3.15-lazy
def __getattr__(name: str) -> Any:
    if name == "__version__":
        from bake.cli.utils.version import _get_version

        globals()["__version__"] = version = _get_version()
        return version
    if name in _SUBMODULES or name in _EXPORTS:
        from importlib import import_module

        if name in _SUBMODULES:
            value = import_module(_SUBMODULES[name])
        else:
            value = getattr(import_module(_EXPORTS[name]), name)
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(__all__)
