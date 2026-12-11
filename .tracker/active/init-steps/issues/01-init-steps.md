# 01: Init steps on a Bakebook

Status: ready-for-agent

**What to build:** a bakebook, or a chain of Space and mixin layers, declares its init work as named init steps in a `Steps` collection with the default phases set, resolve and validate. A child gets its parent's collection from an overridable hook through `super()` and adds, inserts after, replaces or removes steps by name; a wrong name raises `StepsError`. Init steps run one at a time in phase order when the bakebook is constructed, for every env. A bakebook that declares none behaves as today and does not load the step engine. See the spec's Init steps, Outcomes, Step type and No step engine at startup decisions.

**Blocked by:** None (can start immediately)

- [ ] Init steps from every layer run in phase order: every set before any resolve, every resolve before any validate, declared order within a phase unless `after=` says otherwise
- [ ] A child can add, insert after, replace and remove a parent's init step by name; a wrong name raises `StepsError`
- [ ] An init step's exception comes out of construction unchanged
- [ ] An init step that returns Skip or Warn raises `StepsError` naming the step and saying those outcomes are allowed only in lazy-init steps
- [ ] An init step that sets a run-only field (tier, parallel, machine lock, interactive, nested rows) raises when declared
- [ ] Init steps print no pass or fail lines
- [ ] With EnvBakebooks, init steps run once for every env when `get_bakebook()` builds them
- [ ] A bakebook that overrides no init-step hook does not import the step engine (startup test)
- [ ] A test ports the POC's Cloud Run chain shape (insert before a parent's set step, replace a parent's piece) and shows the workaround-free result
- [ ] Glossary gains **Init step**; the Step entry notes that init steps print no pass or fail line
- [ ] ADR: init steps run at construction for every env, and why (bad config in any env fails at load)
- [ ] Bakebook README describes init steps
