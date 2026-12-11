# The word "verify": pstack's usage and the standard senses

Written on 2026-12-09 for [The name of the `assert-` commands](../issues/13-name-of-the-assert-commands.md). Companion note: [how the industry names verification commands](industry-verification-naming.md).

## What verify means in pstack

pstack (the skill suite in `~/.claude/skills`) uses verify as its strongest proof word, and always about the real thing, never the checkout alone:

- **`verify-<app>` skills** (`create-verification-skill`): a project-local skill that "drives the real app the way a user does" and captures evidence: launch, one read-only doctor check, drive, evidence, cleanup. `setup-pstack` step 7 offers one "so agents can drive the app the way a user does and prove changes work". `poteto-help`: without one, "agents have no scripted way to drive the app" and prove "UI/CLI/service behavior".
- **Formal verification skills** (`create-formal-verification-skill`): run a model checker or prover so a property holds for "every case in a stated scope", beyond what tests reach.
- The upkeep loops (`maintain-verification-skill`, `maintain-formal-verification-skill`) keep both honest.

The smaller words sit inside it. A **check** is one read-only inspection: the doctor is "one read-only check that answers 'is this instance worth driving?'", and poteto-mode wants work units that "each end in a check". A **test** "checks the cases that someone thought to write", while formal verification "checks every case". **Assert** is the test-writing verb: "Assert what the code's users can observe" (poteto-mode).

So pstack's ladder is: assert (one must-hold statement in a test), check (one read-only inspection), test (the written cases), verify (the proof that the real app or the property holds). Verify is an activity an agent performs by driving or proving, not a gate a pipeline runs.

Consequence for the naming: bake commands and pstack skills live in the same repos and are invoked by the same agents. A `bake verify-deploy` would sit beside a project's `verify-<app>` skill with an overlapping meaning (both prove the running thing works) but different mechanics (a stepped command versus a skill that drives the app). Keep or rename, the two vocabularies get read together.

## The standard senses

- **Verify** (ISO 9000:2015 "verification"): "confirmation, through the provision of objective evidence, that specified requirements have been fulfilled". The V-model reads it as "did we build the thing right": check the artifact against its spec.
- **Validate** (same standard, "validation"): confirmation that "the requirements for a specific intended use" are fulfilled: "did we build the right thing", fit for real operation.
- **Assert** (programming): a predicate that must hold and fails loudly when it does not. An assertion is a statement, not an activity.

The verification/validation split is about which requirements you compare against, not where you run: both senses can inspect the checkout. Tools do not honor the split consistently; the industry note surveys that.

## Bearing on ticket 13

- Nothing in the developer's own toolchain reserves verify for repo-only work. pstack's verify is live-app proof, which is `assert-deploy`'s sense exactly.
- Check is the small read-only inspection everywhere it appears: pstack's doctor, the factory's automated checks, poteto-mode's unit-ending check.
- Assert has a clean, unclaimed sense, the must-hold statement. Neither pstack nor the factory skill uses assert for anything else, so an `assert-` prefix collides with nothing in it.

## The boundary between check and assert-X (settled with the developer, 2026-12-09)

The line is not where a thing runs (tests also need an installed environment). It is what it gates:

- **A check gates the code**: types, lint, tests. Same tree, same answer, every run, no history needed. It answers "is this code good?".
- **`assert-X` gates an event**: "did X leave the world in the state X promises?" It runs only after X and fails on the state the world was left in, so its result depends on history (the rollout did not land, the environment's tools are wrong).
- **Verify is the activity both perform**, so it carves no joint and names nothing: a `verify-deploy` beside checks named lint and test adds no information. It stays a verb in help text and prose ("Verify deployment succeeded and is healthy"), never a noun in a command name.

`assert-setup-dev` shows the shape: its body is checks (the tool doctor plus lint and test), its role is the postcondition of `setup-dev`. The name names the role.

## assert-* and pstack's verify-*: same job, different names (settled with the developer, 2026-12-09)

The job is the same. `assert-deploy`'s steps (end-to-end tests, smoke requests against the deployed thing) drive the deployed app the way a user would, which is what a pstack `verify-<app>` skill does against a locally launched one. The overlap exists whichever name bake uses; the collision argument is about names, not jobs. Three roles, three names:

- **check**-work (lint, test): deterministic gates on the code, CI, pre-merge.
- **`assert-X`**: the deterministic gate on release X, CI, post-merge, unattended, a pass/fail line.
- **`verify-<app>`** (pstack): the agent-driven skill, dev loop, interactive, evidence captured for a human.

With `assert-`, every name carries its mechanics: "run assert-deploy" names the bake command, "verify the app" names the skill, and the two complement each other (the skill documents how to drive the app; the command packages the deterministic subset of those drives as CI steps). With `verify-deploy`, one name root covers two tool families with overlapping jobs, and an agent told to "verify the deployment" can misroute to the interactive skill and drive a local app instead of running the gate against the live deployment.

## Matt's course: check and verify are two different axes (2026-12-09)

Read from the developer's local copy of Matt Pocock's AI Coding Crash Course (`~/vault/repos/wislertt/ai-coding-crash-course/`). The factory skill's "three brakes" section is the distillation of the course's ladder.

- **Check** is a cost-and-determinism tier ("Three Levels Of Checks", `06-shipping/12-enforcing-your-coding-standards.md`): "Automated checks are linting, typecheck, and unit tests. They matter because they are deterministic. The agent can run them and always get back the same pass or fail... They cost you no tokens to run." The ladder is automated checks (mechanical failures, free) under automated review (judgement-shaped problems, tokens) under human review (attention). The defining property is determinism and zero token cost, not checkout-only; the examples happen to inspect the checkout.
- **Verify** is a closeness-to-reality tier ("Verification methods", `06-shipping/08-executing-your-tickets-solution.md`): "type checking is sort of checking the correctness of the code, tests is checking how it performs at runtime. But we don't really have a way for it to verify a running application. For that, you could use something like the Chrome DevTools MCP server... There's even agent-browser as well." Same lesson: "verification loops can absolutely eat tokens". Lesson 05 lists verify as an activity to name in a skill ("reseed, verify, typecheck").
- **pstack's `verify-*` skills are that missing tier, packaged**: drive the real app, capture evidence, upkeep loops because proofs rot. Course and stack are one ecosystem: the course names the gap, pstack fills it, and both reserve verify for the agent-driven proof of a running application.

So check and verify are not synonyms or rivals; they are two axes. A check is defined by determinism and cost; verification by how close to reality the proof gets and what driving it costs.

Bearing on ticket 13: `assert-deploy`'s steps are checks by the first axis (deterministic, free, unattended, same pass/fail) whose fixture is a deployed environment, and verification-shaped by the second (they drive the running thing), but not verification in Matt's sense, since nothing burns tokens driving them: CI calls a fixed command. That slot, a deterministic post-deploy gate called by name, is unclaimed in the course and in pstack. `assert-X` claims it while both of Matt's words keep their meanings: check stays the free mechanical tier (`lint`, `test`, and the steps inside assert commands), verify stays the agent-driven proof of a running app. A `check-deploy` would read as a lint-shaped gate; a `verify-deploy` would claim the tier pstack already owns, with the wrong mechanics.

## Resolution (2026-12-09)

The developer chose to unify on check, following Matt's vocabulary, over this note's and the industry note's keep-`assert-` recommendation. `assert-deploy` becomes `check-deploy` and `assert-setup-dev` becomes `check-setup-dev`, hard migration with no aliases. The analysis above stands as the trail; the outcome is one word: check covers both the tier and the command form (a check-X command holds command X's checks and runs after X), and verify stays outside bake's vocabulary entirely. The full decisions are in the ticket's Answer.
