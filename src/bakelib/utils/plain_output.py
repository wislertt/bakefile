# for a tool whose captured output is parsed: `gh` colours even a pipe when these are inherited
PLAIN_OUTPUT_ENV: dict[str, str | None] = {
    "NO_COLOR": "1",
    "FORCE_COLOR": None,
    "CLICOLOR_FORCE": None,
}
