import os

# bake test runs pytest with FORCE_COLOR; bake's consoles read it at import, before any fixture
if os.environ.pop("FORCE_COLOR", None):
    # pytest's own report keeps bake's colour: it reads PY_COLORS first, bake's consoles never do
    os.environ.setdefault("PY_COLORS", "1")
os.environ.pop("CLICOLOR_FORCE", None)
# bake test runs pytest in a step, which marks it nested and so turns off its GitHub groups
os.environ.pop("_BAKE_NESTED", None)
