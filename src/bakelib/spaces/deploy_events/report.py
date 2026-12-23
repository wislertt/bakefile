import json
import re
import statistics
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import NamedTuple, get_args

from bake import Context
from bakelib.spaces.base._versioning import semver_normalize
from bakelib.utils.data_branch import TreeEntry, run_git, shown_path, tree_entries

from .changes import UNLINKED_SOURCE, Git, fetch_storage_tip, is_from_pull_request
from .event import (
    KNOWN_SCHEMA,
    NO_LEAD_TIME,
    OLDER_FORMAT,
    DeployEvent,
    EventSource,
    OlderFormatError,
    is_pre_release,
)
from .record import STORAGE_FOLDER, older_format_notes, storage_path
from .regressed_in import unit_and_tag

_GITHUB_ACTIONS: EventSource = "github-actions"
_DECLARED_SCHEMA = re.compile(r'"schema"\s*:\s*([^\s,}\]]{0,40})', re.ASCII)
_INTEGER = re.compile(r"-?\d+", re.ASCII)
_SHOWN_SCHEMA = 40
_BLOB = "blob"
UNREADABLE = "not a readable deploy event"
MISPLACED = "not at the path its content gives"
OLDER_EVENT = f"an event {OLDER_FORMAT}"
_MONTH = re.compile(r"(\d{4})-(0[1-9]|1[0-2])", re.ASCII)
_SEMVER = re.compile(r"(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?", re.ASCII)


class Pair(NamedTuple):
    unit: str
    env: str


class DeployKey(NamedTuple):
    unit: str
    env: str
    version: str | None
    run_id: str


@dataclass(frozen=True)
class StoredEvents:
    tip: str | None
    events: Mapping[str, DeployEvent]
    warnings: tuple[str, ...] = ()
    strays: Mapping[str, str] = field(default_factory=dict)
    stray_times: Mapping[str, datetime] = field(default_factory=dict)
    older: tuple[str, ...] = ()
    entries: Mapping[str, TreeEntry] = field(default_factory=dict)


@dataclass(frozen=True)
class Period:
    label: str
    start: datetime
    end: datetime

    def holds(self, time: datetime) -> bool:
        return self.start <= time < self.end


@dataclass(frozen=True)
class Failure:
    deploy: DeployEvent
    recovered_at: datetime | None


@dataclass(frozen=True)
class LateRegression:
    release: DeployEvent
    fix: DeployEvent


class AbsentReleases(NamedTuple):
    fixes: int = 0
    checks: int = 0


@dataclass(frozen=True)
class DoraMetrics:
    deploys: int
    lead_times: tuple[timedelta, ...]
    deploys_without_lead_time: int
    changes_without_time: int
    failures: tuple[Failure, ...]
    rework: int
    late_regressions: tuple[LateRegression, ...]
    unreadable_versions: tuple[str, ...] = ()
    dirty_deploys: int = 0
    unlinked_changes: int = 0
    later_unknown_fixes: int = 0
    absent_releases: AbsentReleases = field(default_factory=AbsentReleases)
    later_absent_releases: AbsentReleases = field(default_factory=AbsentReleases)


@dataclass(frozen=True)
class EnvDeploys:
    from_default_branch: int = 0
    from_prs: int = 0


class _Unparsed:
    pass


_UNPARSED = _Unparsed()


# Decimal, as an int past 4300 digits fails to parse
def _parsed(text: str) -> object:
    try:
        return json.loads(text.removeprefix("\ufeff"), parse_int=Decimal)
    except (ValueError, RecursionError):
        return _UNPARSED


# a schema this bake cannot read, such as 2.0 or "2", counts as newer, so --prune leaves it
def _newer_schema(text: str, held: object) -> str | None:
    if isinstance(held, _Unparsed):
        declared = _DECLARED_SCHEMA.search(text)
        if declared is None:
            return None
        value = declared[1]
        readable = _INTEGER.fullmatch(value) and Decimal(value) <= KNOWN_SCHEMA
        return None if readable else (value or "?")
    if not isinstance(held, dict) or "schema" not in held:
        return None
    schema = held["schema"]
    if isinstance(schema, Decimal):
        return None if schema <= KNOWN_SCHEMA else str(schema)[:_SHOWN_SCHEMA]
    try:
        return json.dumps(schema, default=int)[:_SHOWN_SCHEMA]
    except (ValueError, RecursionError):
        return "?"


# git shows a shallow clone's boundary commit as a root, but its stored object still names a parent
def _is_history_cut(git: Git, tip: str) -> bool:
    roots = git.lines("rev-list", "--max-parents=0", tip)
    headers = (git.out("cat-file", "commit", root).partition("\n\n")[0] for root in roots)
    return any("\nparent " in header for header in headers)


# a boundary commit shows every file as added, so its time says nothing
def _added_times(ctx: Context, git: Git, tip: str) -> dict[str, datetime]:
    if _is_history_cut(git, tip):
        return {}
    listed = run_git(
        ctx,
        "log",
        "-z",
        "--root",
        "--no-show-signature",
        # a merge counts too, or a file it adds would take the time of an older add
        "--full-history",
        "--diff-merges=separate",
        "--no-renames",
        "--no-relative",
        "--diff-filter=A",
        "--format=commit %ct",
        "--name-only",
        tip,
        "--",
        f":(top,literal){STORAGE_FOLDER}/",
        check=True,
        paths=True,
    )
    added: dict[str, datetime] = {}
    when: datetime | None = None
    for token in (listed.stdout or "").split("\0"):
        name = token.removeprefix("\n")
        if name.startswith("commit "):
            when = datetime.fromtimestamp(int(name.removeprefix("commit ")), UTC)
        elif name and when is not None:
            added[name] = max(added.get(name, when), when)
    return added


class _Reader:
    def __init__(self, git: Git) -> None:
        self.git = git
        self.events: dict[str, DeployEvent] = {}
        self.strays: dict[str, str] = {}
        self.warnings: list[str] = []
        self.older: list[str] = []

    def stray(self, path: str, why: str, warning: str) -> None:
        self.strays[path] = why
        self.warnings.append(warning)

    def read(self, path: str, entry: TreeEntry) -> None:
        shown = shown_path(path)
        if entry.object_type != _BLOB:
            warning = f"skipped {shown}, a {entry.object_type} entry, not a deploy event"
            self.stray(path, UNREADABLE, warning)
            return
        text = self.git.out("cat-file", "blob", entry.object_id)
        held = _parsed(text)
        if (schema := _newer_schema(text, held)) is not None:
            self.warnings.append(
                f"skipped {shown}, of schema {schema}, newer than the {KNOWN_SCHEMA} this bake "
                "reads: a newer bake reads it, and --prune leaves it"
            )
            return
        try:
            event = DeployEvent.from_json(text)
        except OlderFormatError:
            self.older.append(path)
            return
        except ValueError as exc:
            self.stray(path, UNREADABLE, f"skipped the unreadable deploy event {shown}: {exc}")
            return
        key = storage_path(event)
        if key != path:
            self.stray(path, MISPLACED, f"skipped {shown}: its content belongs at {key}")
            return
        self.events[path] = event


def read_stored_events(ctx: Context, branch: str) -> StoredEvents:
    git = Git(ctx)
    tip = fetch_storage_tip(git, branch)
    if tip is None:
        return StoredEvents(tip=None, events={})
    listed = run_git(
        ctx,
        "ls-tree",
        "-r",
        "-z",
        "--full-tree",
        tip,
        "--",
        f"{STORAGE_FOLDER}/",
        check=True,
        paths=True,
    )
    entries = tree_entries(listed.stdout or "")
    reader = _Reader(git)
    for path, entry in entries.items():
        reader.read(path, entry)
    added = _added_times(ctx, git, tip) if reader.strays else {}
    for path, event in reader.events.items():
        if event.kind == "deployed" and deploy_key(event) is None:
            reader.warnings.append(
                f"the deploy {shown_path(path)} has no run_id, so it is counted on its own"
            )
    return StoredEvents(
        tip=tip,
        events=reader.events,
        warnings=(*reader.warnings, *older_format_notes(len(reader.older))),
        strays=reader.strays,
        stray_times={path: added[path] for path in reader.strays if path in added},
        older=tuple(reader.older),
        entries=entries,
    )


def prune_paths(stored: StoredEvents, cutoff: datetime) -> dict[str, str]:
    doomed = {
        path: why
        for path, why in stored.strays.items()
        if (time := stored.stray_times.get(path)) is not None and time < cutoff
    }
    doomed |= dict.fromkeys(stored.older, OLDER_EVENT)
    for path, event in stored.events.items():
        if event.time < cutoff:
            doomed[path] = f"older than {cutoff:%Y-%m-%d}"
    return dict(sorted(doomed.items()))


def file_count(count: int) -> str:
    return _plural(count, "file", "files")


def pruned_head(doomed: Mapping[str, str], commit: str | None, *, done: bool, folder: str) -> str:
    files = file_count(len(doomed))
    if not done:
        return f"Would delete {files} under {folder}:"
    if commit is None:
        return "Nothing to delete: the branch no longer held these files."
    return f"Deleted {files} under {folder} in {commit[:12]}:"


def render_pruned(branch: str, doomed: Mapping[str, str], commit: str | None, *, done: bool) -> str:
    head = pruned_head(doomed, commit, done=done, folder=f"`{STORAGE_FOLDER}/`")
    listed = [f"- `{shown_path(path)}`: {why}" for path, why in doomed.items()]
    return "\n".join(["", f"### Pruned from `{branch}`", "", head, "", *listed]) + "\n"


def month_period(month: str | None, now: datetime) -> Period:
    if month is None:
        this_month = now.astimezone(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        start = (this_month - timedelta(days=1)).replace(day=1)
    else:
        matched = _MONTH.fullmatch(month)
        if not matched:
            raise ValueError(f"not a month in the form YYYY-MM: {month!r}")
        start = datetime(int(matched[1]), int(matched[2]), 1, tzinfo=UTC)
    try:
        end = (start + timedelta(days=32)).replace(day=1)
    except OverflowError:
        raise ValueError(f"no month follows {month}, so it cannot be reported") from None
    return Period(label=start.strftime("%Y-%m"), start=start, end=end)


def deploy_key(event: DeployEvent) -> DeployKey | None:
    if not event.run_id:
        return None
    return DeployKey(event.unit, event.env, event.version, event.run_id)


def pair_of(event: DeployEvent) -> Pair:
    return Pair(event.unit, event.env)


def first_deploys(events: Iterable[DeployEvent]) -> list[DeployEvent]:
    seen: set[DeployKey] = set()
    first: list[DeployEvent] = []
    for event in sorted(events, key=lambda event: event.time):
        key = deploy_key(event)
        if event.kind == "deployed" and (key is None or key not in seen):
            first.append(event)
            if key is not None:
                seen.add(key)
    return first


class _Release(NamedTuple):
    unit: str
    env: str
    version: str | None


def _release(event: DeployEvent) -> _Release:
    return _Release(event.unit, event.env, event.version)


def pair_checks(
    deploys: Iterable[DeployEvent], events: Iterable[DeployEvent]
) -> dict[DeployEvent, list[DeployEvent]]:
    by_release: dict[_Release, list[DeployEvent]] = defaultdict(list)
    for deploy in sorted(deploys, key=lambda deploy: deploy.time):
        by_release[_release(deploy)].append(deploy)
    paired: dict[DeployEvent, list[DeployEvent]] = defaultdict(list)
    for check in sorted(events, key=lambda event: event.time):
        if check.kind == "deployed":
            continue
        earlier = [d for d in by_release.get(_release(check), []) if d.time <= check.time]
        if earlier:
            paired[earlier[-1]].append(check)
    return paired


# absent in events recorded before check runs named their checks, which then ran them all
def _check_names(event: DeployEvent, field: str) -> frozenset[str] | None:
    names = getattr(event, field, None)
    return frozenset(names) if names else None


def _covers(run: DeployEvent, failing: frozenset[str] | None) -> bool:
    ran = _check_names(run, "checks")
    return ran is None or (failing is not None and failing <= ran)


class _CheckOutcome(NamedTuple):
    failed: bool
    recovered_at: datetime | None


def _check_outcome(runs: Iterable[DeployEvent]) -> _CheckOutcome:
    outcome = _CheckOutcome(failed=False, recovered_at=None)
    failing: frozenset[str] | None = frozenset()
    # a failure first at equal times, so runs of the same second give one answer in any order
    for run in sorted(runs, key=lambda run: (run.time, run.kind != "check-failed")):
        if run.kind == "check-failed":
            names = _check_names(run, "failed_checks")
            if outcome.recovered_at is not None:
                failing = frozenset()
            failing = None if names is None or failing is None else failing | names
            outcome = _CheckOutcome(failed=True, recovered_at=None)
        elif outcome.failed and outcome.recovered_at is None and _covers(run, failing):
            outcome = _CheckOutcome(failed=True, recovered_at=run.time)
    return outcome


class _Precedence(NamedTuple):
    core: tuple[int, int, int]
    released: bool
    pre_release: tuple[tuple[int, int, str], ...]


# SemVer 2.0.0 section 11; build metadata is matched but ignored.
def _semver_precedence(matched: re.Match[str]) -> _Precedence:
    major, minor, patch, pre_release = matched.groups()
    identifiers = pre_release.split(".") if pre_release else []
    return _Precedence(
        core=(int(major), int(minor), int(patch)),
        released=pre_release is None,
        pre_release=tuple(
            (0, int(part), "") if part.isdigit() else (1, 0, part) for part in identifiers
        ),
    )


class _Versions:
    def __init__(self) -> None:
        self._semver: dict[str, str | None] = {}

    def semver(self, version: str) -> str | None:
        # pre-3.15-lazy
        import zerv

        if version not in self._semver:
            try:
                rendered: str | None = semver_normalize(version)
            except zerv.ZervError:
                rendered = None
            if rendered is not None and _SEMVER.fullmatch(rendered) is None:
                rendered = None
            self._semver[version] = rendered
            if rendered is not None:
                self._semver.setdefault(rendered, rendered)
        return self._semver[version]

    def normalize(self, event: DeployEvent) -> DeployEvent:
        rendered = None if event.version is None else self.semver(event.version)
        if rendered is None or rendered == event.version:
            return event
        return event.model_copy(update={"version": rendered})


# a pull request's deploy records no fixes: main's deploy of them records them
def _has_unknown_fixes(deploy: DeployEvent) -> bool:
    unread = deploy.dirty or deploy.lead_time_source == NO_LEAD_TIME
    return unread and not is_from_pull_request(deploy)


def _without_build(version: str) -> str:
    return version.partition("+")[0]


class _History:
    def __init__(
        self,
        events: Iterable[DeployEvent],
        fix_window: timedelta,
        versions: _Versions,
        *,
        count_fixes: bool,
    ) -> None:
        events = list(events)
        self.deploys = first_deploys(events)
        self.runs = pair_checks(self.deploys, events)
        self.checks = [event for event in events if event.kind != "deployed"]
        self.fix_window = fix_window
        self.versions = versions
        self.count_fixes = count_fixes
        self.unreadable: dict[str, None] = {}

    def _failed_before(self, deploy: DeployEvent, time: datetime) -> bool:
        return any(r.kind == "check-failed" and r.time < time for r in self.runs.get(deploy, []))

    def _same_pair(self, deploy: DeployEvent) -> list[DeployEvent]:
        return [d for d in self.deploys if pair_of(d) == pair_of(deploy)]

    def _later(self, deploy: DeployEvent) -> list[DeployEvent]:
        return [d for d in self._same_pair(deploy) if d.time > deploy.time]

    # a bare tag names the carrying deploy's own unit; a tag of another unit counts nothing here
    def _fixes(self, deploy: DeployEvent) -> list[str]:
        if not self.count_fixes:
            return []
        tags = []
        for value in deploy.fixes:
            unit, tag = unit_and_tag(value)
            if unit in (None, deploy.unit):
                tags.append(tag)
        return list(dict.fromkeys(tags))

    def _first_of_version(self, deploy: DeployEvent) -> bool:
        same = (d for d in self._same_pair(deploy) if d.version == deploy.version)
        return deploy.version is not None and next(same) is deploy

    def failure(self, deploy: DeployEvent) -> Failure | None:
        later = self._later(deploy)
        tag = f"v{deploy.version}"
        first = self._first_of_version(deploy)
        fixes = [
            d
            for d in later
            if first and tag in self._fixes(d) and d.time - deploy.time <= self.fix_window
        ]
        checks = _check_outcome(self.runs.get(deploy, []))
        if not checks.failed and not fixes:
            return None
        ends = [d.time for d in fixes]
        if checks.failed:
            # the next deploy of the unit and Env ends a failed check's recovery at the latest
            next_deploy = later[0].time if later else None
            check_end = min(filter(None, (checks.recovered_at, next_deploy)), default=None)
            if check_end is None:
                return Failure(deploy, recovered_at=None)
            ends.append(check_end)
        return Failure(deploy, recovered_at=max(ends))

    def late_regressions(self, deploy: DeployEvent) -> list[LateRegression]:
        late = []
        for tag in self._fixes(deploy):
            release = next((d for d in self._same_pair(deploy) if f"v{d.version}" == tag), None)
            if release is not None and deploy.time - release.time > self.fix_window:
                late.append(LateRegression(release, deploy))
        return late

    def later_unknown_fixes(self, period: Period) -> int:
        if not self.count_fixes:
            return 0
        releases = [d for d in self.deploys if period.holds(d.time) and self._first_of_version(d)]
        return sum(
            deploy.time >= period.end
            and _has_unknown_fixes(deploy)
            and any(
                pair_of(release) == pair_of(deploy)
                and deploy.time - release.time <= self.fix_window
                for release in releases
            )
            for deploy in self.deploys
        )

    def absent_releases(self, start: datetime, end: datetime) -> AbsentReleases:
        fixes = sum(
            all(_without_build(f"v{d.version}") != tag for d in self._same_pair(deploy))
            for deploy in self.deploys
            if start <= deploy.time < end
            for tag in self._fixes(deploy)
        )
        stored = {_release(deploy) for deploy in self.deploys}
        checks = sum(start <= c.time < end and _release(c) not in stored for c in self.checks)
        return AbsentReleases(fixes, checks)

    def _precedence(self, version: str) -> _Precedence | None:
        rendered = self.versions.semver(version)
        matched = None if rendered is None else _SEMVER.fullmatch(rendered)
        if matched is None:
            self.unreadable[version] = None
            return None
        return _semver_precedence(matched)

    def _is_rollback(self, previous: DeployEvent, deploy: DeployEvent) -> bool:
        if previous.version is None or deploy.version is None:
            return False
        prior, current = self._precedence(previous.version), self._precedence(deploy.version)
        return current is not None and prior is not None and current < prior

    def is_rework(self, deploy: DeployEvent, late: list[LateRegression]) -> bool:
        if len(self._fixes(deploy)) > len(late):
            return True
        earlier = [d for d in self._same_pair(deploy) if d.time < deploy.time]
        if not earlier:
            return False
        previous = earlier[-1]
        return self._failed_before(previous, deploy.time) or self._is_rollback(previous, deploy)


# production counts release deploys and Regressed-in fixes; otherwise every deploy, checks only
def dora_metrics(
    events: Iterable[DeployEvent],
    period: Period,
    fix_window: timedelta,
    *,
    production: bool = True,
    versions: _Versions | None = None,
) -> DoraMetrics:
    versions = _Versions() if versions is None else versions
    events = [versions.normalize(event) for event in events]
    if production:
        events = [event for event in events if event.production]
    history = _History(events, fix_window, versions, count_fixes=production)
    deploys = [deploy for deploy in history.deploys if period.holds(deploy.time)]
    lead = _lead_times(deploys)
    failures = tuple(f for deploy in deploys if (f := history.failure(deploy)) is not None)
    lates = [history.late_regressions(deploy) for deploy in deploys]
    rework = sum(history.is_rework(d, late) for d, late in zip(deploys, lates, strict=True))
    return DoraMetrics(
        deploys=len(deploys),
        lead_times=tuple(lead.times),
        deploys_without_lead_time=lead.without_lead_time,
        changes_without_time=lead.without_time,
        failures=failures,
        rework=rework,
        late_regressions=tuple(item for late in lates for item in late),
        unreadable_versions=tuple(history.unreadable),
        dirty_deploys=lead.dirty,
        unlinked_changes=lead.unlinked,
        later_unknown_fixes=history.later_unknown_fixes(period),
        absent_releases=history.absent_releases(period.start, period.end),
        later_absent_releases=history.absent_releases(period.end, period.end + fix_window),
    )


@dataclass
class _LeadTimes:
    times: list[timedelta] = field(default_factory=list)
    without_lead_time: int = 0
    without_time: int = 0
    dirty: int = 0
    unlinked: int = 0

    def add_changes(self, deploy: DeployEvent) -> None:
        for change in deploy.changes:
            # its commit date may be a squash's merge time, so it would pass as a first commit
            if change.source == UNLINKED_SOURCE:
                self.unlinked += 1
            elif change.first_commit_time is None:
                self.without_time += 1
            else:
                self.times.append(deploy.time - change.first_commit_time)


def _lead_times(deploys: Iterable[DeployEvent]) -> _LeadTimes:
    lead = _LeadTimes()
    for deploy in deploys:
        # a pull request's deploy records no changes: main's deploy of them counts them
        if is_from_pull_request(deploy):
            continue
        if deploy.dirty:
            lead.dirty += 1
        elif deploy.lead_time_source == NO_LEAD_TIME:
            lead.without_lead_time += 1
        else:
            lead.add_changes(deploy)
    return lead


def deploys_per_env(events: Iterable[DeployEvent], period: Period) -> dict[Pair, EnvDeploys]:
    table: dict[Pair, EnvDeploys] = {}
    for deploy in first_deploys(events):
        if not period.holds(deploy.time):
            continue
        row = table.get(pair_of(deploy), EnvDeploys())
        if is_from_pull_request(deploy):
            row = EnvDeploys(row.from_default_branch, row.from_prs + 1)
        else:
            row = EnvDeploys(row.from_default_branch + 1, row.from_prs)
        table[pair_of(deploy)] = row
    return dict(sorted(table.items()))


def deploys_by_source(events: Iterable[DeployEvent], period: Period) -> dict[str, int]:
    counts: dict[str, int] = {}
    for deploy in first_deploys(events):
        if period.holds(deploy.time):
            # an event recorded before source existed came from GitHub Actions
            source = deploy.source or _GITHUB_ACTIONS
            counts[source] = counts.get(source, 0) + 1
    order = get_args(EventSource)
    return {source: counts[source] for source in order if source in counts}


def _duration(value: timedelta) -> str:
    minutes = round(value.total_seconds() / 60)
    sign = "-" if minutes < 0 else ""
    days, rest = divmod(abs(minutes), 24 * 60)
    hours, minutes = divmod(rest, 60)
    parts = (
        [f"{days}d"] * bool(days) + [f"{hours}h"] * bool(hours) + [f"{minutes}m"] * bool(minutes)
    )
    return sign + (" ".join(parts) or "0m")


def _median(values: Iterable[timedelta]) -> timedelta:
    return timedelta(seconds=statistics.median(value.total_seconds() for value in values))


class Metric(NamedTuple):
    name: str
    figure: str
    detail: str = ""

    @property
    def value(self) -> str:
        return self.figure + self.detail


class Code(NamedTuple):
    text: str


@dataclass(frozen=True)
class Note:
    parts: tuple[str | Code, ...]

    @property
    def plain(self) -> str:
        return "".join(part.text if isinstance(part, Code) else part for part in self.parts)

    @property
    def markdown(self) -> str:
        return "".join(f"`{part.text}`" if isinstance(part, Code) else part for part in self.parts)


@dataclass(frozen=True)
class MetricsTable:
    heading: str
    production: bool
    metrics: tuple[Metric, ...]
    notes: tuple[Note, ...] = ()
    # why not production: "not a production env", "pre-releases only" or "no release recorded"
    label: str = "production"


@dataclass(frozen=True)
class Report:
    period: Period
    fix_window: timedelta
    final_on: datetime
    early: bool
    tables: tuple[MetricsTable, ...] = ()
    per_env: Mapping[Pair, EnvDeploys] = field(default_factory=dict)
    by_source: Mapping[str, int] = field(default_factory=dict)
    notes: tuple[Note, ...] = ()

    @property
    def figures(self) -> str:
        if self.early:
            return f"Early figures (can change until {self.final_on:%Y-%m-%d})"
        return "Final figures"

    @property
    def fix_window_rule(self) -> str:
        return (
            "A fix counts against its release only when deployed within "
            f"{self.fix_window.days} days of it."
        )

    @property
    def several_units(self) -> bool:
        return len({pair.unit for pair in self.per_env}) > 1


def _rate(part: int, whole: int) -> tuple[str, str]:
    return (f"{part / whole:.0%}", f" ({part} of {whole})") if whole else ("n/a", "")


def _plural(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def _over(values: list[timedelta], one: str, many: str) -> tuple[str, str]:
    if not values:
        return "n/a", ""
    return _duration(_median(values)), f" over {_plural(len(values), one, many)}"


def _metrics(metrics: DoraMetrics) -> tuple[Metric, ...]:
    recovered = [f.recovered_at - f.deploy.time for f in metrics.failures if f.recovered_at]
    deploys = "deploy" if metrics.deploys == 1 else "deploys"
    values = [
        ("Deployment frequency", (str(metrics.deploys), f" {deploys}")),
        ("Lead time for changes (median)", _over(list(metrics.lead_times), "change", "changes")),
        ("Change fail rate", _rate(len(metrics.failures), metrics.deploys)),
        (
            "Failed deployment recovery time (median)",
            _over(recovered, "recovered release", "recovered releases"),
        ),
        ("Rework rate", _rate(metrics.rework, metrics.deploys)),
    ]
    return tuple(Metric(name, *value) for name, value in values)


def _note(*parts: str | Code) -> Note:
    return Note(parts)


_FAILURE_RATES = "change fail and rework rates"


def _fixes_unknown(*deploys: str | Code, rates: str) -> Note:
    return _note("Fixes unknown: ", *deploys, f", so the {rates} may be too low.")


def _absent_release_note(absent: AbsentReleases, where: str, effect: str) -> list[Note]:
    named_by = [
        _plural(count, one, many)
        for count, one, many in (
            (absent.fixes, "fix", "fixes"),
            (absent.checks, "check", "checks"),
        )
        if count
    ]
    if not named_by:
        return []
    named = " and ".join(named_by)
    return [_note(f"Release with no stored deploy: named by {named}{where}, so {effect}.")]


def _missing_data_notes(metrics: DoraMetrics, *, production: bool) -> list[Note]:
    notes = []
    if metrics.deploys_without_lead_time:
        deploys = _plural(metrics.deploys_without_lead_time, "deploy", "deploys")
        notes.append(
            _note(f"Left out of lead time: {deploys} with ", Code("lead_time_source: none"), ".")
        )
        # a non-production table counts no fixes
        if production:
            notes.append(
                _fixes_unknown(
                    f"{deploys} with ", Code("lead_time_source: none"), rates=_FAILURE_RATES
                )
            )
    if metrics.changes_without_time:
        changes = _plural(metrics.changes_without_time, "change", "changes")
        notes.append(_note(f"Left out of lead time: {changes} with no first-commit time."))
    if metrics.unlinked_changes:
        counted = len(metrics.lead_times) + metrics.changes_without_time + metrics.unlinked_changes
        notes.append(
            _note(
                f"Left out of lead time: {metrics.unlinked_changes} of "
                f"{_plural(counted, 'change', 'changes')} not linked to a pull request."
            )
        )
    if metrics.dirty_deploys:
        deploys = _plural(metrics.dirty_deploys, "dirty deploy", "dirty deploys")
        notes.append(
            _note(f"Left out of lead time: {deploys}, from a tree with uncommitted changes.")
        )
        if production:
            notes.append(_fixes_unknown(deploys, rates=_FAILURE_RATES))
    if metrics.later_unknown_fixes:
        deploys = _plural(metrics.later_unknown_fixes, "deploy", "deploys")
        notes.append(_fixes_unknown(f"{deploys} after the month", rates="change fail rate"))
    notes += _absent_release_note(
        metrics.absent_releases,
        "",
        "the change fail rate, recovery time and rework rate may be wrong",
    )
    notes += _absent_release_note(
        metrics.later_absent_releases,
        " after the month",
        "the change fail rate and recovery time may be wrong if the release deployed in the month",
    )
    if metrics.unreadable_versions:
        listed = ", ".join(metrics.unreadable_versions)
        notes.append(
            _note(f"Left out of the rollback rule: {listed}, which zerv cannot render as SemVer.")
        )
    return notes


def _outcome_notes(metrics: DoraMetrics) -> list[Note]:
    notes = []
    if unrecovered := [f.deploy for f in metrics.failures if f.recovered_at is None]:
        versions = ", ".join(str(d.version) for d in unrecovered)
        notes.append(_note(f"Not recovered yet: {versions}."))
    if metrics.late_regressions:
        listed = "; ".join(_late_regression(late) for late in metrics.late_regressions)
        notes.append(_note(f"Late regressions, in neither change fail rate nor rework: {listed}."))
    return notes


def _late_regression(late: LateRegression) -> str:
    prs = [f"#{change.pr}" for change in late.fix.changes if change.pr is not None]
    fix = ", ".join(prs) or late.fix.sha[:12] or "an unknown commit"
    # rounded up, so a late gap never reads as inside the window
    days = -(-(late.fix.time - late.release.time) // timedelta(days=1))
    return f"{late.release.version} fixed by {fix}, {_plural(days, 'day', 'days')} after its deploy"


# capture marks a release production only in a production env, so its latest release says which
def _non_production_label(events: Iterable[DeployEvent], pair: Pair, period: Period) -> str:
    releases = [
        event
        for event in events
        if event.kind == "deployed"
        and pair_of(event) == pair
        and event.time < period.end
        and not is_pre_release(event.version)
    ]
    if not releases:
        return "no release recorded"
    if not max(releases, key=lambda event: event.time).production:
        return "not a production env"
    return "pre-releases only"


def _untabled_notes(
    events: list[DeployEvent],
    tabled: Collection[Pair],
    period: Period,
    fix_window: timedelta,
    versions: _Versions,
) -> tuple[Note, ...]:
    span = (period.start, period.end + fix_window)
    named: dict[Pair, AbsentReleases] = {}
    for pair in sorted({pair_of(event) for event in events} - set(tabled)):
        held = [event for event in events if pair_of(event) == pair]
        released = [event for event in held if event.production]
        by_fixes = _History(released, fix_window, versions, count_fixes=True)
        by_checks = _History(held, fix_window, versions, count_fixes=False)
        absent = AbsentReleases(
            fixes=by_fixes.absent_releases(*span).fixes,
            checks=by_checks.absent_releases(*span).checks,
        )
        if any(absent):
            named[pair] = absent
    total = AbsentReleases(
        fixes=sum(absent.fixes for absent in named.values()),
        checks=sum(absent.checks for absent in named.values()),
    )
    pairs = ", ".join(f"{pair.unit} / {pair.env}" for pair in named)
    effect = "the report may be missing a deploy of the month there"
    return tuple(_absent_release_note(total, f" in {pairs}", effect))


def _skeleton(
    period: Period, now: datetime, fix_window: timedelta, notes: tuple[Note, ...]
) -> Report:
    final_on = period.end + fix_window
    return Report(
        period=period,
        fix_window=fix_window,
        final_on=final_on,
        early=now < final_on,
        notes=notes,
    )


def build_report(
    events: Iterable[DeployEvent],
    period: Period,
    fix_window: timedelta,
    now: datetime,
) -> Report:
    versions = _Versions()
    events = [versions.normalize(event) for event in events]
    per_env = deploys_per_env(events, period)
    notes = _untabled_notes(events, per_env, period, fix_window, versions)
    report = _skeleton(period, now, fix_window, notes)
    if not per_env:
        return report

    def pair_table(pair: Pair, *, production: bool) -> MetricsTable:
        held = [event for event in events if pair_of(event) == pair]
        metrics = dora_metrics(held, period, fix_window, production=production, versions=versions)
        heading = f"{pair.unit} / {pair.env}"
        label = "production" if production else _non_production_label(events, pair, period)
        missing = _missing_data_notes(metrics, production=production)
        notes = (*missing, *_outcome_notes(metrics))
        return MetricsTable(heading, production, _metrics(metrics), notes, label)

    released = {
        pair_of(event)
        for event in events
        if event.kind == "deployed" and event.production and period.holds(event.time)
    }
    production = [pair for pair in per_env if pair in released]
    tables: list[MetricsTable] = []
    if len(production) > 1:
        held = [event for event in events if pair_of(event) in production]
        total = dora_metrics(held, period, fix_window, versions=versions)
        # the outcome notes name versions with no unit, so only the pair tables hold them
        missing = tuple(_missing_data_notes(total, production=True))
        tables.append(MetricsTable("Repo total", True, _metrics(total), missing))
    tables += [pair_table(pair, production=True) for pair in production]
    tables += [pair_table(pair, production=False) for pair in per_env if pair not in released]
    return Report(
        period=period,
        fix_window=fix_window,
        final_on=report.final_on,
        early=report.early,
        tables=tuple(tables),
        per_env=per_env,
        by_source=deploys_by_source(events, period),
        notes=notes,
    )


def _markdown_table(table: MetricsTable) -> list[str]:
    return [
        f"### {table.heading} ({table.label})",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        *(f"| {metric.name} | {metric.value} |" for metric in table.metrics),
        "",
        *(f"- {note.markdown}" for note in table.notes),
        *[""] * bool(table.notes),
    ]


def _markdown_per_env(report: Report) -> list[str]:
    if not report.several_units:
        return [
            "| Env | From default branch | From PRs |",
            "| --- | --- | --- |",
            *(
                f"| {p.env} | {row.from_default_branch} | {row.from_prs} |"
                for p, row in report.per_env.items()
            ),
        ]
    return [
        "| Deploy unit | Env | From default branch | From PRs |",
        "| --- | --- | --- | --- |",
        *(
            f"| {p.unit} | {p.env} | {row.from_default_branch} | {row.from_prs} |"
            for p, row in report.per_env.items()
        ),
    ]


def markdown_report(report: Report) -> str:
    lines = [f"## Deploy report for {report.period.label}: {report.figures}", ""]
    notes = [f"- {note.markdown}" for note in report.notes]
    if not report.per_env:
        return "\n".join([*lines, "No deploys in this month.", *[""] * bool(notes), *notes]) + "\n"
    lines += [report.fix_window_rule, "", *notes, *[""] * bool(notes)]
    for table in report.tables:
        if table.production:
            lines += _markdown_table(table)
    if others := [table for table in report.tables if not table.production]:
        lines += [
            f"<details><summary>Non-production envs ({len(others)})</summary>",
            "",
        ]
        for table in others:
            lines += _markdown_table(table)
        lines += ["</details>", ""]
    lines += ["### Deploy breakdown", "", *_markdown_per_env(report), ""]
    lines += ["| Source | Deploys |", "| --- | --- |"]
    lines += [f"| {source} | {count} |" for source, count in report.by_source.items()]
    return "\n".join(lines) + "\n"


def render_report(
    events: Iterable[DeployEvent],
    period: Period,
    fix_window: timedelta,
    now: datetime,
) -> str:
    return markdown_report(build_report(events, period, fix_window, now))
