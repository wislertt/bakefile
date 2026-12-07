# Split `test_factory.py`

Status: needs-triage

Raised on 2026-12-07 in the factory-steering retro (ticket 05 Retro notes, Tool economy).

`tests/unit/bakelib/factories/test_factory.py` is about 1300 lines. Every new managed file or lint step of a Factory adds a class there, so an implementer greps it to find where a test goes, and reading it whole overflows one tool output.

Split it into a `tests/unit/bakelib/factories/` file per area (for example `AGENTS.md`, Steering map, tracker layout, `steering` lint, take-over), with the shared fixtures (`project`, `_bake`, `_lint`, `_write`) in a `conftest.py` or a helper module.
