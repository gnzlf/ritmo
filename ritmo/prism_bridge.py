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


def _versioned(base):
    """Version folders (v2.1.4 ...) inside base, newest first."""
    import re
    try:
        names = [n for n in os.listdir(base) if re.match(r"v?\d+(\.\d+)*$", n)]
    except OSError:
        return []
    key = lambda n: [int(x) for x in re.findall(r"\d+", n)]
    return [os.path.join(base, n) for n in sorted(names, key=key, reverse=True)]


def find_prism():
    """Prism 2 root folder or None."""
    cands = [os.environ.get("PRISM_ROOT"), config().get("prismRoot")]
    if platform.system() == "Windows":
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        cands += _versioned(os.path.join(pf, "Prism Pipeline"))        # Prism 2.1+ (Hub installer): <ver>\Scripts
        cands += [os.path.join(pf, "Prism2"), r"C:\Prism2"]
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


def incompatible_plugins():
    """Prism plugins shipped only as compiled modules for other Python versions (Prism 2.1 builds cp39/310/311/313;
    toolanim runs 3.12). Loading them fails with a popup each, so they are left unloaded."""
    tag = "cp%d%d" % sys.version_info[:2]
    try:
        with open(os.path.join(user_prism_dir(), "PluginPaths.json")) as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = {}
    dirs = [e.get("path", "") for e in data.get("plugins", [])]
    root = os.environ.get("PRISM_ROOT") or find_prism() or ""
    search = [s for s in data.get("searchPaths", [])]
    search += [p for p in os.environ.get("PRISM_PLUGIN_SEARCH_PATHS", "").split(os.pathsep) if p]
    if root and platform.system() == "Windows":                # Prism 2.1's computer plugin folder
        search.append(os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), "Prism Pipeline", "plugins",
                                   os.path.basename(os.path.normpath(root))))
    for s in search:
        sp = s.get("path", "") if isinstance(s, dict) else s
        try:
            dirs += [os.path.join(sp, n) for n in os.listdir(sp)]
        except OSError:
            pass
    out = []
    for d in dirs:
        try:
            names = os.listdir(os.path.join(d, "Scripts"))
        except OSError:
            continue
        pyd = [n for n in names if n.endswith(".pyd") or n.endswith(".so")]
        if pyd and not any(".%s-" % tag in n for n in pyd):
            out.append(os.path.basename(os.path.normpath(d)))
    return out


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
    skip = incompatible_plugins()
    if skip:                                         # compiled for other Pythons: skipped quietly, no error popups
        old = [n for n in os.environ.get("PRISM_IGNORE_AUTOLOAD_PLUGINS", "").split(",") if n.strip()]
        os.environ["PRISM_IGNORE_AUTOLOAD_PLUGINS"] = ",".join(dict.fromkeys(old + skip))
    scripts = os.path.join(root, "Scripts")
    if scripts not in sys.path:
        sys.path.append(scripts)                     # appended: toolanim's own numpy / PySide6 stay first
    import PrismCore
    args = [a for a in os.environ.get("RITMO_PRISM_ARGS", "").split(",") if a]
    win.pcore = PrismCore.PrismCore(app="Toolanim", prismArgs=args)
    return win.pcore
