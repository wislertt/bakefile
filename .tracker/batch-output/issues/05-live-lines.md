# 05: Live lines on a terminal

Status: ready-for-agent

Blocked by: 01, 03

Spec: [dogfood MetaBakebook and a modern batch display](../spec.md), stories 12 to 17, 23, 24 and 50 to 52.

**What to build:** On a terminal, each running entry of a parallel batch owns one line that is redrawn in place and turns into its result line, in the look approved in ticket 02.

- [ ] A running entry's line shows a spinner, its bold name, the dimmed last line of its output (its command until it writes any) and its elapsed time
- [ ] When the entry ends, the line becomes its result line; a failure block is printed above the live lines
- [ ] A line wider than the terminal is cut with `…` and never wraps
- [ ] With more entries than terminal rows, only running entries are redrawn and finished lines scroll away above
- [ ] Without a terminal nothing is redrawn: the output is exactly that of ticket 03
- [ ] Ctrl-C during a batch leaves the terminal clean: cursor back, no half-drawn line
- [ ] Frame tests at the new display seam: the display is fed events and asked for one frame as text at a fixed width and height, with elapsed time passed in. They cover the running line, the last output line, the command before any output, the cut, and more entries than rows. No threads, no clock, no ANSI codes in the assertions
- [ ] The `MetaBakebook` integration fixture test gains one check: the piped output of a parallel batch with a failing SubBakebook has no redraw codes and shows that SubBakebook's stdout and stderr merged in written order
- [ ] `bake foreach` over this repo's examples run for real: in parallel on a terminal, with a failing entry, with `--keep-going`, and piped to a file. Results under Comments
- [ ] The console output guide and the `MetaBakebook` page of the docs site show the new output
- [ ] A `batch-many` scene added to the `console-demo` group: more entries than a typical terminal has rows, some slow, run for real on a terminal
- [ ] The prototype script of ticket 02 is deleted

## Comments
