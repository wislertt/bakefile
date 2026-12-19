# A nested `lint` row stays warned after a clean rerun

Status: needs-triage

Raised on 2026-12-19 in the retro of the github-settings and mise-lock specs (Coding standards, routed at once as a wrong result).

`mark_step` in `src/bake/ui/run/step.py` marks every enclosing row warned when a step warns. When `lint` is a step of another stepped command and only the first format run warns, the `lint` row still shows warned after its rerun passes clean, with no message in the summary. The rerun should reset what its first run marked on the enclosing rows, and a test in `tests/unit/bakelib/spaces/base/test_lint_rerun.py` should run `lint` as a parallel step of another command.
