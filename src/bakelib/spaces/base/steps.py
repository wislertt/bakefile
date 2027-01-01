from collections.abc import Callable, Mapping
from dataclasses import KW_ONLY, dataclass, field
from typing import TYPE_CHECKING, Literal, NamedTuple, Protocol, get_args

from bake.steps.steps import Step, Steps
from bake.ui import console
from bake.ui.run.step import mark_step

if TYPE_CHECKING:
    import zerv

CiHook = Literal["before_tools", "install", "after_install", "after_test"]
CiWorkflow = Literal["test", "lint", "build", "report"]
DeployWorkflow = Literal["ci", "cd"]
DeployWhen = Literal["pre-release-label", "release-candidate"]
TokenAccess = Literal["read", "write"]
DistDownload = Literal["merged", "by-target"]
LintTier = Literal["fast", "slow"]
SetupDevTier = Literal["project", "tools", "platform"]
UpdateTier = SetupDevTier
TestTier = Literal["unit", "integration", "e2e"]
LINT_PHASES = ("pre-format", "format", "check")
LINT_TIERS: tuple[LintTier, ...] = get_args(LintTier)
LINT_DEFAULT_TIER: LintTier = "fast"
PLATFORM_TIER: SetupDevTier = "platform"
TOOLS_TIER: SetupDevTier = "tools"
# the names bakelib's own steps hold; a step of another Space that runs the same tool takes its name
BREW_MACHINE_LOCK = "brew"
MISE_MACHINE_LOCK = "mise"
FNOX_MACHINE_LOCK = "fnox"
DIST_DOWNLOAD_DIRS: dict[DistDownload, str] = {"merged": "dist", "by-target": "artifacts"}
# a run with no pull request, such as a push, a manual or a scheduled one, is the repo's own
OWN_REPO = (
    "(!github.event.pull_request "
    "|| github.event.pull_request.head.repo.full_name == github.repository)"
)
CHECK_TRUST_JOB = "check-trust"
# the output of the job that reads OWN_REPO, so the jobs that write share one decision
TRUSTED = f"needs.{CHECK_TRUST_JOB}.outputs.trusted == 'true'"
# where report.yml downloads what the test runs saved, outside the checkout
COVERAGE_DOWNLOADS = "${{ runner.temp }}/coverage"


@dataclass(frozen=True)
class TokenPermission:
    access: TokenAccess
    why: str


class BuildTarget(NamedTuple):
    os: str
    target: str | None = None


class DeployJob(NamedTuple):
    workflow: DeployWorkflow
    registry: str
    allow_fail: bool = False
    when: DeployWhen | None = None
    after: tuple[str, ...] = ()
    dry_run: bool = False


class DeployVersion(Protocol):
    @property
    def needs_version(self) -> bool: ...

    @property
    def version_format(self) -> "zerv.OutputFormat": ...


@dataclass(frozen=True)
class RegistryJob:
    permissions: Mapping[str, TokenPermission]
    _: KW_ONLY
    publisher: DeployVersion | None = None
    dist: DistDownload | None = "merged"
    auth: str = ""
    token: str | None = None
    env: Mapping[str, str] = field(default_factory=dict)
    reusable: bool = False
    records_events: bool = True
    timeout_minutes: int = 15
    # the deploy step a job of its own runs as the Publisher's publish_command; None for one job
    publish_step: str | None = None
    # the steps that install what publish_command runs, for a tool the runner lacks
    upload_setup: str = ""
    # pre-deploy makes the files to upload, the same on every build leg, so one leg makes them
    built_by_pre_deploy: bool = False


@dataclass(frozen=True)
class CiStep:
    hook: CiHook
    text: str
    workflows: frozenset[CiWorkflow] = frozenset({"test", "lint"})
    secrets: frozenset[str] = frozenset()
    permissions: Mapping[str, TokenPermission] = field(default_factory=dict)


@dataclass(frozen=True)
class LintStep(Step):
    _: KW_ONLY
    tier: str = "slow"


@dataclass(frozen=True)
class SetupDevStep(Step):
    _: KW_ONLY
    tier: str = "project"


@dataclass(frozen=True)
class OptIn:
    check: Callable[[], bool]
    action: Callable[[], object]
    command: str

    def __call__(self) -> None:
        status = self.status()
        console.info(status, markup=False)
        mark_step("passed", status)

    def status(self) -> str:
        return "ready" if self.check() else f"not set up, run `bake {self.command}`"


PLATFORM_PHASE = "platform"
PROJECT_PHASE = "project"
SETUP_DEV_PHASES = ("pre", PLATFORM_PHASE, "tools", PROJECT_PHASE, "post")
# cheapest first
SETUP_DEV_TIERS: tuple[SetupDevTier, ...] = get_args(SetupDevTier)
SETUP_DEV_DEFAULT_TIER = TOOLS_TIER


@dataclass(frozen=True)
class UpdateStep(Step):
    _: KW_ONLY
    tier: str = "project"


UPDATE_PHASES = SETUP_DEV_PHASES
UPDATE_TIERS = SETUP_DEV_TIERS
UPDATE_DEFAULT_TIER = SETUP_DEV_DEFAULT_TIER
# the process boundary: its steps run in `post-update`, on the upgraded code
UPDATE_POST_PHASE = "post"


@dataclass(frozen=True)
class TestStep(Step):
    # pytest would collect it as a test class in any test module that imports it
    __test__ = False
    _: KW_ONLY
    tier: TestTier | tuple[TestTier, ...] = "unit"


TEST_PHASES = ("prepare", "test")
TEST_TIERS: tuple[TestTier, ...] = get_args(TestTier)
TEST_DEFAULT_TIER: TestTier = "unit"


LintSteps = Steps[LintStep]
SetupDevSteps = Steps[SetupDevStep]
UpdateSteps = Steps[UpdateStep]
TestSteps = Steps[TestStep]
