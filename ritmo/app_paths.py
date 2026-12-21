"""Per-user folders and runtime setup shared by the app, the installer and the updater."""
import os
import sys


def frozen():
    return bool(getattr(sys, "frozen", False))


def data_dir():
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    else:                                   # Linux / macOS: the XDG data folder
        base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    from . import APP_NAME
    d = os.path.join(base, APP_NAME)
    os.makedirs(d, exist_ok=True)
    return d


def setup_runtime():
    """Must run before numba is imported: put the JIT cache in a writable per-user folder."""
    if frozen() or not os.environ.get("NUMBA_CACHE_DIR"):
        if frozen():
            from . import __version__
            os.environ["NUMBA_CACHE_DIR"] = os.path.join(data_dir(), "numba_cache", __version__)
    if frozen():
        # keep Qt quiet about the missing console
        os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.*=false")
