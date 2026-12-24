import io
import re
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from bake.ui import console
from bakelib.spaces.deploy_events.event import DeployEvent
from bakelib.spaces.deploy_events.report import Note, build_report
from bakelib.spaces.deploy_events.terminal import print_pruned, print_report
from tests.unit.bakelib.spaces.deploy_events.test_report import (
    DECEMBER,
    NOW,
    WINDOW,
    _deployed,
    _event,
    _two_units,
)


def test_the_report_prints_as_plain_text_when_piped(capsys: pytest.CaptureFixture[str]) -> None:
    print_report(build_report(_two_units(), DECEMBER, WINDOW, NOW))

    assert capsys.readouterr().out == (
        "= Deploy report 2026-12: Early figures (can change until 2027-01-15) =\n"
        "A fix counts against its release only when deployed within 14 days of it.\n"
        "\n"
        "Repo total  production\n"
        "  Deployment frequency                      4 deploys\n"
        "  Lead time for changes (median)            1d over 4 changes\n"
        "  Change fail rate                          25% (1 of 4)\n"
        "  Failed deployment recovery time (median)  1d over 1 recovered release\n"
        "  Rework rate                               25% (1 of 4)\n"
        "\n"
        "api / prod  production\n"
        "  Deployment frequency                      2 deploys\n"
        "  Lead time for changes (median)            1d over 2 changes\n"
        "  Change fail rate                          50% (1 of 2)\n"
        "  Failed deployment recovery time (median)  1d over 1 recovered release\n"
        "  Rework rate                               50% (1 of 2)\n"
        "\n"
        "web / prod  production\n"
        "  Deployment frequency                      2 deploys\n"
        "  Lead time for changes (median)            1d over 2 changes\n"
        "  Change fail rate                          0% (0 of 2)\n"
        "  Failed deployment recovery time (median)  n/a\n"
        "  Rework rate                               0% (0 of 2)\n"
        "\n"
        "api / staging  not a production env\n"
        "  Deployment frequency                      2 deploys\n"
        "  Lead time for changes (median)            n/a\n"
        "  Change fail rate                          50% (1 of 2)\n"
        "  Failed deployment recovery time (median)  1d over 1 recovered release\n"
        "  Rework rate                               50% (1 of 2)\n"
        "\n"
        "-------------------------- Deploy breakdown --------------------------\n"
        "  Deploy unit    Env        From default branch    From PRs\n"
        "  api            prod                         2           1\n"
        "  api            staging                      1           1\n"
        "  web            prod                         2           0\n"
        "  By source  github-actions 7\n"
        "======================================================================\n"
    )


def test_the_report_lists_notes_and_only_the_sources_seen(
    capsys: pytest.CaptureFixture[str],
) -> None:
    events = [
        _deployed("1.0.0", 2),
        _event("check-failed", "1.0.0", 2),
        _deployed("1.0.1", 4, lead_time_source="none", source="local"),
    ]

    print_report(build_report(events, DECEMBER, WINDOW, datetime(2027, 3, 1, tzinfo=UTC)))

    out = capsys.readouterr().out
    assert out.startswith(
        "================ Deploy report 2026-12: Final figures ================\n"
    )
    assert "  - Left out of lead time: 1 deploy with lead_time_source: none.\n" in out
    assert "  - Fixes unknown: 1 deploy with lead_time_source: none" in out
    assert (
        "  Env     From default branch    From PRs\n  pypi                      2           0\n"
        in out
    )
    assert "  By source  github-actions 1 · local 1\n" in out


def test_the_repo_total_lists_its_missing_data_notes(capsys: pytest.CaptureFixture[str]) -> None:
    events = [
        *_two_units(),
        _deployed("1.2.5", 6, run_id="5", unit="web", env="prod", dirty=True),
        _event("check-failed", "1.0.0", 6, run_id="6", unit="api", env="prod"),
    ]

    print_report(build_report(events, DECEMBER, WINDOW, NOW))

    total = capsys.readouterr().out.split("Repo total", 1)[1].split("\n\n", 1)[0]
    # joined again, as a long note wraps
    assert " ".join(total.split("  - ", 1)[1].split()) == (
        "Left out of lead time: 1 dirty deploy, from a tree with uncommitted changes. "
        "- Fixes unknown: 1 dirty deploy, so the change fail and rework rates may be too low. "
        "- Release with no deploy stored under its exact version: named by 1 check, "
        "so the change fail rate, recovery time and rework rate may be wrong."
    )


def test_a_month_without_deploys_says_so(capsys: pytest.CaptureFixture[str]) -> None:
    print_report(build_report([], DECEMBER, WINDOW, NOW))

    assert capsys.readouterr().out.splitlines()[1:] == ["No deploys in this month.", "=" * 70]


@pytest.mark.parametrize("deployed", [[], [_deployed("1.0.0", 2)]])
def test_absent_releases_outside_the_tables_are_noted(
    capsys: pytest.CaptureFixture[str], deployed: list[DeployEvent]
) -> None:
    events = [*deployed, _event("check-failed", "1.0.0", 4, env="prod")]

    print_report(build_report(events, DECEMBER, WINDOW, NOW))

    # joined again, as a long note wraps
    assert (
        "- Release with no deploy stored under its exact version: named by 1 check "
        "in default / prod, so the report may be missing a deploy of the month there."
    ) in " ".join(capsys.readouterr().out.split())


def _terminal(monkeypatch: pytest.MonkeyPatch, *, no_color: bool) -> io.StringIO:
    buf = io.StringIO()
    tty = console.Console(
        file=buf,
        force_terminal=True,
        color_system=None if no_color else "standard",
        no_color=no_color,
        width=100,
        legacy_windows=False,
    )
    monkeypatch.setattr(console, "out", tty)
    return buf


def test_the_report_is_coloured_on_a_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    buf = _terminal(monkeypatch, no_color=False)

    print_report(build_report(_two_units(), DECEMBER, WINDOW, NOW))

    out = buf.getvalue()
    assert "\x1b[33mEarly figures\x1b[0m\x1b[2m (can change until 2027-01-15)\x1b[0m" in out
    assert "\x1b[1m25%\x1b[0m\x1b[2m (1 of 4)\x1b[0m" in out
    assert "\x1b[1mapi / prod\x1b[0m\x1b[2m  production\x1b[0m" in out
    assert not re.search(r"\x1b\[[\d;]*3[456]m", out)


@pytest.mark.parametrize(
    ("events", "label"),
    [
        ([_deployed("1.0.0", 2, env="staging", production=False)], "not a production env"),
        (
            [_deployed("1.0.0", 2, month=11), _deployed("1.1.0-rc.1", 2, production=False)],
            "pre-releases only",
        ),
        ([_deployed("1.1.0-rc.1", 2, production=False)], "no release recorded"),
    ],
)
def test_each_non_production_label_is_dim_on_a_terminal(
    monkeypatch: pytest.MonkeyPatch, events: list[DeployEvent], label: str
) -> None:
    buf = _terminal(monkeypatch, no_color=False)

    print_report(build_report(events, DECEMBER, WINDOW, NOW))

    env = events[-1].env
    assert f"\x1b[1mdefault / {env}\x1b[0m\x1b[2m  {label}\x1b[0m" in buf.getvalue()


def test_the_report_has_no_colour_under_no_color_on_a_terminal(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    piped = console.out
    buf = _terminal(monkeypatch, no_color=True)

    print_report(build_report(_two_units(), DECEMBER, WINDOW, NOW))
    # not monkeypatch.undo(): it would also undo isolate_github_actions, colouring console.out in CI
    monkeypatch.setattr(console, "out", piped)
    print_report(build_report(_two_units(), DECEMBER, WINDOW, NOW))

    assert "\x1b" not in buf.getvalue()
    assert buf.getvalue() == capsys.readouterr().out


@pytest.mark.parametrize(
    ("commit", "done", "head"),
    [
        (None, False, "Would delete 2 files under deploys/:"),
        ("c" * 40, True, "Deleted 2 files under deploys/ in cccccccccccc:"),
        (None, True, "Nothing to delete: the branch no longer held these files."),
    ],
)
def test_the_pruned_list_names_each_path_with_why(
    capsys: pytest.CaptureFixture[str], commit: str | None, done: bool, head: str
) -> None:
    doomed = {"deploys/default/pypi/old.json": "older than 2026-07-06", "deploys/x": "misplaced"}

    print_pruned("bake-data", doomed, commit, done=done)

    assert capsys.readouterr().out.splitlines()[1:] == [
        head,
        "  deploys/default/pypi/old.json  older than 2026-07-06",
        "  deploys/x                      misplaced",
        "=" * 70,
    ]


def test_a_pruned_name_prints_its_control_characters_as_visible_escapes(
    capsys: pytest.CaptureFixture[str],
) -> None:
    doomed = {"deploys/x\x1b[2J\n::error::y.json": "misplaced"}

    print_pruned("bake-data", doomed, None, done=False)

    assert capsys.readouterr().out.splitlines()[1:] == [
        "Would delete 1 file under deploys/:",
        "  deploys/x\\x1b[2J\\n::error::y.json  misplaced",
        "=" * 70,
    ]


def test_a_long_note_wraps_under_its_first_word(capsys: pytest.CaptureFixture[str]) -> None:
    report = build_report(_two_units(), DECEMBER, WINDOW, NOW)
    long = "Late regressions, in neither change fail rate nor rework: 1.0.0 fixed by #12, 20 days."
    table = replace(report.tables[0], notes=(Note((long,)),))

    print_report(replace(report, tables=(table,)))

    assert (
        "  - Late regressions, in neither change fail rate nor rework: 1.0.0 fixed by\n"
        "    #12, 20 days.\n"
    ) in capsys.readouterr().out
