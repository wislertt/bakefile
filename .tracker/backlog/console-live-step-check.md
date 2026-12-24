# Some console helpers never check for a live step

Status: needs-triage

Label: Coding standards. Sighting: 2026-12-24. Found by reading the code, not reproduced.

`cmd`, `_rule` (behind `line` and `thin_line`), `block` and `script_block` in `src/bake/ui/console.py` print straight to their console. They skip `_fold_into_step` and `_loose_target`, which the other helpers use, so inside a step shown as one row their output does not go into the step's window. With `stderr=False` on a terminal, they can also print into the live area.
