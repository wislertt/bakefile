from dataclasses import dataclass


@dataclass(frozen=True)
class Scenario:
    name: str
    fixture: str
    argv: tuple[str, ...]
    help: str
    project_level: bool = False


SCENARIOS: dict[str, Scenario] = {
    s.name: s
    for s in [
        Scenario("inline", "inline", ("bake", "hello"), "bake hello, PEP 723 bakefile.py"),
        Scenario(
            "project", "project", ("bake", "hello"), "bake hello, project-level", project_level=True
        ),
        Scenario("global", "global", ("bake", "-g", "hello"), "bake -g hello, Global bakefile.py"),
        Scenario(
            "help",
            "bakelib",
            ("bake", "--help"),
            "bake --help, bakelib bakefile.py",
            project_level=True,
        ),
        Scenario(
            "bakelib",
            "bakelib",
            ("bake", "hello"),
            "bake hello, bakelib bakefile.py",
            project_level=True,
        ),
        Scenario(
            "repo-help",
            "repo",
            ("bake", "--help"),
            "bake --help in this repo (child is always the repo's .venv)",
            project_level=True,
        ),
        Scenario("bakefile-which", "project", ("bakefile", "which"), "bakefile which"),
        Scenario(
            "bakefile-find-python", "project", ("bakefile", "find-python"), "bakefile find-python"
        ),
        Scenario("bakefile-export", "project", ("bakefile", "export"), "bakefile export"),
        Scenario("bakefile-env", "project", ("bakefile", "env", "greeting"), "bakefile env NAME"),
        Scenario("bakefile-run", "project", ("bakefile", "run", "this"), "bakefile run this"),
        Scenario("bakefile-lint", "project", ("bakefile", "lint", "-b"), "bakefile lint -b"),
        Scenario("bakefile-sync", "inline", ("bakefile", "sync"), "bakefile sync, inline"),
        Scenario("bakefile-lock", "inline", ("bakefile", "lock"), "bakefile lock, inline"),
        Scenario(
            "bakefile-pip", "inline", ("bakefile", "pip", "list"), "bakefile pip list, inline"
        ),
        Scenario("bakefile-venv", "venv", ("bakefile", "venv"), "bakefile venv, inline"),
        Scenario("bakefile-init", "init", ("bakefile", "init"), "bakefile init, empty folder"),
        Scenario(
            "bakefile-add-inline", "add-inline", ("bakefile", "add-inline"), "bakefile add-inline"
        ),
    ]
}


def scenario_help() -> str:
    return "; ".join(f"{s.name}: {s.help}" for s in SCENARIOS.values())
