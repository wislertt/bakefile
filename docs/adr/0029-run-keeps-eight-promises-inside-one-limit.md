# run() keeps eight promises inside one limit

`run()` grew by wishes. It had 65 changes, and 32 of them mended an earlier one. Its options went from 11 to 21, and none was ever removed. Six ways of running each had their own code to start, watch and end a command, so a fault mended in one stayed in the others. How a run looked also changed what it returned: a capture went through a pseudo-terminal, so its text could hold colours and control codes.

`run()` now has one limit: it starts a command, waits for it to end, and gives you the result. Inside the limit it keeps [eight promises](../site/usage/run.mdx#promises), and it [names what it refuses](../site/usage/run.mdx#what-it-does-not-promise). Where that page says nothing, it does what `subprocess.run` does. Every way of running goes through one core, and only a display decides how a run looks. The purpose is a simpler `subprocess.run` for any Python program, not only for bake commands, so the core uses only the standard library.

The promises were held against the 65 changes, against real `subprocess` calls and against the issue trackers of similar tools, until each case had one clear answer: a bug, a look, refused or allowed.

## Consequences

- A report is a bug, a refusal, a matter of look, speed or docs, or a gap in the promises. The [maintainers' README](../../src/bake/ui/run/README.md) says what to do with each.
- The change breaks callers once, in one release: 21 options become 14, no other `Popen` option passes through, and a capture shows no output unless `stream=True`.
- One core also means that one fault reaches every command.
- A stopped command gets SIGINT before SIGTERM, so a nested program can clean up after itself. The price is that under bash `b` of `a; b` can start after a stop, for up to 5 seconds.
- While a command runs, `run()` handles SIGINT itself. A program's own handler is not called.

## Considered Options

- **Keep mending `run()` as it was.** Rejected: half of the changes mended earlier ones, and nothing pointed to an end.
- **Three functions, to show, capture and interact.** Rejected: it breaks far more callers, and one core brings most of the gain.
- **A pseudo-terminal for captures.** Rejected: it changes the text the caller gets.
- **A spinner on a plain run.** Rejected: it needs a pseudo-terminal, or it mixes with the command's own output.
- **Hide only the secret's value, or two switches for the command and the output.** Rejected: both can leak, through a changed form of the value or a forgotten switch. `redact=True` can only hide too much.
- **An option for each wish about the look.** Rejected: a look belongs in a display.
- **Capture stdout alone, a function per line, an async form.** Rejected: `Popen` and `asyncio.to_thread` serve these, and each adds ways of running that every promise must hold on.
- **An option for how long a stop may take.** Rejected: 5 seconds is fixed, so the promise reads the same for every call.
- **SIGTERM first.** Rejected: a nested program died of it at once and left its own command running.
- **Raise from the signal handler, with no thread of its own for the command.** Rejected: in a trial, an exception at a bad moment left about 25 of 300 commands running.
- **A separate small package.** Rejected for now: the core has no other dependency, so it stays possible later without a change to `run()`.
- **A rule that no option is ever added.** Rejected: it would have refused `collapse` and `interactive`, which serve real needs. A new option is a no by default instead.
