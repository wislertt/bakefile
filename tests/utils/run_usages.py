import subprocess
from itertools import combinations
from typing import Any, NamedTuple

DISPLAY = "tests/integration/fixtures/bake/test_run_display.py::"
USE = "tests/integration/fixtures/bake/test_run_options.py::"
RESULT = "tests/integration/fixtures/bake/test_run_result.py::"
BATCH = "tests/unit/bake/ui/run/test_batch.py::"
CAPTURE = "tests/unit/bake/ui/run/test_captures.py::"
ERROR = "tests/unit/bake/ui/run/test_errors.py::"
OPTION = "tests/unit/bake/ui/run/test_options.py::"
ONE = "tests/unit/bake/ui/run/test_run.py::"
STEP = "tests/unit/bake/ui/run/test_step.py::"
FOLD = "tests/unit/bake/steps/test_fold.py::"
CONTEXTS = "tests/unit/bake/steps/test_stepped_contexts.py::"
STEPPED = "tests/unit/bake/steps/test_own_stepped_command.py::"

REFUSED_WITH_INTERACTIVE = OPTION + "test_interactive"
REFUSED = OPTION + "test_the_other_pairs"
PREVIEW = USE + "test_a_preview_prints_the_command_and_runs_nothing"
WITHOUT_ECHO = DISPLAY + "test_without_echo_only_a_failure_that_raises_is_said"
UNCHECKED = DISPLAY + "test_an_unchecked_failure_shows_no_hidden_output"
TWO_LINES = DISPLAY + "test_they_stand_around_the_output"
A_FOLD = DISPLAY + "test_a_failure_shows_all_the_output"
RENAMED = DISPLAY + "test_a_shorter_name_stands_for_the_command_everywhere"
TYPER_APP = USE + "test_a_typer_app_says_why_a_checked_result_ends_it"
TIMEOUT_RAISES = RESULT + "test_a_timeout_always_raises"
MISSING_FOLDER = RESULT + "test_a_missing_folder_is_named_though_the_command_is_not"


class Option(NamedTuple):
    value: Any
    test: str
    # why it meets no other option than those in MEET
    alone: str = ""


# an option without `alone` has every pair of it in MEET, or in one with an option that has it
OPTIONS: dict[str, Option] = {
    "check": Option(True, RESULT + "test_it_raises_unless_told_not_to"),
    "capture_output": Option(True, RESULT + "test_it_is_exact_however_it_looks"),
    "stream": Option(True, TWO_LINES),
    "cwd": Option(
        ".",
        RESULT + "test_it_runs_in_the_folder_given",
        alone="only handed to the child process",
    ),
    "env": Option(
        {"A": "1"},
        RESULT + "test_the_named_variables_are_added_and_none_removes_one",
        alone="only handed to the child process, beside the colour variables",
    ),
    "input": Option(
        "text",
        RESULT + "test_input_arrives_exact_and_is_never_shown",
        alone="only written to the child process",
    ),
    "stdin": Option(
        subprocess.DEVNULL,
        RESULT + "test_a_closed_stdin_makes_a_question_fail",
        alone="only handed to the child process",
    ),
    "timeout": Option(
        9, TIMEOUT_RAISES, alone="only limits the wait, which every call does the same way"
    ),
    "interactive": Option(True, ONE + "test_command_runs_on_bake_s_own_terminal"),
    "redact": Option(True, DISPLAY + "test_a_redacted_command_is_named_so"),
    "echo": Option(False, WITHOUT_ECHO),
    "echo_cmd": Option(
        "deploy", RENAMED, alone="the name is chosen once, before any other option is read"
    ),
    "dry_run": Option(True, PREVIEW),
    "collapse": Option(True, DISPLAY + "test_a_pass_leaves_only_the_result"),
}

# the pairs that meet in the code or in run.mdx; every other pair is independent
MEET: dict[tuple[str, str], str] = {
    # refused together
    ("interactive", "capture_output"): REFUSED_WITH_INTERACTIVE,
    ("interactive", "stream"): REFUSED_WITH_INTERACTIVE,
    ("interactive", "collapse"): REFUSED_WITH_INTERACTIVE,
    ("interactive", "input"): REFUSED_WITH_INTERACTIVE,
    ("interactive", "redact"): REFUSED_WITH_INTERACTIVE,
    ("input", "stdin"): REFUSED,
    ("collapse", "stream"): REFUSED,
    ("redact", "stream"): REFUSED,
    ("redact", "collapse"): REFUSED,
    # what is shown and what is kept
    ("capture_output", "stream"): TWO_LINES,
    ("capture_output", "collapse"): A_FOLD,
    ("capture_output", "redact"): ERROR + "test_it_holds_the_text_but_never_prints_it",
    ("capture_output", "echo"): ONE + "test_stream_false_shows_stdout_when_no_stderr",
    ("stream", "echo"): WITHOUT_ECHO,
    ("collapse", "echo"): WITHOUT_ECHO,
    ("redact", "echo"): TYPER_APP,
    ("echo_cmd", "echo"): TYPER_APP,
    ("interactive", "echo"): ONE + "test_check_raises_on_failure",
    ("env", "capture_output"): OPTION + "test_a_capture_adds_nothing",
    ("env", "stream"): OPTION + "test_live_output_on_a_terminal_gets_only_what_keeps_colour",
    # what a failure says
    ("check", "capture_output"): UNCHECKED,
    ("check", "stream"): UNCHECKED,
    ("check", "collapse"): DISPLAY + "test_a_failure_is_said_once_when_the_result_is_checked",
    ("check", "echo"): WITHOUT_ECHO,
    ("check", "redact"): TYPER_APP,
    ("check", "interactive"): ONE + "test_pass_and_fail_print_the_command_and_result_lines",
    ("timeout", "check"): TIMEOUT_RAISES,
    ("timeout", "capture_output"): RESULT + "test_a_timeout_holds_the_text_so_far",
    ("timeout", "stream"): DISPLAY + "test_a_timeout_ends_with_a_cross",
    ("timeout", "interactive"): ONE + "test_a_timeout_ends_with_its_result_line",
    ("timeout", "redact"): OPTION + "test_a_timeout_does_not_hold_the_output",
    ("timeout", "echo_cmd"): RENAMED,
    # what a hidden command may say
    ("redact", "echo_cmd"): DISPLAY + "test_a_shorter_name_stands_for_a_redacted_command",
    ("redact", "cwd"): MISSING_FOLDER,
    ("echo_cmd", "cwd"): MISSING_FOLDER,
    ("redact", "input"): CAPTURE + "test_nothing_shows_the_command_the_output_or_the_input",
    ("echo_cmd", "input"): RENAMED,
    ("interactive", "stdin"): RESULT + "test_what_no_promise_names_is_as_in_subprocess",
    # a preview
    ("dry_run", "capture_output"): PREVIEW,
    ("dry_run", "stream"): PREVIEW,
    ("dry_run", "collapse"): PREVIEW,
    ("dry_run", "interactive"): PREVIEW,
    ("dry_run", "echo"): PREVIEW,
    ("dry_run", "check"): PREVIEW,
    ("dry_run", "redact"): ERROR + "test_a_dry_run_does_not_print_the_command",
    ("dry_run", "echo_cmd"): RENAMED,
}

_SCRIPT = {
    "title": DISPLAY + "test_a_script_ends_with_the_same_result_line",
    "script": USE + "test_run_script_runs_a_script_with_the_program_it_names",
    "capture_output": OPTIONS["capture_output"].test,
}
_CTX_RUN = USE + "test_what_ctx_run_gives_is_what_run_gives"
_STEP = {
    "name": STEP + "test_pass_opens_with_the_name_and_ends_with_its_result_line",
    "collapse": STEP + "test_pass_leaves_only_the_step_result_line_with_no_blank_line",
    "dry_run": STEP + "test_dry_run_prints_a_plain_step",
    "name_width": BATCH + "test_inside_a_step_the_rows_sit_under_it_and_line_up_with_its_row",
}
_DRY_BATCH = BATCH + "test_prints_one_start_line_per_entry_and_no_summary"

# the parameters each call has of its own, beside those it hands on to run()
CALLS: dict[str, dict[str, str]] = {
    "run_script": _SCRIPT,
    "ctx.run": {"cmd": _CTX_RUN, "capture_output": _CTX_RUN},
    "ctx.run_script": {**_SCRIPT, "capture_output": REFUSED_WITH_INTERACTIVE},
    "run_uv": {
        "cmd": OPTION + "test_run_uv_names_its_command",
        "capture_output": OPTION + "test_run_uv_names_its_command",
    },
    "run_lines": {
        "cmd": ONE + "test_hands_merged_lines_in_written_order_and_returns_exit_code",
        "on_line": ONE + "test_hands_merged_lines_in_written_order_and_returns_exit_code",
        "cwd": ONE + "test_hands_merged_lines_in_written_order_and_returns_exit_code",
        "env": ONE + "test_the_caller_env_can_take_it_off",
    },
    "console.step": _STEP,
    "ctx.step": {
        "name": STEP + "test_dry_run_prints_the_step_and_the_command_lines",
        "collapse": FOLD
        + "test_a_step_that_does_not_fold_keeps_its_output_on_a_pass_while_its_neighbour_folds",
        "name_width": CONTEXTS
        + "test_a_failed_step_is_not_raised_into_the_context_and_the_span_runs_on",
    },
    "ParallelCliTaskRunner": {
        "tasks": BATCH + "test_completed_in_input_order",
        "dry_run": _DRY_BATCH,
        "max_workers": BATCH + "test_max_workers_is_how_many_tasks_run_at_once",
        "show_fail_output": BATCH + "test_show_fail_output_false_keeps_a_failure_to_one_line",
        "show_success_output": BATCH
        + "test_show_success_output_prints_each_entry_whole_in_order_as_verbose_steps_do",
        "show_summary": BATCH + "test_show_summary_false_drops_it_and_still_exits_1",
        "fail_fast": BATCH
        + "test_fail_fast_starts_no_task_after_a_failure_and_counts_the_rest_not_run",
    },
    "SequentialCliTaskRunner": {
        "tasks": BATCH + "test_runs_in_order_streaming_raw_output",
        "dry_run": _DRY_BATCH,
        "stream": BATCH + "test_runs_in_order_one_at_a_time_without_streaming",
        "collapse": BATCH + "test_pass_leaves_one_result_line_and_failure_its_output",
        "show_fail_output": BATCH + "test_show_fail_output_false_keeps_a_failure_to_its_line",
        "show_success_output": BATCH + "test_show_success_output_prints_a_passing_entry_output",
        "show_summary": BATCH + "test_show_summary_false_still_exits_1",
        "fail_fast": BATCH + "test_fail_fast_starts_no_task_after_a_failure",
    },
    "CliTask": {
        "name": BATCH + "test_passing_entries_print_one_result_line_each",
        "command": BATCH + "test_forwards_cwd_and_env",
        "cwd": BATCH + "test_forwards_cwd_and_env",
        "env": BATCH + "test_forwards_cwd_and_env",
        "skip": BATCH + "test_never_starts_and_shows_its_reason_on_its_row_and_counts_as_skipped",
    },
    "stepped steps": {
        "fail_fast": STEPPED + "test_own_command_failed_step_exits_1_and_fail_fast_stops_the_rest",
        "concurrency": FOLD + "test_a_joined_command_keeps_a_member_step_unfolded",
    },
}


def unplanned_pairs(options: set[str]) -> list[str]:
    planned = {frozenset(pair) for pair in MEET}
    alone = {name for name, option in OPTIONS.items() if option.alone}
    return [
        f"{one} with {other}"
        for one, other in combinations(sorted(options), 2)
        if frozenset((one, other)) not in planned and not alone & {one, other}
    ]
