# A link to a missing heading passes lint

Label: Automated checks
Seen: 2026-12-24

`bake docs-check` runs `mint broken-links` without `--check-anchors` (`src/bakelib/spaces/misc/mintlify.py`).

Fix: run `mint broken-links --check-anchors` there. Run by hand on 2026-12-29, it found 4 broken links to `#changing-a-parents-template` and `#replacing-a-parents-template`, in `managed-content.mdx` and `factories.mdx`; fix those first.
