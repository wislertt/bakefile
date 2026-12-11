# 04: Lazy-init steps

Status: ready-for-agent

**What to build:** a bakebook declares heavy or side-effect work as lazy-init steps in a `Steps` collection from a second overridable hook. The base collection holds one step, `lazy_setup_logging`, which runs the bakebook's logging set-up. A child places a step before it (data-kit's stdout noise suppression) with `after=` on that step, or after it by declared order. `lazy_init()` runs the collection. A lazy-init step that returns Warn shows a warning naming the step and the reason, then carries on; Skip is quiet; an exception fails the command. A bakebook that overrides no lazy-init hook does not load the step engine. See the spec's Lazy-init steps and Outcomes decisions.

**Blocked by:** 01 (slim step type and how init steps run), 03 (`lazy_setup_logging`, which the base step calls)

- [ ] Lazy-init steps run from `lazy_init`, after `lazy_setup_logging` by default
- [ ] A child can place a step before `lazy_setup_logging`, and add, replace or remove steps by name; a wrong name raises `StepsError`
- [ ] Warn shows a warning naming the step and reason, and later steps still run
- [ ] Skip is quiet, and later steps still run
- [ ] A raising lazy-init step fails the command, and the `lazy_init` guard stays unset
- [ ] A lazy-init step that sets a run-only field raises when declared
- [ ] An old-style `lazy_init()` override without `super()` keeps its own behaviour
- [ ] A bakebook that overrides no lazy-init hook does not import the step engine (startup test)
- [ ] Glossary gains **Lazy-init step**; the Step entry notes that it prints no pass or fail line
- [ ] Bakebook README describes lazy-init steps
