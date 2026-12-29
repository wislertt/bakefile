# No test runs the real oxfmt on nested mise locks

Label: Automated checks
Seen: 2026-12-24

`test_oxfmt_leaves_the_mise_lock_dependency_folders_alone` (`tests/unit/bakelib/spaces/base/test_lint_phases.py`) compares only the command text, so it passed while `!.mise/locks/**` matched only at the folder oxfmt runs in. The exclude is now `!**/.mise/locks/**`, and the test still compares text.
