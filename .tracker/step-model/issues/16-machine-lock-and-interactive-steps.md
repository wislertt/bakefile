# 16: Machine lock and interactive steps

Spec: [step model](../spec.md). Decision detail: [Lock terms](04-lock-terms.md).

**What to build:** Two bake processes on one machine never run a step with the same machine lock at once: the second waits and says who holds it. A step that may prompt runs alone with the terminal attached.

**Blocked by:** 14

**Status:** resolved

- [x] A step with `machine_lock="name"` holds an OS file lock (`filelock.FileLock`, never the soft lock) while it runs; `filelock` is a runtime dependency of bake.
- [x] The lock file is in a `bake/locks` folder under the user's cache directory, one per name, and stays on disk after release. Two names do not block each other.
- [x] A waiter has no timeout and prints a line naming the holder's pid, command and folder, repeated about every 30 seconds with the elapsed time; when that pid is not alive it says `held by another bake process`.
- [x] The holder's details are in a file beside the lock file and take no part in who gets the lock.
- [x] The lock is free at once when its holder is killed.
- [x] An interactive step is shown as an open block with the terminal attached, never collapsed, and runs with no terminal when there is none.
- [x] `GLOSSARY.md` has Machine lock and Interactive step. The docs state that a step holding a machine lock must not start a bake that takes the same lock.
- [x] The lock is unit tested on its own against a temp cache directory; the feature is tried for real with a temporary `bakebook2`, removed afterwards.

## Comments

- The lock is `src/bakelib/spaces/base/machine_lock.py`: `machine_lock(name, *, command=None, folder=None, repeat_seconds=WAIT_REPEAT_SECONDS, say=None)` is a context manager, and `machine_locks_dir()` resolves `<cache dir>/bake/locks`. It opens its own `FileLock` on every call and keeps no state, so it is safe to call from a worker thread: two threads of one process asking for one name wait for each other like two processes do (tested). The waiter polls and holds nothing else while it waits, so a waiting step keeps its concurrency slot.
- The runner's part is `_run_step(ctx, step)` in `step_runner.py`, which wraps `step.run()` in the step's machine lock. It runs inside the step's row, so the waiting line shows in that step and the wait counts in its time. Ticket 15's batch worker should call `_run_step` instead of `step.run()`. An interactive step is passed `collapse=False` in `_run_alone`.
- A dry run takes no machine lock: it changes nothing on the machine, and the plan tests of tickets 17 and 18 then never touch a lock file.
- `tests/unit/conftest.py` has an autouse `isolate_machine_locks` fixture that points `machine_locks_dir` at a temp folder, so no unit test waits on, or blocks, a real bake on the machine. A test of the real resolver patches it back (`cache_home` in `test_machine_lock.py`).
- The waiting line goes out through `console.info`, so ticket 15's rule (info from inside a step goes into its row) applies to it without a change here. The first line has no time; the repeats add it in the format of the step rows (`2m30s`, not the `2m 30s` of ticket 04's example).
- Holder details: `<name>.holder` beside `<name>.lock`, JSON with `pid`, `command` (`bake` plus the process's arguments) and `folder` (the working folder, with `~` for home). Written whole through a rename after the lock is taken, removed before it is released. A killed holder leaves its file; the next waiter then finds a dead pid and prints `held by another bake process`, and the next holder overwrites it.
- On "holder details survive beside the lock file": they do, and with filelock 4.3.2 on macOS they would also have survived inside it. A lock file with text in it kept that text through a failed attempt by a second process, a release, and a take and release by a second process, and the unix code opens it without `O_TRUNC`. The separate file is kept anyway: it is what the decision says, and it does not depend on filelock leaving the lock file's content alone in later versions.
- Two `FileLock` arguments matter in filelock 4: `fallback_to_soft=False`, since the default falls back to a soft lock on a filesystem without `flock`, and `preserve_lock_file=True`, since the Windows lock otherwise deletes its file on release. Both need filelock 4, so the floor is `filelock>=4.3.2`, the version tested.
- A machine lock name must be a plain file name (letters, digits, `.`, `_`, `-`), checked when the lock is taken, not when the step is built.
- "With the terminal attached" is the step's own `ctx.run(cmd, interactive=True)`, as `setup_brew` already does. The runner only keeps the step an open block; it does not turn every command of an interactive step into an interactive one.
- Real trial with a temporary `bakebook2` and two `bake -b bakebook2 lint` processes: the second printed the holder line, repeated it at 30.0s, and ran when the first ended; after `kill -9` of the holder it ran within the next poll, while the `sleep` the holder had started was still running; a step with another lock name did not wait. The trial had no terminal, so it showed the interactive step running without one; its open block on a terminal is covered by the unit test only.
- The pid check on Windows (`OpenProcess` and `GetExitCodeProcess`, since `os.kill(pid, 0)` is a Ctrl-C event there) is untested: no Windows machine here. OS file locks on a network home directory are still untested too.
