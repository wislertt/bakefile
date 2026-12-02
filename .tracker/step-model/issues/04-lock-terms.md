# 04: Lock terms

Type: grilling

Status: open

## Question

Confirm the names for the two lock reaches: `lock=` for "not at the same time within this bakebook's run" and `machine_lock=` for "not at the same time anywhere on this machine" (a file lock). Alternatives weighed in ticket 01's research: `resource=` / `uses=` (CTest, Gradle), one `lock=Lock(name, scope=...)`. Also settle the glossary wording for step, tier, step lock, and what replaces "Fixed-point step".

Update from ticket 02: the model is now priority numbers with steps alone by default, and lint needs no lock. First decide whether an in-run `lock=` is still needed at all (two `parallel=True` steps of one priority that must not overlap can simply drop the flag), then name what remains; `machine_lock=` still has real cases (`brew`, `rustup`, prompting steps). Glossary wording now also covers priority, the per-command ladder and `parallel`.

## Settled before this ticket (2026-12-02, while reviewing the step runner prototype)

Backed by a tool survey (CTest, Bazel, Gradle, Ninja, Make, Cargo, pre-commit, prek, lefthook, Nx, Turborepo, Go, JUnit, the CI systems).

- **`parallel` stays**, `bool`, default `False`. Its reach is one run: it says nothing about other bake processes, and the glossary entry must say so. Go's `t.Parallel()` has the same shape (serial by default, opt in, scope "a single test binary"). `serial` / `exclusive` would be default-true booleans.
- **No in-run named lock.** `lock=` is dropped: with alone-by-default, a step that conflicts with another simply does not set `parallel`.
- **`machine_lock: str | None = None`**, the user's choice of name (`machine_lock="brew"`). A second holder of the same name waits, in any bake process of this user on this machine. It is named so `brew` and `rustup` steps do not block each other; every cross-process mechanism surveyed is named. Rejected: `lock` (hides the reach), `resource_lock` (in-run to CTest and JUnit readers), `global_lock`, `file_lock`, `concurrency_group`.
- **Why it is needed:** foreach runs one bake process per SubBakebook, so `parallel=False` in one process says nothing to the next. A step that writes its own repo is safe across SubBakebooks without it. `rustup` has no protection against a second concurrent run, and `brew` fails with "already locked" instead of waiting. `mise` and `uv tool` wait on their own file locks and need no `machine_lock`.

Still open, for this ticket:

- Mechanism details: proposed `filelock.FileLock` (OS lock, released if the process dies) in a per-user state directory, a "waiting for lock" line, never the soft lock; what a step holding the lock does when it starts bake again (mise exports a marker so the child does not wait on its parent); whether a waiting step keeps its concurrency slot.
- **Prompting steps:** proposed as a separate `interactive: bool`, not a lock name (lefthook, go-task, Ninja's `console` pool). Its reach is the terminal, not the machine.
- **Nested SubBakebook directories:** proposed for foreach, not the step model: never run an ancestor and its descendant at once, deepest first.
- Glossary wording: step, tier, priority, the per-command ladder, `parallel`, alone, machine lock, and what replaces "Fixed-point step".
