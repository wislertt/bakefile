import os
from collections.abc import Collection, Mapping
from functools import cache, partial
from pathlib import Path
from typing import Any, ClassVar

import typer

from bake import console
from bake.utils.exceptions import BakebookError
from bakelib.managed_content import EXIT_ERROR, ManagedFile
from bakelib.managed_content.engine import load_templates, read_lock, repo_written_text
from bakelib.spaces.base import BaseSpace, LintStep, LintSteps, ManagedSyncStep
from bakelib.utils import Fetch

from .doc_links import check_doc_links
from .glossary import GlossaryTopic, render_topic
from .steering import (
    AGENTS_INTRO,
    AGENTS_MD,
    AGENTS_POINTERS,
    AGENTS_RULES,
    BAKE_ROWS,
    CHECKS_HOOK,
    CHECKS_HOOK_NAME,
    CODING_STANDARDS_MD,
    COMMENTS_MD,
    CONTRIBUTING_MD,
    DEBRIEF_LABELS,
    DEBRIEF_MD,
    GLOSSARY_MAP,
    PROSE_MD,
    PSTACK_LICENSE_MD,
    STEERING_MD,
    SteeringRow,
    holds_section_heading,
    render_debrief_labels,
    render_rows,
)
from .steering_check import CharLimit, check_steering

TICKET_TRACKER_SLOT = "ticket tracker"
# each required slot with the variant bakelib ships for it, named when the slot is empty
REQUIRED_SLOTS: dict[str, str] = {TICKET_TRACKER_SLOT: "LocalMarkdownTrackerFactory"}

OLD_STEERING_ROWS_SEAM = "_get_tracker_steering_rows"

CLAUDE_MD = ".claude/CLAUDE.md"
CLAUDE_MD_TARGET = os.path.join("..", AGENTS_MD)
_MISSING = "missing"
SHARED_GLOSSARY = "docs/reference/SHARED-GLOSSARY.md"
SHARED_GLOSSARY_ENTRY = (
    f"- [Shared glossary](./{SHARED_GLOSSARY}): the terms this repo shares with other repos, "
    "managed by bake; add new terms to one of this repo's own glossaries below, never to it"
)
ADR_FOLDER = "docs/adr"
REFERENCE_FOLDER = "docs/reference"
GITKEEP = ".gitkeep"
SKILLS_HEADING = "## Agent skills"
# the block an upgrade from the one-block and body layouts moved its content out of
MOVED_BODY = "body"
STANDARDS_BODY = "body"


class FactoryPart(BaseSpace):
    # below BaseFactory and every variant, so a variant's override wins in any base order
    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        for base in cls.__mro__:
            if OLD_STEERING_ROWS_SEAM in vars(base):
                raise BakebookError(
                    f"{base.__name__}: `{OLD_STEERING_ROWS_SEAM}()` was renamed and is no longer "
                    "called; rename it to `_get_steering_rows()`"
                )

    def _get_agents_pointers(self) -> dict[str, str]:
        return {}

    def _get_agents_rules(self) -> dict[str, str]:
        return {}

    def _get_agents_skills(self) -> dict[str, str]:
        return {}

    def _get_pre_pr_commands(self) -> dict[str, str]:
        return {}

    def _get_contributing_workflow(self) -> str | None:
        return None

    def _get_pull_request_checks(self, managed_paths: Collection[str]) -> list[str]:
        _ = managed_paths
        return []

    def _get_contributing_tickets(self) -> str | None:
        return None

    def _get_steering_rows(self) -> list[SteeringRow]:
        return []

    def _get_content_homes(self) -> dict[str, str]:
        return {}

    def _get_retro_prune_steps(self) -> dict[str, str]:
        return {}

    def _get_debrief_location(self) -> str | None:
        return None

    def _get_debrief_labels(self) -> Mapping[str, str]:
        return {}

    def _get_retro_read_steps(self) -> str | None:
        return None

    def _get_debrief_files(self) -> list[Path]:
        return []


class BaseTicketTrackerFactory(FactoryPart):
    pass


class BaseFactory(FactoryPart):
    files_only: ClassVar[bool] = True
    repo_root_only: ClassVar[bool] = True
    pushed_char_limit: ClassVar[int] = 6000
    standards_char_limit: ClassVar[int] = 12000

    def _check_bakebook(self) -> None:
        super()._check_bakebook()
        _check_slots(type(self))

    def _get_managed_files(self) -> dict[str, ManagedFile]:
        topics = self._get_glossary_topics()
        return {
            **super()._get_managed_files(),
            AGENTS_MD: self._agents_md(),
            CODING_STANDARDS_MD: ManagedFile(
                __package__, "coding-standards.md"
            ).take_over_hand_file(into=STANDARDS_BODY),
            CONTRIBUTING_MD: self._contributing_md(),
            COMMENTS_MD: ManagedFile(__package__, "comment-sicko.md").take_over_hand_file(),
            PROSE_MD: ManagedFile(__package__, "unslop.md").take_over_hand_file(),
            PSTACK_LICENSE_MD: ManagedFile(__package__, "pstack-license.md"),
            "docs/agents/domain.md": ManagedFile(__package__, "domain.md").take_over_hand_file(),
            GLOSSARY_MAP: self._glossary_map(topics),
            **({SHARED_GLOSSARY: self._shared_glossary(topics)} if topics else {}),
            STEERING_MD: self._steering_md(),
            DEBRIEF_MD: self._debrief_md(),
            **kept_folders(ADR_FOLDER, REFERENCE_FOLDER),
        }

    def _assembled_managed_files(self) -> dict[str, ManagedFile]:
        files = super()._assembled_managed_files()
        contributing = files.get(CONTRIBUTING_MD)
        if (
            contributing is None
            or contributing.detached
            or CHECKS_HOOK not in contributing.read_template()
        ):
            return files
        if checks := self._get_pull_request_checks(files):
            names = ", ".join(f"`{check}`" for check in checks)
            line = f"- CI runs these checks on a pull request: {names}.\n"
            files[CONTRIBUTING_MD] = contributing.insert(CHECKS_HOOK_NAME, line)
        return files

    def _debrief_md(self) -> ManagedFile:
        labels = {**DEBRIEF_LABELS, **self._get_debrief_labels()}
        debrief = (
            ManagedFile(__package__, "debrief.md")
            .take_over_hand_file()
            .insert("labels", render_debrief_labels(labels))
        )
        return _insert_filled(
            debrief, [("debrief_location", "{}\n\n", self._get_debrief_location())]
        )

    def _steering_md(self) -> ManagedFile:
        steering = ManagedFile(__package__, "steering.md").take_over_hand_file()
        # the read steps run on into the template's own steps, so no blank line
        steering = _insert_filled(steering, [("retro_read", "{}\n", self._get_retro_read_steps())])
        for hook, lines in (
            ("retro_prune", self._get_retro_prune_steps()),
            ("homes", self._get_content_homes()),
        ):
            if lines:
                steering = steering.insert(hook, _lines(lines))
        rows = [*BAKE_ROWS, *self._get_steering_rows()]
        return steering.insert("rows", render_rows(rows))

    def _get_glossary_topics(self) -> list[GlossaryTopic]:
        return []

    def _glossary_map(self, topics: list[GlossaryTopic]) -> ManagedFile:
        glossary_map = ManagedFile(__package__, "glossary-map.md").take_over_hand_file(into="repo")
        return _insert_filled(
            glossary_map, [("shared", "{}\n", SHARED_GLOSSARY_ENTRY if topics else None)]
        )

    def _shared_glossary(self, topics: list[GlossaryTopic]) -> ManagedFile:
        glossary = ManagedFile(__package__, "shared-glossary.md").take_over_hand_file()
        for topic in topics:
            glossary = glossary.insert("topics", render_topic(topic))
        return glossary

    def _agents_md(self) -> ManagedFile:
        agents = (
            ManagedFile(__package__, "agents.md")
            # a hand file keeps everything above the skills, its own `## Rules` heading included
            .take_over_hand_file(into=AGENTS_POINTERS, until=SKILLS_HEADING)
            .move_block(MOVED_BODY, into=AGENTS_POINTERS)
        )
        for hook, lines in (
            ("shared_pointers", self._get_agents_pointers()),
            ("shared_rules", self._get_agents_rules()),
            ("skills", self._get_agents_skills()),
        ):
            if lines:
                agents = agents.insert(hook, _lines(lines))
        return agents

    def _contributing_md(self) -> ManagedFile:
        contributing = ManagedFile(__package__, "contributing.md").take_over_hand_file(into="repo")
        if commands := self._get_pre_pr_commands():
            contributing = contributing.insert("pre_pr_commands", _lines(commands))
        return _insert_filled(
            contributing,
            [
                ("workflow", "## Workflow\n\n{}\n\n", self._get_contributing_workflow()),
                ("tickets", "## Tickets\n\n{}\n\n", self._get_contributing_tickets()),
            ],
        )

    def _get_managed_sync_steps(self) -> dict[str, ManagedSyncStep]:
        return {
            **super()._get_managed_sync_steps(),
            "claude-md-link": _link_claude_md,
            "agents-md-intro": _title_note(
                AGENTS_MD,
                (AGENTS_INTRO, AGENTS_POINTERS),
                "the title is bake's, delete it from the block",
            ),
            "agents-md-rules": _rules_note(AGENTS_MD, AGENTS_POINTERS),
            "coding-standards-title": _title_note(
                CODING_STANDARDS_MD,
                (STANDARDS_BODY,),
                "delete the title and the opening line under it from the block, bake writes "
                "both above it",
            ),
        }

    def _get_lint_steps(self, **options: object) -> LintSteps:
        fast_check = partial(LintStep, tier="fast", at="pre-format", parallel=True)
        link = fast_check(_check_claude_md_link, help=f"Check {CLAUDE_MD} links to {AGENTS_MD}")
        steering = fast_check(
            self._check_steering, help="Check the Steering files' budgets, paths and pointers"
        )
        links = fast_check(check_doc_links, help="Check the links to files in READMEs and ADRs")
        return (
            super()
            ._get_lint_steps(**options)
            .add(
                self._if_managed({"claude-md-link": link, "steering": steering, "doc-links": links})
            )
        )

    def _char_limit(self, setting: str) -> CharLimit:
        return CharLimit(setting, getattr(self, setting))

    def _check_steering(self) -> None:
        managed_files = self._assembled_managed_files()
        values = cache(lambda: self._get_managed_values(Fetch.NEVER))

        def repo_text(path: str, text: str) -> str:
            managed_file = managed_files.get(path)
            if managed_file is None:
                return text
            written = repo_written_text(path, managed_file, values(), text)
            if path == AGENTS_MD and not managed_file.detached:
                # a seam line is the repo's to fix; skills lines stay out beside the tracker's
                written += _lines(self._get_agents_pointers())
                written += _lines(self._get_agents_rules())
            return written

        check_steering(
            Path.cwd(),
            repo_text,
            pushed_limit=self._char_limit("pushed_char_limit"),
            standards_limit=self._char_limit("standards_char_limit"),
            debriefs=self._get_debrief_files(),
            blocks=self._agents_blocks(managed_files, values()),
            labels={*self._get_debrief_labels()},
        )

    def _agents_blocks(
        self, managed_files: Mapping[str, ManagedFile], values: Mapping[str, object]
    ) -> dict[str, tuple[int, str]]:
        managed_file = managed_files.get(AGENTS_MD)
        file = Path.cwd() / AGENTS_MD
        # a detached file is the repo's own text, so none of it is a watched block
        if managed_file is None or managed_file.detached or not file.is_file():
            return {}
        template = load_templates({AGENTS_MD: managed_file}, values).get(AGENTS_MD)
        text = file.read_text(encoding="utf-8")
        reading = template.read(text) if template else None
        if reading is None:
            return {}
        watched = (AGENTS_POINTERS, AGENTS_RULES)
        return {
            span.name: (span.first, text[span.start : span.end])
            for span in reading.spans
            if span.name in watched
        }


def _lines(lines: Mapping[str, str]) -> str:
    return "".join(line.removesuffix("\n") + "\n" for line in lines.values())


def _insert_filled(
    managed_file: ManagedFile, parts: list[tuple[str, str, str | None]]
) -> ManagedFile:
    for hook, form, text in parts:
        if text is not None:
            managed_file = managed_file.insert(hook, form.format(text.strip()))
    return managed_file


def kept_folders(*folders: str) -> dict[str, ManagedFile]:
    # one template for every folder, whichever class declares it
    return {
        f"{folder}/{GITKEEP}": ManagedFile.from_text("", package=__package__, name="gitkeep")
        for folder in folders
    }


def _check_slots(cls: type[BaseSpace]) -> None:
    for slot, example in REQUIRED_SLOTS.items():
        variants = _slot_variants(cls, slot)
        if not variants:
            raise BakebookError(
                f"{cls.__qualname__}: the {slot} slot is empty; list one {slot} variant "
                f"in its bases, such as {example}"
            )
        if len(variants) > 1:
            names = " and ".join(variant.__name__ for variant in variants)
            raise BakebookError(
                f"{cls.__qualname__}: the {slot} slot is filled more than once, by {names}; "
                f"keep exactly one of them in its bases"
            )


def _slot_variants(cls: type, slot: str) -> list[type]:
    # a subclass of a variant inherits its slot, so only the class declaring it counts
    return [base for base in cls.__mro__ if vars(base).get("factory_slot") == slot]


def _link_claude_md(*, dry_run: bool, force: bool) -> None:
    link = Path.cwd() / CLAUDE_MD
    problem = _claude_md_link_problem(link)
    if problem is None:
        return
    exists = problem != _MISSING
    if exists and not force:
        console.error(
            f"{CLAUDE_MD}: {problem}; run `bake mc sync --force` to replace it with one "
            "(git diff shows what is dropped)",
            markup=False,
        )
        raise typer.Exit(EXIT_ERROR)
    if dry_run:
        console.info(f"would link {CLAUDE_MD} to {AGENTS_MD}", markup=False)
        return
    if exists:
        link.unlink()
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        link.symlink_to(CLAUDE_MD_TARGET)
    except OSError as e:
        # Windows makes links only with developer mode or as an administrator
        console.warning(f"{CLAUDE_MD}: could not link it to {AGENTS_MD}: {e}", markup=False)
        return
    console.success(f"{CLAUDE_MD}: linked to {AGENTS_MD}", markup=False)


def _title_note(path: str, blocks: tuple[str, ...], fix: str) -> ManagedSyncStep:
    # ruff ARG001 rejects a named keyword the step does not read
    def note(**_: bool) -> None:
        entry = read_lock(Path.cwd()).get(path)
        if entry is None:
            return
        for block in blocks:
            if entry.editable.get(block, "").startswith("# "):
                console.warning(
                    f"{path}: editable block {block!r} opens with a title; {fix}", markup=False
                )

    return note


def _rules_note(path: str, block: str) -> ManagedSyncStep:
    # ruff ARG001 rejects a named keyword the step does not read
    def note(**_: bool) -> None:
        entry = read_lock(Path.cwd()).get(path)
        if entry is None:
            return
        if holds_section_heading(entry.editable.get(block, "")):
            console.warning(
                f"{path}: editable block {block!r} holds rules under a '##' heading; "
                "move them under bake's '## Rules'",
                markup=False,
            )

    return note


def _check_claude_md_link() -> None:
    problem = _claude_md_link_problem(Path.cwd() / CLAUDE_MD)
    if problem is None:
        return
    console.error(
        f"{CLAUDE_MD}: {problem}; run `bake mc sync --force` to link it to {AGENTS_MD}",
        markup=False,
    )
    raise typer.Exit(EXIT_ERROR)


def _claude_md_link_problem(link: Path) -> str | None:
    if not link.is_symlink() and not link.exists():
        return _MISSING
    if not link.is_symlink():
        return f"a regular file, not a link to {AGENTS_MD}"
    if (target := os.readlink(link)) != CLAUDE_MD_TARGET:
        return f"a link to {target}, not to {AGENTS_MD}"
    return None
