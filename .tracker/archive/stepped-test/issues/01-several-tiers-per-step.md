# 01: A step can belong to several tiers

Status: resolved

**What to build:** A bakebook author tags a step with one tier or several (`tier="unit"` or `tier=("unit", "integration", "e2e")`), and the step runs when any of its tiers is selected. A prepare step that several suites need is tagged with each of them and runs whichever suite is picked. See the spec's first Implementation Decision; the PoC in `../poc/` shows the case with a monkeypatch.

**Blocked by:** None (can start immediately)

- [x] `tier=` takes a string or a tuple of strings; a step with one tier behaves exactly as today
- [x] Every name in the tuple is checked against the command's tiers, with the existing "No tier named ..." error and hint
- [x] A step is kept when any of its tiers is selected, under plain runs, `-s`, `-f`, `--tier`, `-a` and `--no-tiers`; `--include` adds and `--exclude` removes as before
- [x] `--plan`'s TIER column shows several tiers joined with `, `, and the table lines up
- [x] `Steps.join` keeps a member step's tuple of tiers; `replace(name, tier=...)` accepts a tuple
- [x] Tests at the CLI seam on a bakebook's own stepped command cover the above
- [x] The stepped-commands docs page ("Tiers", the `Step` field table) describes several tiers per step
