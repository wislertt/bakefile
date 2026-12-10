def section(text: str, heading: str) -> str:
    _, found, rest = text.partition(f"\n## {heading}\n\n")
    assert found, f"no section {heading!r}"
    return rest.split("\n## ", 1)[0]
