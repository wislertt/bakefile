# Design principles: `DesignPrinciplesFactory`

This part of the Factory design covers the file the optional `DesignPrinciplesFactory` manages and what the class fills in base files. The principles cited by number are in `src/bakelib/factories/README.md`.

It fills no slot, so a bakebook lists it or leaves it out, in any base order.

## `docs/reference/design-principles.md`

- **Why managed:** the job of the doc, the test a rule passes to enter it, and the retro step that prunes it are the same in every repo that lists the class. The rules are the repo's own.
- **Audience:** humans and agents.
- **Load:** pointed, before grilling, writing a spec, or choosing an approach. `CODING_STANDARDS.md` is read at Implement and Automated review, after the shape of a change is chosen, so it is too late for these rules.
- **Budget:** 6,000 characters (`principles_char_limit`), bake's text included.
- **Guarded by:** the `design-principles` lint step (the budget, and the area pointers below).

| Part                                  | Owner                     | Kind     | Filled by     |
| ------------------------------------- | ------------------------- | -------- | ------------- |
| Title, and what a rule needs to enter | `DesignPrinciplesFactory` | fixed    | template      |
| The rules                             | repo                      | editable | block `rules` |

- **Two layers.** A rule for one area stays in the Principles section of that area's README. The doc says so once and lists no area docs, since `AGENTS.md` points to each.
- **The pointers are checked.** The lint step fails on a tracked `README.md` with a `## Principles` heading and no pointer in `AGENTS.md`, because no agent would reach those rules. The step counts the README's path in backticks as a pointer, as the `steering` step does.
- **Each rule names its areas.** That shows it passed the two-area test, and it gives the retro something to check.

## What it fills in base files

| File                      | Text                                                         | Seam                       |
| ------------------------- | ------------------------------------------------------------ | -------------------------- |
| `AGENTS.md`               | the pointer, under Read before                               | `_get_agents_pointers()`   |
| `docs/agents/steering.md` | the Steering map row                                         | `_get_steering_rows()`     |
| `docs/agents/steering.md` | the home of a design rule, in "Which home for which content" | `_get_content_homes()`     |
| `docs/agents/steering.md` | the retro step, after Prune                                  | `_get_retro_prune_steps()` |

- **The retro reads the whole doc every time.** It is small, and nobody reports a rule that is merely unused (principle 10).
- **No debrief label of its own.** Human correction and Stale steering route to the doc, as they do to `docs/adr/`, because a design rule usually shows up as a maintainer's correction.
