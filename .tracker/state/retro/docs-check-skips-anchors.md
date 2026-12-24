# A link to a missing heading passes lint

Label: Automated checks
Seen: 2026-12-24

`bake docs-check` runs `mint broken-links` without `--check-anchors` (`src/bakelib/spaces/misc/mintlify.py`).
