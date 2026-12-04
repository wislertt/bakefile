# 06: Named lint steps

**What to build:** `bake lint` runs named **lint steps**, each in the fast or slow tier and slow unless its Space marks it fast. A project moves, drops or adds a step by name instead of overriding a lint method (spec: Lint steps, user stories 2, 3, 17 to 23).

**Blocked by:** 02

**Status:** resolved

- [x] `_get_lint_steps()` returns an ordered mapping of step name to a step value with a tier and what it runs; child Spaces extend it with `super()` and it runs in base order
- [x] The step value's tier defaults to slow
- [x] Every Space's lint is converted; existing steps keep their current tier (Mintlify `docs-check` stays slow from 02)
- [x] `_lint_fast` and `_lint_slow` are removed
- [x] `bake lint` runs fast steps, `bake lint --slow` runs all
- [x] Dry-run tests show: tier selection, base order, moving a step to slow, dropping a step, adding a repo step
- [x] Docs describe lint steps; release notes list `_lint_fast` and `_lint_slow` as removed

## Comments

- `LintStep` is a frozen dataclass (`run: Callable[[], object]`, `tier: Literal["fast", "slow"] = "slow"`) in `bakelib/spaces/base/lint_step.py`, exported from `bakelib`. Conditional steps (drift check, mise toml-sort, standalone `bakefile lint`, Node lint script) are always in the mapping and no-op when they do not apply, so a name is always there to `del` or move.
- Node already splits `stray-lockfiles` (first, before the base steps, as before) and `lint-script`; 07 adds the typecheck step and settings.
- The repo's own `bakefile.py` moves its locked-pins guard to a slow `locked-pins` step.
