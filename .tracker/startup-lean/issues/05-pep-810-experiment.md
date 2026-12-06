# 05: PEP 810 lazy imports for 3.15+ targets, time-boxed experiment

Status: ready-for-agent
Blocked by: None (can start immediately)

Spec: [../spec.md](../spec.md), "PEP 810 experiment".

## What to build

A recommendation with evidence, not shipped behaviour. Time-boxed to one working session. On a 3.15+ target Python, run the re-invoked process in three modes: lazy imports off, all, and a filter limited to bake's packages and known dependencies (`-X lazy_imports` or `sys.set_lazy_imports_filter`). Compare module counts, paired timing and behaviour on the startup e2e matrix and `bake bench-startup`. Look for side effects that change when deferred: loguru setup (ADR 0020), settings reading the environment, import-time registration in a user's `bakefile.py`, and errors that move from import to first use. Nothing changes on 3.11 to 3.14.

## Acceptance criteria

- [ ] Results for the three modes recorded in the comments: module counts, paired timing, and every behaviour difference found (review's first check: identical output in 8 cases, 480 to 304 modules, 62 to 89ms less CPU).
- [ ] A recommendation: adopt, adopt with a filter, or drop, with the reason.
- [ ] If adopting: an ADR draft and a follow-up ticket for shipping it; nothing shipped in this ticket.
- [ ] A note on what the result means for ticket 06's scope.

## Comments
