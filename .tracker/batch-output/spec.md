# Spec: dogfood MetaBakebook and a modern batch display

Status: ready-for-agent

Decided in a grilling session on 2026-11-30. No ADR: nothing here is hard to reverse. Vocabulary: **Batch**, **MetaBakebook** and **SubBakebook** in [the glossary](../../GLOSSARY.md). One item of a batch is called an entry in this spec.

Tickets: [01](issues/01-foreach-step-and-dogfood.md) and [02](issues/02-display-prototype.md) can start at once; [03](issues/03-plain-parallel-display.md) waits for 02; [04](issues/04-sequential-display.md) waits for 03; [05](issues/05-live-lines.md) waits for 01 and 03.

## Problem Statement

As the bakefile maintainer I hit these:

- bakefile ships `MetaBakebook` but does not use it. Its own `bakefile.py` hand-rolls the same thing for `bake update`: it builds one task per `examples/*` directory and runs them as a batch. Nobody on the project runs `bake foreach` day to day, so its gaps go unseen.
- `foreach` is only a command. A Bakebook that wants to run a batch over its SubBakebooks from another command has to rebuild the task list, which is why the hand-rolled version exists.
- The hand-rolled version puts each example's `.venv/bin` first on `PATH`; `MetaBakebook` does not. Nobody knows whether a SubBakebook resolves its own tools without it.

As a bake user I hit these when I run a batch:

- A parallel batch is silent between its start lines and its end. I cannot tell a slow entry from a stuck one.
- A passing entry never shows what it did.
- A failure is framed in `=====` rules with separate `stdout` and `stderr` sections, so I lose the order the lines were written in.
- The summary is a framed block that lists every entry a second time.
- Nothing shows how long an entry or the batch took.
- The look is labels and rules (`[START] Running ...`, `✅ [SUCCESS]`), heavier than tools such as mise.

## Solution

- bakefile's own Bakebook becomes a `MetaBakebook` over `examples/*`. `bake foreach <command>` works on the examples, and `bake update` updates them through the same code.
- `MetaBakebook` gains a protected step, `_foreach`, that any command of a subclass can call. The `foreach` command is a thin wrapper around it.
- A batch gets a display in the style of mise's install progress. On a terminal, each running entry of a parallel batch owns one line, redrawn in place, that turns into a one-line result. A failure prints its output at once. The batch ends in a one-line summary. Without a terminal the same information is appended as plain lines.

A parallel batch on a terminal, mid-run:

```
✓ examples/simple                                        0.8s
⠹ examples/python-package   Resolved 42 packages in 12ms  2.1s
⠸ examples/docs             $ bake update -ff             0.1s
```

A failure and the summary:

```
✗ examples/python-package  exit 3  0.4s
  │ out
  │ boom

2 passed, 1 failed in 2.4s
  ✗ examples/python-package (exit 3)
```

A sequential batch:

```
● examples/simple  $ bake setup-dev
...raw output, untouched...
✓ examples/simple  3.2s
```

## User Stories

### Dogfood

1. As a bakefile maintainer, I want bakefile's own Bakebook to declare `examples/*` as its SubBakebooks, so that I use `MetaBakebook` the way a monorepo user does.
2. As a bakefile maintainer, I want `bake foreach <command>` to run a command in every example, so that I can lint, test or update all examples with one command.
3. As a bakefile maintainer, I want `bake update` to update the examples through `_foreach`, so that the repo holds no second copy of the foreach logic.
4. As a bakefile maintainer, I want `bake update` to try every example and exit 1 if any failed, as today, so that one run shows the whole picture.
5. As a bakefile maintainer, I want to know whether a SubBakebook run by `MetaBakebook` resolves its own tools without its `.venv/bin` on `PATH`, so that the switch does not silently run an example with the root's tools.
6. As a `MetaBakebook` user, I want any gap that check finds fixed in `MetaBakebook` itself, so that my monorepo gets the fix too.

### `_foreach` as a step

7. As a Bakebook author, I want `_foreach(args, *, include, exclude, concurrency, keep_going)` as a protected step, so that I build my own commands on it without re-parsing CLI flags.
8. As a Bakebook author, I want `_foreach` to behave exactly as the `foreach` command with the same options, so that a shortcut command and `bake foreach` never differ.
9. As a Bakebook author, I want `_foreach` to honour the context's dry run, so that my command's `--dry-run` covers its batch.
10. As a Bakebook author, I want `_foreach` to use the Bakebook's default concurrency when I pass none, so that the class setting applies to my commands too.
11. As a bake user, I want the `foreach` command and its flags unchanged, so that nothing I type today breaks.

### Parallel batch on a terminal

12. As a bake user, I want each running entry on its own line, so that I see what is running now.
13. As a bake user, I want a spinner on a running entry's line, so that I see the batch is alive.
14. As a bake user, I want the entry's name in bold on its line, so that I find an entry at a glance.
15. As a bake user, I want the dimmed last line of an entry's output on its line, so that I see progress without a flood of text.
16. As a bake user, I want the entry's command shown in that place until it writes output, so that I see what was started.
17. As a bake user, I want the entry's elapsed time on its line, so that I can spot a slow or stuck entry.
18. As a bake user, I want a finished entry's line to become `✓ name  time`, so that a passing entry costs one line.
19. As a bake user, I want a failed entry's line to become `✗ name  exit N  time`, so that I see the exit code without scrolling.
20. As a bake user, I want a failed entry's full output printed once, right when it fails, above the live lines, so that I can read the failure while the rest runs.
21. As a bake user, I want that output under the entry's `✗` line with a `│` gutter and no rules, so that I see where it starts and ends without heavy framing.
22. As a bake user, I want stdout and stderr of an entry merged in the order they were written, so that I read what I would see running the command by hand.
23. As a bake user, I want a line wider than the terminal cut with `…`, so that each entry stays on one line.
24. As a bake user, I want only running entries redrawn when there are more entries than terminal rows, with finished lines scrolling away above, so that a large batch does not break the display.
25. As a `CliTaskRunner` caller, I want `show_success_output` to print a passing entry's output the same way as a failed one's, so that I can ask for it when a command's output matters.
26. As a `CliTaskRunner` caller, I want `show_fail_output=False` to keep a failure to its one line, so that a caller that reports failures itself is not doubled.

### No terminal

27. As a CI reader, I want no redraw codes and no spinner in the log, so that the log is readable.
28. As a CI reader, I want one line when an entry ends, with its result and time, so that the log has one line per passing entry.
29. As a CI reader, I want a failed entry's output block right after its line, so that the failure reads top to bottom.
30. As an agent reading bake output, I want no start lines and no progress lines, so that the output is short and stable.
31. As a bake user piping output to a file, I want the same plain lines as CI, so that the file needs no cleaning.

### Sequential batch

32. As a bake user, I want a sequential batch to stream each entry's output raw and untouched, so that prompts, colours and progress bars of the command still work.
33. As a bake user, I want a `● name  $ command` line before each entry, so that I see where one entry starts.
34. As a bake user, I want a `✓ name  time` or `✗ name  exit N  time` line after each entry, so that I see where it ends and how.
35. As a bake user, I want a failed sequential entry's output not printed a second time, so that I do not read it twice.

### Look and summary

36. As a bake user, I want `✓`, `✗` and `●` in place of `✅ [SUCCESS]`, `❌ [ERROR]` and `[START] Running ...`, so that the batch reads lighter.
37. As a bake user, I want no `=====` or `-----` rules anywhere in a batch, so that the output is not boxed.
38. As a bake user, I want commands, times and counts dimmed, so that names and results stand out.
39. As a bake user, I want a one-line summary such as `3 passed, 1 failed, 2 skipped in 4.2s`, so that the result fits one glance.
40. As a bake user, I want the summary followed by the failed names only, each with its exit code, so that I am not shown every entry again.
41. As a bake user, I want entries never started after a fail-fast stop counted as skipped, so that the counts add up to the batch size.
42. As a bake user, I want the total elapsed time in the summary, so that I know what the batch cost.
43. As a bake user on a terminal without colour or Unicode, I want the display to fall back to plain text marks, so that it stays readable on Windows CI and with `NO_COLOR`.

### Dry run, options and exit

44. As a bake user, I want `--dry-run` to print one `● name  $ command` line per entry and no summary, so that I see what would run.
45. As a `CliTaskRunner` caller, I want the new display to be the only one, so that there is one look to learn and maintain.
46. As a `CliTaskRunner` caller, I want `show_summary=False` to drop the summary and still exit 1 on a failure, as today.
47. As a `CliTaskRunner` caller, I want `show_count` gone, so that I do not pass an option that does nothing.
48. As a bake user, I want a batch with a failed entry to exit 1, as today.
49. As a bake user, I want fail-fast and `--keep-going` to behave as today, so that only the look changes.
50. As a bake user, I want Ctrl-C during a parallel batch to leave the terminal clean, with the cursor back and no half-drawn line.

### Docs

51. As a bakefile user, I want the `MetaBakebook` page to show the new output and `_foreach` used from a command, so that I know what to expect and how to build on it.
52. As a Space author, I want the console output guide to show the batch display and its options, so that I know what my batch will print.

## Implementation Decisions

- **Dogfood.** bakefile's own Bakebook takes `MetaBakebook` as a base and declares `examples/*` as its SubBakebooks. The helper that built the example tasks is deleted, and the update step calls `_foreach(["update", "-ff"], keep_going=True)`.
- **First check of the dogfood**, before any code: run an example the way `MetaBakebook` would and compare with today's run that prepends the example's `.venv/bin`. A difference is fixed in `MetaBakebook`, not worked around in bakefile's Bakebook.
- **`_foreach`.** A protected step on `MetaBakebook` with the signature `_foreach(args, *, include=None, exclude=None, concurrency=None, keep_going=False)`. It holds what the `foreach` command does today; the command only forwards its options.
- **Scope of the look.** Only what the batch runners print changes. The other console helpers (`[START]`, `✅ [SUCCESS]`, `❯`, blocks) keep their look, so a batch looks different from a single command until a later effort.
- **The display is its own module**, separate from the runners. It takes events (an entry started, an entry wrote a line, an entry ended with an exit code) and knows two things: what to append to the log, and what the live lines are at a given width and height. The runners own processes, threads, fail-fast and the exit code, and only send events.
- **Live rendering** uses Rich, already a dependency. Whether to redraw is decided by whether the console is a terminal; without one the display only appends.
- **Reading output while it is written.** A parallel entry's output is read line by line as the command runs, with stderr merged into stdout, and kept in memory for the failure block. Today it is captured as two streams at the end.
- **Sequential entries** are not captured: their output goes straight to the terminal, as today.
- **Runner options.** `show_count` is removed from the runners and from every caller. `show_success_output`, `show_fail_output`, `show_summary`, `fail_fast` and `dry_run` keep their meaning.
- **Marks.** `✓`, `✗`, `●` and `│`, with plain text fallbacks where the console has no Unicode or colour, following the rule the console helpers already use.
- **Prototype first.** The display work starts with a throwaway script that plays the display on fake entries (passing, slow, failing, long lines, a narrow terminal, more entries than rows, no terminal). The developer approves the look before the runners are rewritten. The script is deleted afterwards.
- **Docs** change with the code: the `MetaBakebook` page of the site and the console output guide beside the UI code.

## Testing Decisions

A good test here checks what a user sees or what a caller gets: the lines printed, the exit code, which entries ran. It does not check threads, private methods, ANSI codes or the exact spinner frame.

Four seams, three of which exist:

1. **A composed `MetaBakebook` through the bake CLI, runners faked** (exists; prior art: the `MetaBakebook` unit tests). Covers `_foreach` called from another command of a test Bakebook, and the `foreach` command forwarding its flags to it.
2. **A runner with the command run faked, output captured as text with no terminal** (exists; prior art: the batch runner unit tests). Covers the plain display: result lines, the failure block, merged output order, the summary and its counts, skipped entries, dry run, fail-fast, `show_success_output`, `show_fail_output`, `show_summary`, the exit code. Most of the current tests are rewritten here. The fake changes shape: it hands the runner output lines while the command "runs", where today it returns one finished result.
3. **The display on its own, fed events, asked for one frame as text at a fixed width and height** (new). Covers what the live lines contain: the running line, the dimmed last line, the command before any output, cutting with `…`, more entries than rows, a finished line. No threads and no clock: elapsed time is passed in.
4. **Real `bake foreach` in a temp folder** (exists; prior art: the `MetaBakebook` integration fixture test). One added check: the piped output of a parallel batch with a failing SubBakebook has no redraw codes and shows that SubBakebook's stdout and stderr merged in written order.

bakefile's own `bake foreach` and `bake update` are checked by running them for real, on a terminal and piped, with the output recorded in the ticket.

## Out of Scope

- Restyling the rest of the console helpers.
- Running the examples' lint or tests from the root `bake lint`, `bake test` or CI.
- A choice of output mode on `foreach` (mise's `prefix`, `keep-order` and the like).
- A setting to get the old look back.
- Changes to the `foreach` flags, to how SubBakebooks are declared, or to ADR 0005 (one `bakefile.py` per run).

## Further Notes

- mise 2026.11.15 was the reference. Its `mise run --output` modes are `prefix`, `interleave`, `replacing`, `timed`, `keep-order`, `summary` and `silent`. This display is closest to `summary` (one line per passing entry, a failed entry's full output) drawn like mise's install progress.
- Downstream repos that pass `show_count` to a runner break when it is removed. The project is before 1.0, so the release notes name it and no shim is kept.
- A child `bake` process prints its own `[START]` and `✅ [SUCCESS]` lines. In a parallel batch they pass through the dimmed last line and the failure block as they are.
