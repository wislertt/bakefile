# Migrations: stateless checks in the lifecycle, expiry enforced by the owner's lint

When a Space stops wanting something it once put in a project (a tool it added with `mise use`, a config file it no longer reads), nothing removed it. A Space now ships a Migration for that: a `Migration` subclass with `expires`, `description`, a read-only `check` and an `apply`, returned from `_get_migrations()` and composed through `super()`.

- **Stateless.** Nothing records which Migrations ran. `check` reads the project itself, so a Migration is idempotent and works without git or a lock entry.
- **No command.** Migrations are rare, so they run inside existing commands: `lint` fails while one is pending (so CI and the git hook catch a repo that skipped `update`), and `setup-dev` and `update` apply them.
- **Expiry enforced only by the owner's lint.** A downstream repo never breaks because of a date: `bake lint` fails on an expired Migration only when its class is defined in the repo being linted.
- **A dead opt-out fails.** A project drops a Migration with `del migrations["<key>"]`; once upstream removes it, the `KeyError` from `collect_migrations()` fails naming the key, so the dead line surfaces at the upgrade that removed it.
- **No built-in subclasses.** Leftovers vary too much to generalise, and each built-in would be public API.

## Considered Options

- **A declarative list such as retired mise tools.** Rejected: it fits one case only; leftovers take many forms.
- **Callables (`check`/`apply` closures over `self.ctx`).** Rejected: the read-only and dry-run contract would live at each call site, and reusable cases need `ctx` at construction.
- **A "migrations run" list in `bake.lock`.** Rejected: a second source of truth that goes stale when a project is edited by hand.
- **A public `bake migrate` command.** Rejected as surface for something rarely run.
- **`pop(key, None)` or a `skip_migrations()` helper to opt out.** Rejected: `pop` leaves dead opt-outs forever, and a helper is needless API over plain `del`.
- **Expiry by bakefile version, or a runtime warning after the date.** Rejected: a date is simpler to set at release, and runtime effects would break or nag downstream repos for a decision that belongs to the Space author.
- **A public `assert_no_expired_migrations` test helper.** Rejected: a Space author had to remember to call it. Lint in the owning repo needs nothing.
- **Scanning every imported `Migration` subclass in lint.** Rejected: it depends on what happens to be imported, and test-defined subclasses would leak into lint runs in the same process.
