"""Run Maya Python scripts inside toolanim.

`install(app)` puts a `maya` package in sys.modules (maya.cmds, maya.mel, maya.utils, maya.OpenMaya,
maya.OpenMayaUI, maya.api.*) that works on the toolanim scene: rig controls are Maya nodes named
"namespace:control", their channels are plugs ("ns:ctrl.translateX"), keyed channels are animCurve nodes
("ns:ctrl_translateX"), workspaceControl / window give real Qt widgets docked in the toolanim window, and
OpenMayaUI.MQtUtil returns their pointers so shiboken.wrapInstance works as in Maya.

Only part of Maya exists here: a command or flag that toolanim does not have raises
`MayaCompatError` and is listed by `unsupported()`, so a tool fails clearly instead of doing something wrong.
"""
import os
import sys
import types

_APP = None
_UNSUPPORTED = {}


class MayaCompatError(RuntimeError):
    pass


def app():
    return _APP


def note_unsupported(what):
    _UNSUPPORTED[what] = _UNSUPPORTED.get(what, 0) + 1


def unsupported():
    """{command or command:flag: times} that scripts asked for and toolanim does not have."""
    return dict(sorted(_UNSUPPORTED.items(), key=lambda kv: -kv[1]))


def maya_app_dir():
    """Maya's user folder (Documents/maya): scripts installed for Maya (AnimKey, ...) live there."""
    env = os.environ.get("MAYA_APP_DIR")
    if env:
        return env
    home = os.path.expanduser("~")
    for d in (os.path.join(home, "Documents", "maya"), os.path.join(home, "maya")):
        if os.path.isdir(d):
            return d
    return os.path.join(home, "Documents", "maya")


def install(app=None):
    """Make `import maya.cmds` (and friends) work on this toolanim session. Safe to call again."""
    global _APP
    if app is not None:
        _APP = app
    from . import cmds, mel, utils, openmaya, openmayaui, openmayaanim
    maya = sys.modules.get("maya")
    if maya is None or not getattr(maya, "_toolanim", False):
        maya = types.ModuleType("maya")
        maya.__path__ = []
        maya._toolanim = True
        sys.modules["maya"] = maya
        api = types.ModuleType("maya.api"); api.__path__ = []
        sys.modules["maya.api"] = api
        maya.api = api
        for name, mod in (("cmds", cmds), ("mel", mel), ("utils", utils), ("OpenMaya", openmaya.v1),
                          ("OpenMayaUI", openmayaui.v1), ("OpenMayaAnim", openmayaanim.v1)):
            sys.modules["maya." + name] = mod
            setattr(maya, name, mod)
        for name, mod in (("OpenMaya", openmaya.v2), ("OpenMayaUI", openmayaui.v2), ("OpenMayaAnim", openmayaanim.v2)):
            sys.modules["maya.api." + name] = mod
            setattr(api, name, mod)
        if "shiboken2" not in sys.modules:
            import shiboken6
            sys.modules["shiboken2"] = shiboken6
        if "pymel" not in sys.modules:
            pass                                   # pymel is not emulated
    d = maya_app_dir()
    if os.path.isdir(d) and d not in sys.path:
        sys.path.append(d)                         # Maya's own user folder: AnimKey installs itself there
    for sub in ("scripts",):
        p = os.path.join(d, sub)
        if os.path.isdir(p) and p not in sys.path:
            sys.path.append(p)
    return sys.modules["maya"]
