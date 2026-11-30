# 06: Console helpers and blocks in the new look

Status: ready-for-agent

Blocked by: 03

Spec: [dogfood MetaBakebook, a modern batch display, and the console in the same look](../spec.md), stories 53 to 63, 67 to 70 and 71 to 74; the marks table and console samples in the Solution; the Implementation Decisions on scope, console helpers, no colour and blocks.

**What to build:** Every console helper prints in the same look as the batch, with the marks from ticket 03, while keeping its name and signature, so every Space of `bakelib` gets the new look with no edit and no user breaks.

- [ ] `success` prints `✓ msg`, `error` `✗ msg`, `warning` `! msg` (yellow), `info` `msg` (blue) or `LABEL msg` with a label, `start` `┌ msg` (no trailing `...`), `end` `└ msg`. Emoji and the built-in words (`SUCCESS`, `START`, `END`, `ERROR`, `WARNING`, `INFO`) are gone
- [ ] `prefix` keeps the caller's label, label style and emoji
- [ ] The GitHub Actions `::error::` and `::warning::` forms are unchanged; `cmd` keeps `❯`
- [ ] With colour off (`no_color=True` or `NO_COLOR`), the marks stay and only ANSI codes go; a caller's own label is shown in brackets (`[DEPLOY] msg`)
- [ ] Without Unicode, the marks fall back to ASCII by the rule `❯` already follows, using the shared marks from ticket 03
- [ ] `block` prints `┌ title` before its body and `└ title` after it, also after a failure, with no rules. Its frame options are accepted and ignored
- [ ] `script_block` prints `┌ title`, then the script raw (no gutter, indent or prefix), then a blank line, so it copies cleanly from first line to last
- [ ] `line` prints a blank line and `thin_line` prints nothing
- [ ] No helper's name or signature changes, and no call site in `bakelib` is edited
- [ ] The console unit tests are rewritten at the existing seam (helper called directly, output captured as text), with colour on and off. No assertion on ANSI codes
- [ ] The console output guide beside the UI code and the site pages that show console output (logging, context, managed content) show the new look
- [ ] `helpers` (every helper once, with colour on and off) and `script` scenes added to the `console-demo` group, run for real with the output under Comments

## Comments
