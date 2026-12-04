# 09: The full foreach demo set

Spec: [foreach commands](../spec.md).

**What to build:** The demo shows every foreach behaviour on the real examples, each scene running the real `foreach` command path and printing the real `bake foreach ...` line, so copying it gives the same output.

**Blocked by:** 02, 05, 06, 07, 08

**Status:** resolved

- [x] Scenes: `foreach` (hello, parallel), `foreach-sequential`, `foreach-verbose`, `foreach-defaults` (update under dry run), `foreach-subset` (foo), `foreach-fail` (check, no fail fast), `foreach-undeclared`, `foreach-lock` (warm).
- [x] Each prints the real `bake foreach ...` line (or `bake -n foreach ...`) that reproduces it.
- [x] `foreach-lock` shows one SubBakebook waiting for the machine lock and a step running alone beside a parallel batch.
- [x] All are in `bake demo all`, which passes or fails each as meant and ends with its success line.
