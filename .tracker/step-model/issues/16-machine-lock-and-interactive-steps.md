# 16: Machine lock and interactive steps

Spec: [step model](../spec.md). Decision detail: [Lock terms](04-lock-terms.md).

**What to build:** Two bake processes on one machine never run a step with the same machine lock at once: the second waits and says who holds it. A step that may prompt runs alone with the terminal attached.

**Blocked by:** 14

**Status:** ready-for-agent

- [ ] A step with `machine_lock="name"` holds an OS file lock (`filelock.FileLock`, never the soft lock) while it runs; `filelock` is a runtime dependency of bake.
- [ ] The lock file is in a `bake/locks` folder under the user's cache directory, one per name, and stays on disk after release. Two names do not block each other.
- [ ] A waiter has no timeout and prints a line naming the holder's pid, command and folder, repeated about every 30 seconds with the elapsed time; when that pid is not alive it says `held by another bake process`.
- [ ] The holder's details are in a file beside the lock file and take no part in who gets the lock.
- [ ] The lock is free at once when its holder is killed.
- [ ] An interactive step is shown as an open block with the terminal attached, never collapsed, and runs with no terminal when there is none.
- [ ] `GLOSSARY.md` has Machine lock and Interactive step. The docs state that a step holding a machine lock must not start a bake that takes the same lock.
- [ ] The lock is unit tested on its own against a temp cache directory; the feature is tried for real with a temporary `bakebook2`, removed afterwards.
