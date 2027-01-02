import tomllib
from pathlib import Path
from typing import ClassVar

from typer.testing import CliRunner, Result

from bake.cli.common.context import context
from bake.ui.logger import strip_ansi
from bakelib import (
    BaseFactory,
    LocalMarkdownTrackerFactory,
)
from bakelib.factories import (
    BAKEFILE_TOPIC,
    BaseTicketTrackerFactory,
    GlossaryTopic,
)
from bakelib.managed_content import ManagedFile
from tests.utils.cli import exit_code
from tests.utils.runs import passing_tools

HEADER = "<!-- managed by bakefile; run `bake mc view <path>` to see what you may edit -->\n\n"
TITLE = "# AGENTS.md\n\n"
INTRO_STUB = (
    "Say what this repo is in one to three sentences, with the fact a newcomer gets wrong.\n"
)
COMMANDS = (
    "## Commands\n\n"
    "- Quick automated checks (before you commit): `bake lint`.\n"
    "- Automated checks (before you open a pull request): `bake test`. "
    "A new worktree needs `bake setup-dev` first. "
    "Leave `bake lint --all-tiers` to the pull request's CI. Run it locally only "
    "to reproduce a CI failure or when CI does not run it.\n"
    "- Read `CONTRIBUTING.md` before running any other command.\n\n"
)
POINTERS_BODY = (
    "## Read before\n\n"
    "- Read `CODING_STANDARDS.md` before writing code or reviewing a diff.\n"
    "- Read `docs/agents/steering.md` before editing a Steering file.\n"
)
POINTERS_STUB = "- Read `path` before case: one line for each doc only this repo has.\n"
RULES_HEADING = "## Rules\n\n"
RULES_STUB = (
    "- Write each rule as one line, verb first: the wanted behaviour, with the exact command "
    "where one exists.\n"
)
TRACKER_SKILLS = (
    "- **Issue tracker**: local markdown in `.tracker/`, committed. "
    "Read `docs/agents/issue-tracker.md` before reading or writing a spec or ticket.\n"
    "- **Triage labels**: canonical names, unchanged. "
    "Read `docs/agents/triage-labels.md` before labelling a ticket.\n"
)
BASE_SKILLS = (
    "- **Domain docs**: multi-context. "
    "Read `docs/agents/domain.md` before naming a new class, command, option or step, "
    "or exploring code.\n"
    "- **Debrief**: every session that changes the repo writes one before it reports "
    "its work done, unless it has no fact to report. "
    "Read `docs/agents/debrief.md` before writing it.\n"
    '- **Retro**: read "Running a retro" in `docs/agents/steering.md` before acting on '
    '"run retro", and follow it. '
    "When the `retro` skill is installed, first open its skill file and do its step 1 "
    '(load `writing-for-agents`). "Running a retro" replaces its steps 2 to 4. '
    'Without the skill, follow "Running a retro" alone.\n'
)
SKILLS_HEAD = "## Agent skills\n\n"
HAND_INTRO = "# My repo\n\nMy repo does things.\n"
HAND_POINTERS = "- Read `docs/guide.md` before working.\n"
HAND_RULES = "- Be kind.\n"
# what the body block held before ticket 13: the pointers, then the rules under a heading of its own
HAND_AGENTS_BODY = f"{HAND_POINTERS}\n## Rules\n\n{HAND_RULES}"
HAND_AGENTS = f"{HAND_INTRO}\n{HAND_AGENTS_BODY}"
POINTERS_TITLE_NOTE = (
    "AGENTS.md: editable block 'pointers' opens with a title; "
    "the title is bake's, delete it from the block"
)
RULES_NOTE = (
    "AGENTS.md: editable block 'pointers' holds rules under a '##' heading; "
    "move them under bake's '## Rules'"
)


def _agents_md(
    intro: str = INTRO_STUB,
    pointers: str = POINTERS_STUB,
    rules: str = RULES_STUB,
    seam_pointers: str = "",
    seam_rules: str = "",
    skills: str = TRACKER_SKILLS,
) -> str:
    return (
        f"{HEADER}{TITLE}{intro}\n{COMMANDS}{POINTERS_BODY}"
        f"{seam_pointers}{pointers}\n{RULES_HEADING}{seam_rules}{rules}\n"
        f"{SKILLS_HEAD}{skills}{BASE_SKILLS}"
    )


def _plain(output: str) -> str:
    return " ".join(strip_ansi(output).split())


class MyBakebook(LocalMarkdownTrackerFactory, BaseFactory):
    bake_manage_content = True


def _with_template(files: dict[str, ManagedFile], path: str, source: str) -> dict[str, ManagedFile]:
    shipped = files[path]
    own = ManagedFile.from_text(source, package=shipped.package, name=shipped.name)
    return {**files, path: own.take_over_hand_file(into="body")}


def _bake(project: Path, *args: str, bakebook: type[BaseFactory] = MyBakebook) -> Result:
    obj = context(chdir=project).obj
    return CliRunner().invoke(bakebook()._app, list(args), obj=obj)


def _editable(project: Path, path: str) -> dict[str, str]:
    lock = tomllib.loads((project / "bake.lock").read_text(encoding="utf-8"))["managed-content"]
    return lock[path].get("editable", {})


SHARED = "docs/reference/SHARED-GLOSSARY.md"


class WithBakefileTopic(MyBakebook):
    def _get_glossary_topics(self) -> list[GlossaryTopic]:
        return [BAKEFILE_TOPIC]


STEERING = "docs/agents/steering.md"


def _above_and_repo_rows(steering_text: str) -> tuple[str, str]:
    above, _, repo_rows = steering_text.rpartition("\n\n")
    return above, repo_rows


CODING_STANDARDS = "CODING_STANDARDS.md"
STANDARDS_STUB = (
    "Write here the judgement calls a review applies: each as the rule, one line of reason, "
    "and a bad and good pair where one helps.\n"
)
HAND_RULES = "## Naming\n\n- Name it `bakebook`.\n"


CONTRIBUTING = "CONTRIBUTING.md"


class SilentTracker(BaseTicketTrackerFactory):
    factory_slot: ClassVar[str] = "ticket tracker"


class SilentTrackerBakebook(SilentTracker, BaseFactory):
    bake_manage_content = True


def _lint(project: Path, bakebook: type[BaseFactory] = MyBakebook) -> int:
    ctx = context(chdir=project, dry_run=False)
    with ctx, passing_tools(ctx):
        return exit_code(bakebook().lint)


NOTE = "- **Navigation**: `docs/guide.md` is reached from nowhere.\n"


def _write(project: Path, path: str, text: str = "Status: ready-for-agent\n") -> None:
    file = project / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")


def _standards_body(project: Path, body: str) -> None:
    standards = project / CODING_STANDARDS
    standards.write_text(
        standards.read_text(encoding="utf-8").replace(STANDARDS_STUB, body), encoding="utf-8"
    )


def _repo_rows(project: Path, *files: str, load: str = "pointed") -> None:
    steering = project / "docs" / "agents" / "steering.md"
    head, _ = _above_and_repo_rows(steering.read_text(encoding="utf-8"))
    rows = "".join(f"| `{file}` | {load} | Explore | Navigation |\n" for file in files)
    steering.write_text(
        f"{head}\n\n| File | Load | Read by | Edit when |\n| - | - | - | - |\n{rows}",
        encoding="utf-8",
    )
