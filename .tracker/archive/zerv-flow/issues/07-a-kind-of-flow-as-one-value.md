# 07: A kind of flow as one value

Status: resolved

Blocked by: 06

Spec: [zerv flow jobs and sections](../spec.md), stories 16 to 28 and 56. Plan: [zerv flow rework](../plan.md), decision 8 and its section "A kind of flow". ADR: [0011](../../../../docs/adr/0011-zerv-flow-jobs-declared-per-workflow-and-section.md).

**What to build:** a kind of flow (a Python library, a company service) is one `ZervFlowJobs` value a reader takes in top to bottom, and a repo picks it with one class attribute. A change on top stays ordinary list use in the hook. Rendered output does not change in this ticket.

- [x] `ZervFlowJobs`, `ZervFlowWorkflow` and `ZervFlowSection` take their content in the constructor, every part optional, so a whole flow is one literal. A workflow accepts a plain list or tuple of jobs where a section is expected
- [x] The flow Space has a class attribute, `zerv_flow`, that holds a `ZervFlowJobs`. Its default is an exported base value with the two default versioning sets and nothing else, so a repo that sets nothing gets the same files as after ticket 06
- [x] `_get_zerv_flow_jobs()` returns a deep copy of the attribute by default. A subclass extends it through `super()` and changes its copy; after a sync, the shared value a Space or bakebook picked is unchanged
- [x] A bakebook picks a kind by setting the attribute with no method. A company Space sets it for every repo that composes it, and a repo's own setting wins over its Space's. The attribute and a hook override work together in one class
- [x] The order of a bakebook's bases still does not change the output
- [x] bakefile's bakebook declares its flow as one value (test and pre-commit in both workflows, the ci gate, `publish-pypi` in cd, the three reusable workflow files) and has no hook override; after `bake mc sync` its `ci.yml`, `cd.yml` and `bake.lock` are byte-identical, and `bake lint` passes
- [x] Tests through the sync seam: the default with nothing set, a kind picked by the attribute, a change on top in the hook, a company Space's kind replaced by a repo's, two bakebooks sharing one kind where one changes its copy, and a kind built from a job that a function returns
- [x] `TemplateSuite`'s test Spaces pick their flow by the attribute where that reads shorter; no expected file changes
- [x] Docs: the managed-content page leads the zerv flow section with a whole kind as one value and the one line that picks it, then the hook for changes on top; the Spaces page entry; the bakebook README hooks table; the glossary term **Zerv flow job**; ADR 0011 (a value changed step by step in hooks only moves to Considered Options)

## Comments

- `ZervFlowWorkflow` has its own `__init__` (`@dataclass(init=False)`): each section argument is a `ZervFlowSection`, any iterable of jobs, or nothing. It always builds a new section with a new list, so one list used for ci and cd (`PYTHON_CHECKS`) is not shared, and a section's name is still set by `__setattr__`. A `ZervFlowSection` passed in is copied too, keeping its `shown`.
- A list or tuple given as `versioning=` becomes a shown section, so clearing it in the hook keeps the banner. A workflow written without `versioning=` has an empty, shown versioning section.
- `ZervFlowSection.__post_init__` copies `jobs` into a list, so a tuple passed straight to a section still supports list operations.
- `zerv_flow` is annotated `ClassVar[ZervFlowJobs]` on the flow Space; a subclass sets it with no annotation and pydantic accepts that. The default is `ZERV_FLOW_BASE`, exported.
- `ZervFlowJobs` is unchanged: two kinds that share one `workflows` dict are separated only by the hook's deep copy. Passing the same `ZervFlowWorkflow` object as both `ci` and `cd` would stay aliased inside one copy; no test or doc does that.
- `ReusableWorkflowsSpace` in `test_templates.py` keeps the hook (the attribute would restate both versioning sets); the minimal and gates Spaces pick by the attribute.
- Kind tests are `TestKinds` in `test_zerv_flow.py`, with the kinds `PYTHON_LIB` and `COMPANY_SERVICE` above it. Their asserted text ends in the first build's block layout, so ticket 08 updates them with the others.
