# Selection beyond tiers

Type: grilling
Status: open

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
