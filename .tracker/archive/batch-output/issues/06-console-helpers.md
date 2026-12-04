# 06: Console helpers and blocks in the new look

Status: resolved

Blocked by: 03

Spec: [dogfood MetaBakebook, a modern batch display, and the console in the same look](../spec.md), stories 53 to 63, 67 to 70 and 71 to 74; the marks table and console samples in the Solution; the Implementation Decisions on scope, console helpers, no colour and blocks.

**What to build:** Every console helper prints in the same look as the batch, with the marks from ticket 03, while keeping its name and signature, so every Space of `bakelib` gets the new look with no edit and no user breaks.

- [x] `success` prints `✓ msg`, `error` `✗ msg`, `warning` `! msg` (yellow), `info` `msg` (blue) or `LABEL msg` with a label, `start` `┌ msg` (no trailing `...`), `end` `└ msg`. Emoji and the built-in words (`SUCCESS`, `START`, `END`, `ERROR`, `WARNING`, `INFO`) are gone
- [x] `prefix` keeps the caller's label, label style and emoji
- [x] The GitHub Actions `::error::` and `::warning::` forms are unchanged; `cmd` keeps `❯`
- [x] With colour off (`no_color=True` or `NO_COLOR`), the marks stay and only ANSI codes go; a caller's own label is shown in brackets (`[DEPLOY] msg`)
- [x] Without Unicode, the marks fall back to ASCII by the rule `❯` already follows, using the shared marks from ticket 03
- [x] `block` prints `┌ title` before its body and `└ title` after it, also after a failure, with no rules. Its frame options are accepted and ignored
- [x] `script_block` prints `┌ title`, then the script raw (no gutter, indent or prefix), then a blank line, so it copies cleanly from first line to last
- [x] `line` prints a blank line and `thin_line` prints nothing
- [x] No helper's name or signature changes, and no call site in `bakelib` is edited
- [x] The console unit tests are rewritten at the existing seam (helper called directly, output captured as text), with colour on and off. No assertion on ANSI codes
- [x] The console output guide beside the UI code and the site pages that show console output (logging, context, managed content) show the new look
- [x] `helpers` (every helper once, with colour on and off) and `script` scenes added to the `console-demo` group, run for real with the output under Comments

## Comments

2026-11-30: Built in `src/bake/ui/console.py`; marks come from `look.MARKS` (read at call time, so `cmd` follows the same fallback). Notes:

- Marked helpers and `prefix` now default `highlight=False`: Rich's highlighter recoloured numbers inside a one-colour line (`3.15` turned cyan inside a blue `info`). A caller can still pass `highlight=True`.
- `info`'s `label` default went from `"INFO"` to `""` (same name and type).
- A `NO_COLOR` console still renders bold, so the block title and the `cmd` arrow drop their style whenever the console has no colour, not only with `no_color=True`.
- `script_block` prints with `markup`, `emoji`, `highlight` and wrapping off (`soft_wrap=True`), so a long line or `[pypi]` in a script is not touched.
- `dump_output` in `bake/ui/run/main.py` used `thin_line("stdout")` / `thin_line("stderr")` as headings; they now print nothing. Left for ticket 07.
- The sequential runner's `console.start("Running ...")` now prints `┌ Running ...` with no matching `└`; ticket 04 replaces those lines.

Real runs (`script -q /dev/null` for the terminal). Terminal, ANSI stripped (colours: green `✓`, blue `info` and `┌`/`└`, yellow `! ...`, red `✗`, bold block title):

```
$ bake console-demo helpers
no_color=False
✓ Lint passed
Using Python 3.15
NOTE Using Python 3.15
┌ Running uv sync
└ Running uv sync
! lockfile is stale
✗ Command failed
DEPLOY Deployed v1.2
❯ uv sync
┌ Running tests
tests run here
└ Running tests

no_color=True
✓ Lint passed
Using Python 3.15
[NOTE] Using Python 3.15
┌ Running uv sync
└ Running uv sync
! lockfile is stale
✗ Command failed
[DEPLOY] Deployed v1.2
❯ uv sync
┌ Running tests
tests run here
└ Running tests

```

Piped (`| cat`): both halves print as the `no_color=True` half above (labels in brackets, no ANSI). `NO_COLOR=1` on a terminal: the same, with zero ANSI codes in the output (`grep -c $'\e\['` gives 0).

```
$ bake console-demo script | cat -e
┌ Script: deploy$
set -euo pipefail$
if [ -n "${CI:-}" ]; then$
    uv build$
fi$
uv publish --index "[pypi]"$
$
```

On a terminal the script block is the same, with only `┌` blue and the title bold.
