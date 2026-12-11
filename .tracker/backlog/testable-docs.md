# Test the docs' examples so they cannot go stale

Status: needs-triage

Raised on 2026-12-11 in the stepped-commands retro (Automated checks, Repeated work).

The docs pair a `python` example bakefile with the `bake … --plan` output it gives: ten blocks across `docs/site/concepts/stepped-commands.mdx` and `docs/site/bakelib/spaces.mdx`, plus the literal plan rows in tests under `tests/unit/bakelib/spaces/base/`. Each phase-name or column-width change was realigned by throwaway scripts, and no check catches an example whose code no longer runs or whose output no longer matches.

Make the docs testable: load each page's `python` block as the bakefile, run the command the page shows, and compare the result with the output block beneath it. A stale example fails the test; `BAKE_UPDATE_EXPECTED=1` rewrites the output blocks, as `test_templates.py` does for managed files.

To settle: how the test pairs a code block, its command and its output block on a page, and how it pins machine-dependent rows (the `pin_platform` fixture pins tests to macOS).
