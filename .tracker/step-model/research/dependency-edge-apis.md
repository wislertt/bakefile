# Dependency edge APIs in graph libraries and DAG task tools (research, 2026-12-03)

Input for the question "how should a child add an ordering to a step the parent already declared?". The candidates are F (edge on the waiting step, plus a handle: `steps.step("push").also_after("sign")`), a reverse field (`Step(..., before="push")`), A (ordered list with `insert_before`), C (ordering statements on the collection) and combinators. This note looks at API shape only: the word, the call, where the edge is stored, and how a later party extends a node it did not declare. It does not repeat [step-ordering-in-other-tools.md](step-ordering-in-other-tools.md), which covers hook runners, numbers and plan output.

Sources are official docs and source code, fetched 2026-12-03. Versions read: CPython `main` docs plus a local run on Python 3.13.7, networkx `main` (3.7.1rc0.dev0), petgraph 0.8.2, rustworkx `main`, Gradle 9.9.3 docs, Terraform 1.12 docs, and the default branch of every other project.

Tags: **[V]** = read directly from the linked raw doc, source file or stripped HTML page. **[R]** = run locally. **[U]** = from memory or not confirmed. **[I]** = inference.

Throughout, "dependent" means the node that waits (our `push`) and "dependency" means the node that goes first (our `sign`).

## Short answer

- **The dominant shape is: the edge is declared on the dependent, and a later party adds to it by naming the dependent again.** Rake, Make, graphlib, Gradle, systemd drop-ins, Dagster, Turborepo and compose all work this way. That is shape F.
- **The adding call normally reuses the declaring word and is additive by default.** Gradle uses `dependsOn` or `mustRunAfter` both at registration and later. Rake uses `task` again, or `enhance`. Make repeats the target line. graphlib repeats `add`. No tool surveyed has a second verb such as `also_after`. Replacing is the marked case (`setDependsOn`, `clear_prerequisites`).
- **The reverse direction exists in about a third of the tools, mostly those built for extension without a handle** (systemd `Before=`, MSBuild `BeforeTargets`, pytest-order `before`, tapable `before`), plus Airflow, where both directions are equal citizens. Gradle, Rake, Make, GitHub Actions, compose, Terraform, Turborepo, Nx, Bazel, doit, Luigi, Dagster and graphlib have no reverse form. I found no doc that warns against the reverse direction.
- **Vocabulary splits by meaning.** "depends" family words mean "pull it in and wait for it". "after" and "wait" words mean "order only, if both are present". bakefile's edge is the second kind.
- **Two positional names in one call have no settled argument order.** graphlib and `dependency-graph` put the dependent first. networkx, petgraph and rustworkx put the earlier node first.
- **Combinators and ordered lists exist (gulp 4, Celery canvas) and lose third-party insertion and run-once deduplication.** Chain helpers that only emit edges (Airflow `chain`, `nx.add_path`, DOT `a -> b -> c`) lose nothing.

## 1. Comparison table

| Tool                      | Example call                                                   | Word and direction                                                                                | Edge stored on                                          | How a third party extends an existing node                                   | Unknown name                                                                                  | Both directions                                 |
| ------------------------- | -------------------------------------------------------------- | ------------------------------------------------------------------------------------------------- | ------------------------------------------------------- | ---------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------- | ----------------------------------------------- |
| **graphlib**              | `ts.add("push", "sign")`                                       | `predecessors`; dependent first                                                                   | graph (map from node to predecessor set)                | call `add("push", "sign")` again; sets union                                 | created silently                                                                              | no                                              |
| **networkx**              | `G.add_edge("sign", "push")`                                   | edge `u -> v`; `predecessors`, `successors`; earlier first                                        | graph, in both `_succ` and `_pred`                      | same call                                                                    | created silently                                                                              | one call, two views                             |
| **petgraph**              | `g.add_edge(a, b, w)`                                          | edge "from `a` to `b`"                                                                            | graph                                                   | same call                                                                    | `Graph` panics; `GraphMap` creates                                                            | one call                                        |
| **rustworkx**             | `g.add_edge(parent, child, w)`                                 | `parent`, `child`; earlier first                                                                  | graph                                                   | same call, or `add_parent(child, obj, w)`                                    | `IndexError`                                                                                  | yes: `add_child`, `add_parent`                  |
| **dependency-graph** (JS) | `graph.addDependency("push", "sign")`                          | `dependency`; dependent first                                                                     | graph, both `outgoingEdges` and `incomingEdges`         | same call                                                                    | throws at once                                                                                | one call, two queries                           |
| **toposort** (JS)         | `toposort([["sign", "push"]])`                                 | bare pairs; README shows both readings                                                            | edge list                                               | append a pair                                                                | created silently                                                                              | reader's choice                                 |
| **Graphviz DOT**          | `build -> sign -> push`                                        | `->` chain; earlier first                                                                         | graph                                                   | another statement anywhere in the file                                       | created [U]                                                                                   | no                                              |
| **Rake**                  | `task push: [:sign]`                                           | `prerequisites`; on the dependent                                                                 | the dependent task                                      | reopen: `task push: [:sign]`, or `Rake::Task[:push].enhance([:sign])`        | reopening creates the task; `Rake::Task[]` fails at once; a prerequisite name fails at invoke | no                                              |
| **Make**                  | `push: sign`                                                   | `prerequisites`; on the dependent                                                                 | the target                                              | repeat the target line: `push: sign`; order-only: `push: \| sign`            | fails at build time [U]                                                                       | no                                              |
| **Gradle**                | `tasks.named("push") { dependsOn("sign") }`                    | `dependsOn`, `mustRunAfter`, `shouldRunAfter` on the dependent; `finalizedBy` on the earlier task | the task that carries the call                          | `tasks.named(name) { ... }` then the same methods                            | `named` throws at once; a name inside `dependsOn` is resolved later [U]                       | only `finalizedBy`; there is no `mustRunBefore` |
| **Airflow**               | `sign >> push`                                                 | `upstream`, `downstream`; `>>`, `<<`                                                              | both tasks (`upstream_task_ids`, `downstream_task_ids`) | `dag.get_task("push").set_upstream(sign)`                                    | `get_task` raises `TaskNotFound`                                                              | yes, fully symmetric                            |
| **Prefect**               | `push.submit(wait_for=[s])`                                    | `wait_for`, "upstream"; on the dependent call                                                     | the call (a future)                                     | none; the flow is imperative code [I]                                        | not a name; a future object                                                                   | no                                              |
| **Dagster**               | `@asset(deps=["sign"])`                                        | `deps`, "upstream"; on the dependent                                                              | the asset spec                                          | `spec.merge_attributes(deps=[...])` returns a new spec                       | not checked [U]                                                                               | no                                              |
| **Luigi**                 | `def requires(self): return Sign()`                            | `requires`; on the dependent                                                                      | a method of the dependent class                         | subclass and override `requires()` [I]                                       | not a name; a task object                                                                     | no                                              |
| **doit**                  | `"task_dep": ["sign"]`                                         | `task_dep`, `setup`; on the dependent                                                             | the task dict                                           | none found; edit the dict before returning it [I]                            | `InvalidTask` when tasks are loaded                                                           | no                                              |
| **invoke**                | `@task(pre=[sign], post=[notify])`                             | `pre`, `post`; on the middle task                                                                 | the task (`.pre`, `.post` lists)                        | mutate `push.pre` [I]                                                        | not a name; a task object                                                                     | yes, as `pre` and `post`                        |
| **Celery canvas**         | `chain(a.s(), group(b.s(), c.s()), d.s())` or `a.s() \| d.s()` | `chain`, `group`, `chord`, `link`                                                                 | the composed signature                                  | `sig.link(other)` adds a callback to a signature you hold                    | not a name                                                                                    | n/a                                             |
| **gulp 4**                | `series(build, parallel(unit, scan), push)`                    | `series`, `parallel`                                                                              | the composed function                                   | none; recompose                                                              | "Task never defined" at compose time                                                          | n/a                                             |
| **Turborepo**             | `"dependsOn": ["sign"]`                                        | `dependsOn`; on the dependent                                                                     | the task                                                | package `turbo.json` with `"dependsOn": ["$TURBO_EXTENDS$", "sign"]`         | not checked [U]                                                                               | no                                              |
| **Nx**                    | `"dependsOn": ["build"]`                                       | `dependsOn`; on the dependent                                                                     | the target                                              | not checked [U]                                                              | not checked [U]                                                                               | no                                              |
| **Bazel**                 | `deps = [":sign"]`                                             | `deps`, "depends upon"; on the dependent                                                          | the target                                              | none; edit the rule or wrap it in a macro [U]                                | fails at load or analysis [U]                                                                 | no                                              |
| **Terraform**             | `depends_on = [aws_x.sign]`                                    | `depends_on`; on the dependent                                                                    | the resource                                            | none; override files reject `depends_on`                                     | fails at validation [U]                                                                       | no                                              |
| **docker compose**        | `depends_on: [db]`                                             | `depends_on`; on the dependent                                                                    | the service                                             | an override file; sequences append, mappings merge                           | fails at load [U]                                                                             | no                                              |
| **GitHub Actions**        | `needs: [sign]`                                                | `needs`; on the dependent                                                                         | the job                                                 | none across workflows                                                        | workflow is invalid [U]                                                                       | no                                              |
| **systemd**               | `After=sign.service`                                           | `After=`, `Before=`; either side                                                                  | declared on one unit, shown on both                     | drop-in `push.service.d/10-sign.conf` with `[Unit]` and `After=sign.service` | ordering only applies when both units are in the transaction                                  | yes, documented as inverses                     |
| **pytest-order**          | `@pytest.mark.order(after="test_sign")`                        | `after`, `before`; on the marked test                                                             | the marker                                              | none; mark your own test and point it at the other                           | warning, marker ignored (strict modes are opt-in)                                             | yes                                             |

## 2. Per-tool facts

### Pure graph libraries

#### Python `graphlib.TopologicalSorter` (stdlib, 3.9+)

Source: [graphlib.rst](https://github.com/python/cpython/blob/main/Doc/library/graphlib.rst) ([rendered](https://docs.python.org/3/library/graphlib.html)).

- **Call.** `add(node, *predecessors)`: "Add a new node and its predecessors to the graph." [V] The dependent comes first, then everything it waits for. The constructor takes the same shape as a dict: "the keys are nodes and the values are iterables of all predecessors of that node". [V]
- **Word.** The signature says `predecessors`. The prose in the same paragraph says "dependencies" ("the set of dependencies will be the union of all dependencies passed in"). [V]
- **Repeated `add` accumulates.** "If called multiple times with the same node argument, the set of dependencies will be the union of all dependencies passed in." [V] Confirmed: `add("push", "build")` then `add("push", "sign")` gives the order `build, sign, push`. [R] This is the stdlib version of "a later party adds an edge to an existing node": the same call, repeated.
- **Unknown names are created.** "If a node that has not been provided before is included among _predecessors_ it will be automatically added to the graph with no predecessors of its own." [V] There is no way to ask for an error.
- **Stored on the graph**, keyed by the dependent. There is no node object and no handle. [V]
- **No reverse call.** There is no `add_successor`. [V, by reading the whole page]
- **Freeze.** `add` "Raises `ValueError` if called after `prepare()`". [V, R]
- **Cycles are found late.** `CycleError` is "raised by `TopologicalSorter.prepare()` if cycles exist". The cycle is `args[1]`, a list whose "first and the last node will be the same". [V] Confirmed: `('nodes are in a cycle', ['a', 'b', 'a'])`. [R]
- **Parallel batches.** `get_ready()` returns every node whose predecessors are done; `done(*nodes)` releases the next ones. [V, R] This is the "batch" idea without numbers.

#### networkx (3.7 dev)

Sources: [digraph.py](https://github.com/networkx/networkx/blob/main/networkx/classes/digraph.py), [function.py](https://github.com/networkx/networkx/blob/main/networkx/classes/function.py), [dag.py](https://github.com/networkx/networkx/blob/main/networkx/algorithms/dag.py).

- **Call.** `G.add_edge(u_of_edge, v_of_edge, **attr)`. For a `DiGraph` the edge points from `u` to `v`, so the earlier node comes first. This is the opposite argument order from graphlib. [V]
- **Unknown names are created.** "The nodes u and v will be automatically added if they are not already in the graph." [V]
- **Repeats are harmless.** "Adding an edge that already exists updates the edge data." [V]
- **Bulk and chain forms.** `G.add_edges_from([(1, 2)])`; `nx.add_path(G, [0, 1, 2, 3])`: "A path will be constructed from the nodes (in order) and added to the graph." [V] `add_path` is the list-shaped sugar: it emits one edge per neighbouring pair.
- **Stored on the graph, in both directions.** `add_edge` writes `self._succ[u][v]` and `self._pred[v][u]`. [V] So one declaration answers both questions: `G.predecessors(n)` ("a node m such that there exists a directed edge from m to n") and `G.successors(n)`. [V]
- **No cycle check on insert.** `add_edge` does none. [V] `topological_generations` raises `NetworkXUnfeasible` for a cyclic graph, and only "during iteration over the returned generator". [V]
- **Batches.** `topological_generations(G)` "Stratifies a DAG into generations"; "Nodes are guaranteed to be in the earliest possible generation that they can belong to." Example: `nx.DiGraph([(2, 1), (3, 1)])` gives `[[2, 3], [1]]`. [V]

#### petgraph (Rust, 0.8.2) and rustworkx (Python over petgraph)

Sources: [graph_impl/mod.rs](https://github.com/petgraph/petgraph/blob/petgraph@v0.8.2/src/graph_impl/mod.rs), [graphmap.rs](https://github.com/petgraph/petgraph/blob/petgraph@v0.8.2/src/graphmap.rs), [acyclic.rs](https://github.com/petgraph/petgraph/blob/petgraph@v0.8.2/src/acyclic.rs), [rustworkx digraph.rs](https://github.com/Qiskit/rustworkx/blob/main/src/digraph.rs).

- **petgraph `Graph`.** `add_edge(a, b, weight)`: "Add an edge from `a` to `b`". Nodes are index handles returned by `add_node`. "**Panics** if any of the nodes don't exist." [V] So the handle model fails eagerly on a missing node.
- **petgraph `GraphMap`.** Same call with node values instead of handles: `g.add_edge("x", "y", -1)` and then `g.node_count()` is 2. Missing nodes are created. [V] One library, two answers to "unknown name", chosen by whether nodes are handles or values.
- **petgraph `Acyclic`.** `try_add_edge(a, b, weight)` returns an error "if the edge would create a cycle, a self-loop". [V] This is the eager cycle check.
- **rustworkx.** `add_edge(parent, child, edge)`; a missing index raises "One of the endpoints of the edge does not exist in graph". [V] It names the two roles `parent` and `child`, and it has both directional helpers: `add_child(parent, obj, edge)` ("create a new node on the graph and add an edge leading from an existing parent to that new node") and `add_parent(child, obj, edge)` ("add an edge leading from that new node to an existing child"). [V] `add_parent` is exactly "I add `sign`, and the existing `push` now comes after it", expressed as one call from the new node's side.
- **rustworkx cycle check is opt-in.** `PyDiGraph(check_cycle=True)` makes `add_edge` raise when the new edge would create a cycle. [V]

#### JS `dependency-graph` and `toposort`

Sources: [dependency-graph README](https://github.com/jriecken/dependency-graph/blob/master/README.md), [dep_graph.js](https://github.com/jriecken/dependency-graph/blob/master/lib/dep_graph.js), [toposort README](https://github.com/marcelklehr/toposort/blob/master/README.md).

- **`dependency-graph`.** Nodes must be declared first (`graph.addNode('a')`), then `graph.addDependency('a', 'b')` means `a` depends on `b`. The README's own comment: "`circularGraph.addDependency('b', 'c'); // b depends on c`". [V] The dependent comes first, as in graphlib.
- **Eager failure.** `addDependency(from, to)` "will throw an `Error` if one of the nodes does not exist". The source throws "Node does not exist: " plus the name. [V]
- **Stored in both directions on the graph** (`outgoingEdges` and `incomingEdges`), so it offers `dependenciesOf(name)` and `dependantsOf(name)`. [V]
- **Cycles are found late**, "when running `dependenciesOf`, `dependantsOf`, and `overallOrder`", with the path in the message: "Dependency Cycle Found: a -> b -> c -> a". [V]
- **`toposort` shows the direction problem in its own README.** It first sorts edges read as sequences (`['put on your shoes', 'tie your shoes']`). Then: "It is usually more convenient to specify _dependencies_ instead of 'sequences'", with the pairs flipped, and the user must call `toposort(graph).reverse()` to get an execution order. [V] A bare pair of names carries no direction, so the library documents both readings.

#### Graphviz DOT

Source: [DOT language](https://graphviz.org/doc/info/lang.html).

- **Edge chains.** The grammar is `edge_stmt : (node_list | subgraph) edgeRHS [ attr_list ]` and `edgeRHS : edgeop (node_list | subgraph) [ edgeRHS ]`, so `a -> b -> c` is one statement. "An edgeop is `->` in directed graphs". [V]
- **Fan-out with a group.** "`A -> {B C}` is equivalent to `A -> B` `A -> C`": "an edge is created from every node on the left to every node on the right". [V] This is the same idea as Airflow's `a >> [b, c]`.
- **Edges are statements on the graph, not on a node.** Any later line can add another edge to an existing node. That a node is created on first mention is from memory. [U]

### Task and workflow tools

#### Rake

Sources: [rakefile.rdoc](https://github.com/ruby/rake/blob/master/doc/rakefile.rdoc), [task.rb](https://github.com/ruby/rake/blob/master/lib/rake/task.rb), [task_manager.rb](https://github.com/ruby/rake/blob/master/lib/rake/task_manager.rb).

- **Call.** `task name: [:prereq1, :prereq2]`. The word is "prerequisites". [V]
- **Reopening is the documented extension mechanism.** Section "Multiple Definitions": "A task may be specified more than once. Each specification adds its prerequisites and actions to the existing definition. This allows one part of a rakefile to specify the actions and a different rakefile (perhaps separately generated) to specify the dependencies." The example: `task :name`, then `task name: :prereq1`, then `task name: %w[prereq2]`. [V]
- **The handle form.** "To find a task object use `Rake::Task.[]`." The method is `enhance`: "Enhance a task with prerequisites or actions. Returns self." Its body is `@prerequisites |= deps if deps` and `@actions << block if block_given?`. [V] So `Rake::Task[:push].enhance([:sign])` is a set union on the dependent's own list.
- **Both forms are one code path.** `define_task` calls `intern` (`@tasks[task_name.to_s] ||= task_class.new(...)`) and then `task.enhance(...)`. [V] Declaring and extending are the same operation, which is why reopening needs no extra word.
- **Unknown names.**
    - Reopening an undefined name creates the task silently (the `||=` above). [V]
    - `Rake::Task[:nope]` fails at once with "Don't know how to build task", plus did-you-mean suggestions. [V]
    - A prerequisite is stored as a name and looked up when the task is invoked (`lookup_prerequisite`), so a bad prerequisite fails late. [V]
- **Replacing is the marked case.** `clear_prerequisites`, `clear_actions`, `clear`. [V]
- **Order-only prerequisites** exist as a second list (`order_only_prerequisites`, added with the `|` method). [V]
- **No reverse form.** A task cannot declare what comes after it. `enhance` with a block appends an action to the same task, which is how "run this afterwards" is usually done. [V for the code, I for the usage]

#### GNU Make

Sources: [Multiple Rules for One Target](https://www.gnu.org/software/make/manual/html_node/Multiple-Rules.html), [Types of Prerequisites](https://www.gnu.org/software/make/manual/html_node/Prerequisite-Types.html).

- **Repeating the target adds prerequisites.** "One file can be the target of several rules. All the prerequisites mentioned in all the rules are merged into one list of prerequisites for the target." [V]
- **The manual presents this as an extension tool.** "An extra rule with just prerequisites can be used to give a few extra prerequisites to many files at once", for example `$(objects) : config.h`. "This could be inserted or taken out without changing the rules that really specify how to make the object files". [V]
- **Only prerequisites merge.** "There can only be one recipe to be executed for a file. If more than one rule gives a recipe for the same file, make uses the last one given and prints an error message." [V]
- **Order-only prerequisites** are the pure ordering edge: `targets : normal-prerequisites | order-only-prerequisites`. A normal prerequisite "imposes an order" and also "a dependency relationship"; order-only ones keep the order and drop the rebuild. They merge across lines too: "you may still declare multiple lines of prerequisites for the same target: they are appended appropriately". If a name is in both lists, "the normal prerequisite takes precedence". [V]
- **Unknown prerequisite:** the "No rule to make target" error at build time is from memory. [U]
- **No reverse form.** [V, by absence in both pages]

#### Gradle (9.9.3 docs)

Sources: [Controlling task execution](https://docs.gradle.org/current/userguide/controlling_task_execution.html), [Task configuration avoidance](https://docs.gradle.org/current/userguide/task_configuration_avoidance.html), [Base plugin](https://docs.gradle.org/current/userguide/base_plugin.html), [Task.java](https://github.com/gradle/gradle/blob/master/subprojects/core-api/src/main/java/org/gradle/api/Task.java), [NamedDomainObjectCollection.java](https://github.com/gradle/gradle/blob/master/subprojects/core-api/src/main/java/org/gradle/api/NamedDomainObjectCollection.java).

- **Declaring.** `tasks.register("taskX") { dependsOn("taskY") }`. [V]
- **The handle-then-configure pattern.** `named(String name)`: "Locates a object by name, failing if there is no such object." `named(String name, Action configurationAction)`: "The given configure action is executed against the object before it is returned from the provider." Both throw `UnknownDomainObjectException`. [V] So a plugin writes `tasks.named("push") { dependsOn("sign") }` or `tasks.named("push") { mustRunAfter("sign") }`. The docs call this "configure a task by name". [V]
- **The verb is the same in both places, and it adds.** `dependsOn(Object... paths)`: "Adds the given dependencies to this task." The replacing form is a different method: `setDependsOn(Iterable)`: "Sets the dependencies of this task." [V] Likewise `finalizedBy(Object...)` adds and `setFinalizedBy(Iterable)` replaces. [V]
- **Ordering without dependency.** `mustRunAfter(Object... paths)`: "Specifies that this task must run after all of the supplied tasks", written `taskY { mustRunAfter(taskX) }` and described as `taskY.mustRunAfter(taskX)`. "this action adds a task 'ordering', and does not specify a 'dependency' between the tasks." [V]
- **There is no `mustRunBefore`.** `Task.java` contains no method with "before" in its name. [V, by search of the file] Every ordering rule sits on the task that waits.
- **The one reverse relation is a different relation.** `finalizedBy` sits on the earlier task (`taskX { finalizedBy(taskY) }`), but "Finalizer tasks are automatically added to the task graph when the finalized task is scheduled to run" and "are executed even if the finalized task fails". [V] It is not a mirror of `mustRunAfter`.
- **Lifecycle tasks are the intended extension point.** `check`: "Plugins and build authors should attach their verification tasks, such as ones that run tests, to this lifecycle task using `check.dependsOn(task)`." Same for `assemble`. [V] This confirms the item marked [U] in the earlier note. The extender takes a handle to someone else's node and adds its own task as a predecessor: shape F again.
- **Ordering calls do not create tasks.** "Calling ordering methods will not cause task creation by itself. All these methods do is declare relationships." [V]
- **Unknown names.** `named("nope")` fails at once. [V] That a task name given as a string inside `dependsOn` is resolved only when the graph is built is from memory. [U]

#### Airflow

Sources: [dags.rst](https://github.com/apache/airflow/blob/main/airflow-core/docs/core-concepts/dags.rst), [tasks.rst](https://github.com/apache/airflow/blob/main/airflow-core/docs/core-concepts/tasks.rst), [taskflow.rst](https://github.com/apache/airflow/blob/main/airflow-core/docs/core-concepts/taskflow.rst), [node.py](https://github.com/apache/airflow/blob/main/task-sdk/src/airflow/sdk/definitions/_internal/node.py), [dag.py](https://github.com/apache/airflow/blob/main/task-sdk/src/airflow/sdk/definitions/dag.py).

- **Nodes first, edges second.** "You declare your Tasks first, and then you declare their dependencies second." [V] Edges are statements between objects, never fields of the task constructor.
- **Words.** "it has dependencies on other tasks (those _upstream_ of it), and other tasks depend on it (those _downstream_ of it)". [V]
- **Two equal directions.** `first_task >> [second_task, third_task]` and `third_task << fourth_task`; or `first_task.set_downstream(second_task)` and `third_task.set_upstream(second_task)`. "These both do exactly the same thing, but in general we recommend you use the bitshift operators, as they are easier to read in most cases." [V] The docs prefer the operator over the method. They do not prefer one direction over the other.
- **Stored on both tasks.** `_set_relatives` runs `source.downstream_task_ids.add(task.node_id)` and `task.upstream_task_ids.add(source.node_id)`. [V] Whichever side declares it, each task can list what it waits for.
- **Third-party extension.** `dag.get_task(task_id)` returns the task or raises `TaskNotFound(f"Task {task_id} not found")`. [V] Then `dag.get_task("push").set_upstream(sign)` or `sign >> dag.get_task("push")`. This is handle-then-add, with eager failure on the name.
- **Sequence helpers that emit edges.**
    - `chain(op1, op2, op3, op4)` "Replaces `op1 >> op2 >> op3 >> op4`". [V]
    - `chain(op1, [op2, op3], [op4, op5], op6)` does "_pairwise_ dependencies for lists the same size (this is different from the _cross dependencies_ created by `cross_downstream`!)". [V] The docs flag the surprise themselves.
    - `cross_downstream([op1, op2], [op3, op4])` exists because "If you want to make a list of tasks depend on another list of tasks, you can't use either of the approaches above". [V]
- **TaskFlow infers edges from data flow.** Calling a `@task` function returns an `XComArg`; passing it to another task results in "automatically declaring that `compose_email` is _downstream_ of `get_ip`". [V] No edge is written at all.

#### Prefect, Dagster, Luigi

- **Prefect.** `y = task_2.submit(wait_for=[x])`, with the comment "task 2 will wait for task_1 to complete". The parameter doc: "Upstream task futures to wait for before starting the task". ([tasks.py](https://github.com/PrefectHQ/prefect/blob/main/src/prefect/tasks.py)) [V] The edge is an argument of one call inside imperative flow code, and it names a future, not a task name. There is no declared graph for a third party to extend. [I]
- **Dagster.** `@asset(deps=[...])`: "The assets that are upstream dependencies, but do not correspond to a parameter of the decorated function." The older name `non_argument_deps` is "Deprecated, use deps instead". ([asset_decorator.py](https://github.com/dagster-io/dagster/blob/master/python_modules/dagster/dagster/_core/definitions/decorators/asset_decorator.py)) [V] For someone else's asset there is `AssetSpec.merge_attributes(deps=...)`: "Returns a new AssetSpec with the specified attributes merged with the current attributes", where `deps` is "A set of asset dependencies to add to the asset". Its sibling `replace_attributes` replaces. ([asset_spec.py](https://github.com/dagster-io/dagster/blob/master/python_modules/dagster/dagster/_core/definitions/assets/definition/asset_spec.py)) [V] Dagster names the add-or-replace split in the method name (`merge` versus `replace`) and returns a new immutable value, which is close to bakefile's `steps.replace(...)` on a frozen step. Behaviour for an unknown dep key was not checked. [U]
- **Luigi.** "The `requires()` method is used to specify dependencies on other Task object", for example `def requires(self): return OtherTask(self.date), DailyReport(...)`. "First it figures out all dependencies between tasks, then it runs everything." ([tasks.rst](https://github.com/spotify/luigi/blob/master/doc/tasks.rst)) [V] The edge is a method on the dependent class that returns task objects. The only way to add one from outside is to subclass and extend `requires()`. [I] This is the pure "inheritance carries the edges" design.

#### doit, invoke, Celery canvas

- **doit.** "To define a dependency on another task use the task name ... in the 'task_dep' attribute." "A _task-dependency_ **only** indicates that another task should be 'executed' before itself." `setup` is a second edge kind: "A _task-dependency_ is executed before checking if the task is up-to-date. A _setup-task_ is executed after the checking if the task is up-to-date and it is executed only if the task is not up-to-date". ([dependencies.rst](https://github.com/pydoit/doit/blob/master/doc/dependencies.rst)) [V] An unknown name fails when tasks are loaded: "Task dependency '{dep}' does not exist." and "invalid setup task". ([control.py](https://github.com/pydoit/doit/blob/master/doit/control.py)) [V] I found no public call to add a `task_dep` to a task defined elsewhere. [I]
- **invoke.** "Tasks that should always have another task executed before or after them, may use the `@task` decorator's `pre` and/or `post` kwargs": `@task(pre=[clean], post=[publish])`. "pre-tasks (and pre-tasks only) may be given as positional arguments, in a manner similar to build systems like `make`": `@task(clean)`. ([invoking-tasks.rst](https://github.com/pyinvoke/invoke/blob/main/sites/docs/concepts/invoking-tasks.rst)) [V] They are plain lists on the task object (`self.pre = pre or []`, `self.post = post or []` in [tasks.py](https://github.com/pyinvoke/invoke/blob/main/invoke/tasks.py)). [V] `post` is a reverse edge that also pulls the task in, like Gradle's `finalizedBy`. The forward direction gets the shortcut.
- **Celery canvas.** No edges, only combinators. `group`: "a list of tasks that should be applied in parallel". `chain`: "lets us link together signatures so that one is called after the other". `chord`: "just like a group but with a callback". Written `chain(add.s(2, 2), add.s(4), add.s(8))` or with a pipe, `add.s(2, 2) | add.s(4) | add.s(8)`; nested as `chain(add.s(2, 2), group(add.s(1), add.s(2)), add.s(1))`. ([canvas.rst](https://github.com/celery/celery/blob/main/docs/userguide/canvas.rst)) [V] The one way to extend a signature you hold is `s.link(mul.s(4))`, which adds a callback after it. [V] That is a reverse edge stored on the earlier node. Where `link` stores it was not read. [U]

#### gulp

Sources: [series.md](https://github.com/gulpjs/gulp/blob/master/docs/api/series.md), [creating tasks](https://github.com/gulpjs/gulp/blob/master/docs/getting-started/3-creating-tasks.md), [CHANGELOG.md](https://github.com/gulpjs/gulp/blob/master/CHANGELOG.md).

- **Call.** `exports.build = series(javascript, css);`. "`series()` and `parallel()` can be nested within themselves or each other to any depth." [V]
- **gulp moved from edges to combinators.** The 4.0 changelog: "removed 3 argument syntax for `gulp.task`" (the form that took a dependency list) and "added `gulp.series` and `gulp.parallel` methods for composing tasks. Everything must use these now." [V]
- **What it lost, in gulp's own words.**
    - **No run-once.** "When a composed operation is run, each task will be executed every time it was referenced. For example, a `clean` task referenced before two different tasks would be run twice and lead to undesired results. Instead, refactor the `clean` task to be specified in the final composition." [V] A graph deduplicates a shared predecessor; a combinator tree does not.
    - **No late binding.** "Tasks are composed immediately when either `series()` or `parallel()` is called." Forward references by name were "a common practice in older versions, but this feature was removed"; now "you'll get an error, with the message 'Task never defined'". Strings are allowed for registered tasks "but this is not recommended". [V]
    - **No insertion.** The result is "A composed operation": an opaque function. Nothing in the API reaches inside it to add a task between two others. [I from the API surface]

#### Turborepo, Nx, Bazel

- **Turborepo.** `"test": { "dependsOn": ["lint", "build"] }`: "A list of tasks that are required to complete before the task begins running." A `^` prefix means the same task in the package's dependencies. ([configuration.mdx](https://github.com/vercel/turborepo/blob/main/apps/docs/content/docs/reference/configuration.mdx)) [V]
- **Turborepo's extension rule is replace by default, append by marker.** "When using Package Configurations, array fields completely replace the values from the root `turbo.json` by default. The `$TURBO_EXTENDS$` microsyntax changes this behavior to **append** instead of **replace**." It works in `dependsOn` among other fields. [V] This is the only tool here where the plain form replaces and adding needs a marker. It is also the only one whose extension is a child config overriding a parent config, which is the closest structural match to a bakefile child class.
- **Nx.** `"test": { "dependsOn": ["build"] }`: "Targets can depend on other targets." Same `^` convention. ([project-configuration.mdoc](https://github.com/nrwl/nx/blob/master/astro-docs/src/content/docs/reference/project-configuration.mdoc)) [V] How a project-level `dependsOn` merges with `targetDefaults` or plugin-inferred targets was not checked. [U]
- **Bazel.** "A target `A` _depends upon_ a target `B` if `B` is needed by `A` at build or execution time." ([dependencies](https://bazel.build/concepts/dependencies)) `deps`: "Dependencies for this target." ([common definitions](https://bazel.build/reference/be/common-definitions)) [V] The edge is an attribute of the dependent, written once. That no third party can add a `dep` to an existing target without editing it or wrapping it in a macro is from memory. [U]

#### Terraform, docker compose, GitHub Actions

- **Terraform.** `depends_on` "requires a list of references to other resources or child modules in the same calling module". It is for "hidden resource or module dependencies that Terraform cannot automatically infer"; most edges are inferred from references, as in Airflow TaskFlow. ([depends_on.mdx](https://github.com/hashicorp/web-unified-docs/blob/main/content/terraform/v1.12.x/docs/language/meta-arguments/depends_on.mdx)) [V]
- **Terraform refuses third-party edges.** Override files can change most arguments of an existing block, but "The `depends_on` meta-argument may not be used in override blocks, and will produce an error." ([override.mdx](https://github.com/hashicorp/web-unified-docs/blob/main/content/terraform/v1.12.x/docs/language/files/override.mdx)) [V] The doc gives no reason.
- **docker compose.** "`depends_on` expresses startup and shutdown dependencies between services." Short form: `depends_on: [db, redis]`. Long form is a mapping with `condition`, `restart` and `required` (when `false`, "Compose only warns you when the dependency service isn't started or available"). ([spec.md](https://github.com/compose-spec/compose-spec/blob/main/spec.md#depends_on)) [V] Override files follow the general merge rules: "A YAML `sequence` is merged by appending values from the overriding Compose file to the previous one" and "A YAML `mapping` gets merged by adding missing entries and merging the conflicting ones." ([13-merge.md](https://github.com/compose-spec/compose-spec/blob/main/13-merge.md)) [V] So an override file that restates the service with one more `depends_on` entry adds an edge. [I, the merge page has no `depends_on` example]
- **GitHub Actions.** "Use `jobs.<job_id>.needs` to identify any jobs that must complete successfully before this job will run. It can be a string or array of strings." ([reusable doc source](https://github.com/github/docs/blob/main/data/reusables/actions/jobs/section-using-jobs-in-a-workflow-needs.md)) [V] One file, one author, no extension mechanism, no reverse form.

#### systemd

Source: [systemd.unit.xml](https://github.com/systemd/systemd/blob/main/man/systemd.unit.xml).

- **Both directions, documented as inverses.** "`After=` is the inverse of `Before=`, i.e. while `Before=` ensures that the configured unit is started before the listed unit begins starting up, `After=` ensures the opposite". [V] Neither is preferred.
- **Additive by repetition.** "They may be specified more than once, in which case dependencies for all listed names are created." [V]
- **Order only when both are present.** "If unit `foo.service` contains the setting `Before=bar.service` and both units are being started, `bar.service`'s start-up is delayed until `foo.service` has finished starting up." [V] An `After=` that names a unit which is not part of the transaction therefore has no effect. [I]
- **The third-party mechanism is the drop-in.** "Along with a unit file `foo.service`, a 'drop-in' directory `foo.service.d/` may exist. All files with the suffix `.conf` from this directory will be merged in the alphanumeric order and parsed after the main unit file itself has been parsed. This is useful to alter or add configuration settings for a unit, without having to modify unit files." [V] So a package that ships `sign.service` has two choices:
    - reverse, in its own unit: `Before=push.service`;
    - forward, as a drop-in on the other unit: `push.service.d/10-sign.conf` containing `[Unit]` and `After=sign.service`.
- **Declared on one side, visible on both.** "Unit settings that create a relationship with a second unit usually show up in properties of both units, for example in `systemctl show` output." The table pairs `Before=` with `After=`, `Requires=` with `RequiredBy=`, `Wants=` with `WantedBy=`. [V] This is how systemd answers "the truth about `push` is spread over other units": you can always ask `push` what it comes after.
- **A reverse form that is stored as forward.** `WantedBy=` and `RequiredBy=` "are used in the `[Install]` section to create symlinks in `.wants/`, `.requires/`" directories of the other unit. "They cannot be used directly as a unit configuration setting." [V] The author writes the reverse direction in their own file, and enabling the unit turns it into an entry in the target's own directory.

#### pytest-order

Sources: [usage.rst](https://github.com/pytest-dev/pytest-order/blob/main/docs/source/usage.rst), [sorter.py](https://github.com/pytest-dev/pytest-order/blob/main/src/pytest_order/sorter.py).

- **Both directions as keywords on the marked test.** `@pytest.mark.order(after="test_second")` and `@pytest.mark.order(before="test_second")`; lists are allowed (`after=["test_second", "other_module.py::test_other"]`); both can be combined (`after="test_anchor", before="test_last"`); and a number can be mixed in (`index=0, after="test_second"`). [V]
- **Unknown names are ignored with a warning.** `warn_about_unknown_test` writes "WARNING: cannot execute '...' relative to others: '...' - ignoring the marker." Raising is opt-in through two settings (`error_on_failed_ordering`, `fail_all_on_failed_ordering`). [V]
- This adds one shape to the earlier note's tapable entry: a tool where `before` and `after` are symmetric keywords of one marker. pytest-dependency (`depends=`) was not read closely. [U]

## 3. What this means for bakefile

Everything in this section is [I], built on the facts above.

### Which shape is most common for extending someone else's node, and what is it called?

**Name the existing node again and add to its predecessor list.** The edge stays on the dependent.

| Tool      | The extension, as written                               | What the tool calls it                                                   |
| --------- | ------------------------------------------------------- | ------------------------------------------------------------------------ |
| graphlib  | `ts.add("push", "sign")` again                          | (nothing; `add` unions)                                                  |
| Make      | `push: sign` on a new line                              | "multiple rules for one target", "an extra rule with just prerequisites" |
| Rake      | `task push: [:sign]` again                              | "multiple definitions"                                                   |
| Rake      | `Rake::Task[:push].enhance([:sign])`                    | `enhance`                                                                |
| Gradle    | `tasks.named("push") { mustRunAfter("sign") }`          | "configure a task by name"                                               |
| Gradle    | `check.dependsOn(task)`                                 | "attach" to a lifecycle task                                             |
| systemd   | `push.service.d/10-sign.conf` with `After=sign.service` | drop-in                                                                  |
| Dagster   | `spec.merge_attributes(deps=["sign"])`                  | `merge_attributes`                                                       |
| Turborepo | `"dependsOn": ["$TURBO_EXTENDS$", "sign"]`              | `extends`, `$TURBO_EXTENDS$`                                             |
| compose   | override file restating `depends_on`                    | merge                                                                    |
| Airflow   | `dag.get_task("push").set_upstream(sign)`               | (nothing special; edges are always separate statements)                  |

Three things are consistent across this group:

1. **Adding is the default and reuses the declaring word.** Gradle's `dependsOn` and `mustRunAfter` mean "add" wherever they are called. Rake's `task` and Make's rule line mean "add" on every repeat. graphlib's `add` unions. Replacing gets the marked name: `setDependsOn`, `clear_prerequisites`, Dagster's `replace_attributes`.
2. **Turborepo is the counterexample, and it is the one closest to bakefile's structure** (a child config layered on a parent config). There the plain form replaces, and appending needs a marker. Dagster handles the same choice with two method names, `merge_attributes` and `replace_attributes`.
3. **No tool has a second verb like `also_after` or `add_after`.** The closest named verb is Rake's `enhance`, which is generic (it also adds actions).

So bakefile's F is the mainstream shape. Its naming is the unusual part. The precedent points at `steps.step("push").after("sign")`, where `after` adds, as it does in Gradle. If the handle also needs to replace, the replacing call is the one that deserves a different name.

### Do established tools offer the reverse direction, and do their docs warn about it?

**Some do. None of the docs I read warns against it.** The reverse forms fall into three kinds:

- **True mirrors, order only:** systemd `Before=`, MSBuild `BeforeTargets` (earlier note), pytest-order `before`, tapable `before` (earlier note), Airflow `set_downstream` and `>>`. These are the tools where a third party must extend a node without touching it, or where both ends are plain objects in one file.
- **Reverse forms with different semantics:** Gradle `finalizedBy` (pulls the finalizer in, runs it even on failure), invoke `post`, mise `depends_post` and just `&&` (earlier note), Celery `link`. These are not mirrors of the forward edge. They mean "also run this afterwards".
- **Reverse sugar stored as forward:** systemd `WantedBy=`, which becomes an entry in the target's `.wants/` directory.

**Tools with no reverse form at all:** graphlib, Rake, Make, Gradle's ordering rules (no `mustRunBefore`), GitHub Actions, compose, Terraform, Turborepo, Nx, Bazel, doit, Luigi, Dagster. This is the larger group, and it includes Gradle, the tool with the largest third-party plugin ecosystem here. Gradle gets by on "take a handle to the other task and add to it".

Points that bear on the author's objection (the truth about `push` gets spread over other steps):

- **It is a real cost, and the tools that offer a mirror pay for it in tooling.** systemd shows the relation "in properties of both units". Airflow and networkx store both `upstream` and `downstream` sets. `dependency-graph` has `dependenciesOf` and `dependantsOf`. Wherever a true mirror exists, the node can still be asked what it waits for.
- **Shape F spreads the truth too.** A drop-in, a reopened Rake task or a `tasks.named` block can sit in any file. The declaration of `push` no longer shows all its predecessors in either design. What differs is where the reader looks: at statements that mention `push` by name (F), or at every other step's `before` field (reverse). F is greppable by the name of the node you are asking about. The reverse field is not.
- **The reverse direction reads better from the extender's seat.** In the scenario the child owns `sign`, and "sign goes before push" is a sentence about `sign`. That is why MSBuild describes `BeforeTargets` as a way to "augment build logic you don't directly control". If a child Space cannot reach the collection that holds `push`, reverse is the only shape that works. bakefile's child can reach it, so this argument does not apply.
- **Unknown-name behaviour is weaker in the mirror tools.** tapable ignores unknown `before` names. pytest-order warns and ignores by default. systemd orders only when both units are present. The handle tools fail at once: `Rake::Task[]`, `tasks.named`, `dag.get_task`, petgraph and rustworkx indices, `dependency-graph`. A handle is a natural place for an eager check, which fits ADR 0013's choice to raise.

### Which vocabulary dominates?

| Meaning                         | Words                                                                        | Tools                                                                                         |
| ------------------------------- | ---------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------- |
| Pull it in and wait for it      | `dependsOn`, `depends_on`, `deps`, `task_dep`, `depends`, `addDependency`    | Gradle, Turborepo, Nx, compose, Terraform, Bazel, Dagster, doit, hk, mise, `dependency-graph` |
| same                            | `needs`, `requires`, `prerequisites`, `pre`                                  | GitHub Actions, Luigi, Rake, Make, invoke                                                     |
| Order only, if both are present | `After=`, `mustRunAfter`, `shouldRunAfter`, `after=`, `AfterTargets`         | systemd, Gradle, pytest-order, MSBuild                                                        |
| same                            | `wait_for`, order-only prerequisite                                          | Prefect, mise, Make                                                                           |
| Position in a graph             | `upstream` / `downstream`, `predecessors` / `successors`, `parent` / `child` | Airflow (also Dagster and Prefect prose), graphlib, networkx, rustworkx                       |

- "depends" is the most common word overall, and it almost always also means "this causes the other thing to run". Gradle, Make and systemd each have a separate order-only form, and each gives it a different word: `mustRunAfter`, order-only, `After=`.
- In a bakefile command every planned step runs anyway, so the edge is order only. `after` is the right family. Using `depends` or `needs` would suggest that naming a step pulls it into the plan.
- "wait" appears as `wait_for` (Prefect, mise). No tool uses a bare `wait(a, b)`.

### Is "get a handle, then add a dependency" an established pattern?

**Yes.** Rake (`Rake::Task[:push].enhance([:sign])`), Gradle (`tasks.named("push") { dependsOn("sign") }`), Airflow (`dag.get_task("push").set_upstream(sign)`), invoke (`push.pre`), Dagster (`spec.merge_attributes(deps=...)`), and at library level petgraph and rustworkx node indices.

- **Lookup names:** `Rake::Task[]`, `tasks.named()`, `dag.get_task()`. All fail at once on an unknown name. Rake adds did-you-mean suggestions.
- **Method names on the handle:** `enhance` (Rake), `dependsOn` / `mustRunAfter` / `finalizedBy` (Gradle), `set_upstream` / `set_downstream` (Airflow), `merge_attributes` (Dagster). Apart from `enhance` and `merge_attributes`, the handle exposes the same word as the declaration.
- **Two-name calls on the collection are the weaker form.** `steps.wait("push", "sign")` has the argument order of graphlib (`add(node, *predecessors)`) and `dependency-graph` (`addDependency(from, to)`): dependent first. networkx, petgraph and rustworkx put the earlier node first. The `toposort` README documents both readings side by side. A reader cannot know which convention applies without checking. A handle with a directional verb (`.after(...)`) or keyword arguments removes the question.

### Do any tools avoid edges entirely, and what do they lose?

- **gulp 4** replaced dependency arrays with `series` and `parallel`. Losses, from its own docs: a task referenced twice runs twice; composition is immediate, so names must already exist; and the result is an opaque function that nobody can insert into.
- **Celery canvas** composes `chain`, `group` and `chord`. A canvas is a value built by one author for one call. The only extension is `link`, a callback appended after a signature.
- **lefthook `jobs`** (earlier note) is an ordered list with nested groups. It has no "insert at", and merged lists have already come out in the wrong order once ([evilmartians/lefthook#1218](https://github.com/evilmartians/lefthook/issues/1218)).
- **Helpers that look like combinators but emit edges lose nothing:** Airflow `chain(op1, [op2, op3], op4)`, `nx.add_path(G, [...])`, DOT `a -> b -> c`. They are a way to write several edges in one line, and a third party can still add another edge afterwards. Airflow's own doc warns about one trap: lists in `chain` pair up element by element and do not cross-connect.

What a pure combinator tree cannot say is "this one step also waits for that one", across branches. It also has no natural place for a child class to add to a parent's plan, short of rebuilding the whole expression.

### Each candidate shape, its closest precedent and known pain points

| Candidate                                                             | Closest precedents                                                                                                                                                        | Known pain points                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| --------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **F**: `Step(after=...)` plus `steps.step("push").also_after("sign")` | Gradle `tasks.named("push") { mustRunAfter("sign") }`; Rake `Rake::Task[:push].enhance([:sign])`; systemd drop-in with `After=`; Make extra rule; graphlib repeated `add` | Predecessors of `push` are no longer all in its declaration (true for every tool in this row; they answer with a plan or graph view). The handle needs the node to exist first, so declaration order between parent and child matters (Gradle's `named` and Rake's `[]` both fail otherwise). A second verb (`also_after`) has no precedent; add-by-default with the same word does. If add and replace both exist, name the pair as Dagster does (`merge` and `replace`) or as Gradle does (`x` and `setX`), and avoid Turborepo's "plain form replaces" surprise. |
| **Reverse field**: `Step(before="push")`                              | systemd `Before=`; MSBuild `BeforeTargets`; pytest-order `before`; tapable `before`; rustworkx `add_parent`                                                               | Truth about `push` is spread over other nodes unless the graph can be queried from both ends (systemd, Airflow and networkx all store or show both). Mirror tools tend to tolerate unknown names. Reverse forms drift into different semantics (`finalizedBy`, `post`, `depends_post`). Gradle, Rake and Make never added one. Two ways to say one thing invites contradictory pairs (`a` before `b` and `a` after `b`), which then need a cycle error.                                                                                                             |
| **A**: ordered list, `steps.insert_before("push", {...})`             | lefthook `jobs`; pre-commit's list; MSBuild's older `$(BuildDependsOn)` list property (earlier note)                                                                      | One anchor only: "after `scan` and before `push`" needs the anchors to be neighbours already. No parallelism in the shape. Two children inserting before the same anchor get an order that depends on class order. lefthook's merged list came out reversed in [evilmartians/lefthook#1218](https://github.com/evilmartians/lefthook/issues/1218). MSBuild moved from the list property to `BeforeTargets` and `AfterTargets`.                                                                                                                                      |
| **C**: `steps.order("scan", "sign", "push")`                          | Airflow `chain()` and `a >> b`; `nx.add_path`; DOT chains; graphlib's graph-level `add`; `dependency-graph`                                                               | Edges live in statements apart from the steps, so reading one step shows none of its order (Airflow accepts this as its normal style: "declare your Tasks first, and then you declare their dependencies second"). A sequence reads unambiguously, earlier first, which a two-name call does not. Lists inside a chain have the pairwise versus cross surprise. Works best as sugar over stored edges, not as the only form.                                                                                                                                        |
| **Combinators**: `series(build, parallel(unit, scan), push)`          | gulp 4; Celery canvas; lefthook groups                                                                                                                                    | A shared step runs once per mention (gulp). No handle for a child to insert into a parent's expression. Names must exist at composition time. Cannot express a single cross-branch edge. gulp chose it to replace edges; nobody surveyed added it on top of third-party extension.                                                                                                                                                                                                                                                                                  |

### A check on the suspected bias toward F

The evidence supports F, with two corrections that the bias may have hidden:

1. **F's shape is standard; its extra verb is not.** The established handle APIs add with the declaring word.
2. **The reverse direction is not "messy" by consensus.** A third of the tools offer it, without warnings, and for a party that cannot reach the other node it is the only option. The tools that offer it keep the graph queryable from the dependent's side. If bakefile ever adds `before=`, the lesson from systemd and Airflow is to resolve it into the same stored edge set and show it on `push` in `--plan`. The lesson from Gradle is that a handle makes it unnecessary.

C is compatible with F, as in Airflow where `chain()` sits on top of per-task edges. A and the combinators replace the graph, and the tools that went that way gave up third-party insertion.

## 4. Open questions and unverified items

- **Make:** the error for an unknown prerequisite ("No rule to make target") is from memory. The double-colon rules page timed out and was not read.
- **Gradle:** that a string task name inside `dependsOn` or `mustRunAfter` is resolved only when the task graph is built, and what error it gives, is from memory. "No `mustRunBefore`" is from a search of `Task.java` on `master` only.
- **Graphviz DOT:** implicit node creation on first mention is from memory.
- **Airflow:** when cycles are detected, and what happens when tasks from two DAGs are linked, were not read.
- **Prefect:** "no third-party extension" is an inference from the imperative model. Only the `wait_for` parameter was read.
- **Dagster:** behaviour for an unknown key in `deps` was not checked. `map_asset_specs` exists in the same file but was not read.
- **Luigi:** extending `requires()` in a subclass is an inference. `luigi.util.requires` and `inherits` were not read.
- **doit:** "no public call to add a `task_dep` from outside" is from the two doc pages only.
- **invoke:** mutating `task.pre` from another module is an inference from the attribute being a plain list.
- **Celery:** where `link` stores the callback was not read.
- **Turborepo, Nx:** unknown task names in `dependsOn` were not checked. Nx merge rules between `targetDefaults`, inferred targets and `project.json` were not read.
- **Bazel:** eager failure on an unknown label, and the lack of any third-party way to add a `dep`, are from memory.
- **Terraform, compose, GitHub Actions:** the unknown-name behaviour in the table is from memory. Compose `depends_on` merging is inferred from the general sequence and mapping rules. Terraform gives no reason for rejecting `depends_on` in override blocks.
- **systemd:** "an `After=` naming an absent unit has no effect" is inferred from "both units are being started".
- **pytest-dependency:** not read closely; the usage page pulls its examples from files that were not fetched.
- **Not covered:** igraph, Boost Graph, Kubernetes and Argo `dependencies`, Snakemake `ruleorder`, CMake `add_dependencies(target dep...)`. CMake is likely another instance of "name the existing target again and add to it", but it was not read.
- **Open design questions for bakefile:**
    - Should the handle's adding method reuse the field's word (`steps.step("push").after("sign")`), given that every handle API surveyed does?
    - If a child restates a parent's step with a new `after=`, does that replace or add? Turborepo replaces and needed `$TURBO_EXTENDS$`; Rake and Make add. The answer should be the same for the handle and for redeclaration, or the two forms should have visibly different names.
    - Should `--plan` list each step's predecessors, including those added by a child? Every tool that lets edges be declared away from the node offers some view like this.
