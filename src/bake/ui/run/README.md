# run() design

The design the `run()` code follows. Read it before changing `run()`. When the code and the design disagree, the code is wrong, or the design changes first on purpose.

The guide for users is [run()](../../../../docs/site/usage/run.mdx). It holds the limit, the [promises](../../../../docs/site/usage/run.mdx#promises), their exceptions and the [refusals](../../../../docs/site/usage/run.mdx#what-it-does-not-promise). This page links to them and never repeats them. Why they were chosen, and what was turned down, is in [ADR 0029](../../../../docs/adr/0029-run-keeps-eight-promises-inside-one-limit.md).

## Structure

- **The core** starts the command, waits, ends it and returns the result. Every way of running goes through it, so each promise is kept in one place.
- **A display** decides how a run looks. The core tells it four things: about to start, started, a line (when it asks for lines), ended. The plain display prints the two lines. bake's windows (`collapse`, steps, parallel runs) are the other one, and load on first use.
- **Kept output** is printed as a `GutterLine` of `bake/ui/look.py`, on every way of running. That class stops its workflow commands in GitHub Actions, and lets only `::add-mask::` through: a stopped mask would print the secret.
- `from bake import run` loads the core only, and so does a plain run. Tests keep `rich`, `typer` and `pydantic` out of both.
- **No import in a run happens on the main thread.** Python can swallow what a signal handler raises inside an import, and the command would run on. `load()` in `apart.py` imports on a thread of its own. A module that a run needs, and that is not in a list there, fails a test in `test_run_stops.py`.

### The files

| File                                                   | Holds                                                                                            |
| ------------------------------------------------------ | ------------------------------------------------------------------------------------------------ |
| `main.py`, `script.py`, `uv.py`                        | `run`, `run_lines`, `run_script`, `run_uv`                                                       |
| `options.py`, `result.py`                              | the options and what they refuse, the results and `RunError`                                     |
| `core.py`                                              | the core, with `output.py` (reads the pipes), `stopping.py` (signals) and `workers.py` (threads) |
| `plain.py`, `lines.py`                                 | the plain display, and the one of `run_lines`. Neither needs rich                                |
| `window.py`, `display.py`                              | the displays of `collapse` and of a step, and how their rows are drawn                           |
| `step.py`, `open_step.py`, `step_batch.py`, `batch.py` | steps, the step that is open now, and steps that run together                                    |
| `apart.py`                                             | loads modules where a stop still counts                                                          |
| `../plain_lines.py`, `../line_parts.py`                | the lines of a plain run, byte for byte as rich prints them                                      |
| `../../utils/environment.py`                           | the few variables a run reads, without bake's settings                                           |

### The proof

`tests/integration/fixtures/bake/test_run_{result,options,display,stops,everywhere}.py` hold the promises. They play the same calls in every way of running. `tests/utils/ways.py` lists the ways, and `ways_program.py` beside it makes the calls.

## Principles

1. **A report gets one of four answers.** Hold it against the user page first.
    - It breaks a promise, or any other sentence or table of the page. "What `subprocess.run` does" is such a sentence. Then it is a bug. Fix it in the core, once, with a test on each way of running.
    - It asks for something the page refuses. Close it with that sentence. A fault on Windows is refused too.
    - It is about a look, speed or docs. Then it is fine to change.
    - It is none of these. Then the promises have a gap. Change them first, with the maintainer's yes, and the code after that.
2. **A new option is a no by default.** Ask in this order:
    - Can the caller do it in plain Python around `run()`? Then `run()` does not need it.
    - Is it about how a run looks? Then it goes into a display, with no option.
    - Does it start a command, wait for it or give its result? If not, it is outside the limit.
    - An option that still goes in names the promise it serves, and updates the table of options that contradict each other.
3. **A fix belongs in the core.** A fix that needs a special case for one way of running is a sign that it is in the wrong place.
4. **Each promise has a test on each way of running**: plain, captured, captured and shown, collapsed, interactive, in a thread, in a step, in a parallel run, `run_script`, `dry_run`.
5. **No exception is raised from a signal handler.** The handler only notes the signal, and the wait acts on it. An exception can land between any two lines, also right after the command started, and then nothing stops the command.
6. **A capture never uses a pseudo-terminal.** With one, a tool changes its output for a terminal, and the look of a run leaks into its result.
7. **Every wait can be ended** by Ctrl-C or `timeout`, also a wait for a helper that holds the output open. A line that nobody reads must not keep the program from ending either, so print through `unlocked()` of `output.py` and not through the stream itself.
8. **The core uses only the standard library.** That keeps the import fast, and `run()` usable in any Python program.

## After the release

Before the redesign, 32 of 65 changes to `run()` mended an earlier change, and 20 were new wishes. The redesign has to beat that. Judge every change to `run()` with this list and add it to the record.

**Fine** is a small fix:

- a broken promise, mended in one place with its test
- something new in Python, a system or a tool
- a change of look inside a display
- clearer docs, also a sentence that only names a case the limit already refuses
- more speed

**Failed** means that a promise or the limit has to be added, changed or dropped, or that a big feature has to go in. The definition was then wrong. Stop, and settle the definition with the maintainer before any code.

**Early signs** that it is failing:

- S1: the same promise breaks again, or breaks on a second way of running
- S2: a fix needs several places or a special case
- S3: a fix causes the next fault
- S4: `run()` gets a new option, whatever for
- S5: callers go back to `subprocess` for a job inside the limit

On one sign, mend what is urgent, then find out why the design allowed it. On two signs within three months, treat that part as failed.

Look back at the record three months after the release. It should get shorter each month.

### Record

One line per change to `run()`, newest last. "Verdict" is `fine`, `failed` or the sign, such as `S2`.

| Date       | Change                                                                                                                                                                                                                | Verdict | Promise    | PR  |
| ---------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------- | ---------- | --- |
| 2026-12-28 | Findings of the review before the release: odd variables, light first run, stops during imports, colour, `input` of a wrong type, names in errors, `check_returncode()` says what it raises                           | fine    | 2, 5, 6, 7 |     |
| 2026-12-28 | A nested bake stopped as its worker thread started left the thread's command running. A Ctrl-C or SIGTERM that ends a bake command now stops the runs of its threads, late ones too                                   | S1      | 5          |     |
| 2026-12-28 | A stop inside a step hung while the pipe of the end row had no reader. A stop now leaves such a pipe after 1 second, an error still waits for it                                                                      | S1      | 5          |     |
| 2026-12-28 | A stop as the window of a collapsed step started or ended could leave the cursor hidden. The step now always shows it again                                                                                           | S1      | 7          |     |
| 2026-12-28 | A Ctrl-C in the clean-up of the `Popen` of a command that had just ended was lost. The runner's thread now does that clean-up                                                                                         | S1      | 5          |     |
| 2026-12-29 | A Ctrl-C that the caller caught around a collapsed step inside another one showed the cursor while the outer window still ran. Only the step that owns the window shows it again now                                  | fine    | 7          |     |
| 2026-12-29 | After a stopped bake command, a host program that went on had `run()` refused in every thread but the main one. Now only the threads that the command left stay stopped                                               | S3      | 5, 7       |     |
| 2026-12-29 | After a SIGTERM, a bake command waited twice, 7 seconds each, for a command of a thread that could not be stopped. It now waits once, and once more only as the program exits                                         | fine    | 5          |     |
| 2026-12-29 | A Ctrl-C in Python's clean-up of the threads of a command that had just ended was lost. That clean-up now runs on the runner's thread, or while the signals are still recorded                                        | S1      | 5          |     |
| 2026-12-29 | A Ctrl-C that Python dropped while a nested bake started left a command that ignores the signals running. Listed as a nested case, not fixed: shorter gaps between the last signals left a command after two SIGTERMs | S1      | 5          |     |
| 2026-12-29 | After a SIGTERM that the caller caught inside a step, the end row still hung on a pipe that nobody reads. It now leaves such a pipe too                                                                               | S1      | 5          |     |
| 2026-12-29 | A Ctrl-C while a nested bake imports its own modules now ends it by the system. The case stays listed for the imports of a `bakefile.py`, for what bake loads on first use on 3.15 and for programs that are not bake | fine    | 5          |     |
| 2026-12-29 | A SIGTERM during the wait after a Ctrl-C was lost, and the caller got the Ctrl-C's `KeyboardInterrupt`. It now ends the bake command with 143, after the same one wait                                                | S1      | 5          |     |
| 2026-12-29 | Promise 5 is narrower, docs only, settled with the maintainer: what other threads start, queue or run while the bake command runs is not promised, in a program that goes on after its stop                           | failed  | 5          |     |
| 2026-12-29 | A SIGTERM at the start of the wait after a Ctrl-C could leave the recorder's SIGINT handler in a program that went on. The wait now puts the handlers back there too                                                  | fine    | 7          |     |
| 2026-12-29 | A stopped bake command can hang on a pipe that nobody reads when its worker thread was in `run()`. Listed as a limit, settled with the maintainer, not fixed: only bake's own output is left after 1 second           | failed  | 5          |     |
| 2026-12-29 | Outside a bake command, a Ctrl-C can end the interactive command of a worker thread: the first on Python 3.11 and 3.12, a second on newer ones. Listed as a limit, settled with the maintainer, not fixed             | failed  | 5          |     |
| 2026-12-30 | After two quick Ctrl-C, a nested command that ignores the signals ran on: the outer stop's SIGINT and SIGTERM counted as one ask. The SIGTERM in it now counts too, so the next one kills the command                 | S1      | 5          |     |
| 2027-01-01 | Three programs deep, two quick Ctrl-C can leave a command that ignores SIGINT running: the first SIGTERM joins the SIGINT and is not sent on. Listed as a limit, settled with the maintainer, not fixed               | S1      | 5          |     |
| 2027-01-02 | After a timeout, `run()` raised 1 second after the command was over, while a slow screen still got its last lines. It now waits for them, up to 10 seconds after the timeout                                          | fine    | 4          |     |
