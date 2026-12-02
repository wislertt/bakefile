# 02: DAG step runner prototype

Type: prototype

Status: open

## Question

Does a dict of named steps with `after=` / `before=` edges, run by `graphlib.TopologicalSorter`, hold up on the real `bake lint`? Build a throwaway runner (edges, `lock=`, `--concurrency`, collapsed per-step output, summary line, keep-going) behind a `bakebook2` (see AGENTS.md) and react to it: is ordering easy to read and override from a child, does `before=` replace `_get_lint_steps_before_format` cleanly, does parallel output stay legible, what breaks.
