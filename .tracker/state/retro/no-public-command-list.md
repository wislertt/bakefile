# `Bakebook` has no public list of its commands

Label: Navigation
Seen: 2026-12-21

`src/bake/bakebook/bakebook.py` has only `_registered_commands` and `_app`, so command-set tests read a private name.
