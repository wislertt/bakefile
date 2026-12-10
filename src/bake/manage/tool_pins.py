# uvx, not dependencies: ~50MB per script env, and our floors would bind the project's ruff/ty
# rewritten from uv.lock by `bake update`; the locked-pins lint step fails on drift
TOOL_PINS = {
    "ruff": "0.17.6",
    "ty": "1.3.0",
}


def tool_run_args(tool: str) -> list[str]:
    return ["tool", "run", f"{tool}@{TOOL_PINS[tool]}"]
