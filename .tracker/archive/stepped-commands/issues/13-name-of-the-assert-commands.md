# The name of the `assert-` commands

Type: grilling
Status: resolved
Blocked by: 07

## Question

Do `assert-deploy` and `assert-setup-dev` keep their names, or become `check-` or `verify-` commands?

Raised by [Whether `bd` carries a verify member](07-verify-member-of-bd.md). The developer uses "check" for CI and CD work and wants the names to be consistent with the software factory's language.

What the words mean today:

- **check**: the software factory's "automated checks" are "deterministic gates (types, lint, tests) that every run must pass" (`.claude/skills/software-factory/SKILL.md`). The Steering map lists `bake lint` with the kind `check` (`docs/agents/steering.md`). Lint's last phase is `check`, `ci.yml` has a `check-pre-release` job, and the glossary lists bare "check" under Avoid for a Lint step.
- **verify**: not a term in the software factory skill. In the trials it is a phase of `deploy` (`_shape_service.py` on `prototype/stepped-commands`), and the help of `assert-deploy` says "Verify deployment succeeded and is healthy".
- **assert**: bakelib's two commands, `assert-setup-dev` and `assert-deploy`. Each is run after the command it names. Every surveyed service CI calls `bake assert-deploy`, and one personal repo's workflow calls `bake assert-setup-dev` ([patterns from service repos](../research/service-repo-patterns.md), [personal repos](../research/personal-repos.md)).

To decide:

- Is a command that needs a deployed environment, and runs after the merge, a "check" in the factory's sense? An automated check needs only the checkout and gates a PR.
- Do both commands change together, so the pair stays consistent?
- If they change: the Migration, how long the old names stay as deprecated aliases, and which spec carries it (`assert-setup-dev` is outside build and deploy).
- Whether the chosen word becomes a glossary term with a rule for when to use it.

The recommendation from the session that raised it: keep `assert-`, and write the rule down. `check` inspects the repo and can run at any time. `assert-X` is the postcondition of command X, run after X. Under that rule `check-deploy` would put a command that needs a live environment among the commands an agent runs when told to run the automated checks.

## Answer

Resolved on 2026-12-09 with the developer. The commands rename: `assert-deploy` becomes `check-deploy`, `assert-setup-dev` becomes `check-setup-dev`. One word, check, following Matt: the developer chose Matt's vocabulary over the keep-`assert-` recommendation of both research notes, weighing unity with the ecosystem's word over industry precedent.

### Decisions

- **One concept, one word.** A check is a deterministic must-pass gate: same pass or fail every run, free to run unattended, Matt's tier definition ([verify-word.md](../research/verify-word.md), "Matt's course" section). bake spells the one word in three places: a check step inside a command's phases (lint's `check` phase, `ruff-check`, `ty`), a check job in CI (`check-pre-release`), and a **check-X command**, which holds command X's checks and runs after X. The timing the `assert-` prefix used to encode moves into this rule sentence; the suffix carries the subject. The earlier three-role carve (check, assert-X, verify) collapses into one word with forms; the notes keep the analysis as the trail.
- **Names**: the suffix is the command each follows, so the pairing is mechanical. Both rename together.
- **Hard migration**: no aliases, no Migration; the old names go at once, the [ticket 10](10-checkpoint-or-phase.md) treatment. The release note lists the renames. Downstream repos whose CI calls `bake assert-deploy` fix their workflows in their own trackers, out of this map's scope.
- **Placement**: `check-setup-dev` rides the mechanism spec (`_tools.py`, ticket 06 territory; the release note can list it beside ticket 10's renames). `check-deploy` rides the adoption spec, where the command becomes stepped under its new name.
- **Help copy** updates with the rename: "Check that the deployment succeeded and is healthy", no "Verify".
- **Glossary term "Check"**, written with the mechanism spec's first ticket, beside the phase rename's glossary changes (the map defers glossary writes that would name commands src does not ship yet): _a deterministic must-pass gate, same pass or fail every run, free to run unattended; a check step in a command's phases, a check job in CI, and a check-X command, which holds command X's checks and runs after X._ Avoid: assert (the retired prefix), verify (pstack's word for the agent-driven proof, not bake's), validate. The "check (bare)" entry on the Lint step's Avoid list stays. Matt's umbrella phrase "Automated checks" (the factory loop, the steering docs) and the steering kind `check` stay as they are.
- **Verify leaves bake's vocabulary.** It stays pstack's word for driving the real app and proving it ([verify-word.md](../research/verify-word.md)); no bake rule needs it. The guideline from [Whether `bd` carries a verify member](07-verify-member-of-bd.md) (a check that the release landed in `deploy`'s late phase, a check that the deployed thing works in this command) survives under the new name.

### For the adoption seed

- The rename to `check-deploy`, the hard migration, and the guideline above, from this ticket and from 07.
- 07's open items carry over: whether `check-deploy` takes `--version`, and what the base's `check-deploy` returns when no Space fills it.

### Notes

- The research trail: [verify-word.md](../research/verify-word.md) (pstack's verify, Matt's course, the check/assert boundary, the three-role partition this ticket superseded) and [industry-verification-naming.md](../research/industry-verification-naming.md) (the industry survey; its check-deploy warning was about other tools' flag semantics and did not decide the outcome). Both recommended keeping `assert-`; the developer's call overrules them.
- Rename targets in src: `assert_setup_dev` at `src/bakelib/spaces/base/_tools.py:443`, overrides in `spaces/misc/fnox.py` and `spaces/dvc/space.py`; `assert-deploy` stubbed at `src/bakelib/bakebooks/misc/service.py:24`; docs mentions in `docs/site/bakelib/spaces.mdx` and the bakebook README.

## Comments

- 2026-12-10: Two changes to the Decisions above, by the developer.
    - The glossary term "Check" is dropped: `docs/reference/GLOSSARY.md` gains no entry for check, joined command or member command, and only Join stays. "check" is a plain word; the three forms and the Avoid words (assert, verify, validate) stay as naming guidance in the spec. The glossary no longer has a Lint step entry, so the "check (bare)" Avoid line above has nothing to stay on.
    - A check is a must-pass gate, deterministic or not, not only a deterministic one. One meaning covers both, which also matches the Steering map's load kind "check (run by the lint command)" in `docs/agents/steering.md`.
