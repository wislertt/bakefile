import re


def canonical_name(name: str) -> str:
    # PEP 503 normalisation, so distribution names compare across spellings
    return re.sub(r"[-_.]+", "-", name).lower()
