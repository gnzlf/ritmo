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


# flags that take no value (MEL command syntax): the next word is an argument, not their value
BOOL_FLAGS = {"r", "replace", "add", "af", "addFirst", "d", "deselect", "tgl", "toggle", "cl", "clear", "q", "query",
              "e", "edit", "ex", "exists", "sl", "selection", "l", "long", "hi", "hierarchy", "ne", "noExpand",
              "ws", "worldSpace", "os", "objectSpace", "relative", "absolute", "k", "keyable", "tc", "timeChange",
              "vc", "valueChange", "iv", "indexValue", "sn", "shortNames", "fl", "flatten", "o", "objectsOnly",
              "c", "children", "p", "parent", "ad", "allDescendents", "s", "shapes", "lock", "lk", "an", "animated",
              "v", "visible", "ap", "allParents", "fp", "fullPath", "ra", "removeAll", "da", "deselectAll",
              "ac", "allCurves", "cp", "copy", "pas", "paste", "update", "uh", "unhide", "nr", "noReturn"}


def _split_statements(code):
    out, cur, q, depth = [], "", None, 0
    for ch in code:
        if q:
            cur += ch
            if ch == q and not cur.endswith("\\" + q):
                q = None
            continue
        if ch in "\"'":
            q = ch
        elif ch in "({":
            depth += 1
        elif ch in ")}":
            depth -= 1
        if ch == ";" and depth <= 0:
            out.append(cur.strip()); cur = ""
            continue
        cur += ch
    if cur.strip():
        out.append(cur.strip())
    return [x for x in out if x and not x.startswith("//")]


def _num(t):
    try:
        f = float(t)
    except ValueError:
        return None
    return int(f) if re.fullmatch(r"-?\d+", t) else f


def _command(stmt):
    """MEL command syntax ("select -r pCube1", "setAttr \"ctrl.tx\" 5", "currentTime 12") on maya.cmds."""
    import shlex
    try:
        toks = shlex.split(stmt, posix=True)
    except ValueError:
        return False, None
    if not toks or not re.fullmatch(r"[A-Za-z_]\w*", toks[0]):
        return False, None
    name, rest = toks[0], toks[1:]
    if name == "print":
        print(" ".join(t for t in rest if t != "+").replace("\\n", "\n"), end="")
        return True, None
    from . import cmds
    fn = cmds.__dict__.get(name)
    if fn is None or not callable(fn):
        return False, None
    args, kw, i = [], {}, 0
    while i < len(rest):
        t = rest[i]
        if t.startswith("-") and len(t) > 1 and _num(t) is None:
            flag = t[1:]
            vals = []
            if flag not in BOOL_FLAGS:
                j = i + 1
                while j < len(rest) and not (rest[j].startswith("-") and _num(rest[j]) is None):
                    v = _num(rest[j])
                    if v is None and vals:
                        break
                    vals.append(rest[j] if v is None else v)
                    j += 1
                    if v is None:
                        break
                i = j
            else:
                i += 1
            kw[flag] = True if not vals else (vals[0] if len(vals) == 1 else tuple(vals))
            continue
        v = _num(t)
        args.append(t if v is None else v)
        i += 1
    return True, fn(*args, **kw)


def eval(expr):
    parts = _split_statements(str(expr))
    if len(parts) > 1:
        res = None
        for p in parts:
            res = eval(p)
        return res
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
    m = re.fullmatch(r'print\s*\(?\s*"((?:[^"\\]|\\.)*)"\s*\)?', s, re.S)
    if m:
        print(m.group(1).replace("\\n", "\n").replace('\\"', '"'), end="")
        return None
    ok, res = _command(s)
    if ok:
        return res
    note_unsupported("mel: " + s[:60] if s else "mel")
    raise MayaCompatError("MEL is not available in toolanim: %s" % s[:80])


def source(*a, **kw):
    return None
