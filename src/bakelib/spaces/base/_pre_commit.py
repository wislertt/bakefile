import re

from bakelib.managed_content import ManagedFile

from ._gitignore import _GitignoreSpace


class _PreCommitSpace(_GitignoreSpace):
    def _get_pre_commit_hooks(self) -> dict[str, str]:
        return {}

    def _pre_commit_config(self) -> ManagedFile:
        config = ManagedFile(__package__, "pre-commit-config.yaml")
        # sorted, so the file does not depend on base order
        for hook_id, text in sorted(self._get_pre_commit_hooks().items()):
            block = "hook_" + re.sub(r"[^a-z0-9_]", "_", hook_id.lower())
            config = config.insert(
                "space_hooks",
                f"# (editable) {hook_id} hook\n{{% editable {block} %}}\n{text.rstrip()}\n"
                "{% endeditable %}\n",
            )
        return config
