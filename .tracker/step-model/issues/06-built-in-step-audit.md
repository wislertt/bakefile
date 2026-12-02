# 06: Built-in step audit

Type: grilling

Status: open

Blocked by: 02, 03

## Question

Give each built-in lint, setup-dev and update step its tier, `after=` / `before=` edges, `lock=` and `machine_lock=`, using the prototype's model and the shared-state research. Which fixers must not overlap within a repo? Which tools-tier steps need a machine lock? Is the result safe enough to raise `--concurrency` above 1 by default, and for which commands?
