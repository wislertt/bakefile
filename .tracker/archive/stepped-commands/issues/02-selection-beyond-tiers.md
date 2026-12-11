# Selection beyond tiers

Type: grilling
Status: resolved

## Question

Which selection flags does a stepped command gain, and does `--include` stay strict?

Today: tiers select (`-s`, `-f`, `--tier`, `-a`), `--include` runs only the named steps whatever their tier, `--exclude` drops steps. `--include` does not run the steps a named step waits for.

Open points, with the charting session's recommendations:

1. **The default tier plus an extra step** is not possible today. Recommended: `--also NAME` (repeatable, globs, the same unknown-name error), with `--exclude` still winning. Other names considered: `--with`, `--add`.
2. **Running a step without what comes before it.** The situations found:

    | Situation                                   | Example                                             | What should happen                                           |
    | ------------------------------------------- | --------------------------------------------------- | ------------------------------------------------------------ |
    | The earlier step ran in another job         | an upload-once job on a downloaded `dist/`          | Run alone                                                    |
    | The earlier step is only an order           | lint `check` after `format`                         | Run alone                                                    |
    | The step needs a value from an earlier step | a release needs the image digest                    | It computes the value itself (the map's `self` convention)   |
    | The step needs a context                    | impersonation                                       | [A context that spans steps](04-context-that-spans-steps.md) |
    | The step needs an artifact that is missing  | apply with no saved plan, upload with empty `dist/` | The step fails with a line naming the command to run first   |
    | Resume after a failure                      | a long deploy fails near the end                    | Not covered today                                            |
    | Run up to a point                           | a build without its last checks                     | Not covered today                                            |

    Recommended: `--include` stays strict and there is no `needs=` field, because `after=` means order, not need. Add `--from NAME` and `--to NAME`, which keep the tier selection and cut the plan to that range.

3. How these combine with each other and with `--tier`, and what `--plan` prints for them.

## Answer

Resolved on 2026-12-09 by grilling. Recorded in [ADR 0013](../../../../docs/adr/0013-stepped-commands-order-by-phases.md) (first written as ADR 0025, folded into 0013 by ticket 17). The charting session's recommendations (`--also`, `--from`, `--to`, a strict `--include`) were all dropped.

**The model**: the tiers pick a base, `--include` adds steps, `--exclude` removes steps.

- `--include NAME` adds the named steps to the tier selection, whatever their tier. `--exclude` still wins.
- `--no-tiers` (`-n`, Python argument `no_tiers=True`) starts from no steps, on a command with tiers and on one without. `bake deploy --no-tiers --include upload` runs exactly `upload`.
- `--no-tiers` cannot be used with `-s`, `-f`, `--tier` or `-a`. With no `--include` it is an error, exit code 2, with this line:

    ```
    ✗ --no-tiers selects no step. Add --include NAME, or for a dry run put -n before the command: bake -n deploy.
    ```

- `-n` after the command is `--no-tiers`; before it, the dry run (`bake -n lint -n`). The launcher stops reading global options at the first argument (`src/_bake_launcher/options.py`), as it does for `-v`, `-f` and `-c`. A mistyped `bake deploy -n` is safe only because the empty selection is an error, so the spec states the two rules together.
- `-s`, `-f`, `--tier` and `-a` combine with `--include`. Nothing is silently ignored any more.
- No `needs=` field, and no flag runs a step because another waits for it. A step run without its artifact fails with a line naming the command to run first: a convention the spec states.
- The tally counts as "not run" every step the tiers left out and `--include` did not add back. An excluded step stays uncounted. `--plan` drops its "--include picks the steps" line and shows every tier unselected under `--no-tiers`.

**The situations from the question**:

| Situation                                  | Answer                                                        |
| ------------------------------------------ | ------------------------------------------------------------- |
| The default tier plus an extra step        | `--include NAME`                                              |
| Only one step                              | `--no-tiers --include NAME`                                   |
| The earlier step ran in another job        | `--no-tiers --include NAME`                                   |
| The step needs an artifact that is missing | The step fails with a line naming the command to run first    |
| Resume after a failure, run up to a point  | Not covered, on purpose: `--include` or `--exclude` and globs |

**Not adopted**: `--also`, `--only`, `--from` and `--to`, `--resume`, `needs=`, an error for tier flags next to `--include`. The reasons are in the ADR.

**A breaking change**: `--include` keeps its name and changes meaning, so there is no alias and no transition period. It ships in the beta, named in the release notes. Callers found on 2026-12-09: zerv's tests (12 calls of `include=`, all with `slow=1`), and bakefile's own docs, tests and one shipped migration. No workflow in a local repo passes `--include` to bake.

No glossary term was added.
