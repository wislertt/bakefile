# Parsed `ctx.run` output needs `color=False`

Label: Coding standards
Seen: 2026-12-16

`ctx.run` (`src/bake/ui/run/main.py`) forces colour by default, so `_compare_github_labels` crashed on coloured `gh` JSON until it passed `color=False`; the test's stand-in `gh` printed plain JSON and hid it.
