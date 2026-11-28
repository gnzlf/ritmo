"""toolanim scripting API — the same module scripts get with `import toolanim` inside the program.

    import toolanim as ta
    ta.help()                  # every command by category
    ta.help("set_key")         # one command

Reference: docs/API.md (generated from ritmo/api.py). Examples: examples/scripts/.
"""
from ritmo.api import *                    # noqa: F401,F403
from ritmo.api import (ToolanimError, attach, commands, help, reference_json,  # noqa: F401
                       reference_markdown, ROTATE_ORDERS, TANGENTS, SHORT)
