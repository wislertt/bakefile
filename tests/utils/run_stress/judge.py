from dataclasses import dataclass
from typing import Any

from tests.utils.run_stress.plan import Plan

ERRORS = {"timeout": "TimeoutExpired", "exception": "HandlerError"}


@dataclass(frozen=True)
class Outcome:
    code: int | None
    # what the program wrote once the call was back; none when a signal ended the program first
    report: dict[str, Any] | None
    hangs: str
    left: list[str]
    stopped_at: float
    wrote_at: float | None
    ended_itself: bool
    is_terminal_changed: bool
    payload: bytes
    out: bytes
    terminal: bytes


def faults(plan: Plan, outcome: Outcome) -> list[str]:
    if outcome.hangs:
        return [f"HANGS: {outcome.hangs}"]
    found = [*_left(plan, outcome), *_code(plan, outcome)]
    # a command that ended by itself may leave the terminal as it likes
    if outcome.is_terminal_changed and not (plan.kind == "raw" and outcome.ended_itself):
        found.append("TERMINAL not put back")
    if outcome.report is None:
        return found if plan.cause == "sigterm" else [*found, "NO REPORT"]
    return [*found, *_result(plan, outcome.report), *_output(plan, outcome, outcome.report)]


def _left(plan: Plan, outcome: Outcome) -> list[str]:
    # " job " marks a nested bake: only the innermost commands are excused
    has_bake = any(" job " in line for line in outcome.left)
    if not has_bake and len(outcome.left) <= plan.excused_commands:
        return []
    is_over = outcome.ended_itself or (outcome.report or {}).get("out") == "ok"
    # a helper stays when its command ended by itself
    if plan.kind == "helper" and is_over:
        return []
    return [f"LEFT RUNNING: {outcome.left}"]


def _code(plan: Plan, outcome: Outcome) -> list[str]:
    right = {0}
    if plan.cause == "sigterm":
        right = {143 if plan.in_bake else -15}
        report = outcome.report
        if report and report["out"] == "ok" and report["at"] <= outcome.stopped_at:
            # the call was back by then
            right |= {0, -15}
    return [] if outcome.code in right else [f"EXIT CODE {outcome.code}, not {right}"]


def _is_right_error(plan: Plan, report: dict[str, Any]) -> bool:
    if plan.cause in ERRORS:
        return ERRORS[plan.cause] in report["bases"]
    # a step and a batch end the task with the code instead
    is_exit = plan.way in ("step", "batch") and report["code"] in (130, 143)
    return "KeyboardInterrupt" in report["bases"] or is_exit


def _result(plan: Plan, report: dict[str, Any]) -> list[str]:
    found = []
    is_early_or_late = plan.moment != "mid" and report["out"] in ("ok", "cut")
    if not is_early_or_late and not _is_right_error(plan, report):
        told = {name: report[name] for name in ("out", "bases", "code", "text")}
        found.append(f"WRONG RESULT: {told}")
    if plan.cause.endswith("ctrl-c") and not report["seen"]:
        found.append("CTRL-C LOST")
    if report["rung"] and "HandlerError" not in report["seen"]:
        found.append("EXCEPTION LOST")
    if report["changed_handlers"]:
        found.append(f"HANDLERS not put back: {report['changed_handlers']}")
    if not report.get("next_run_works", True):
        found.append("NEXT RUN broken")
    return found


def _output(plan: Plan, outcome: Outcome, report: dict[str, Any]) -> list[str]:
    found = []
    if not all(report["batch"]):
        found.append("OUTPUT LOST in a batch's result")
    if plan.quiet and outcome.out:
        found.append(f"STDOUT TOUCHED by a quiet call: {outcome.out[:60]!r}")
    if plan.only_floods:
        return found
    if report["out"] == "ok" and outcome.ended_itself:
        return [*found, *_whole_output(plan, outcome, report)]
    is_kept_by_nest = plan.nest == "captured"
    if plan.capture and "TimeoutExpired" in report["bases"] and not is_kept_by_nest:
        wrote_long_before = outcome.wrote_at and outcome.wrote_at < outcome.stopped_at - 0.3
        if wrote_long_before and not report["kept"]:
            found.append("OUTPUT LOST: the error holds less than the command wrote")
    return found


def _whole_output(plan: Plan, outcome: Outcome, report: dict[str, Any]) -> list[str]:
    if plan.capture and "kept" in report:
        # a nested capture shows none of its command's stderr
        is_whole = report["kept"] and (report["kept_error"] or plan.nest == "captured")
        return [] if is_whole else ["OUTPUT LOST: the result holds less than the command wrote"]
    if not plan.live:
        return []
    if plan.pipes:
        return [] if outcome.out == outcome.payload else ["OUTPUT LOST or changed on stdout"]
    # a full terminal may show a line break as \r\r\n
    shown = outcome.terminal.replace(b"\r", b"").replace(b"^C", b"").replace(b"E:a\n", b"")
    return [] if outcome.payload in shown else ["OUTPUT LOST on the terminal"]
