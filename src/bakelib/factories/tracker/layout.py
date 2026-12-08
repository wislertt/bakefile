import re
from collections.abc import Iterator
from pathlib import Path

from bakelib.factories.checks import gitignored, report_problems

TRACKER = ".tracker"
KEPT_FOLDERS = ("backlog", "active", "archive")
TOP_LEVEL = (*KEPT_FOLDERS, ".scratch")
SPEC_FOLDERS = ("active", "archive")
_SLUG = r"[a-z0-9]+(?:-[a-z0-9]+)*"
TICKET_NAME = re.compile(rf"\d{{2,}}-{_SLUG}\.md")
NOTES_NAME = re.compile(rf"\d{{4}}-\d{{2}}-\d{{2}}-{_SLUG}\.md")
RETRO_TASKS = ("implement", "review", "review-fix")
RETRO_NAME = re.compile(rf"\d{{4}}-\d{{2}}-\d{{2}}-(?:\d{{2,}}-)?(?:{'|'.join(RETRO_TASKS)})\.md")
STATUS_LINE = re.compile(r"^Status:", re.MULTILINE)


def check_tracker_layout() -> None:
    root = Path.cwd()
    report_problems(_problems(root, root / TRACKER))


def _problems(root: Path, tracker: Path) -> Iterator[str]:
    if not tracker.is_dir():
        return
    yield from _top_level_problems(root, tracker)
    for folder in SPEC_FOLDERS:
        yield from _spec_folder_problems(root, tracker / folder)


def _top_level_problems(root: Path, tracker: Path) -> Iterator[str]:
    unknown = sorted(entry for entry in tracker.iterdir() if entry.name not in TOP_LEVEL)
    ignored = gitignored(root, [_rel(root, entry) for entry in unknown])
    for entry in unknown:
        if _rel(root, entry) not in ignored:
            yield (
                f"{_rel(root, entry)}: not part of the tracker layout; move it into "
                f"{TRACKER}/backlog/, {TRACKER}/active/ or {TRACKER}/archive/, or gitignore it"
            )


def _spec_folder_problems(root: Path, folder: Path) -> Iterator[str]:
    if not folder.is_dir():
        return
    for entry in sorted(folder.iterdir()):
        if entry.name.startswith("."):
            continue
        if entry.is_dir():
            yield from _ticket_problems(root, entry / "issues")
            yield from _retro_name_problems(root, entry / "retro")
        elif folder.name == "archive" and not NOTES_NAME.fullmatch(entry.name):
            yield (
                f"{_rel(root, entry)}: a single file in {TRACKER}/archive/ must be Retro notes "
                "named <YYYY-MM-DD>-<slug>.md; rename it, or move it into a spec folder"
            )


def _ticket_problems(root: Path, issues: Path) -> Iterator[str]:
    if not issues.is_dir():
        return
    for ticket in sorted(issues.iterdir()):
        if ticket.name.startswith(".") or not ticket.is_file():
            continue
        if not TICKET_NAME.fullmatch(ticket.name):
            yield f"{_rel(root, ticket)}: a ticket must be named NN-<slug>.md; rename it"
        elif not STATUS_LINE.search(ticket.read_text(encoding="utf-8")):
            yield (
                f"{_rel(root, ticket)}: no `Status:` line; add one below the title, "
                "such as `Status: ready-for-agent`"
            )


def _retro_name_problems(root: Path, retro: Path) -> Iterator[str]:
    for notes in _visible_files(retro):
        if not RETRO_NAME.fullmatch(notes.name):
            yield (
                f"{_rel(root, notes)}: Retro notes must be named <YYYY-MM-DD>-<NN>-<task>.md or "
                f"<YYYY-MM-DD>-<task>.md, <task> one of {', '.join(RETRO_TASKS)}; rename it"
            )


def retro_notes_files(root: Path) -> list[Path]:
    tracker = root / TRACKER
    in_specs = (
        notes
        for folder in SPEC_FOLDERS
        for spec in sorted((tracker / folder).glob("*/retro"))
        for notes in _visible_files(spec)
        if RETRO_NAME.fullmatch(notes.name)
    )
    single = (f for f in _visible_files(tracker / "archive") if NOTES_NAME.fullmatch(f.name))
    return [*in_specs, *single]


def _visible_files(folder: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    return sorted(f for f in folder.iterdir() if not f.name.startswith(".") and f.is_file())


def _rel(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()
