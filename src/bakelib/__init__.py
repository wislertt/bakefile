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
    from bakelib.bakebooks.misc import CiVars, CleanUtils
    from bakelib.bakebooks.secret import SecretUtils
    from bakelib.factories import (
        BaseFactory,
        DesignPrinciplesFactory,
        LocalMarkdownTrackerFactory,
        ZervFlowFactory,
    )
    from bakelib.managed_content import ManagedFile
    from bakelib.spaces.base import (
        DIST_DOWNLOAD_DIRS,
        LINT_DEFAULT_TIER,
        LINT_PHASES,
        LINT_TIERS,
        PROJECT_PHASE,
        SETUP_DEV_DEFAULT_TIER,
        SETUP_DEV_PHASES,
        SETUP_DEV_TIERS,
        TEST_DEFAULT_TIER,
        TEST_PHASES,
        TEST_TIERS,
        UPDATE_DEFAULT_TIER,
        UPDATE_PHASES,
        UPDATE_TIERS,
        BaseSpace,
        BuildTarget,
        CiStep,
        DeployJob,
        DistDownload,
        GitHook,
        LintStep,
        LintSteps,
        Migration,
        OptIn,
        RegistryJob,
        SetupDevStep,
        SetupDevSteps,
        TestStep,
        TestSteps,
        TestTier,
        TokenPermission,
        UpdateStep,
        UpdateSteps,
    )
    from bakelib.spaces.base.deployable import BaseDeployableSpace, BaseVersionedDeployableSpace
    from bakelib.spaces.deploy_events import (
        RootCheckStep,
        RootDeployEventsSpace,
        UnitDeployEventsSpace,
    )
    from bakelib.spaces.dvc import DvcSpace, MediaDvcSpace
    from bakelib.spaces.git_hooks import PreCommitSpace
    from bakelib.spaces.github_actions import (
        GitHubActionsSpace,
        SecurityGitHubActionsSpace,
        ZervFlowGitHubActionsSpace,
    )
    from bakelib.spaces.github_settings import (
        GitHubLabel,
        GitHubRepositorySetting,
        GitHubRuleset,
        GitHubSettingsSpace,
        ZervFlowGitHubSettingsSpace,
    )
    from bakelib.spaces.lib import BaseLibSpace
    from bakelib.spaces.misc import (
        CodecovSpace,
        FnoxSpace,
        MintlifySpace,
        QuickTestSpace,
        RenovateSpace,
        SonarQubeSpace,
        SubmodulesSpace,
        TrivySpace,
    )
    from bakelib.spaces.node import BaseNodeSpace, BunSpace, NodeLibSpace, NpmSpace
    from bakelib.spaces.python import PythonLibSpace, PythonSpace
    from bakelib.spaces.rust import RustLibSpace, RustSpace
    from bakelib.utils import suppress

    __version__: str

__all__ = [
    "DIST_DOWNLOAD_DIRS",
    "LINT_DEFAULT_TIER",
    "LINT_PHASES",
    "LINT_TIERS",
    "PROJECT_PHASE",
    "SETUP_DEV_DEFAULT_TIER",
    "SETUP_DEV_PHASES",
    "SETUP_DEV_TIERS",
    "TEST_DEFAULT_TIER",
    "TEST_PHASES",
    "TEST_TIERS",
    "UPDATE_DEFAULT_TIER",
    "UPDATE_PHASES",
    "UPDATE_TIERS",
    "BaseDeployableSpace",
    "BaseEnv",
    "BaseFactory",
    "BaseLibSpace",
    "BaseNodeSpace",
    "BaseSpace",
    "BaseVersionedDeployableSpace",
    "BuildTarget",
    "BunSpace",
    "CiStep",
    "CiVars",
    "CleanUtils",
    "CodecovSpace",
    "DeployJob",
    "DesignPrinciplesFactory",
    "DevEnvBakebook",
    "DistDownload",
    "DvcSpace",
    "EnvBakebook",
    "EnvBakebooks",
    "FnoxSpace",
    "ForeachCommand",
    "GcpLandingZoneEnv",
    "GcpLandingZoneSubEnv",
    "GitHook",
    "GitHubActionsSpace",
    "GitHubLabel",
    "GitHubRepositorySetting",
    "GitHubRuleset",
    "GitHubSettingsSpace",
    "LintStep",
    "LintSteps",
    "LocalMarkdownTrackerFactory",
    "ManagedFile",
    "MediaDvcSpace",
    "MetaBakebook",
    "Migration",
    "MintlifySpace",
    "NodeLibSpace",
    "NpmSpace",
    "OptIn",
    "PreCommitSpace",
    "ProdEnvBakebook",
    "PythonLibSpace",
    "PythonSpace",
    "QuickTestSpace",
    "RegistryJob",
    "RenovateSpace",
    "RootCheckStep",
    "RootDeployEventsSpace",
    "RustLibSpace",
    "RustSpace",
    "SecretUtils",
    "SecurityGitHubActionsSpace",
    "SetupDevStep",
    "SetupDevSteps",
    "SonarQubeSpace",
    "StagingEnvBakebook",
    "SubBakebook",
    "SubmodulesSpace",
    "TestStep",
    "TestSteps",
    "TestTier",
    "TokenPermission",
    "TrivySpace",
    "UnitDeployEventsSpace",
    "UpdateStep",
    "UpdateSteps",
    "ZervFlowFactory",
    "ZervFlowGitHubActionsSpace",
    "ZervFlowGitHubSettingsSpace",
    "__version__",
    "get_bakebook",
    "params",
    "suppress",
]


# eager exports load Spaces a bakefile never uses; deferring is safe as no module has import effects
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
    "bakelib.bakebooks.misc": ("CiVars", "CleanUtils"),
    "bakelib.bakebooks.secret": ("SecretUtils",),
    "bakelib.factories": (
        "BaseFactory",
        "DesignPrinciplesFactory",
        "LocalMarkdownTrackerFactory",
        "ZervFlowFactory",
    ),
    "bakelib.managed_content": ("ManagedFile",),
    "bakelib.spaces.base": (
        "DIST_DOWNLOAD_DIRS",
        "LINT_PHASES",
        "LINT_DEFAULT_TIER",
        "LINT_TIERS",
        "PROJECT_PHASE",
        "SETUP_DEV_PHASES",
        "SETUP_DEV_DEFAULT_TIER",
        "SETUP_DEV_TIERS",
        "TEST_PHASES",
        "TEST_DEFAULT_TIER",
        "TEST_TIERS",
        "UPDATE_PHASES",
        "UPDATE_DEFAULT_TIER",
        "UPDATE_TIERS",
        "BaseSpace",
        "BuildTarget",
        "CiStep",
        "DeployJob",
        "DistDownload",
        "GitHook",
        "LintStep",
        "LintSteps",
        "Migration",
        "OptIn",
        "RegistryJob",
        "SetupDevStep",
        "SetupDevSteps",
        "TestStep",
        "TestSteps",
        "TestTier",
        "TokenPermission",
        "UpdateStep",
        "UpdateSteps",
    ),
    "bakelib.spaces.dvc": ("DvcSpace", "MediaDvcSpace"),
    "bakelib.spaces.git_hooks": ("PreCommitSpace",),
    "bakelib.spaces.github_actions": (
        "GitHubActionsSpace",
        "SecurityGitHubActionsSpace",
        "ZervFlowGitHubActionsSpace",
    ),
    "bakelib.spaces.github_settings": (
        "GitHubLabel",
        "GitHubRepositorySetting",
        "GitHubRuleset",
        "GitHubSettingsSpace",
        "ZervFlowGitHubSettingsSpace",
    ),
    "bakelib.spaces.lib": ("BaseLibSpace",),
    "bakelib.spaces.base.deployable": ("BaseDeployableSpace", "BaseVersionedDeployableSpace"),
    "bakelib.spaces.deploy_events": (
        "RootCheckStep",
        "RootDeployEventsSpace",
        "UnitDeployEventsSpace",
    ),
    "bakelib.spaces.misc": (
        "CodecovSpace",
        "FnoxSpace",
        "MintlifySpace",
        "QuickTestSpace",
        "RenovateSpace",
        "SonarQubeSpace",
        "SubmodulesSpace",
        "TrivySpace",
    ),
    "bakelib.spaces.node": ("BaseNodeSpace", "BunSpace", "NodeLibSpace", "NpmSpace"),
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
