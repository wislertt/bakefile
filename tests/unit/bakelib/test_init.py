import importlib
from importlib.metadata import PackageNotFoundError
from unittest.mock import patch

import pytest

EXPORTS = {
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
    "GcpLandingZoneEnv",
    "GcpLandingZoneSubEnv",
    "GitHook",
    "GitHubActionsSpace",
    "LintStep",
    "LintSteps",
    "SetupDevStep",
    "SetupDevSteps",
    "UpdateStep",
    "UpdateSteps",
    "Skip",
    "Warn",
    "Step",
    "StepOutcome",
    "Steps",
    "run_stepped",
    "ManagedFile",
    "MediaDvcSpace",
    "MetaBakebook",
    "ForeachCommand",
    "SubBakebook",
    "Migration",
    "MintlifySpace",
    "NpmSpace",
    "ProdEnvBakebook",
    "PreCommitSpace",
    "PythonLibSpace",
    "PythonSpace",
    "RenovateSpace",
    "RustLibSpace",
    "RustSpace",
    "SecretUtils",
    "SecurityGitHubActionsSpace",
    "StagingEnvBakebook",
    "SubmodulesSpace",
    "TrivySpace",
    "ZervFlowGitHubActionsSpace",
    "__version__",
    "get_bakebook",
    "params",
    "suppress",
}

RENAMED = [
    "GitHubActionsTools",
    "ZervGitHubActionsTools",
    "GitHubActionsEnvVars",
    "SubmodulesUtils",
    "DevEnvMixin",
    "StagingEnvMixin",
    "ProdEnvMixin",
    "ServiceSpaceMixin",
    "BaseServiceSpace",
]


def test_version_available() -> None:
    import bakelib

    assert isinstance(bakelib.__version__, str)
    assert bakelib.__version__ != ""


def test_get_version_fallback_to_default() -> None:
    with patch("importlib.metadata.version", side_effect=PackageNotFoundError):
        import bakelib

        importlib.reload(bakelib)
        assert bakelib.__version__ == "0.0.0"


def test_exports_every_public_reusable_bakebook_and_extension_point() -> None:
    import bakelib

    assert set(bakelib.__all__) == EXPORTS
    assert all(hasattr(bakelib, name) for name in EXPORTS)


@pytest.mark.parametrize("name", RENAMED)
def test_renamed_names_are_gone(name: str) -> None:
    with pytest.raises(ImportError):
        exec(f"from bakelib import {name}")
