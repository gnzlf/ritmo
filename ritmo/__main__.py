import os
import sys

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ritmo.app_paths import setup_runtime  # noqa: E402

setup_runtime()

if "--warmup" in sys.argv:
    from ritmo.engine.warmup import warmup
    warmup()
    sys.exit(0)

if "--uninstall" in sys.argv:
    from ritmo.install_support import uninstall_from_app
    uninstall_from_app()
    sys.exit(0)

if "--mcp" in sys.argv:                  # the MCP server for Claude (docs/MCP.md): no window
    from ritmo.mcp.server import main as mcp_main
    sys.exit(mcp_main())

if "--version" in sys.argv:
    from ritmo import __version__
    print(__version__)
    sys.exit(0)

from ritmo.ui.main_window import main  # noqa: E402

sys.exit(main())
