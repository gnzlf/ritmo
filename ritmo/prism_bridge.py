"""Prism Pipeline inside toolanim (like Prism in Maya): finds Prism, registers the toolanim app plugin shipped in
prism_plugin/Toolanim and starts PrismCore(app="Toolanim") in the running window.

Prism is found through PRISM_ROOT, ~/.ritmo/prism.json (written by Prism Settings > DCC apps > Toolanim) or its
default install folder. RITMO_NO_PRISM=1 keeps it off.
"""
import json
import os
import platform
import sys

PLUGIN_DIR = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "prism_plugin", "Toolanim"))
CONFIG = os.path.join(os.path.expanduser("~"), ".ritmo", "prism.json")


def plugin_dir():
    """The Toolanim Prism plugin (next to the package; in the installer next to the executable)."""
    cands = [PLUGIN_DIR]
    if getattr(sys, "frozen", False):
        cands[:0] = [os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(sys.executable)), "prism_plugin", "Toolanim"),
                     os.path.join(os.path.dirname(sys.executable), "prism_plugin", "Toolanim")]
    for c in cands:
        if os.path.exists(os.path.join(c, "Scripts", "Prism_Toolanim_init.py")):
            return c
    return PLUGIN_DIR


def config():
    try:
        with open(CONFIG) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def find_prism():
    """Prism 2 root folder or None."""
    cands = [os.environ.get("PRISM_ROOT"), config().get("prismRoot")]
    if platform.system() == "Windows":
        cands += [os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Prism2"), r"C:\Prism2"]
    else:
        cands += ["/opt/Prism2", os.path.expanduser("~/Prism2")]
    for c in cands:
        if c and os.path.exists(os.path.join(c, "Scripts", "PrismCore.py")):
            return os.path.normpath(c)
    return None


def user_prism_dir():
    """Prism's per-user preferences folder (Documents/Prism2, or PRISM_USER_PREFS like Prism)."""
    if os.environ.get("PRISM_USER_PREFS"):
        return os.environ["PRISM_USER_PREFS"]
    if platform.system() == "Windows":
        try:
            import ctypes.wintypes
            buf = ctypes.create_unicode_buffer(ctypes.wintypes.MAX_PATH)
            ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf)          # CSIDL_PERSONAL (Documents)
            docs = buf.value
        except Exception:
            docs = os.path.join(os.path.expanduser("~"), "Documents")
    else:
        docs = os.path.expanduser("~")
    return os.path.join(docs, "Prism2")


def plugin_registered():
    p = os.path.join(user_prism_dir(), "PluginPaths.json")
    try:
        with open(p) as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return False
    want = os.path.normcase(os.path.normpath(plugin_dir()))
    return any(os.path.normcase(os.path.normpath(e.get("path", ""))) == want for e in data.get("plugins", []))


def register_plugin():
    """Add the Toolanim plugin to Prism's plugin paths (Documents/Prism2/PluginPaths.json, a .bak is kept)."""
    p = os.path.join(user_prism_dir(), "PluginPaths.json")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    try:
        with open(p) as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = {"plugins": [], "searchPaths": []}
    if plugin_registered():
        return p
    if os.path.exists(p):
        import shutil
        shutil.copy2(p, p + ".toolanim.bak")
    data.setdefault("plugins", []).append({"path": plugin_dir()})
    tmp = p + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(data, fh, indent=4)
    os.replace(tmp, p)
    return p


def start(win):
    """PrismCore(app="Toolanim") in this window. Returns the core (None when Prism is not installed)."""
    if os.environ.get("RITMO_NO_PRISM") == "1":
        return None
    root = find_prism()
    if root is None:
        return None
    if not plugin_registered():
        register_plugin()
    os.environ.setdefault("PRISM_ROOT", root)
    scripts = os.path.join(root, "Scripts")
    if scripts not in sys.path:
        sys.path.append(scripts)                     # appended: toolanim's own numpy / PySide6 stay first
    import PrismCore
    args = [a for a in os.environ.get("RITMO_PRISM_ARGS", "").split(",") if a]
    win.pcore = PrismCore.PrismCore(app="Toolanim", prismArgs=args)
    return win.pcore
