# One `bakefile.py` per run: nearest, then global, no merging

`bake` and `bakefile` load exactly one `bakefile.py` per run: the nearest one walking up, else the Global `bakefile.py`. A command missing from the chosen Bakebook is an error, not a lookup in the next layer. People will rely on the fallback, so removing it later would break them.

## Considered Options

- **Mise-style layering**, where every config from the current directory up to global is merged and a closer task shadows a farther one. Rejected: mise merges cheaply because its tasks are TOML data. A Bakebook is live Python imported under the fixed module name `bakefile`, and layers can need different environments (a Bakefile-level global next to a Project-level repo file), so merging would mean one subprocess per layer and routing each command to the layer that defines it. just and go-task also pick a single file.
