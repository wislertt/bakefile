# Run a command

A task runs its commands with `self.ctx.run(...)`, and any Python program with `from bake import run`. The command's output passes live between a `❯` line and a `✓` or `✗` line, or shows in a small window that folds to one line. Whatever ends the run early leaves no process behind and the terminal as it was.

## Sub-features

- `run-ways` runs commands plain, captured, folded, in a step, side by side and as a script, on a terminal and through pipes.
- `run-dry` prints the commands with `bake -n` and runs none.
- `run-stops` ends the command, and what it started, on Ctrl-C (exit code `130`), SIGTERM (`143`) and a timeout.
- `run-window` draws the window of a folded command: the running time, the last 8 lines under it, then the result line alone.
- `run-asks` gives the terminal to a command that asks something (`interactive=True`).

## How to get to it (user POV)

- A task that calls `self.ctx.run`, `self.ctx.step` or `self.ctx.run_script`.
- `bake -n <task>` for the dry run.
- `run()` and `run_script()` in a Python program. The [run() page](../../../../docs/site/usage/run.mdx) has the options and what each shows.

## Driving it with the sandbox shell

Preconditions:

- The Doctor passes in `$RUN/leetcode-py`.
- The shell runs on a real terminal, about 100 columns wide, that you can read as a screen: tmux (`tmux capture-pane -p`) will do. A captured pipe shows neither sub-feature.

Set up: in that shell run `. "$RUN/env.sh" && mkdir "$RUN/run" && cd "$RUN/run" && uv init --bare --name run && uv add "bakefile @ $(cat "$RUN/wheel.txt")"`, and write this `bakefile.py`:

```python
from bake import Bakebook, command


class Book(Bakebook):
    @command()
    def fold(self, code: int = 0):
        lines = "for i in $(seq 1 30); do echo line $i; sleep 0.2; done"
        self.ctx.run(f"{lines}; exit {code}", collapse=True)

    @command()
    def ask(self):
        self.ctx.run("printf 'name? '; read name; echo \"hello $name\"", interactive=True)


bakebook = Book()
```

- **Window.** Run `bake fold` and read the screen twice, about 3 and 5 seconds in. Each time the window shows the running time and the last 8 lines, in place: no line of an earlier window stays above it. After the end one `✓` line is left, with none of the 30 lines.
- **Window of a failure.** Run `bake fold --code 3`. All 30 lines are on the screen, then a `✗` line with `exit 3`.
- **Window, narrower.** Start `bake fold`, make the terminal about 60 columns wide halfway, and read the screen at the end. The `✓` line is whole. Record any row of the old width that stays above it.
- **Window, stopped.** Start `bake fold` and press Ctrl-C halfway. The prompt comes back on a line of its own, the cursor shows, and what you type next appears.
- **A question.** Run `bake ask`, type a name and press Enter. The question shows before you type, each key shows as you type it, and `hello <name>` follows.

## Gotchas

- `run-stops` is covered at random moments by the stress test. To look for a rare fault, make that run longer (`RUN_STRESS_ROUNDS`, see `tests/README.md`).
- A folded command shows its output live when stdout is no terminal, so a drive with `> file` never sees the window.
- `NO_COLOR=1` in `env.sh` takes the colours away. Unset it to look at them.
- The e2e tests of `run()` skip Windows, where the run() page promises best effort only.
