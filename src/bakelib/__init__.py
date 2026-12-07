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
_SUBMODULES = {"params": "bakelib._params", "suppress": "bakelib.utils.suppress"}
# pre-3.15-lazy
_EXPORTS = {
    "BaseEnv": "bakelib.bakebooks.environ",
    "DevEnvBakebook": "bakelib.bakebooks.environ",
    "EnvBakebook": "bakelib.bakebooks.environ",
    "EnvBakebooks": "bakelib.bakebooks.environ",
    "GcpLandingZoneEnv": "bakelib.bakebooks.environ",
    "GcpLandingZoneSubEnv": "bakelib.bakebooks.environ",
    "ProdEnvBakebook": "bakelib.bakebooks.environ",
    "StagingEnvBakebook": "bakelib.bakebooks.environ",
    "get_bakebook": "bakelib.bakebooks.environ",
    "ForeachCommand": "bakelib.bakebooks.meta",
    "MetaBakebook": "bakelib.bakebooks.meta",
    "SubBakebook": "bakelib.bakebooks.meta",
    "BaseServiceUtils": "bakelib.bakebooks.misc",
    "CiVars": "bakelib.bakebooks.misc",
    "CleanUtils": "bakelib.bakebooks.misc",
    "SecretUtils": "bakelib.bakebooks.secret",
    "ManagedFile": "bakelib.managed_content",
    "LINT_CHECKPOINTS": "bakelib.spaces.base",
    "LINT_DEFAULT_TIER": "bakelib.spaces.base",
    "LINT_TIERS": "bakelib.spaces.base",
    "PROJECT_CHECKPOINT": "bakelib.spaces.base",
    "SETUP_DEV_CHECKPOINTS": "bakelib.spaces.base",
    "SETUP_DEV_DEFAULT_TIER": "bakelib.spaces.base",
    "SETUP_DEV_TIERS": "bakelib.spaces.base",
    "UPDATE_CHECKPOINTS": "bakelib.spaces.base",
    "UPDATE_DEFAULT_TIER": "bakelib.spaces.base",
    "UPDATE_TIERS": "bakelib.spaces.base",
    "BaseSpace": "bakelib.spaces.base",
    "CiStep": "bakelib.spaces.base",
    "GitHook": "bakelib.spaces.base",
    "LintStep": "bakelib.spaces.base",
    "LintSteps": "bakelib.spaces.base",
    "Migration": "bakelib.spaces.base",
    "SetupDevStep": "bakelib.spaces.base",
    "SetupDevSteps": "bakelib.spaces.base",
    "Skip": "bakelib.spaces.base",
    "Step": "bakelib.spaces.base",
    "StepOutcome": "bakelib.spaces.base",
    "Steps": "bakelib.spaces.base",
    "UpdateStep": "bakelib.spaces.base",
    "UpdateSteps": "bakelib.spaces.base",
    "Warn": "bakelib.spaces.base",
    "run_stepped": "bakelib.spaces.base",
    "DvcSpace": "bakelib.spaces.dvc",
    "MediaDvcSpace": "bakelib.spaces.dvc",
    "PreCommitSpace": "bakelib.spaces.git_hooks",
    "GitHubActionsSpace": "bakelib.spaces.github_actions",
    "SecurityGitHubActionsSpace": "bakelib.spaces.github_actions",
    "ZervFlowGitHubActionsSpace": "bakelib.spaces.github_actions",
    "BaseLibSpace": "bakelib.spaces.lib",
    "BaseVersionedServiceSpace": "bakelib.spaces.misc",
    "FnoxSpace": "bakelib.spaces.misc",
    "MintlifySpace": "bakelib.spaces.misc",
    "RenovateSpace": "bakelib.spaces.misc",
    "SubmodulesSpace": "bakelib.spaces.misc",
    "TrivySpace": "bakelib.spaces.misc",
    "BaseNodeSpace": "bakelib.spaces.node",
    "BunSpace": "bakelib.spaces.node",
    "NpmSpace": "bakelib.spaces.node",
    "PythonLibSpace": "bakelib.spaces.python",
    "PythonSpace": "bakelib.spaces.python",
    "RustLibSpace": "bakelib.spaces.rust",
    "RustSpace": "bakelib.spaces.rust",
}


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
