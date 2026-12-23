import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# how fnox 1.54.0 prints an error, by what the terminal and the environment ask for
URL = "https://fnox.jdx.dev/x"
BODY = "\n\n  x fake-quoted-line\n"
LINKED = f"Error: \x1b]8;;{URL}\x1b\\{{code}} (link)\x1b]8;;\x1b\\{BODY}"
ERROR_FORMS = {
    "plain": f"Error: {{code}} ({URL}){BODY}",
    "hyperlink": LINKED,
    "colour": f"Error: \x1b[31m{{code}}\x1b[0m (\x1b[36;1;4m{URL}\x1b[0m){BODY}",
    "colour-hyperlink": (
        f"Error: \x1b]8;;{URL}\x1b\\\x1b[31m{{code}} \x1b[0m\x1b[36;1;4m(link)\x1b[0m"
        f"\x1b]8;;\x1b\\{BODY}"
    ),
    "debug-log": f"\x1b[34mDEBUG\x1b[0m fnox::commands::get: fake-logged\n{LINKED}",
}
NO_ENTRY = ["fnox::secret::not_found", "fnox::config::not_found", "fnox::profile::not_found"]
AUTH_FAILED = "fnox::provider::auth_failed"
LOST_KEY = [
    "fnox::encryption::age::identity_read_failed",
    "fnox::encryption::age::decrypt_failed",
]

WRITTEN = "# written: "


@dataclass
class FakeFnox:
    entries: dict[str, str] = field(default_factory=dict)
    fails: dict[str, str] = field(default_factory=dict)
    drops_writes: bool = False
    error_form: str = ERROR_FORMS["plain"]
    calls: list[list[str]] = field(default_factory=list)
    remote: dict[str, str] = field(default_factory=dict)

    def __call__(self, argv: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append(argv)
        if argv[2] == "get":
            if argv[3] in self.remote:
                return subprocess.CompletedProcess(argv, 0, self.remote[argv[3]], "")
            return subprocess.CompletedProcess(
                argv, 1, "", self.error_form.format(code=AUTH_FAILED)
            )
        store = Path(argv[3])
        verb, key, *rest = argv[4:]
        if code := self.fails.get(verb):
            return subprocess.CompletedProcess(argv, 1, "", self.error_form.format(code=code))
        if verb == "set":
            if not self.drops_writes:
                with store.open("a", encoding="utf-8") as file:
                    file.write(f"{WRITTEN}{key} {rest[0]}\n")
            return subprocess.CompletedProcess(argv, 0, "", "")
        entries = self.saved(store)
        if key not in entries:
            return subprocess.CompletedProcess(
                argv, 1, "", self.error_form.format(code=NO_ENTRY[0])
            )
        if verb == "remove":
            self.entries.pop(key, None)
            lines = store.read_text(encoding="utf-8").splitlines(keepends=True)
            kept = [line for line in lines if not line.startswith(f"{WRITTEN}{key} ")]
            store.write_text("".join(kept), encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, f"{entries[key]}\n", "")

    def saved(self, store: Path) -> dict[str, str]:
        lines = store.read_text(encoding="utf-8").splitlines()
        written = [line.removeprefix(WRITTEN) for line in lines if line.startswith(WRITTEN)]
        return self.entries | dict(line.split(" ", 1) for line in written)
