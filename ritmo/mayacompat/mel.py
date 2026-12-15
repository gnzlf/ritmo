"""maya.mel: the few MEL expressions animation scripts use (global UI names, getModifiers, setToolTo...)."""
import re

from . import MayaCompatError, note_unsupported, app as _app

GLOBALS = {"gPlayBackSlider": "timeControl1", "gChannelBoxName": "mainChannelBox", "gMainWindow": "MayaWindow",
           "gMainProgressBar": "mainProgressBar", "gWorkspaceControlLock": 0, "gGraphEditor": "graphEditor1",
           "gShelfTopLevel": "ShelfLayout", "gMainPane": "MainPane"}


def _modifiers():
    from PySide6 import QtCore, QtWidgets
    m = QtWidgets.QApplication.keyboardModifiers()
    v = 0
    if m & QtCore.Qt.ShiftModifier:
        v |= 1
    if m & QtCore.Qt.ControlModifier:
        v |= 4
    if m & QtCore.Qt.AltModifier:
        v |= 8
    return v


def eval(expr):
    s = str(expr).strip().rstrip(";").strip()
    # "global string $gX; $tmp = $gX" / "$tmp=$gX"
    m = re.search(r"\$\w+\s*=\s*\$(g\w+)\s*;?\s*$", s)
    if m and m.group(1) in GLOBALS:
        return GLOBALS[m.group(1)]
    if s == "getModifiers":
        return _modifiers()
    m = re.match(r"setToolTo\s+(\w+)$", s)
    if m:
        from . import cmds
        return cmds.setToolTo(m.group(1))
    if s in ("GraphEditor", "tearOffPanel \"Graph Editor\" graphEditor true"):
        a = _app()
        if a is not None:
            a.toggle_dock("Graph Editor", True)
        return None
    m = re.match(r"python\(\"(.*)\"\)$", s, re.S)
    if m:
        return __builtins__["eval"](m.group(1).replace('\\"', '"')) if isinstance(__builtins__, dict) else None
    m = re.match(r'enableIsolateSelect\s*\(\s*"?[\w|]*"?\s*,\s*(\d)\s*\)', s)
    if m:
        from . import cmds
        return cmds.isolateSelect("modelPanel4", state=int(m.group(1)))
    if s.startswith("global ") and "=" not in s:
        return None
    if s.startswith(("doTemplateChannel", "enableIsolateSelect", "updateEditorFeedbackAttrs", "refreshAE",
                     "global proc", "source ")):
        return None
    note_unsupported("mel: " + s[:60] if s else "mel")
    raise MayaCompatError("MEL is not available in toolanim: %s" % s[:80])


def source(*a, **kw):
    return None
