import os

# bake test runs pytest with FORCE_COLOR; bake's consoles read it at import, before any fixture
for _name in ("FORCE_COLOR", "CLICOLOR_FORCE"):
    os.environ.pop(_name, None)
