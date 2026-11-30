from bakelib.utils.gitignore import GITHUB, Upstream

from ._migrations import _MigrationsSpace


class _GitignoreSpace(_MigrationsSpace):
    def _get_gitignore_templates(self) -> set[str]:
        # every repo runs bakefile.py, which leaves __pycache__/ behind
        return {"Global/macOS", "Global/Windows", "Global/VisualStudioCode", "Python"}

    def _get_gitignore_upstream(self) -> Upstream:
        return GITHUB

    def _get_gitignore_lines(self) -> set[str]:
        return {
            ".env*",
            "*.local.md",
            "*.local.toml",
            ".claude/settings.local.json",
            ".claude/worktrees/",
            ".playwright-mcp/",
            ".scratch",
            "**/.ssh/id_*",
            "**/.ssh/*_id_*",
            "**/.ssh/known_hosts",
        }
