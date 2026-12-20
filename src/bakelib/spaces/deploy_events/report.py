import re
import statistics
import subprocess
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import NamedTuple

from bake import Context
from bakelib.spaces.base._versioning import _semver_normalize
from bakelib.spaces.github_actions.ci_context import is_github_pull_request

from .changes import STORAGE_FOLDER, Git, fetch_storage_tip
from .event import NO_LEAD_TIME, DeployEvent

_MONTH = re.compile(r"(\d{4})-(0[1-9]|1[0-2])", re.ASCII)
_SEMVER = re.compile(r"(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?", re.ASCII)


class DeployKey(NamedTuple):
    env: str
    version: str | None
    run_id: str


@dataclass(frozen=True)
class StoredEvents:
    tip: str | None
    events: Mapping[str, DeployEvent]
    warnings: tuple[str, ...] = ()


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


@dataclass(frozen=True)
class EnvDeploys:
    from_main: int = 0
    from_prs: int = 0


def read_events(ctx: Context, branch: str) -> StoredEvents:
    git = Git(ctx)
    tip = fetch_storage_tip(git, branch)
    if tip is None:
        return StoredEvents(tip=None, events={})
    listed = git.out("ls-tree", "-r", "-z", "--name-only", tip, "--", f"{STORAGE_FOLDER}/")
    events: dict[str, DeployEvent] = {}
    warnings: list[str] = []
    for path in filter(None, listed.split("\0")):
        try:
            events[path] = DeployEvent.from_json(git.out("cat-file", "blob", f"{tip}:{path}"))
        except (ValueError, subprocess.CalledProcessError) as exc:
            warnings.append(f"skipped the unreadable deploy event {path}: {exc}")
            continue
        if deploy_key(events[path]) is None:
            warnings.append(
                f"the event {path} has no run_id, so it is counted on its own"
                " and matched to no other event"
            )
    return StoredEvents(tip=tip, events=events, warnings=tuple(warnings))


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
    return DeployKey(event.env, event.version, event.run_id)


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


def _check_times(events: Iterable[DeployEvent]) -> dict[tuple[DeployKey, str], list[datetime]]:
    times: dict[tuple[DeployKey, str], list[datetime]] = defaultdict(list)
    for event in events:
        if event.kind != "deployed" and (key := deploy_key(event)) is not None:
            times[(key, event.kind)].append(event.time)
    return times


class _Precedence(NamedTuple):
    core: tuple[int, int, int]
    released: bool
    pre_release: tuple[tuple[int, int, str], ...]


# SemVer 2.0.0 section 11; build metadata is matched but ignored.
def _semver_precedence(version: str) -> _Precedence | None:
    matched = _SEMVER.fullmatch(version)
    if matched is None:
        return None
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
        self._seen: dict[str, _Precedence | None] = {}

    def precedence(self, version: str) -> _Precedence | None:
        # pre-3.15-lazy
        import zerv

        if version not in self._seen:
            try:
                self._seen[version] = _semver_precedence(_semver_normalize(version))
            except zerv.ZervError:
                self._seen[version] = None
        return self._seen[version]

    def unreadable(self) -> tuple[str, ...]:
        return tuple(version for version, seen in self._seen.items() if seen is None)

    def is_rollback(self, previous: DeployEvent, deploy: DeployEvent) -> bool:
        if previous.version is None or deploy.version is None:
            return False
        prior, current = self.precedence(previous.version), self.precedence(deploy.version)
        return current is not None and prior is not None and current < prior


class _History:
    def __init__(self, events: Iterable[DeployEvent], fix_window: timedelta) -> None:
        production = [event for event in events if event.production]
        self.deploys = first_deploys(production)
        self.checks = _check_times(production)
        self.fix_window = fix_window
        self.versions = _Versions()

    def _checked(self, deploy: DeployEvent, kind: str, before: datetime | None = None) -> bool:
        key = deploy_key(deploy)
        times = self.checks.get((key, kind), []) if key is not None else []
        return any(deploy.time <= time and (before is None or time < before) for time in times)

    def _later(self, deploy: DeployEvent) -> list[DeployEvent]:
        return [d for d in self.deploys if d.env == deploy.env and d.time > deploy.time]

    def check_failed(self, deploy: DeployEvent) -> bool:
        return self._checked(deploy, "check-failed")

    def _first_of_version(self, deploy: DeployEvent) -> bool:
        same = (d for d in self.deploys if d.env == deploy.env and d.version == deploy.version)
        return deploy.version is not None and next(same) is deploy

    def failure(self, deploy: DeployEvent) -> Failure | None:
        later = self._later(deploy)
        tag = f"v{deploy.version}"
        first = self._first_of_version(deploy)
        fixes = [
            d for d in later if first and tag in d.fixes and d.time - deploy.time <= self.fix_window
        ]
        check_failed = self.check_failed(deploy)
        if not check_failed and not fixes:
            return None
        passed = next((d for d in later if self._checked(d, "check-passed")), None)
        if passed is None and check_failed:
            return Failure(deploy, recovered_at=None)
        ends = [d.time for d in (*fixes, passed) if d is not None]
        return Failure(deploy, recovered_at=max(ends))

    def late_regressions(self, deploy: DeployEvent) -> list[LateRegression]:
        late = []
        for tag in dict.fromkeys(deploy.fixes):
            release = next(
                (d for d in self.deploys if d.env == deploy.env and f"v{d.version}" == tag), None
            )
            if release is not None and deploy.time - release.time > self.fix_window:
                late.append(LateRegression(release, deploy))
        return late

    def is_rework(self, deploy: DeployEvent, late: list[LateRegression]) -> bool:
        if len(set(deploy.fixes)) > len(late):
            return True
        earlier = [d for d in self.deploys if d.env == deploy.env and d.time < deploy.time]
        if not earlier:
            return False
        previous = earlier[-1]
        return self._checked(
            previous, "check-failed", before=deploy.time
        ) or self.versions.is_rollback(previous, deploy)


def dora_metrics(
    events: Iterable[DeployEvent], period: Period, fix_window: timedelta
) -> DoraMetrics:
    history = _History(events, fix_window)
    deploys = [deploy for deploy in history.deploys if period.holds(deploy.time)]
    lead_times: list[timedelta] = []
    without_lead_time = without_time = 0
    for deploy in deploys:
        if deploy.lead_time_source == NO_LEAD_TIME:
            without_lead_time += 1
            continue
        for change in deploy.changes:
            if change.first_commit_time is None:
                without_time += 1
            else:
                lead_times.append(deploy.time - change.first_commit_time)
    failures = tuple(f for deploy in deploys if (f := history.failure(deploy)) is not None)
    lates = [history.late_regressions(deploy) for deploy in deploys]
    rework = sum(history.is_rework(d, late) for d, late in zip(deploys, lates, strict=True))
    return DoraMetrics(
        deploys=len(deploys),
        lead_times=tuple(lead_times),
        deploys_without_lead_time=without_lead_time,
        changes_without_time=without_time,
        failures=failures,
        rework=rework,
        late_regressions=tuple(item for late in lates for item in late),
        unreadable_versions=history.versions.unreadable(),
    )


def _from_pull_request(event: DeployEvent) -> bool:
    if event.from_pull_request is not None:
        return event.from_pull_request
    # an event recorded before from_pull_request existed came from GitHub Actions
    return is_github_pull_request(event.event_name)


def deploys_per_env(events: Iterable[DeployEvent], period: Period) -> dict[str, EnvDeploys]:
    table: dict[str, EnvDeploys] = {}
    for deploy in first_deploys(events):
        if not period.holds(deploy.time):
            continue
        row = table.get(deploy.env, EnvDeploys())
        if _from_pull_request(deploy):
            row = EnvDeploys(row.from_main, row.from_prs + 1)
        else:
            row = EnvDeploys(row.from_main + 1, row.from_prs)
        table[deploy.env] = row
    return dict(sorted(table.items()))


def old_event_paths(events: Mapping[str, DeployEvent], cutoff: datetime) -> set[str]:
    return {path for path, event in events.items() if event.time < cutoff}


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


def _rate(part: int, whole: int) -> str:
    return f"{part / whole:.0%} ({part} of {whole})" if whole else "n/a"


def _plural(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def _metric_rows(metrics: DoraMetrics) -> list[tuple[str, str]]:
    lead_time = (
        f"{_duration(_median(metrics.lead_times))} over "
        f"{_plural(len(metrics.lead_times), 'change', 'changes')}"
        if metrics.lead_times
        else "n/a"
    )
    recovered = [f.recovered_at - f.deploy.time for f in metrics.failures if f.recovered_at]
    recovery = (
        f"{_duration(_median(recovered))} over "
        f"{_plural(len(recovered), 'recovered release', 'recovered releases')}"
        if recovered
        else "n/a"
    )
    return [
        ("Deployment frequency", _plural(metrics.deploys, "deploy", "deploys")),
        ("Lead time for changes (median)", lead_time),
        ("Change fail rate", _rate(len(metrics.failures), metrics.deploys)),
        ("Failed deployment recovery time (median)", recovery),
        ("Rework rate", _rate(metrics.rework, metrics.deploys)),
    ]


def _notes(metrics: DoraMetrics, fix_window: timedelta) -> list[str]:
    notes = []
    if metrics.deploys_without_lead_time:
        deploys = _plural(metrics.deploys_without_lead_time, "deploy", "deploys")
        notes.append(f"Left out of lead time: {deploys} with `lead_time_source: none`.")
    if metrics.changes_without_time:
        changes = _plural(metrics.changes_without_time, "change", "changes")
        notes.append(f"Left out of lead time: {changes} with no first-commit time.")
    if unrecovered := [f.deploy for f in metrics.failures if f.recovered_at is None]:
        notes.append(
            f"Not recovered yet: {', '.join(f'{d.env} {d.version}' for d in unrecovered)}."
        )
    if metrics.late_regressions:
        listed = "; ".join(_late_regression(late) for late in metrics.late_regressions)
        notes.append(f"Late regressions, in neither change fail rate nor rework: {listed}.")
    if metrics.unreadable_versions:
        listed = ", ".join(metrics.unreadable_versions)
        notes.append(
            f"Left out of the rollback rule: {listed}, which zerv cannot render as SemVer."
        )
    notes.append(
        f"A fix counts against its release only when deployed within {fix_window.days} days of it."
    )
    return notes


def _late_regression(late: LateRegression) -> str:
    prs = [f"#{change.pr}" for change in late.fix.changes if change.pr is not None]
    fix = ", ".join(prs) or late.fix.sha[:12] or "an unknown commit"
    # rounded up, so a late gap never reads as inside the window
    days = -(-(late.fix.time - late.release.time) // timedelta(days=1))
    return (
        f"{late.release.env} {late.release.version} fixed by {fix}, "
        f"{_plural(days, 'day', 'days')} after its deploy"
    )


def figures(period: Period, now: datetime, fix_window: timedelta) -> str:
    return "Early figures" if now - period.end < fix_window else "Final figures"


def render_report(
    events: Iterable[DeployEvent], period: Period, fix_window: timedelta, now: datetime
) -> str:
    events = list(events)
    metrics = dora_metrics(events, period, fix_window)
    lines = [
        f"## Deploy report for {period.label}: {figures(period, now, fix_window)}",
        "",
        "### DORA metrics, production deploys",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        *(f"| {name} | {value} |" for name, value in _metric_rows(metrics)),
        "",
        *(f"- {note}" for note in _notes(metrics, fix_window)),
        "",
        "### Successful deploys per Env",
        "",
    ]
    table = deploys_per_env(events, period)
    if table:
        lines += [
            "| Env | From `main` | From PRs |",
            "| --- | --- | --- |",
            *(f"| {env} | {row.from_main} | {row.from_prs} |" for env, row in table.items()),
        ]
    else:
        lines.append("No deploys in this month.")
    return "\n".join(lines) + "\n"
