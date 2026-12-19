# The design doc test skips seams

Label: Automated checks
Seen: 2026-12-19

`tests/unit/bakelib/factories/test_design_doc.py` checks the Template hooks a parts table names but not the seams, so a new seam (`_get_debrief_labels()`) left the labels row of `src/bakelib/factories/_docs/base-factory.md` stale without a failure.
