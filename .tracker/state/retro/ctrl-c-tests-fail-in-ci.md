# Ctrl-C tests fail now and then in CI

Label: Automated checks
Seen: 2026-12-28
Seen: 2026-12-29

Sightings come from CI logs, not debriefs. Failed `ci` runs on four Renovate branches (fnox, zerv, mise-action, typer) each ended on one of these, in one job each:

- `tests/unit/bake/ui/run/test_script.py::test_a_program_ended_by_a_signal_leaves_no_script_file`
- `tests/unit/bake/ui/run/test_plain.py::test_a_ctrl_c_just_before_an_interactive_command_starts_is_not_lost`
- `tests/unit/bake/ui/run/test_core.py::test_a_ctrl_c_as_a_command_is_cleaned_up_is_not_lost`
- `tests/integration/fixtures/bake/test_core.py::test_a_program_that_exits_after_a_ctrl_c_leaves_a_cleanup_its_time`
- `tests/e2e/run/test_run_stress.py::test_a_stop_at_a_random_moment`, `captured` and `shown`

716d3769a and 2fe5c8c84, merged after those runs, changed this area. Checked 2026-12-29: no job failed in the four runs that hold 2fe5c8c84. The `cd` run of 2c4027bb9 passed every test job on Linux, macOS and Windows. The `cd` run of 2fe5c8c84 and two `ci` runs had some macOS jobs cancelled before they started. The failures were rare, so four clean runs do not prove the fix.

Fix: none known. Close this at the next retro when no later run shows one.
