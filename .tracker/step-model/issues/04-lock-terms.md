# 04: Lock terms

Type: grilling

Status: resolved

## Question

Confirm the names for the two lock reaches: `lock=` for "not at the same time within this bakebook's run" and `machine_lock=` for "not at the same time anywhere on this machine" (a file lock). Alternatives weighed in ticket 01's research: `resource=` / `uses=` (CTest, Gradle), one `lock=Lock(name, scope=...)`. Also settle the glossary wording for step, tier, step lock, and what replaces "Fixed-point step".

Update from ticket 02: the model is now priority numbers with steps alone by default, and lint needs no lock. First decide whether an in-run `lock=` is still needed at all (two `parallel=True` steps of one priority that must not overlap can simply drop the flag), then name what remains; `machine_lock=` still has real cases (`brew`, `rustup`, prompting steps). Glossary wording now also covers priority, the per-command ladder and `parallel`.

## Settled before this ticket (2026-12-02, while reviewing the step runner prototype)

Backed by a tool survey (CTest, Bazel, Gradle, Ninja, Make, Cargo, pre-commit, prek, lefthook, Nx, Turborepo, Go, JUnit, the CI systems): [lock and exclusivity terms](../research/lock-and-exclusivity-terms.md).

- **`parallel` stays**, `bool`, default `False`. Its reach is one run: it says nothing about other bake processes, and the glossary entry must say so. Go's `t.Parallel()` has the same shape (serial by default, opt in, scope "a single test binary"). `serial` / `exclusive` would be default-true booleans.
- **No in-run named lock.** `lock=` is dropped: with alone-by-default, a step that conflicts with another simply does not set `parallel`.
- **`machine_lock: str | None = None`**, the user's choice of name (`machine_lock="brew"`). A second holder of the same name waits, in any bake process of this user on this machine. It is named so `brew` and `rustup` steps do not block each other; every cross-process mechanism surveyed is named. Rejected: `lock` (hides the reach), `resource_lock` (in-run to CTest and JUnit readers), `global_lock`, `file_lock`, `concurrency_group`.
- **Why it is needed:** foreach runs one bake process per SubBakebook, so `parallel=False` in one process says nothing to the next. A step that writes its own repo is safe across SubBakebooks without it. `rustup` has no protection against a second concurrent run, and `brew` fails with "already locked" instead of waiting. `mise` and `uv tool` wait on their own file locks and need no `machine_lock`.

Still open, for this ticket:

- Mechanism details: proposed `filelock.FileLock` (OS lock, released if the process dies) in a per-user state directory, a "waiting for lock" line, never the soft lock; what a step holding the lock does when it starts bake again (mise exports a marker so the child does not wait on its parent); whether a waiting step keeps its concurrency slot.
- **Prompting steps:** proposed as a separate `interactive: bool`, not a lock name (lefthook, go-task, Ninja's `console` pool). Its reach is the terminal, not the machine.
- **Nested SubBakebook directories:** proposed for foreach, not the step model: never run an ancestor and its descendant at once, deepest first.
- Glossary wording: step, tier, priority, the per-command ladder, `parallel`, alone, machine lock, and what replaces "Fixed-point step".

## Answer

Settled with the user on 2026-12-02. Adds to "Settled before this ticket" above (`parallel` stays, no in-run `lock=`, `machine_lock: str | None = None`). Tool facts are in [lock and exclusivity terms](../research/lock-and-exclusivity-terms.md).

### Machine lock mechanism

- **Library:** `filelock.FileLock`, the OS lock (`flock` on macOS and Linux, `LockFileEx` on Windows), added as a runtime dependency of bake. Never `SoftFileLock`.
- **Location:** `<cache dir>/bake/locks/<name>.lock`, where the cache dir is `XDG_CACHE_HOME` or `~/.cache` (as `src/bake/manage/script_envs.py` resolves it). The file stays on disk after release. Reach: every bake process of the current user on this machine; two users do not block each other.
- **Waiting:** no timeout, Ctrl-C is the way out. A real `brew upgrade` can hold the lock for 20 minutes, so a fixed limit would fail healthy runs.
- **The waiting line names the holder** and repeats with the elapsed time (about every 30 seconds): `waiting for machine lock "brew": held by pid 4312 (bake update in ~/repos/zerv), 2m 30s`. The holder writes its pid, command and folder when it takes the lock. The waiter re-reads them on each repeat and, if that pid is not alive, prints `held by another bake process` without details.
- **The pid is text for the message only.** Who gets the lock is decided by the OS lock alone.
- **Tested on macOS with filelock 4.3.2:** a holder killed with `kill -9` frees the lock at once, also while a command it started is still running. A lock cannot go stale from a dead process; a holder that is alive but stuck (a forgotten sudo prompt) keeps it, which is what the holder line is for.
- **To verify when implementing:** keep the holder details in a file beside the lock file, not inside it; `filelock` is believed to truncate the lock file on each acquire attempt. OS file locks are unreliable on a network home directory (NFS), untested.
- **A lock holder that starts bake again is not supported.** No environment variable, no re-entrancy. The spec states the rule: a step holding a machine lock must not start a bake that takes the same lock. If one does, the inner run waits and the holder line shows why. (The user: a parent holding `brew` while its child takes `brew` again is a design mistake.)
- **A waiting step keeps its concurrency slot.** It only matters for a step with both `parallel=True` and a `machine_lock`, which no known step is.

### Prompting steps

`interactive: bool = False` on a step, for a step that may prompt (a `brew` sudo password, gcloud auth, fnox secrets):

- It cannot also set `parallel=True`: an error when the steps are built.
- The runner shows it as an open block with the real terminal attached, not as a collapsed row (`ctx.run(interactive=True)` refuses `collapse`).
- It takes no cross-process lock. Its reach is the terminal, not the machine. Under foreach a child has no terminal, so the step runs without one and the tool decides, as `brew` does in CI.

### Nested SubBakebook directories

Not decided here: moved to the map's Not yet specified, under foreach.

### Glossary wording

Recorded here; `GLOSSARY.md` is edited when the step model is implemented, since today's code still has the fixed-point hooks and no machine lock. "Ladder" is not a glossary word: it was used for both tiers and priorities.

- **Step** (widened): a named, timed unit of a command's work with its own pass or fail line. "stage" comes off its avoid list.
- **Stepped command** (new): a command built from a set of named steps that a project can add to, replace or drop by name (lint, setup-dev, update).
- **Lint step**: stays, as a step of `bake lint`.
- **Tier**: whether a step runs. Each stepped command has its own ordered tiers (lint: fast, slow; setup-dev and update: project, tools, platform), and a run selects how far up it goes.
- **Priority**: when a step runs. A number; lower runs first, equal numbers keep the order the steps were declared in.
- **Stage**: a named priority of one stepped command (lint: pre-format, format, check), so Spaces that do not know each other can place steps relative to the same named moment. _Avoid_: fixed-point step, hook, ladder.
- **Fixed-point step**: entry deleted; stages replace it.
- **Parallel step**: a step marked safe to run at the same time as the other parallel steps of its priority, within one run. A step not marked parallel runs alone: no other step of that run executes meanwhile. It says nothing about other bake processes.
- **Machine lock**: a name a step holds while it runs, shared by every bake process of the current user on the machine; a second step asking for the same name waits. For steps that change state outside the project, such as `brew` or `rustup`. _Avoid_: lock (bare), global lock, resource lock.
- **Interactive step**: a step that may prompt. It runs alone and is shown with the terminal attached, not folded to one line.
