from bakelib.spaces.python.comments import long_comment_runs


def test_an_unterminated_pep723_block_exempts_nothing() -> None:
    source = (
        "# /// script\n"
        '# requires-python = ">=3.14"\n'
        "value = 1\n"
        "# a comment worth keeping\n"
        "# needs its second line\n"
    )
    assert long_comment_runs(source) == [(1, 2), (4, 2)]


def test_an_unterminated_pep723_block_reports_its_own_lines() -> None:
    source = '# /// script\n# requires-python = ">=3.14"\n'
    assert long_comment_runs(source) == [(1, 2)]


def test_well_formed_pep723_blocks_stay_exempt() -> None:
    source = (
        "# /// script\n"
        '# requires-python = ">=3.14"\n'
        "# ///\n"
        "value = 1\n"
        "# /// tool-config\n"
        "# key = 1\n"
        "# ///\n"
    )
    assert long_comment_runs(source) == []


def test_a_licence_header_exempts_only_up_to_its_notice() -> None:
    source = (
        "# Copyright 2026 The bakefile authors\n"
        "# Licensed under the MIT license found in the\n"
        "# LICENSE file in the root directory.\n"
        "# This module frobs the widgets.\n"
        "# It keeps each frob under a second.\n"
        "value = 1\n"
    )
    assert long_comment_runs(source) == [(4, 2)]


def test_a_one_line_notice_exempts_itself_only() -> None:
    source = (
        "# SPDX-License-Identifier: MIT\n"
        "# This module frobs the widgets.\n"
        "# It keeps each frob under a second.\n"
    )
    assert long_comment_runs(source) == [(2, 2)]
