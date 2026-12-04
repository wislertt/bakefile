# 04: Sequential batch in the new look

Status: resolved

Blocked by: 03

Spec: [dogfood MetaBakebook and a modern batch display](../spec.md), stories 32 to 35.

**What to build:** A sequential batch (`foreach -c 1`) streams each entry's raw output untouched between a header line and a result line in the new look.

- [x] Before each entry: `● name  $ command`. After it: `✓ name  time` or `✗ name  exit N  time`
- [x] The entry's output goes straight to the terminal, not captured and not changed, so prompts, colours and progress bars of the command still work
- [x] A failed entry's output is not printed a second time
- [x] No rules and no `[START]`, `✅ [SUCCESS]` or `❌ [ERROR]` lines come from the batch runner. A child `bake` process prints its own lines, in whatever look ticket 06 has reached
- [x] The summary, the skipped count after a fail-fast stop and the dry run lines are the same as for a parallel batch
- [x] Unit tests at the runner seam cover the header, the result lines, fail-fast and the dry run
- [x] The result lines reuse the shared result line from ticket 03
- [x] A `sequential` scene added to the `console-demo` group
- [x] `bake console-demo sequential` and `bake foreach -c 1` run for real over a temp fixture or the examples, with the output pasted under Comments

## Comments

Built: `BatchDisplay(show_start=True)` returns the `start_line` on `EntryStarted`; `SequentialCliTaskRunner` prints the display's lines around a raw `run(stream=True, capture_output=False, echo=False)`. The start line replaces `run`'s own command echo, so `CliTask.echo` is no longer read by either runner.

Real runs (pty via `script -q /dev/null`, ANSI stripped here; the scene's green text and `\r` progress reached the terminal unchanged):

`bake console-demo sequential`:

```
● examples/simple          $ printf '\033[32mgreen\033[0m raw output\n'; sleep 0.3; echo done
green raw output
done
✓ examples/simple          0.4s
● examples/python-package  $ echo out; sleep 0.3; echo 'warning: lockfile is stale' >&2; ...; exit 3
out
warning: lockfile is stale
out again
error: boom (from stderr)
✗ examples/python-package  exit 3  0.7s
● examples/docs            $ for i in 1 2 3; do printf '\rprogress %s/3' $i; sleep 0.2; done; echo
progress 3/3
✓ examples/docs            0.7s

2 passed, 1 failed in 1.7s
  ✗ examples/python-package (exit 3)
```

`bake foreach -c 1 --keep-going hello`:

```
● examples/python-package  $ bake -C examples/python-package hello
Hello world!
✓ examples/python-package  4.1s
● examples/simple          $ bake -C examples/simple hello
Hello world!
✓ examples/simple          2.1s

2 passed in 6.2s
```

`bake foreach -c 1 no-such-command` (fail-fast):

```
● examples/python-package  $ bake -C examples/python-package no-such-command
Usage: bake [OPTIONS] COMMAND [ARGS]...
Try 'bake --help' for help.
╭─ Error ───────────────────────────────────────╮
│ No such command 'no-such-command'.            │
╰───────────────────────────────────────────────╯
✗ examples/python-package  exit 2  3.0s

0 passed, 1 failed, 1 skipped in 3.0s
  ✗ examples/python-package (exit 2)
```

`bake --dry-run foreach -c 1 hello`:

```
● examples/python-package  $ bake -C examples/python-package hello
● examples/simple          $ bake -C examples/simple hello
```
