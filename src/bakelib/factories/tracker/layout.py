import re
from collections.abc import Iterator
from pathlib import Path

from bakelib.utils._checks import gitignored, report_problems

TRACKER = ".tracker"
KEPT_FOLDERS = ("backlog", "active", "archive", "state/retro")
TOP_LEVEL = (*(folder.split("/")[0] for folder in KEPT_FOLDERS), ".scratch")
SPEC_FOLDERS = ("active", "archive")
DEBRIEFS = "debriefs"
_SLUG = r"[a-z0-9]+(?:-[a-z0-9]+)*"
TICKET_NAME = re.compile(rf"\d{{2,}}-{_SLUG}\.md")
SINGLE_DEBRIEF_NAME = re.compile(rf"\d{{4}}-\d{{2}}-\d{{2}}-{_SLUG}\.md")
DEBRIEF_TASKS = ("implement", "review", "review-fix", "follow-up")
DEBRIEF_NAME = re.compile(
    rf"\d{{4}}-\d{{2}}-\d{{2}}-(?:(?:\d{{2,}}-)?(?:{'|'.join(DEBRIEF_TASKS)})|review-\d{{2,}})\.md"
)
REVIEW_FIX_NAME = re.compile(r"\d{4}-\d{2}-\d{2}-(?:\d{2,}-)?review-fix\.md")
REVIEW_NAME = re.compile(r"\d{4}-\d{2}-\d{2}-review(?:-\d{2,})?\.md")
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
                f"{TRACKER}/backlog/, {TRACKER}/active/, {TRACKER}/archive/ or {TRACKER}/state/, "
                "or gitignore it"
            )


def _spec_folder_problems(root: Path, folder: Path) -> Iterator[str]:
    if not folder.is_dir():
        return
    for entry in sorted(folder.iterdir()):
        if entry.name.startswith("."):
            continue
        if entry.is_dir():
            yield from _ticket_problems(root, entry / "issues")
            yield from _debrief_name_problems(root, entry / DEBRIEFS)
            yield from _missing_review_problems(root, entry / DEBRIEFS)
        elif folder.name == "archive" and not SINGLE_DEBRIEF_NAME.fullmatch(entry.name):
            yield (
                f"{_rel(root, entry)}: a single file in {TRACKER}/archive/ must be a debrief "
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


def _debrief_name_problems(root: Path, debriefs: Path) -> Iterator[str]:
    for debrief in _visible_files(debriefs):
        if not DEBRIEF_NAME.fullmatch(debrief.name):
            yield (
                f"{_rel(root, debrief)}: a debrief must be named <YYYY-MM-DD>-<NN>-<task>.md, "
                f"<YYYY-MM-DD>-<task>.md or <YYYY-MM-DD>-review-<NN>.md, "
                f"<task> one of {', '.join(DEBRIEF_TASKS)}; rename it"
            )


def _missing_review_problems(root: Path, debriefs: Path) -> Iterator[str]:
    names = [debrief.name for debrief in _visible_files(debriefs)]
    has_fix = any(REVIEW_FIX_NAME.fullmatch(name) for name in names)
    if has_fix and not any(REVIEW_NAME.fullmatch(name) for name in names):
        yield (
            f"{_rel(root, debriefs)}: a review-fix debrief needs the Automated review "
            "debrief it fixes; add <YYYY-MM-DD>-review.md to this folder"
        )


def debrief_files(root: Path) -> list[Path]:
    tracker = root / TRACKER
    in_specs = (
        debrief
        for folder in SPEC_FOLDERS
        for spec in sorted((tracker / folder).glob(f"*/{DEBRIEFS}"))
        for debrief in _visible_files(spec)
        if DEBRIEF_NAME.fullmatch(debrief.name)
    )
    single = (
        f for f in _visible_files(tracker / "archive") if SINGLE_DEBRIEF_NAME.fullmatch(f.name)
    )
    return [*in_specs, *single]


def _visible_files(folder: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    return sorted(f for f in folder.iterdir() if not f.name.startswith(".") and f.is_file())


def _rel(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()
