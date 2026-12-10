from pathlib import Path

from bakelib.factories.steering_check import CharLimit, check_steering


def test_a_section_heading_in_a_block_the_check_does_not_watch_passes(tmp_path: Path) -> None:
    check_steering(
        tmp_path,
        lambda _, text: text,
        pushed_limit=CharLimit("pushed_char_limit", 6000),
        standards_limit=CharLimit("standards_char_limit", 12000),
        debriefs=[],
        blocks={"intro": (5, "## Layout\n")},
    )
