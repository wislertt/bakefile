import base64
import json
import os
import subprocess
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# how fnox 1.54.0, and 1.58.0 in brackets, print an error by terminal and environment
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
    "brackets": f"error[{{code}}]: fake-quoted-line\n  url: {URL}\n",
    "brackets-colour": (
        "\x1b[1;31merror[{code}]\x1b[0m: \x1b[1mfake-quoted-line\x1b[0m\n"
        f"  \x1b[32murl\x1b[0m: {URL}\n"
    ),
}
NO_ENTRY = ["fnox::secret::not_found", "fnox::config::not_found", "fnox::profile::not_found"]
AUTH_FAILED = "fnox::provider::auth_failed"
# what fnox 1.54.0 answers when Bitwarden's server cannot be reached
UNREACHABLE = "fnox::provider::cli_failed"
# how fnox 1.54.0 passes on Bitwarden's answer to a bad token
INVALID_CLIENT = (
    f"Error: {UNREACHABLE} ({URL})\n\n  x Bitwarden Secrets Manager: CLI command failed: "
    'Received error message from server: [400 Bad Request] {"error":"invalid_client"}\n'
)
LOST_KEY = [
    "fnox::encryption::age::identity_read_failed",
    "fnox::encryption::age::decrypt_failed",
]

FAKE_RECIPIENT = "age1fake"


def empty_store(key_file: Path) -> str:
    return (
        '[providers.bake-cache-age]\ntype = "age"\n'
        f'key_file = "{key_file.as_posix()}"\nrecipients = ["{FAKE_RECIPIENT}"]\n\n[secrets]\n'
    )


def write_empty_store(store: Path, key_file: Path) -> None:
    key_file.touch()
    store.write_text(empty_store(key_file), encoding="utf-8")


def _entries(text: str) -> dict[str, str]:
    secrets = tomllib.loads(text).get("secrets", {})
    return {key: base64.b64decode(entry["value"]).decode() for key, entry in secrets.items()}


def _with_entries(text: str, entries: dict[str, str]) -> str:
    # the same layout as bake writes: the default profile's entries, then the other profiles
    head, _, rest = text.partition("[secrets]\n")
    _, profiles, tail = rest.partition("\n[profiles.")
    lines = [
        f'{key} = {{ provider = "bake-cache-age", '
        f"value = {json.dumps(base64.b64encode(value.encode()).decode())}, env = false }}\n"
        for key, value in entries.items()
    ]
    return f"{head}[secrets]\n{''.join(lines)}{profiles}{tail}"


@dataclass
class FakeFnox:
    entries: dict[str, str] = field(default_factory=dict)
    fails: dict[str, str] = field(default_factory=dict)
    drops_writes: bool = False
    error_form: str = ERROR_FORMS["plain"]
    rejection: str | None = None
    calls: list[list[str]] = field(default_factory=list)
    inputs: list[str | None] = field(default_factory=list)
    remote: dict[str, str] = field(default_factory=dict)
    credentials: dict[str, str] = field(default_factory=dict)
    envs: list[dict[str, str]] = field(default_factory=list)
    config_files: list[Path] = field(default_factory=list)

    def __call__(
        self,
        argv: list[str],
        *,
        input: str | None = None,
        env: Mapping[str, str | None] | None = None,
        **_kwargs: Any,
    ) -> subprocess.CompletedProcess[str]:
        if argv[1:] == ["config-files"]:
            listed = "".join(f"{file}\n" for file in self.config_files)
            return subprocess.CompletedProcess(argv, 0, listed, "")
        if argv[1:] == ["--version"]:
            return subprocess.CompletedProcess(argv, int("--version" in self.fails), "", "")
        self.calls.append(argv)
        self.inputs.append(input)
        # a failing test prints this list, so it leaves out the machine's other variables
        received = {
            name: value
            for name, value in {**os.environ, **(env or {})}.items()
            if value is not None and name.startswith(("FNOX_", "BWS_"))
        }
        self.envs.append(received)
        if argv[2] == "get":
            if code := self.fails.get("fetch"):
                return subprocess.CompletedProcess(argv, 1, "", self.error_form.format(code=code))
            if argv[3] in self.remote and self.credentials.items() <= received.items():
                return subprocess.CompletedProcess(argv, 0, self.remote[argv[3]], "")
            rejection = self.rejection or self.error_form.format(code=AUTH_FAILED)
            return subprocess.CompletedProcess(argv, 1, "", rejection)
        file = Path(argv[3])
        text = input if file == Path("/dev/stdin") else file.read_text(encoding="utf-8")
        assert text is not None
        verb, key, *_flags = argv[4:]
        if code := self.fails.get(verb):
            return subprocess.CompletedProcess(argv, 1, "", self.error_form.format(code=code))
        written = _entries(text)
        if verb == "set":
            assert input is not None
            if not self.drops_writes:
                saved = _with_entries(text, {**written, key: input})
                Path(argv[3]).write_text(saved, encoding="utf-8")
            return subprocess.CompletedProcess(argv, 0, "", "")
        entries = self.entries | written
        if key not in entries:
            return subprocess.CompletedProcess(
                argv, 1, "", self.error_form.format(code=NO_ENTRY[0])
            )
        if verb == "remove":
            self.entries.pop(key, None)
            written.pop(key, None)
            Path(argv[3]).write_text(_with_entries(text, written), encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, f"{entries[key]}\n", "")

    def saved(self, store: Path) -> dict[str, str]:
        return self.entries | _entries(store.read_text(encoding="utf-8"))
