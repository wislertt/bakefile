# Spec: dogfood MetaBakebook, a modern batch display, and the console in the same look

Status: ready-for-agent

Decided in grilling sessions on 2026-11-30 (the console restyle was folded in after the ticket 02 prototype was approved). No ADR: nothing here is hard to reverse. Vocabulary: **Batch**, **MetaBakebook** and **SubBakebook** in [the glossary](../../GLOSSARY.md). One item of a batch is called an entry in this spec. A **shell command** is what `ctx.run` or a batch entry runs (`uv lock --upgrade`), as opposed to a Bakebook command (`bake lint`).

Tickets: [01](issues/01-foreach-step-and-dogfood.md) and [02](issues/02-display-prototype.md) can start at once; [03](issues/03-plain-parallel-display.md) waits for 02; [04](issues/04-sequential-display.md) waits for 03; [05](issues/05-live-lines.md) waits for 01 and 03; [06](issues/06-console-helpers.md) and [07](issues/07-failed-shell-command.md) wait for 03. Added after review (2026-11-30): [08](issues/08-run-as-sequential-entry.md) waits for 07; [09](issues/09-collapse.md) waits for 08. Added 2026-12-01: [10](issues/10-ctx-step.md) waits for 09; [11](issues/11-run-interactive.md) waits for 10.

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

As a bake user I hit these outside a batch:

- The console helpers print the same heavy labels (`✅ SUCCESS`, `START ...`, `❌ ERROR`), so a single command and a batch would look like two different tools once the batch is restyled.
- A shell command run by `ctx.run` that fails after streaming its output prints nothing: the run just stops with its exit code.
- `start` and `end` print `START` and `END` labels that say nothing about which is which beyond the word.

As the bakefile maintainer I hit this:

- There is no one place to see everything the console can print, so a look change is checked by hunting for a command that happens to print it.

## Solution

- bakefile's own Bakebook becomes a `MetaBakebook` over `examples/*`. `bake foreach <command>` works on the examples, and `bake update` updates them through the same code.
- `MetaBakebook` gains a protected step, `_foreach`, that any command of a subclass can call. The `foreach` command is a thin wrapper around it.
- A batch gets a display in the style of mise's install progress. On a terminal, each running entry of a parallel batch owns one line, redrawn in place, that turns into a one-line result. A failure prints its output at once. The batch ends in a one-line summary. Without a terminal the same information is appended as plain lines.
- The console helpers print in the same look, with the same marks, keeping their names and signatures, so every Space gets the new look with no change and no user breaks.
- A failed shell command of `ctx.run` ends with one `✗` result line.
- A `bake console-demo` command group in this repo's own `bakefile.py` plays every look, one command per scene, and stays after the spec lands.

The marks, each with one meaning:

| Mark      | Meaning                                              | ASCII fallback |
| --------- | ---------------------------------------------------- | -------------- |
| `┌` / `└` | a section opens or closes, no claim about the result | `/` / `\`      |
| `●`       | an entry of a batch starts                           | `*`            |
| `✓` / `✗` | a result                                             | `+` / `x`      |
| `!`       | a warning                                            | `!`            |
| `❯`       | a shell command about to run                         | `>`            |
| `│`       | gutter of captured output                            | `\|`           |

The console helpers (colour on; without colour the marks stay and only a user's own label gains brackets):

```
✓ Lint passed                 success
Using Python 3.15             info
NOTE Using Python 3.15        info(label="NOTE")
┌ Running uv sync             start
└ Running uv sync             end
! lockfile is stale           warning
✗ Command failed              error
DEPLOY Deployed v1.2          prefix(label="DEPLOY")
```

A shell command of `ctx.run` that fails:

```
❯ uv lock --upgrade
...raw output...
✗ uv lock --upgrade  exit 1  1.2s
```

A script block, copyable from its first line to its last (in GitHub Actions, a `::group::` instead):

```
======================================================================
Script: deploy
----------------------------------------------------------------------
set -euo pipefail
uv build
uv publish
======================================================================
```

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
    35a. Added after review (2026-11-30): as a bake user, I want `SequentialCliTaskRunner(stream=False)` to run entries one at a time in the parallel look (no start lines, one result line each, failed output under the gutter, `show_fail_output` and `show_success_output` honoured), so that an ordered batch whose output I do not need stays short.
    35b. Added after review (2026-11-30): as a bake user, I want a streamed sequential entry to show the parallel spinner line while it is quiet, so that every runner shows the same sign of work in progress. The spinner goes at the entry's first output, then `● name` and the raw output follow; a quiet entry ends as one result line.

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

### Console helpers in the same look

53. As a Space author, I want every console helper to keep its name and signature, so that my Space needs no change.
54. As a bake user, I want `success` to print `✓ msg` and `error` to print `✗ msg`, so that a single result looks like a batch result.
55. As a bake user, I want `warning` to print `! msg` in yellow, so that a warning stands out without an emoji.
56. As a bake user, I want `info` to print the message alone in blue, or `LABEL msg` when a label is passed, so that plain information carries no `INFO` noise.
57. As a Space author, I want `prefix` to keep my own label, label style and emoji, so that a custom label looks as it does today.
58. ~~As a bake user, I want `start` to print `┌ msg` and `end` to print `└ msg`.~~ Replaced by the step (ticket 10): `start` and `end` are removed.
59. ~~As a bake user, I want `end` to make no claim of success.~~ Replaced by the step (ticket 10).
60. As a CI reader, I want the GitHub Actions `::error::` and `::warning::` forms unchanged, so that annotations keep working.
61. As a bake user with colour off (`no_color=True` or `NO_COLOR`), I want the same marks with no ANSI codes, so that the output reads the same.
62. As a bake user with colour off, I want a custom label in brackets (`[DEPLOY] msg`), so that it does not run into the message.
63. As a bake user on a console without Unicode, I want the marks to fall back to ASCII by the rule `❯` already follows, so that the output stays readable.

### A single shell command

Changed after review (2026-11-30): a single shell command looked like a different tool from a sequential batch, so it now follows the sequential entry. Stories 75 and 76 were added later, numbered as tickets 08 and 09 cite them.

64. As a bake user, I want `ctx.run` to print `❯ cmd` before a shell command's raw output, so that I see what is about to run; on an interactive terminal a spinner shows the command until its first output, and a quiet command never prints the `❯` line.
65. As a bake user, I want a shell command to end with `✓ cmd  time`, the command's first line cut to fit, so that a single command reads like an entry of a sequential batch.
66. As a bake user, I want a failed shell command to end with `✗ cmd  exit N  time`, its captured output (`stream=False`) under the `│` gutter, so that a failure is never silent.
67. As a bake user, I want `echo=False` to print nothing for a shell command but a `check=True` failure, so that quiet internal calls stay quiet.
68. As a bake user, I want `ctx.run(..., collapse=True)` to show a live window of the latest output under a spinner and collapse it to the result line on a pass, keeping the full output on a failure, so that a long noisy command (`docker build`) leaves one line behind.

### Steps

Added with ticket 10 (2026-12-01): `console.start` was rarely closed and `console.end` was used once, so a block of work now opens and closes as a step.

68a. As a Space author, I want `with ctx.step(name):` (also `console.step`) to print `● name` on entry and `✓ name  time` or `✗ name  exit N  time` and a blank line when the block ends, so that every step I open is closed with its result.
68b. As a Space author, I want an exception inside a step to print the `✗` line with its exit code (`typer.Exit`, `CalledProcessError`, else 1) and re-raise, so that a failure is reported once and still stops the command.
68c. As a bake user, I want the command names in `ctx.run` result lines dimmed inside a step, so that the step's bold result line stands out from its commands.
68d. As a Space author, I want steps to nest and print flat, so that a command's output is never indented and tools that draw with the cursor still work.
68e. As a bake user, I want `collapse=True` on a step to fold every `ctx.run` inside it into one spinner line with a live window, leave only the step's result line on a pass, and on a failure show one result line per finished command and the failing command's full output under the gutter, so that a long setup leaves one line behind unless it fails.
68f. As a bake user without an interactive terminal or under `--dry-run`, I want a collapsing step to print as a plain step, so that logs and previews show every command.
68g. As a CI reader, I want the outermost step to be a folded `::group::` with its result line after it, so that I see each step's result with the groups closed.
68h. As a Space author, I want `console.start`, `console.end` and their `┌`/`└` marks removed (a breaking change), so that there is one way to mark a block of work.

### Commands that need the terminal

Added with ticket 11 (2026-12-01): `bake update` failed when `brew upgrade` ran `sudo`, because a command run by bake has no controlling terminal and cannot prompt.

68i. As a Space author, I want `ctx.run(cmd, interactive=True)` to run a shell command on bake's own terminal, so that `sudo`, `ssh`, `gpg` and `git` can prompt for a password.
68j. As a bake user, I want an `interactive=True` command to print `❯ cmd` before it and `✓ cmd  time` or `✗ cmd  exit N  time` after it, with no spinner while it runs, so that it reads like any other shell command and nothing draws over its prompt.
68k. As a bake user, I want Ctrl-C during an `interactive=True` command to reach the command, then stop bake with exit 130, so that the command can clean up and no child is left behind.
68l. As a Space author, I want `interactive=True` with `capture_output=True`, `stream=False`, `collapse=True` or `redact=True` to raise `ValueError`, so that I never ask bake to read output it never sees.
68m. As a bake user, I want an `interactive=True` command inside a collapsing step to pause the step's window while it runs, so that its prompt is visible.
68n. As a bake user, I want `bake update` to run `brew upgrade` with `interactive=True`, so that a cask upgrade that needs `sudo` asks for my password instead of failing.

### Blocks

67. As a Space author, I want `block`, `script_block`, `line` and `thin_line` to keep their signatures and their frame options, so that my code still runs and looks as it did.
68. As a bake user, I want a block to keep its `=====` / `-----` frame and its `END title` closer, so that I can see where a long block ends even with no colour.
69. As a bake user, I want a script block's script printed raw inside the block frame, with no gutter, indent, prefix or markup, so that I can copy it from first line to last and run it myself; in GitHub Actions I want it folded into a `::group::` instead.
70. As a bake user, I want `line` and `thin_line` to keep drawing their rules, so that a rule I ask for is still drawn; bake's own output (helpers, `ctx.run`, batches) calls neither and has no rules.

### Console demo

71. As the bakefile maintainer, I want a `bake console-demo` command group in this repo's own `bakefile.py`, so that I see every look in one place.
72. As the bakefile maintainer, I want one command per scene (`helpers`, `run`, `run-fail`, `script`, `parallel`, `parallel-fail`, `parallel-many`, `sequential`, `sequential-fail`, `sequential-captured`, `sequential-captured-fail`, `run-collapse`, `run-collapse-fail`, `sequential-collapse`, `sequential-collapse-fail`, `step`, `step-fail`, `step-collapse`, `step-collapse-fail`, `step-nested`, `run-interactive`, `dry-run`, plus `all` to play them in turn), so that I replay exactly the look I am checking.
73. As the bakefile maintainer, I want each scene's code short and readable in one place, so that I see what call prints what.
74. As the bakefile maintainer, I want the demo kept after this spec lands and outside `examples/`, so that I rerun it after any console change and `bake foreach` never picks it up.

## Implementation Decisions

- **Dogfood.** bakefile's own Bakebook takes `MetaBakebook` as a base and declares `examples/*` as its SubBakebooks. The helper that built the example tasks is deleted, and the update step calls `_foreach(["update", "-ff"], keep_going=True)`.
- **First check of the dogfood**, before any code: run an example the way `MetaBakebook` would and compare with today's run that prepends the example's `.venv/bin`. A difference is fixed in `MetaBakebook`, not worked around in bakefile's Bakebook.
- **`_foreach`.** A protected step on `MetaBakebook` with the signature `_foreach(args, *, include=None, exclude=None, concurrency=None, keep_going=False)`. It holds what the `foreach` command does today; the command only forwards its options.
- **Scope of the look.** Everything the bake console prints takes the new look: the batch runners, the console helpers and the single shell command run. Only the UI layer of `bake` changes: every helper keeps its name and signature, so the Spaces of `bakelib` pick up the look with no edits and no user breaks.
- **Shared pieces live in the UI layer**, not in the batch display: the marks with their fallbacks, the duration format, the `│` gutter block and the `✓ name  time` / `✗ name  exit N  time` result line. The batch display and the console helpers both use them. Ticket 03 creates them.
- **Console helpers.** `success` → `✓ msg`; `error` → `✗ msg`; `warning` → `! msg` (yellow); `info` → `msg` (blue), or `LABEL msg` with a label; `start` and `end` were `┌ msg` and `└ msg` until ticket 10 replaced them with `step`; `prefix` keeps the user's label, label style and emoji. Emoji and built-in words (`SUCCESS`, `START`, `END`, `ERROR`, `WARNING`, `INFO`) go. The GitHub Actions `::error::` and `::warning::` forms are unchanged. `cmd` keeps `❯`.
- **No colour.** With `no_color=True` or `NO_COLOR`, the marks stay and only ANSI codes go. A user's own label is shown in brackets (`[DEPLOY] msg`). The ASCII fallback is chosen by the console's encoding, as `❯` is today, not by colour.
- **A single shell command.** Changed after review (2026-11-30), ticket 08: `ctx.run` shows one shell command as a one-entry sequential batch with no summary, and keeps `❯` (not `●`) for its start line, the mark for a shell command about to run. The name is the command's first line, cut to fit the terminal. On an interactive POSIX terminal a streamed command runs on the pty relay of the sequential runner: a spinner until the first output, then `❯ cmd` and the raw output. Elsewhere `❯ cmd` comes first. A captured command (`stream=False`) shows the spinner on an interactive terminal and `❯ cmd` elsewhere, so a CI log shows what is running. Every command ends with `✓ cmd  time` or `✗ cmd  exit N  time`, also with `check=False`; a captured failure follows with its output under the `│` gutter unless `redact`. `echo=False` prints nothing but a `check=True` failure. `dry_run` prints `❯ cmd` only.
- **Collapse.** Ticket 09: `collapse=True` needs `stream=True` (`ValueError` otherwise). On an interactive terminal the command's output is read line by line (stdout and stderr on two pipes, so `capture_output=True` keeps them apart; amended on build) and shown as the last 8 lines under the spinner, shrunk to the terminal height and cut, not wrapped. A pass collapses to `✓ cmd  time`, a failure prints `✗ cmd  exit N  time` and the full output under the `│` gutter. Without an interactive terminal it streams as `collapse=False` does. Named after Nx's `static-failures-only` and listr2's `collapse`; `compact` was rejected (vague, and it named `stream=False` in the demo). The demo's `stream=False` scenes are renamed `sequential-captured` and `sequential-captured-fail`.
- **Terminal mode.** Ticket 11: every `run()` path starts its command with `start_new_session=True`, so Ctrl-C can kill the whole process tree; the cost is a command with no controlling terminal, so `sudo` and other `/dev/tty` prompts fail. `interactive=True` starts the command in bake's own session and foreground process group with stdin, stdout and stderr inherited, no pty and no pipes. Bake holds SIGINT while it waits and raises `KeyboardInterrupt` once the command ends (amended on build: also when the command traps it and exits non-zero). Nothing of the output passes through bake, so the options that read it raise `ValueError`, and a collapsing step pauses its window around the command. Batches do not offer it. Named `interactive` over `tty`, which means "allocate a pty" elsewhere (`docker run -t`); unlike `console.is_interactive`, it is about the command's keyboard, not bake's output.
- **Blocks.** Changed after review (2026-11-30): `┌ title` / `└ title` and a blank line after a script were too faint to find the end of a block. `block`, `script_block`, `line` and `thin_line` keep their look from before this spec: `block` frames its body in `=====` / `-----` rules with an `END title` closer (also after a failure), every frame option works, and `script_block` prints the script raw (markup off, so `[pypi]` survives) inside a block whose closer has no title. In GitHub Actions `script_block` prints `::group::title`, the script and `::endgroup::`, which the log viewer folds; `block` keeps its rules there, because groups cannot nest. Rules stay out of everything else bake prints. The `│` gutter is only for captured output.
- **Console demo.** A `console-demo` command group in this repo's own `bakefile.py`, kept after the spec lands, with one command per scene. Each ticket adds the scenes for what it builds: 03 `batch`, `batch-fail`, `dry-run`; 04 `sequential`; 05 `batch-many`; 06 `helpers`, `run`, `run-fail`, `script`. A ticket's real-run evidence includes its scenes. Renamed after review (2026-11-30): a bare name is the all-pass scene and `-fail` the one-failure scene, and `batch` became `parallel` since a sequential run is a batch too; `all` expects exactly the `-fail` scenes to fail. Closed tickets keep the old names in their evidence.
- **The display is its own module**, separate from the runners. It takes events (an entry started, an entry wrote a line, an entry ended with an exit code) and knows two things: what to append to the log, and what the live lines are at a given width and height. The runners own processes, threads, fail-fast and the exit code, and only send events.
- **Live rendering** uses Rich, already a dependency. Whether to redraw is decided by whether the console is interactive (`console.is_interactive`), not whether it is a terminal: bake forces a terminal in GitHub Actions for colour, and CI must get plain appended lines. Without an interactive console the display only appends.
- **Display events and shape** (approved with the ticket 02 prototype). Times are seconds since the batch started, stamped by the runner, so the display has no clock and no threads. It gets the full entry list up front, to count skipped entries and line up the name column. Amended on build: events carry the entry's `index` in that list, not its `name`, so two entries may share a name; an `Entry` without a command has `command=None`.

    ```python
    @dataclass(frozen=True) class Entry:        name: str; command: str | None
    @dataclass(frozen=True) class EntryStarted: index: int; at: float
    @dataclass(frozen=True) class EntryWrote:   index: int; line: str   # stdout+stderr merged, parallel only
    @dataclass(frozen=True) class EntryEnded:   index: int; exit_code: int; at: float
    Event = EntryStarted | EntryWrote | EntryEnded

    class BatchDisplay(Protocol):
        def apply(self, event: Event) -> list[Text]: ...                         # lines to append; never depends on width
        def frame(self, width: int, height: int, now: float) -> list[Text]: ...  # live lines, running entries only
        def summary(self, now: float) -> list[Text]: ...
        def dry_run(self) -> list[Text]: ...
    ```

- **Approved look details** (ticket 02). Result lines pad names to the longest name and put the time right after (`✓ name  0.8s`), not right-aligned, so the log is the same on a terminal and piped. Live lines are capped at 100 columns. With more running entries than rows, the frame ends in `… N more running`. On a narrow terminal, names keep their width and the output detail is cut. Failure output wraps on a terminal with the `│` gutter repeated, and goes out whole when piped. In a live line, a `\r` progress line shows its last state, ANSI stripped; the failure block keeps the child's colours. Text fallback marks: see the table in the Solution (`●` falls back to `*`, not `>`, so it does not clash with `❯`), `...`, spinner `|/-\`. Summary counts are coloured (passed green, failed red, skipped yellow) and only ` in Ns` is dimmed; `exit N` in a result line is red. A blank line comes before the summary only.
- **Reading output while it is written.** A parallel entry's output is read line by line as the command runs, with stderr merged into stdout, and kept in memory for the failure block. Today it is captured as two streams at the end.
- **Sequential entries** are not captured: their output goes straight to the terminal, as today. Added after review (2026-11-30): `stream=False` captures them instead and runs the parallel path with one worker, so both runners share one captured implementation. `show_fail_output` and `show_success_output` raise `ValueError` with `stream=True`, where no output is kept for them to show. Also added after review (2026-11-30): on an interactive POSIX terminal a streamed entry runs on a pty for its output (stdin stays the real terminal), so bake sees its first byte and can drop the spinner then, while the child still sees a terminal. A pipe was rejected: tools switch off progress bars and prompts when stdout is not a terminal. CI, piped output, a redirected stdout and Windows keep the inherited terminal and no spinner.
- **Runner options.** `show_count` is removed from the runners and from every caller. `show_success_output`, `show_fail_output`, `show_summary`, `fail_fast` and `dry_run` keep their meaning.
- **Marks.** The table in the Solution, one meaning per mark, with ASCII fallbacks where the console has no Unicode, following the rule `❯` already uses.
- **Prototype first.** The display work starts with a throwaway script that plays the display on fake entries (passing, slow, failing, long lines, a narrow terminal, more entries than rows, no terminal). The developer approves the look before the runners are rewritten. The script is deleted afterwards.
- **Docs** change with the code: the `MetaBakebook` page of the site, the console output guide beside the UI code, and the site pages that show console output (logging, context, managed content).

## Testing Decisions

A good test here checks what a user sees or what a caller gets: the lines printed, the exit code, which entries ran. It does not check threads, private methods, ANSI codes or the exact spinner frame.

Five seams, four of which exist:

1. **A composed `MetaBakebook` through the bake CLI, runners faked** (exists; prior art: the `MetaBakebook` unit tests). Covers `_foreach` called from another command of a test Bakebook, and the `foreach` command forwarding its flags to it.
2. **A runner with the command run faked, output captured as text with no terminal** (exists; prior art: the batch runner unit tests). Covers the plain display: result lines, the failure block, merged output order, the summary and its counts, skipped entries, dry run, fail-fast, `show_success_output`, `show_fail_output`, `show_summary`, the exit code. Most of the current tests are rewritten here. The fake changes shape: it hands the runner output lines while the command "runs", where today it returns one finished result.
3. **The display on its own, fed events, asked for one frame as text at a fixed width and height** (new). Covers what the live lines contain: the running line, the dimmed last line, the command before any output, cutting with `…`, more entries than rows, a finished line. No threads and no clock: elapsed time is passed in.
4. **Real `bake foreach` in a temp folder** (exists; prior art: the `MetaBakebook` integration fixture test). One added check: the piped output of a parallel batch with a failing SubBakebook has no redraw codes and shows that SubBakebook's stdout and stderr merged in written order.

5. **A console helper or a single `ctx.run` called directly, output captured as text** (exists; prior art: the console unit tests and the run unit tests). Covers each helper's line with colour on and off, the custom label, the GitHub Actions forms, blocks with their rules and frame options, a script block whose script lines are untouched (and its GitHub Actions group), and the `✗` line after a failed shell command. About ten existing assertions on the old labels are rewritten.

bakefile's own `bake foreach`, `bake update` and `bake console-demo` scenes are checked by running them for real, on a terminal and piped, with the output recorded in the ticket.

## Out of Scope

- Renaming or changing the signature of any console helper, and editing the call sites in `bakelib`.
- ~~A result line after a passing shell command of `ctx.run`.~~ Brought into scope by the review of 2026-11-30: story 65.
- The logger's debug messages.
- Running the examples' lint or tests from the root `bake lint`, `bake test` or CI.
- A choice of output mode on `foreach` (mise's `prefix`, `keep-order` and the like).
- A setting to get the old look back.
- Changes to the `foreach` flags, to how SubBakebooks are declared, or to ADR 0005 (one `bakefile.py` per run).

## Further Notes

- mise 2026.11.15 was the reference. Its `mise run --output` modes are `prefix`, `interleave`, `replacing`, `timed`, `keep-order`, `summary` and `silent`. This display is closest to `summary` (one line per passing entry, a failed entry's full output) drawn like mise's install progress.
- Downstream repos that pass `show_count` to a runner break when it is removed. The project is before 1.0, so the release notes name it and no shim is kept.
- A child `bake` process prints its own lines (in the new look once ticket 06 lands). In a parallel batch they pass through the dimmed last line and the failure block as they are.
- Nothing outside the UI layer parses the old labels: no workflow and not the logger. About ten test assertions and four doc pages show them.
