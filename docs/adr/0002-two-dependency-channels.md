# Loose floors for libraries, exact pins in a `locked` extra

`[project.dependencies]` holds true minimum floors so library consumers keep resolver freedom. The public `[project.optional-dependencies.locked]` extra holds exact `==` pins for using bakefile as a CLI (`uv tool install "bakefile[locked]"`), giving a reproducible tested set. Pins change only through `bake update`, and a `# hold` comment exempts one.

## Considered Options

- **One exact-pinned list.** Rejected: it would break library consumers' resolution.
- **One loose list.** Rejected: tool installs would drift away from the tested set.
