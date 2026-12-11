# Prove a test bites by mutation

Label: Repeated work
Seen: 2026-12-09
Missed: 0

Proving a pinning test catches the bug took a hand-rolled mutation, twice: patch `src/bakelib/managed_content/engine.py`, run one test, `git checkout --`. No command runs a mutation check.
