"""maya.cmds on the toolanim scene (see ritmo.mayacompat). Flags take Maya's long or short names."""
import fnmatch
import os
import sys

from . import MayaCompatError, note_unsupported, maya_app_dir, app as _app
from . import bridge as B

_UNDO_DEPTH = [0]
_OPTION_VARS = {}
_SCRIPT_JOBS = {}
_NEXT_JOB = [1]


def _flag(kw, *names, default=None):
    for n in names:
        if n in kw:
            return kw[n]
    return default


def _has(kw, *names):
    return any(n in kw and kw[n] not in (False, None) for n in names)


def _q(kw):
    return _has(kw, "query", "q")


def _e(kw):
    return _has(kw, "edit", "e")


def _list(x):
    if x is None:
        return []
    if isinstance(x, (list, tuple, set)):
        out = []
        for i in x:
            out.extend(_list(i))
        return out
    return [x]


def _unsupported(cmd, flag=None):
    what = cmd if flag is None else "%s -%s" % (cmd, flag)
    note_unsupported(what)
    raise MayaCompatError("maya.cmds.%s is not available in toolanim" % what)


def __getattr__(name):
    if name.startswith("__"):
        raise AttributeError(name)

    def missing(*a, **k):
        _unsupported(name)
    missing.__name__ = name
    return missing


# ---------------------------------------------------------------------- info
def about(*a, **kw):
    if _has(kw, "version", "v"):
        return "2025"
    if _has(kw, "apiVersion", "api"):
        return 20250000
    if _has(kw, "majorVersion"):
        return "2025"
    if _has(kw, "batch", "b"):
        return _app() is None
    if _has(kw, "windows", "nt", "win64"):
        return sys.platform.startswith("win")
    if _has(kw, "macOS", "mac"):
        return sys.platform == "darwin"
    if _has(kw, "linux", "li"):
        return sys.platform.startswith("linux")
    if _has(kw, "operatingSystem", "os"):
        return {"win32": "win64", "darwin": "mac"}.get(sys.platform, "linux64")
    if _has(kw, "product", "p"):
        return "toolanim (Maya compatibility)"
    if _has(kw, "uiLanguage", "uil"):
        return "en_US"
    return "2025"


def internalVar(*a, **kw):
    d = maya_app_dir()
    if _has(kw, "userAppDir", "uad"):
        return d.replace("\\", "/").rstrip("/") + "/"
    if _has(kw, "userScriptDir", "usd"):
        return os.path.join(d, "scripts").replace("\\", "/") + "/"
    if _has(kw, "userPrefDir", "upd"):
        return os.path.join(d, "prefs").replace("\\", "/") + "/"
    if _has(kw, "userTmpDir", "utd"):
        import tempfile
        return tempfile.gettempdir().replace("\\", "/") + "/"
    if _has(kw, "userBitmapsDir", "ubd"):
        return os.path.join(d, "prefs", "icons").replace("\\", "/") + "/"
    _unsupported("internalVar", ",".join(kw))


def pluginInfo(*a, **kw):
    if _q(kw):
        return False
    return None


def loadPlugin(*a, **kw):
    note_unsupported("loadPlugin")
    return None


def unloadPlugin(*a, **kw):
    return None


def optionVar(*a, **kw):
    if _has(kw, "exists", "ex"):
        return _flag(kw, "exists", "ex") in _OPTION_VARS
    if _has(kw, "query", "q"):
        return _OPTION_VARS.get(_flag(kw, "query", "q"), 0)
    if _has(kw, "remove", "rm"):
        _OPTION_VARS.pop(_flag(kw, "remove", "rm"), None)
        return None
    for f in ("intValue", "iv", "floatValue", "fv", "stringValue", "sv"):
        if f in kw:
            k, v = kw[f]
            _OPTION_VARS[k] = v
    for f in ("stringValueAppend", "sva", "intValueAppend", "iva", "floatValueAppend", "fva"):
        if f in kw:
            k, v = kw[f]
            cur = _OPTION_VARS.get(k)
            _OPTION_VARS[k] = (cur if isinstance(cur, list) else ([] if cur is None else [cur])) + [v]
    return None


def warning(*a, **kw):
    msg = " ".join(str(x) for x in a)
    sys.stderr.write("# Warning: %s\n" % msg)
    ap = _app()
    if ap is not None:
        ap.status.showMessage("Warning: " + msg, 5000)


def error(*a, **kw):
    raise RuntimeError(" ".join(str(x) for x in a))


def inViewMessage(*a, **kw):
    msg = _flag(kw, "assistMessage", "amg", "message", "msg", "statusMessage", "smg", default="")
    import re
    msg = re.sub(r"<[^>]+>", "", str(msg))
    ap = _app()
    if ap is not None and msg:
        ap.status.showMessage(msg, int(_flag(kw, "fadeStayTime", "fst", default=2500) or 2500))
    return None


def headsUpMessage(msg="", **kw):
    return inViewMessage(message=msg)


def waitCursor(*a, **kw):
    return None


def refresh(*a, **kw):
    ap = _app()
    if ap is not None:
        for vp in getattr(ap, "all_viewports", [ap.viewport]):
            vp.update()
        if _has(kw, "force", "f"):
            from PySide6 import QtWidgets
            QtWidgets.QApplication.processEvents()


def dgdirty(*a, **kw):
    B.scene().invalidate()


def evalDeferred(cmd=None, *a, **kw):
    from . import utils
    utils.executeDeferred(cmd)


def scriptEditorInfo(*a, **kw):
    return None


def progressBar(*a, **kw):
    if _q(kw):
        return False
    return None


def currentUnit(*a, **kw):
    if _q(kw):
        if _has(kw, "time", "t"):
            s = B.scene()
            return {24: "film", 25: "pal", 30: "ntsc", 48: "show", 50: "palf", 60: "ntscf"}.get(int(round(s.fps)), "%gfps" % s.fps)
        if _has(kw, "angle", "a"):
            return "deg"
        return "cm"
    return None


def evaluationManager(*a, **kw):
    if _q(kw) and _has(kw, "mode"):
        return ["parallel"]
    return None


# ---------------------------------------------------------------------- undo
def undoInfo(*a, **kw):
    from .. import api
    if _has(kw, "openChunk", "ock"):
        if _UNDO_DEPTH[0] == 0:
            B.scene().checkpoint()
        _UNDO_DEPTH[0] += 1
        api._STATE["chunk"] = api._STATE.get("chunk", 0) + 1
        return None
    if _has(kw, "closeChunk", "cck"):
        if _UNDO_DEPTH[0] > 0:
            _UNDO_DEPTH[0] -= 1
            api._STATE["chunk"] = max(0, api._STATE.get("chunk", 1) - 1)
            if _UNDO_DEPTH[0] == 0:
                B.changed(True)
        return None
    if _q(kw):
        return True
    return None


def undo(*a, **kw):
    ap = _app()
    (ap.undo if ap is not None else B.scene().undo)()


def redo(*a, **kw):
    ap = _app()
    (ap.redo if ap is not None else B.scene().redo)()


def _checkpoint():
    if _UNDO_DEPTH[0] == 0:
        B.scene().checkpoint()


def _done():
    if _UNDO_DEPTH[0] == 0:
        B.changed(True)


# ---------------------------------------------------------------------- nodes
def _all_nodes():
    s = B.scene()
    for ri, inst in enumerate(s.rigs):
        for n in getattr(inst.rig, "nodes", {}):
            yield ri, n


def _node_type(ri, n):
    node = B.scene().rigs[ri].rig.nodes.get(n)
    t = getattr(node, "type", None) or "transform"
    return {"joint": "joint"}.get(t, "transform" if t in ("transform", "control") else t)


def objExists(name, **kw):
    name = str(name)
    if "." in B.leaf(name):
        return B.find_plug(name) is not None
    return (B.find_node(name) is not None or B.find_curve(name) is not None or _shape_of(name) is not None
            or name in _UI_EXISTS() or name in ("persp", "top", "front", "side", "time1"))


def _UI_EXISTS():
    from . import ui
    return ui.registry()


def _shape_of(name):
    nm = str(name)
    if nm.endswith("Shape"):
        hit = B.find_node(nm[:-5])
        if hit is not None:
            node = B.scene().rigs[hit[0]].rig.nodes[hit[1]]
            if getattr(node, "type", "") == "mesh":
                return hit, "mesh"
            if getattr(node, "is_control", False):
                return hit, "nurbsCurve"
    return None


def nodeType(name, **kw):
    if _has(kw, "apiType", "api"):
        return "kTransform"
    sh = _shape_of(name)
    if sh is not None:
        if _has(kw, "inherited", "i"):
            return ["containerBase", "entity", "dagNode", "shape", "geometryShape", "deformableShape",
                    "controlPoint", "curveShape" if sh[1] == "nurbsCurve" else "surfaceShape", sh[1]]
        return sh[1]
    c = B.find_curve(name)
    if c is not None:
        return B.curve_type(*c)
    hit = B.find_node(str(name).split(".")[0])
    if hit is None:
        raise RuntimeError("No object matches name: %s" % name)
    if _has(kw, "inherited", "i"):
        t = _node_type(*hit)
        return ["containerBase", "entity", "dagNode", "transform"] + (["joint"] if t == "joint" else [])
    return _node_type(*hit)


def objectType(name, **kw):
    if "isAType" in kw or "isa" in kw:
        want = _flag(kw, "isAType", "isa")
        try:
            return want in (nodeType(name, inherited=True) or []) or nodeType(name) == want
        except Exception:
            return False
    if "isType" in kw:
        return nodeType(name) == kw["isType"]
    return nodeType(name)


def ls(*args, **kw):
    sel = _has(kw, "selection", "sl")
    long_ = _has(kw, "long", "l")
    typ = _flag(kw, "type", "typ")
    types = set(_list(typ))
    out = []

    def name(ri, n):
        return B.long_name(ri, n) if long_ else B.maya_name(ri, n)
    if typ and types & {"animLayer", "camera", "mesh", "nurbsCurve", "reference", "objectSet", "container",
                        "locator", "parentConstraint", "constraint", "animBlendNodeBase", "displayLayer",
                        "shadingEngine", "skinCluster", "ikHandle", "dagContainer"}:
        return []
    if typ and types & {"animCurve", "animCurveTL", "animCurveTA", "animCurveTU"}:
        s = B.scene()
        for ri, inst in enumerate(s.rigs):
            for cid, c in inst.curves.items():
                if c is not None and c.keys and (B.curve_type(ri, cid) in types or "animCurve" in types):
                    out.append(B.curve_name(ri, cid))
        if args:                                    # Maya: only the curves the names / patterns match
            pats = [B.leaf(str(x)) for x in _list(args)]
            out = [o for o in out if any(fnmatch.fnmatchcase(o, x) for x in pats)]
        return out
    if sel:
        items = B.selection()
        if args:
            want = {B.find_node(x) for x in _list(args)}
            items = [x for x in items if x in want]
        out = [name(ri, n) for ri, n in items]
        if _has(kw, "head", "hd"):
            out = out[:int(_flag(kw, "head", "hd"))]
        if _has(kw, "tail", "tl"):
            out = out[-int(_flag(kw, "tail", "tl")):]
        if types:
            out = [o for o in out if nodeType(o) in types]
        return out
    if not args:
        nodes = _all_nodes()
        if types:                                   # filter on the nodes themselves, not their names (faster)
            nodes = [(ri, n) for ri, n in nodes if _node_type(ri, n) in types]
            types = set()
        out = [name(ri, n) for ri, n in nodes]
    else:
        for a in _list(args):
            a = str(a)
            if "." in B.leaf(a):
                p = B.find_plug(a)
                if p is not None:
                    out.append(B.plug_name(*p))
                continue
            if any(ch in a for ch in "*?["):
                pat = B.leaf(a)
                for ri, n in _all_nodes():
                    full = B.maya_name(ri, n)
                    if fnmatch.fnmatchcase(full, pat) or fnmatch.fnmatchcase(n, pat):
                        out.append(name(ri, n))
                continue
            hit = B.find_node(a)
            if hit is not None:
                out.append(B.leaf(name(*hit)) if _has(kw, "shortNames", "sn") else name(*hit))
            elif B.find_curve(a) is not None:
                out.append(B.leaf(a))
    if types:
        out = [o for o in out if nodeType(o) in types]
    if _has(kw, "uuid"):                            # Maya: the nodes' UUIDs instead of their names
        out = [u for u in (B.node_uuid(o) for o in out) if u]
    return out


# Maya selection mask types -> toolanim's (the others do not exist in toolanim scenes: left as they are)
_SELECT_TYPES = {"polymesh": "geometry", "pm": "geometry", "nurbsCurve": "curves", "nc": "curves",
                 "joint": "joints", "j": "joints"}


def selectType(*args, **kw):
    """Maya's selection mask (status line buttons): selectType(polymesh=False), selectType(q=True, nurbsCurve=True)."""
    a = _app()
    if a is None:
        _unsupported("selectType", "no window")
    mask = a.viewport.sel_mask
    q = _q(kw)
    for flag, v in kw.items():
        if flag in ("q", "query"):
            continue
        k = _SELECT_TYPES.get(flag)
        if q:
            return bool(mask.get(k, False)) if k else False
        if k is not None:
            a.set_select_mask(**{k: bool(v)})
    return None


def selectMode(*args, **kw):
    """Maya's selection mode: selectMode(object=True) / selectMode(component=True), or the query of one."""
    a = _app()
    if a is None:
        _unsupported("selectMode", "no window")
    obj = getattr(a, "model_mode", "object") == "object"
    if _q(kw):
        if _has(kw, "component", "co"):
            return not obj
        if _has(kw, "hierarchical", "h", "preset", "p"):
            return False
        return obj
    if _has(kw, "component", "co") and kw.get("component", kw.get("co")):
        if obj:
            a.set_model_mode("vertex")
    elif _has(kw, "object", "o"):
        if not obj:
            a.set_model_mode("object")
    return None


def viewFit(*args, **kw):
    """Maya's Frame Selection (F) / Frame All (viewFit -all, A) on the active panel."""
    a = _app()
    if a is None:
        return None
    if _has(kw, "allObjects", "all") or (not B.selection() and not args):
        a.frame_all()
    else:
        if args:
            select(*args)
        a.viewport.frame_selection()
    return None


def select(*args, **kw):
    if _has(kw, "clear", "cl"):
        B.set_selection([])
        return
    items = []
    for a in _list(args):
        hit = B.find_node(str(a).split(".")[0])
        if hit is not None:
            items.append(hit)
    cur = B.selection()
    if _has(kw, "add", "af", "addFirst"):
        new = cur + [i for i in items if i not in cur]
    elif _has(kw, "deselect", "d"):
        new = [i for i in cur if i not in items]
    elif _has(kw, "toggle", "tgl"):
        new = [i for i in cur if i not in items] + [i for i in items if i not in cur]
    else:
        new = items
    B.set_selection(new)


def listRelatives(*args, **kw):
    out = []
    for a in _list(args) or [B.maya_name(*x) for x in B.selection()]:
        hit = B.find_node(a)
        if hit is None:
            continue
        ri, n = hit
        node = B.scene().rigs[ri].rig.nodes[n]
        if _has(kw, "parent", "p"):
            p = getattr(node, "parent", None)
            if p is not None:
                out.append(B.long_name(ri, p.name) if _has(kw, "fullPath", "f") else B.maya_name(ri, p.name))
        elif _has(kw, "allParents", "ap"):
            p = getattr(node, "parent", None)
            while p is not None:
                out.append(B.maya_name(ri, p.name)); p = getattr(p, "parent", None)
        elif _has(kw, "shapes", "s"):
            if getattr(node, "is_control", False) or getattr(node, "type", "") == "mesh":
                out.append(B.maya_name(ri, n) + "Shape")
            continue
        else:
            todo = list(getattr(node, "children", []))
            while todo:
                c = todo.pop(0)
                out.append(B.long_name(ri, c.name) if _has(kw, "fullPath", "f") else B.maya_name(ri, c.name))
                if _has(kw, "allDescendents", "ad"):
                    todo.extend(getattr(c, "children", []))
    if _has(kw, "type", "typ"):
        types = set(_list(_flag(kw, "type", "typ")))
        out = [o for o in out if nodeType(o) in types]
    return out or None


def listConnections(*args, **kw):
    """The connections scripts look for: animCurve -> control channel (keyed channels on the active layer)."""
    typ = set(_list(_flag(kw, "type", "t")))
    src = _flag(kw, "source", "s")
    dst = _flag(kw, "destination", "d")
    want_src = src if src is not None else (True if dst is None else not dst)
    want_dst = dst if dst is not None else (True if src is None else not src)
    plugs_out = _has(kw, "plugs", "p")
    conns = _has(kw, "connections", "c")
    out = []
    for a in _list(args):
        a = str(a)
        base = a.split(".")[0]
        cv = B.find_curve(base)
        if cv is not None:                                   # curve -> the channel it drives
            if not want_dst or (typ and not typ & {"transform", "joint", B.scene() and "transform"}):
                continue
            ri, cid = cv
            if conns:
                out.append(B.curve_name(ri, cid) + ".output")
            node, attr = cid.split(".", 1)
            out.append(B.plug_name(ri, cid) if plugs_out else B.maya_name(ri, node))
            continue
        if not want_src:
            continue
        plugs = []
        p = B.find_plug(a) if "." in B.leaf(a) else None
        if p is not None:
            plugs = [p]
        else:
            hit = B.find_node(a)
            if hit is not None:
                ri, n = hit
                plugs = [(ri, "%s.%s" % (n, at)) for at in B.node_attrs(ri, n)]
        for ri, cid in plugs:
            c = B.curve(ri, cid)
            if c is None or not c.keys:
                continue
            if typ and not (typ & {"animCurve", B.curve_type(ri, cid)}):
                continue
            cn = B.curve_name(ri, cid)
            if conns:
                out.append(B.plug_name(ri, cid))
            out.append(cn + ".output" if plugs_out else cn)
    return out or None


def listHistory(*a, **kw):
    return []


def namespaceInfo(*a, **kw):
    if _has(kw, "listOnlyNamespaces", "lon"):
        return [inst.namespace for inst in B.scene().rigs]
    if _has(kw, "currentNamespace", "cur"):
        return ":"
    return []


def namespace(*args, **kw):
    """namespace -exists / -set (only the root and the rigs' namespaces exist) / -query -currentNamespace."""
    names = [inst.namespace for inst in B.scene().rigs]
    if _has(kw, "exists", "ex"):
        n = str(_flag(kw, "exists", "ex") if not isinstance(_flag(kw, "exists", "ex"), bool) else (args[0] if args else ""))
        return n.strip(":") in names or n in (":", "")
    if _q(kw):
        if _has(kw, "currentNamespace", "cur"):
            return ":"
        if _has(kw, "parent", "p"):
            return ":"
        return ":"
    if _has(kw, "set", "set"):
        return ":"                                  # new nodes always go to the root here
    _unsupported("namespace", ",".join(kw) or "create")


def pickWalk(*args, **kw):
    """pickWalk -direction up / down / left / right on the controls (Maya's arrow keys)."""
    a = _app()
    d = str(_flag(kw, "direction", "d", default="down")).lower()
    if args:
        select(*args)
    if a is not None and d in ("up", "down", "left", "right"):
        a.pickwalk(d)
    return [B.maya_name(ri, n) for ri, n in B.selection()]


def mute(*args, **kw):
    """mute plug (-disable to unmute, -query): Channel Box > Mute, the channel holds its value."""
    s = B.scene()
    plugs = []
    for a in _list(args) or [B.maya_name(ri, n) for ri, n in B.selection()]:
        a = str(a)
        if "." in B.leaf(a):
            p = B.find_plug(a)
            if p is not None:
                plugs.append(p)
        else:
            hit = B.find_node(a)
            if hit is not None:
                ri, n = hit
                plugs += [(ri, "%s.%s" % (n, at)) for at in B.node_attrs(ri, n)]
    if _q(kw):
        return any(cid in s.rigs[ri].muted for ri, cid in plugs)
    _checkpoint()
    off = _has(kw, "disable", "d") and bool(_flag(kw, "disable", "d"))
    for ri, cid in plugs:
        inst = s.rigs[ri]
        if off:
            inst.muted.pop(cid, None)
        elif cid not in inst.muted:
            inst.muted[cid] = float(s.current_value(ri, cid))
    s.invalidate()
    B.changed(True)
    return None


_PROGRESS = {"dlg": None, "max": 100, "progress": 0, "status": "", "cancelled": False}


def progressWindow(*args, **kw):
    """Maya's progress window: -title -progress -status -maxValue -isInterruptable, -edit, -query -isCancelled,
    -endProgress."""
    from PySide6 import QtCore, QtWidgets
    P = _PROGRESS
    if _has(kw, "endProgress", "ep"):
        if P["dlg"] is not None:
            P["dlg"].close(); P["dlg"].deleteLater()
        P.update(dlg=None, cancelled=False, progress=0)
        return None
    if _q(kw):
        if _has(kw, "isCancelled", "ic"):
            QtWidgets.QApplication.processEvents()
            return bool(P["cancelled"] or (P["dlg"] is not None and P["dlg"].wasCanceled()))
        if _has(kw, "progress", "pr"):
            return P["progress"]
        if _has(kw, "status", "st"):
            return P["status"]
        if _has(kw, "maxValue", "max"):
            return P["max"]
        return None
    if P["dlg"] is None:
        from .ui import main_window
        d = QtWidgets.QProgressDialog(main_window())
        d.setWindowModality(QtCore.Qt.WindowModal)
        d.setMinimumDuration(0)
        d.setAutoClose(False); d.setAutoReset(False)
        P["dlg"], P["cancelled"] = d, False
        if not _flag(kw, "isInterruptable", "ii", default=False):
            d.setCancelButton(None)
    d = P["dlg"]
    if _has(kw, "title", "t"):
        d.setWindowTitle(str(_flag(kw, "title", "t")))
    if _has(kw, "maxValue", "max"):
        P["max"] = int(_flag(kw, "maxValue", "max")); d.setMaximum(P["max"])
    if _has(kw, "minValue", "min"):
        d.setMinimum(int(_flag(kw, "minValue", "min")))
    if _has(kw, "status", "st"):
        P["status"] = str(_flag(kw, "status", "st")); d.setLabelText(P["status"])
    if _has(kw, "progress", "pr"):
        P["progress"] = int(_flag(kw, "progress", "pr")); d.setValue(P["progress"])
    if _has(kw, "step", "s"):
        P["progress"] += int(_flag(kw, "step", "s")); d.setValue(P["progress"])
    d.show()
    QtWidgets.QApplication.processEvents()
    return True


def flushUndo(*a, **kw):
    """Maya empties the undo queue."""
    s = B.scene()
    for k in ("undo_stack", "redo_stack"):
        st = getattr(s, k, None)
        if isinstance(st, list):
            st.clear()
    return None


def dgeval(*a, **kw):
    """Evaluate now (the scene at the current frame)."""
    B.changed(True)
    return None


def getModifiers(*a, **kw):
    from .mel import _modifiers
    return _modifiers()


def setFocus(name, **kw):
    from . import ui as U
    w = U.widget(str(name).split("|")[-1])
    if w is not None:
        w.setFocus()
    elif "modelPanel" in str(name) and _app() is not None:
        _app().viewport.setFocus()
    return None


def displayPref(*a, **kw):
    """displayPref: queries answer Maya's defaults; edits that toolanim has no use for are accepted."""
    if _q(kw):
        if _has(kw, "displayAffected", "da"):
            return False
        if _has(kw, "wireframeOnShadedActive", "wsa"):
            return "full"
        if _has(kw, "materialLoadingMode", "mld"):
            return "immediate"
        return 0
    return None


def commandEcho(*a, **kw):
    """commandEcho -state on / off: the Script Editor's Echo All Commands."""
    from ..ui import script_editor as se
    if _q(kw):
        return bool(se.ECHO[0])
    if _has(kw, "state", "st"):
        se.ECHO[0] = bool(_flag(kw, "state", "st"))
        ed = getattr(_app(), "script_editor", None)
        if ed is not None:
            ed.set_echo(se.ECHO[0])
    return None


def cycleCheck(*a, **kw):
    """Maya's cycle warning: toolanim solves rig cycles itself; queries answer off."""
    return False if _q(kw) else None


def ogs(*a, **kw):
    """ogs -reset / -pause: the viewport redraws (toolanim has no VP2 cache to reset)."""
    a_ = _app()
    if a_ is not None:
        if _has(kw, "pause", "p"):
            a_._ogs_paused = not getattr(a_, "_ogs_paused", False)
            a_.viewport.setUpdatesEnabled(not a_._ogs_paused)
        a_.viewport.update()
    return None


def lockNode(*args, **kw):
    """lockNode: nodes of referenced rigs are locked in toolanim; queries answer that, edits are accepted."""
    if _q(kw):
        return [bool(B.find_node(str(x))) for x in _list(args)] if args else [False]
    return None


def headsUpDisplay(*args, **kw):
    """headsUpDisplay: -exists / -query answer that toolanim's HUD has no user sections; making one is noted in the
    compatibility report (nothing is drawn)."""
    if _has(kw, "exists", "ex"):
        return False
    if _q(kw):
        return [] if _has(kw, "listHeadsUpDisplays", "lh") else None
    if _has(kw, "remove", "rem", "removePosition", "rp", "nextFreeBlock", "nfb"):
        return 0
    note_unsupported("headsUpDisplay (drawn)")
    return None


def shelfButton(*args, **kw):
    """shelfButton -label -command -annotation [-parent shelf]: a button on toolanim's shelf (that tab)."""
    a = _app()
    if a is None or _q(kw) or _has(kw, "edit", "e"):
        return None
    from ..ui.mayalayout import add_shelf_button
    par = str(_flag(kw, "parent", "p", default="Custom")).split("|")[-1]
    label = str(_flag(kw, "label", "l", default=_flag(kw, "imageOverlayLabel", "iol", default="button")))
    cmd = _flag(kw, "command", "c")
    if isinstance(cmd, str) and str(_flag(kw, "sourceType", "stp", default="mel")).lower() == "mel" \
            and not cmd.lstrip().startswith(("import ", "from ", "cmds.", "ta.")):
        cmd = "import maya.mel\nmaya.mel.eval(%r)" % cmd        # Maya: shelf commands are MEL unless -stp python
    add_shelf_button(a, par, label, cmd if callable(cmd) else str(cmd or ""), str(_flag(kw, "annotation", "ann", default=label)))
    return label


def referenceQuery(node, **kw):
    hit = B.find_node(node)
    if _has(kw, "isNodeReferenced", "inr"):
        return hit is not None
    if _has(kw, "namespace", "ns"):
        return ":" + B.scene().rigs[hit[0]].namespace if hit else ""
    if _has(kw, "filename", "f"):
        return (B.scene().rigs[hit[0]].source or B.scene().rigs[hit[0]].path) if hit else ""
    if _has(kw, "referenceNode", "rfn"):
        return B.scene().rigs[hit[0]].namespace + "RN" if hit else ""
    _unsupported("referenceQuery", ",".join(kw))


# ---------------------------------------------------------------------- attributes
def listAttr(*args, **kw):
    out = []
    targets = _list(args) or [B.maya_name(*x) for x in B.selection()]
    for a in targets:
        hit = B.find_node(str(a).split(".")[0])
        if hit is None:
            continue
        ri, n = hit
        attrs = B.node_attrs(ri, n)
        if _has(kw, "userDefined", "ud"):
            attrs = [x for x in attrs if x not in B.LONG2SHORT]
        if _has(kw, "shortNames", "sn"):
            attrs = [B.LONG2SHORT.get(x, x) for x in attrs]
        out.extend(attrs)
    return out or None


def listAnimatable(*args, **kw):
    out = []
    for a in _list(args) or [B.maya_name(*x) for x in B.selection()]:
        hit = B.find_node(a)
        if hit:
            out.extend(B.plug_name(hit[0], "%s.%s" % (hit[1], at)) for at in B.node_attrs(*hit))
    return out or None


def attributeQuery(attr, node=None, **kw):
    node = node or _flag(kw, "node", "n")
    p = B.find_plug("%s.%s" % (node, attr))
    if _has(kw, "exists", "ex"):
        return p is not None
    if p is None:
        raise RuntimeError("attributeQuery: no attribute %s.%s" % (node, attr))
    ri, cid = p
    ch = B.scene().rigs[ri].rig.channels[cid]
    long_attr = cid.split(".", 1)[1]
    if _has(kw, "longName", "ln"):
        return long_attr
    if _has(kw, "shortName", "sn"):
        return B.LONG2SHORT.get(long_attr, long_attr)
    if _has(kw, "niceName", "nn"):
        return B.NICE.get(long_attr, long_attr[:1].upper() + long_attr[1:])
    if _has(kw, "keyable", "k"):
        return True
    if _has(kw, "hidden", "h"):
        return False
    if _has(kw, "multi", "m") or _has(kw, "listChildren", "lc") or _has(kw, "listParent", "lp"):
        return False if not _has(kw, "listChildren", "lc", "listParent", "lp") else None
    if _has(kw, "minExists", "mne"):
        return ch.minv is not None
    if _has(kw, "maxExists", "mxe"):
        return ch.maxv is not None
    if _has(kw, "softMinExists", "sme", "softMaxExists", "sxe"):
        return False
    if _has(kw, "minimum", "min"):
        return [B.to_user(ri, cid, ch.minv)] if ch.minv is not None else []
    if _has(kw, "maximum", "max"):
        return [B.to_user(ri, cid, ch.maxv)] if ch.maxv is not None else []
    if _has(kw, "attributeType", "at"):
        return _attr_type(ri, cid)
    if _has(kw, "listDefault", "ld"):
        return [B.to_user(ri, cid, B.scene().rigs[ri].rig.rest_values.get(cid, 0.0))]
    if _has(kw, "enum", "e"):
        return getattr(ch, "kind", "") == "enum"
    if _has(kw, "listEnum", "le"):
        names = getattr(ch, "enum_names", None) or getattr(ch, "enums", None)
        return [":".join(names)] if names else None
    if _has(kw, "usesMultiBuilder", "umb", "indexMatters", "im"):
        return False
    if _has(kw, "typeExact", "tex", "type", "typ"):
        return False
    _unsupported("attributeQuery", ",".join(k for k in kw if k not in ("node", "n")))


def _attr_type(ri, cid):
    k = getattr(B.scene().rigs[ri].rig.channels[cid], "kind", "")
    if k == "angle":
        return "doubleAngle"
    if k == "bool":
        return "bool"
    if k == "enum":
        return "enum"
    if cid.split(".", 1)[1].startswith("translate"):
        return "doubleLinear"
    return "double"


def getAttr(plug, **kw):
    plug = str(plug)
    p = B.find_plug(plug)
    if p is None:
        node, _, attr = plug.rpartition(".")
        hit = B.find_node(node)
        if hit is not None and attr in ("translate", "rotate", "scale", "t", "r", "s"):
            full = {"t": "translate", "r": "rotate", "s": "scale"}.get(attr, attr)
            return [tuple(getAttr("%s.%s%s" % (node, full, ax), **kw) for ax in "XYZ")]
        if hit is not None and attr in ("worldMatrix", "worldMatrix[0]"):
            from .. import api
            m = api.world_matrix(B.maya_name(*hit), _flag(kw, "time", "t"))
            return [float(x) for x in __import__("numpy").asarray(m).reshape(-1)]
        if hit is not None and attr in ("rotateOrder", "ro"):
            from .. import api
            return int(api.rotate_order(B.maya_name(*hit)) or 0) if not isinstance(api.rotate_order(B.maya_name(*hit)), str) else \
                ["xyz", "yzx", "zxy", "xzy", "yxz", "zyx"].index(api.rotate_order(B.maya_name(*hit)))
        if hit is not None and attr in ("visibility", "v"):
            return True
        raise ValueError("No object matches name: %s" % plug)
    ri, cid = p
    if _has(kw, "type", "typ"):
        return _attr_type(ri, cid)
    if _has(kw, "lock", "l"):
        return False
    if _has(kw, "settable", "se", "keyable", "k", "channelBox", "cb"):
        return True
    if _has(kw, "size", "s"):
        return 1
    s = B.scene()
    t = _flag(kw, "time", "t")
    if t is None or float(t) == s.frame:
        v = s.current_value(ri, cid)
    else:
        v = s.rigs[ri].channel_value(cid, float(t))
    v = B.to_user(ri, cid, v)
    at = _attr_type(ri, cid)
    if at == "bool":
        return bool(round(v))
    if at == "enum":
        return int(round(v))
    return v


def setAttr(plug, *values, **kw):
    p = B.find_plug(str(plug))
    if p is None:
        node, _, attr = str(plug).rpartition(".")
        if attr in ("translate", "rotate", "scale", "t", "r", "s") and len(values) == 3:
            full = {"t": "translate", "r": "rotate", "s": "scale"}.get(attr, attr)
            for ax, v in zip("XYZ", values):
                setAttr("%s.%s%s" % (node, full, ax), v)
            return
        if kw.keys() & {"lock", "l", "keyable", "k", "channelBox", "cb"}:
            return
        raise RuntimeError("setAttr: no attribute %s" % plug)
    if not values or kw.keys() & {"lock", "l", "keyable", "k", "channelBox", "cb"}:
        return
    ri, cid = p
    _checkpoint()
    B.scene().set_value(ri, cid, B.to_internal(ri, cid, values[0]), autokey=False)
    _done()


def addAttr(*a, **kw):
    _unsupported("addAttr")


# ---------------------------------------------------------------------- time
def currentTime(*args, **kw):
    s = B.scene()
    if _q(kw) or not args and not kw.get("edit") and not kw.get("e"):
        if not args:
            return float(s.frame)
    f = float(args[0]) if args else float(s.frame)
    ap = _app()
    if ap is not None:
        ap.goto(f)
    else:
        s.frame = f
    return f


def playbackOptions(*args, **kw):
    s = B.scene()
    ap = _app()
    if _q(kw):
        if _has(kw, "animationStartTime", "ast"):
            return float(ap.anim_start.value() if ap is not None else (s.anim_range or (s.start, s.end))[0])
        if _has(kw, "animationEndTime", "aet"):
            return float(ap.anim_end.value() if ap is not None else (s.anim_range or (s.start, s.end))[1])
        if _has(kw, "minTime", "min"):
            return float(s.start)
        if _has(kw, "maxTime", "max"):
            return float(s.end)
        if _has(kw, "playbackSpeed", "ps"):
            return 1.0
        if _has(kw, "loop", "l"):
            return "continuous"
        if _has(kw, "by", "by"):
            return 1.0
        if _has(kw, "framesPerSecond", "fps"):
            return float(s.fps)
        return None
    lo, hi = _flag(kw, "minTime", "min"), _flag(kw, "maxTime", "max")
    a0, a1 = _flag(kw, "animationStartTime", "ast"), _flag(kw, "animationEndTime", "aet")
    if a0 is not None or a1 is not None:              # Maya: the playback range always stays inside the animation range
        r0, r1 = s.anim_range or (s.start, s.end)
        r0 = int(round(a0)) if a0 is not None else r0
        r1 = max(r0 + 1, int(round(a1)) if a1 is not None else r1)
        if lo is None and s.start < r0:
            lo = r0
        if hi is None and s.end > r1:
            hi = r1
        s.anim_range = (r0, r1)
        if ap is not None:
            ap.set_ranges(min(max(lo if lo is not None else s.start, r0), r1 - 1),
                          max(min(hi if hi is not None else s.end, r1), r0 + 1), (r0, r1))
            return None
    if lo is not None or hi is not None:
        if ap is not None:
            if lo is not None:
                ap.start_spin.setValue(int(round(lo)))
            if hi is not None:
                ap.end_spin.setValue(int(round(hi)))
        else:
            s.start = int(round(lo)) if lo is not None else s.start
            s.end = int(round(hi)) if hi is not None else s.end
    return None


def timeControl(*args, **kw):
    if _q(kw):
        r = B.time_range()
        if _has(kw, "rangeArray", "ra"):
            if r:
                return [float(r[0]), float(r[1]) + 1.0]          # Maya: end is exclusive
            f = float(B.scene().frame)
            return [f, f + 1]
        if _has(kw, "rangeVisible", "rv"):
            return bool(r)
        if _has(kw, "playing", "pl"):
            ap = _app()
            return bool(ap is not None and getattr(ap, "playing", False))
        if _has(kw, "exists", "ex"):
            return True
        return None
    return None


def autoKeyframe(*args, **kw):
    ap = _app()
    if _q(kw):
        return bool(getattr(ap, "autokey", False)) if ap is not None else False
    st = _flag(kw, "state", "st")
    if st is not None and ap is not None:
        ap.autokey_act.setChecked(bool(st))


def play(*args, **kw):
    ap = _app()
    if _q(kw) and _has(kw, "state", "st"):
        return bool(ap is not None and getattr(ap, "playing", False))
    if ap is not None and hasattr(ap, "toggle_play"):
        st = _flag(kw, "state", "st")
        if st is None or bool(st) != bool(getattr(ap, "playing", False)):
            ap.toggle_play()


# ---------------------------------------------------------------------- keys
def _range(kw):
    t = _flag(kw, "time", "t")
    if t is None:
        return None
    if isinstance(t, (list, tuple)) and t and isinstance(t[0], (list, tuple)):
        t = t[0]
    if isinstance(t, (list, tuple)):
        a = t[0] if len(t) > 0 else None
        b = t[1] if len(t) > 1 else a
    elif isinstance(t, str) and ":" in t:
        a, b = t.split(":")
        a = float(a) if a else None
        b = float(b) if b else None
    else:
        a = b = float(t)
    return (None if a in (None, "") else float(a), None if b in (None, "") else float(b))


def _index_range(kw):
    i = _flag(kw, "index", "in")
    if i is None:
        return None
    if isinstance(i, (list, tuple)) and i and isinstance(i[0], (list, tuple)):
        i = i[0]
    if isinstance(i, (list, tuple)):
        return int(i[0]), int(i[1] if len(i) > 1 else i[0])
    return int(i), int(i)


def _targets(args, kw, keyed_only=True):
    """[(ri, cid)] of plugs, nodes (their keyable channels) or curve names; default the selection."""
    items = _list(args)
    attrs = _list(_flag(kw, "attribute", "at"))
    if not items:
        items = [B.maya_name(*x) for x in B.selection()]
    out = []
    for a in items:
        a = str(a)
        c = B.find_curve(a)
        if c is not None:
            out.append(c); continue
        p = B.find_plug(a) if "." in B.leaf(a) else None
        if p is not None:
            out.append(p); continue
        hit = B.find_node(a)
        if hit is None:
            continue
        ri, n = hit
        names = attrs or B.node_attrs(ri, n)
        for at in names:
            pp = B.find_plug("%s.%s" % (B.maya_name(ri, n), at))
            if pp is None:
                continue
            if keyed_only:
                c = B.curve(*pp)
                if c is None or not c.keys:
                    continue
            out.append(pp)
    seen = set()
    return [x for x in out if not (x in seen or seen.add(x))]


def _keys_in(c, kw):
    keys = list(c.keys)
    r = _range(kw)
    if r is not None:
        a, b = r
        keys = [k for k in keys if (a is None or k.t >= a - 1e-6) and (b is None or k.t <= b + 1e-6)]
    ir = _index_range(kw)
    if ir is not None:
        keys = [k for i, k in enumerate(c.keys) if ir[0] <= i <= ir[1]]
    return keys


def keyframe(*args, **kw):
    s = B.scene()
    gsel = None
    if _has(kw, "selected", "sl"):
        gsel = B.graph_selection()
        tg = [x for x in (_targets(args, kw) if args else list(gsel)) if x in gsel]
    else:
        tg = _targets(args, kw)
    if _q(kw):
        if _has(kw, "name", "n"):
            return [B.curve_name(ri, cid) for ri, cid in tg] or None
        if _has(kw, "keyframeCount", "kc"):
            return sum(len(_keys_in(B.curve(ri, cid), kw)) for ri, cid in tg)
        out = []
        for ri, cid in tg:
            c = B.curve(ri, cid)
            if _has(kw, "eval", "ev"):
                r = _range(kw)
                ts = [s.frame] if r is None else [r[0]]
                for t in ts:
                    out.append(B.to_user(ri, cid, s.rigs[ri].channel_value(cid, t)))
                continue
            keys = _keys_in(c, kw)
            if gsel is not None:
                ts = set(gsel.get((ri, cid), ()))
                keys = [k for k in keys if float(k.t) in ts]
            for k in keys:
                if _has(kw, "indexValue", "iv"):
                    out.append(c.keys.index(k))
                if _has(kw, "timeChange", "tc"):
                    out.append(float(k.t))
                if _has(kw, "valueChange", "vc"):
                    out.append(B.to_user(ri, cid, k.v))
            if _has(kw, "breakdown", "bd"):
                out.extend(float(k.t) for k in keys if k.tick == "green")
                continue
            if _has(kw, "tickDrawSpecial", "tds"):
                out.extend(float(k.t) for k in keys if k.tick == "yellow")
                continue
            if not any(_has(kw, f) for f in ("indexValue", "iv", "timeChange", "tc", "valueChange", "vc")):
                out.extend(float(k.t) for k in keys)
        return out or None
    # edit
    vc = _flag(kw, "valueChange", "vc")
    tc = _flag(kw, "timeChange", "tc")
    rel = _has(kw, "relative", "r")
    marks = {t: bool(v) for t, v in (("green", _flag(kw, "breakdown", "bd")), ("yellow", _flag(kw, "tickDrawSpecial", "tds")))
             if v is not None}                          # key colours of the time slider
    if vc is None and tc is None and not marks:
        if _has(kw, "absolute", "a", "option", "o"):
            return 0
        _unsupported("keyframe", ",".join(kw))
    _checkpoint()
    n = 0
    for ri, cid in tg:
        c = B.curve(ri, cid)
        if c is None:
            continue
        keys = _keys_in(c, kw)
        if gsel is not None:
            ts = set(gsel.get((ri, cid), ()))
            keys = [k for k in keys if float(k.t) in ts]
        for k in keys:
            for tick, on in marks.items():
                if on or k.tick == tick:
                    k.tick = tick if on else None
            if vc is not None:
                cur = B.to_user(ri, cid, k.v)
                k.v = B.to_internal(ri, cid, cur + float(vc) if rel else float(vc))
            if tc is not None:
                k.t = k.t + float(tc) if rel else float(tc)
            n += 1
        c._sync(); c.recompute()
    _done()
    return n


def setKeyframe(*args, **kw):
    s = B.scene()
    tg = _targets(args, kw, keyed_only=False)
    t = _range(kw)
    frames = [s.frame] if t is None else sorted({t[0], t[1]})
    value = _flag(kw, "value", "v")
    itt = _flag(kw, "inTangentType", "itt")
    ott = _flag(kw, "outTangentType", "ott")
    tangent = _tangent(ott or itt)
    _checkpoint()
    n = 0
    for ri, cid in tg:
        inst = s.rigs[ri]
        c = B.curve(ri, cid, create=True)
        for f in frames:
            v = B.to_internal(ri, cid, value) if value is not None else inst.to_layer_value(cid, f, s.current_value(ri, cid) if f == s.frame else inst.channel_value(cid, f))
            if value is not None:
                v = inst.to_layer_value(cid, f, v)
            ct = inst.wt(f, cid)
            c.set_key(ct, v, tangent)
            if _flag(kw, "breakdown", "bd") and c.key_at(ct) is not None:
                c.key_at(ct).tick = "green"
            n += 1
        s.pending.pop((ri, cid), None)
    _done()
    return n


def _tangent(t):
    if t is None:
        return None
    return {"auto": "auto", "spline": "spline", "clamped": "clamped", "linear": "linear", "flat": "flat",
            "step": "step", "stepnext": "step", "plateau": "auto", "fixed": "spline"}.get(str(t), None)


def cutKey(*args, **kw):
    tg = _targets(args, kw)
    _checkpoint()
    n = 0
    for ri, cid in tg:
        c = B.curve(ri, cid)
        if c is None:
            continue
        for k in list(_keys_in(c, kw)):
            c.remove_key(k.t)
            n += 1
    _done()
    return n


def keyTangent(*args, **kw):
    tg = _targets(args, kw)
    if _q(kw):
        out = []
        for ri, cid in tg:
            c = B.curve(ri, cid)
            for k in _keys_in(c, kw):
                if _has(kw, "inTangentType", "itt"):
                    out.append(k.itype)
                if _has(kw, "outTangentType", "ott"):
                    out.append(k.otype)
                if _has(kw, "lock", "l"):
                    out.append(not k.broken)
                if _has(kw, "weightedTangents", "wt"):
                    out.append(False)
                if _has(kw, "inWeight", "iw"):
                    out.append(1.0)
                if _has(kw, "outWeight", "ow"):
                    out.append(1.0)
                if _has(kw, "weightLock", "wl"):
                    out.append(True)
                if _has(kw, "inAngle", "ia"):
                    import math
                    out.append(math.degrees(math.atan(k.islope)))
                if _has(kw, "outAngle", "oa"):
                    import math
                    out.append(math.degrees(math.atan(k.oslope)))
        return out or None
    itt = _tangent(_flag(kw, "inTangentType", "itt"))
    ott = _tangent(_flag(kw, "outTangentType", "ott"))
    gt = _flag(kw, "global", "g")
    if itt is None and ott is None:
        if gt or kw.keys() & {"lock", "l", "weightLock", "wl", "weightedTangents", "wt"}:
            return None
        if kw.keys() & {"inAngle", "ia", "outAngle", "oa"}:
            import math
            _checkpoint()
            for ri, cid in tg:
                c = B.curve(ri, cid)
                for k in _keys_in(c, kw):
                    if "inAngle" in kw or "ia" in kw:
                        k.itype = "fixed" if False else "spline"; k.islope = math.tan(math.radians(_flag(kw, "inAngle", "ia")))
                    if "outAngle" in kw or "oa" in kw:
                        k.otype = "spline"; k.oslope = math.tan(math.radians(_flag(kw, "outAngle", "oa")))
                c.recompute()
            _done()
            return None
        _unsupported("keyTangent", ",".join(kw))
    _checkpoint()
    for ri, cid in tg:
        c = B.curve(ri, cid)
        if c is None:
            continue
        for k in _keys_in(c, kw):
            if itt:
                k.itype = itt
            if ott:
                k.otype = ott
        c.recompute()
    _done()


def selectKey(*args, **kw):
    """Select keys in the Graph Editor (curves / plugs / nodes, -time / -index ranges)."""
    if _has(kw, "clear", "cl") and not args:
        B.set_graph_selection([])
        return 0
    tg = _targets(args, kw)
    items = []
    for ri, cid in tg:
        c = B.curve(ri, cid)
        if c is None:
            continue
        for k in _keys_in(c, kw):
            items.append((ri, cid, c.keys.index(k)))
    if _has(kw, "remove", "rm"):
        cv = B.graph_canvas()
        if cv is not None:
            cv.sel_keys -= set(items); cv.update()
    else:
        B.set_graph_selection(items, add=_has(kw, "add", "addTo", "tgl", "toggle"))
    return len(items)


def setInfinity(*args, **kw):
    if _q(kw):
        tg = _targets(args, kw)
        c = B.curve(*tg[0]) if tg else None
        out = []
        if _has(kw, "preInfinite", "pri"):
            out.append(getattr(c, "pre", "constant") if c is not None else "constant")
        if _has(kw, "postInfinite", "poi"):
            out.append(getattr(c, "post", "constant") if c is not None else "constant")
        return out or ["constant"]
    tg = _targets(args, kw)
    pri = _flag(kw, "preInfinite", "pri")
    poi = _flag(kw, "postInfinite", "poi")
    for ri, cid in tg:
        c = B.curve(ri, cid)
        if c is None:
            continue
        if pri:
            c.pre = pri
        if poi:
            c.post = poi
        c.recompute()
    B.changed(True)


def bufferCurve(*args, **kw):
    """Graph Editor buffer curves (shared with toolanim's Graph Editor: View > Buffer Curve Snapshot)."""
    from ..core import buffercurves
    tg = _targets(args, kw)
    s = B.scene()
    if _q(kw):
        if _has(kw, "exists", "ex"):
            return any(buffercurves.exists(s, ri, cid) for ri, cid in tg)
        return None
    if _has(kw, "swap", "sw"):
        _checkpoint()
        buffercurves.swap(s, tg)
        _done()
        return None
    if kw.get("overwrite", kw.get("ov", True)):
        buffercurves.snapshot(s, tg)
    else:
        buffercurves.snapshot(s, [x for x in tg if not buffercurves.exists(s, *x)])
    ap = _app()
    if ap is not None:
        ap.graph.canvas.update()
    return None


def findKeyframe(*args, **kw):
    s = B.scene()
    tg = _targets(args, kw)
    which = _flag(kw, "which", "w", default="next")
    ts = sorted({k.t for ri, cid in tg for k in B.curve(ri, cid).keys})
    t = _flag(kw, "time", "t")
    now = float(t[0] if isinstance(t, (list, tuple)) else t) if t is not None else float(s.frame)
    if not ts:
        return now
    if which == "first":
        return ts[0]
    if which == "last":
        return ts[-1]
    if which == "next":
        nx = [x for x in ts if x > now + 1e-6]
        return nx[0] if nx else ts[0]
    if which == "previous":
        pv = [x for x in ts if x < now - 1e-6]
        return pv[-1] if pv else ts[-1]
    return now


# ---------------------------------------------------------------------- transforms (controls)
def xform(*args, **kw):
    import numpy as np
    from .. import api
    targets = _list(args) or [B.maya_name(*x) for x in B.selection()]
    if _q(kw):
        hit = B.find_node(targets[0])
        if hit is None:
            raise RuntimeError("xform: no object %s" % targets[0])
        nm = B.maya_name(*hit)
        if _has(kw, "worldSpace", "ws"):
            M = np.asarray(api.world_matrix(nm), float).reshape(4, 4)
            if _has(kw, "matrix", "m"):
                return [float(x) for x in M.reshape(-1)]
            if _has(kw, "translation", "t", "rotatePivot", "rp", "scalePivot", "sp"):
                return [float(x) for x in M[3, :3]]
            if _has(kw, "rotation", "ro", "scale", "s"):
                from ..core import mathutil as mu
                t, r, sc = mu.decompose(M, 0)
                return [float(np.degrees(x)) for x in r] if _has(kw, "rotation", "ro") else [float(x) for x in sc]
            if _has(kw, "boundingBox", "bb"):
                p = M[3, :3]
                return [float(p[0]), float(p[1]), float(p[2]), float(p[0]), float(p[1]), float(p[2])]
            _unsupported("xform", "q " + ",".join(kw))
        if _has(kw, "translation", "t"):
            return [getAttr(nm + ".translate" + a) for a in "XYZ"]
        if _has(kw, "rotation", "ro"):
            return [getAttr(nm + ".rotate" + a) for a in "XYZ"]
        if _has(kw, "scale", "s"):
            return [getAttr(nm + ".scale" + a) for a in "XYZ"]
        if _has(kw, "rotateOrder", "roo"):
            return "xyz"
        _unsupported("xform", "q " + ",".join(kw))
    if _has(kw, "worldSpace", "ws"):
        for nm in targets:
            hit = B.find_node(nm)
            if hit is None:
                continue
            W = np.asarray(api.world_matrix(B.maya_name(*hit)), float).reshape(4, 4)
            if _has(kw, "matrix", "m"):
                W = np.asarray(kw.get("matrix", kw.get("m")), float).reshape(4, 4)
            else:
                from ..core import mathutil as mu
                t, r, sc = mu.decompose(W, 0)
                if "translation" in kw or "t" in kw:
                    v = np.asarray(_flag(kw, "translation", "t"), float)
                    t = t + v if _has(kw, "relative", "r") else v
                if "rotation" in kw or "ro" in kw:
                    import math as _m
                    r = np.radians(np.asarray(_flag(kw, "rotation", "ro"), float))
                W = mu.compose(t, r, sc, 0)
            set_world(hit, W)
        return None
    for nm in targets:
        for flag, base in (("translation", "translate"), ("t", "translate"), ("rotation", "rotate"), ("ro", "rotate"),
                           ("scale", "scale"), ("s", "scale")):
            if flag in kw:
                v = kw[flag]
                for a, x in zip("XYZ", v):
                    if B.find_plug("%s.%s%s" % (nm, base, a)) is not None:
                        cur = getAttr("%s.%s%s" % (nm, base, a)) if _has(kw, "relative", "r") else 0.0
                        setAttr("%s.%s%s" % (nm, base, a), cur + x)


def set_world(hit, W):
    """Put a control at world matrix W (4x4) at the current frame (auto key as setAttr)."""
    from ..core import tools
    ri, n = hit
    s = B.scene()
    _checkpoint()
    for cid, v in tools.local_from_world(s, ri, n, W).items():
        s.set_value(ri, cid, v, autokey=False)
    _done()


def matchTransform(*args, **kw):
    """matchTransform target... source: the first objects take the world position / rotation of the last."""
    import numpy as np
    from .. import api
    from ..core import mathutil as mu
    names = _list(args) or [B.maya_name(*x) for x in B.selection()]
    if len(names) < 2:
        raise RuntimeError("matchTransform: needs a target and a source")
    src = B.find_node(names[-1])
    Ws = np.asarray(api.world_matrix(B.maya_name(*src)), float)
    only = {k for k in ("position", "pos", "rotation", "rot", "scale", "scl") if _has(kw, k)}
    for nm in names[:-1]:
        hit = B.find_node(nm)
        if hit is None:
            continue
        if only:
            Wt = np.asarray(api.world_matrix(B.maya_name(*hit)), float)
            tt, rt, st = mu.decompose(Wt, 0)
            ts, rs, ss = mu.decompose(Ws, 0)
            W = mu.compose(ts if only & {"position", "pos"} else tt, rs if only & {"rotation", "rot"} else rt,
                           ss if only & {"scale", "scl"} else st, 0)
        else:
            W = Ws
        set_world(hit, W)


def exactWorldBoundingBox(*args, **kw):
    _unsupported("exactWorldBoundingBox")


# ---------------------------------------------------------------------- layers / sets (toolanim has its own)
def animLayer(*args, **kw):
    s = B.scene()
    if _q(kw):
        if _has(kw, "root", "r"):
            return "BaseAnimation" if s.layers else None
        if _has(kw, "affectedLayers", "afl", "children", "c", "selected", "sel", "bestLayer", "bl"):
            return None if not _has(kw, "selected", "sel") else False
        if _has(kw, "exists", "ex"):
            return bool(args) and args[0] in ([l.get("name") for l in s.layers] + ["BaseAnimation"])
        if _has(kw, "mute", "m", "lock", "l", "solo", "s"):
            return False
        if _has(kw, "weight", "w"):
            return 1.0
        return None
    _unsupported("animLayer", ",".join(kw))


def _active_layer_name():
    s = B.scene()
    li = int(getattr(s, "active_layer", 0) or 0)
    if li > 0 and li - 1 < len(s.layers):
        return s.layers[li - 1].get("name")
    return "BaseAnimation"


def treeView(*args, **kw):
    """Maya's Animation Layer editor tree ("AnimLayerTabanimLayerEditor"): -query -selectItem gives the layer
    selected in toolanim's Animation Layers panel."""
    name = str(args[0]) if args else ""
    if _q(kw) and "animLayerEditor" in name:
        if _has(kw, "selectItem", "si"):
            return [_active_layer_name()] if B.scene().layers else None
        if _has(kw, "children", "ch"):
            return ["BaseAnimation"] + [l.get("name") for l in B.scene().layers]
        return None
    if _has(kw, "exists", "ex"):
        return "animLayerEditor" in name
    _unsupported("treeView", ",".join(kw) or "create")


def playblast(*args, **kw):
    """Maya's playblast to images: the viewport frame by frame, <filename>.####.<png|jpg> (-format image,
    -compression, -startTime / -endTime or -frame, -width / -height / -percent, -showOrnaments, -framePadding).
    Returns the file pattern, as Maya. A movie (-format qt / avi / movie) is encoded to MP4 from those frames."""
    from PySide6 import QtCore, QtGui
    a = _app()
    if a is None:
        _unsupported("playblast", "no viewport")
    s = a.scene
    if _has(kw, "activeEditor", "ae"):
        return "modelPanel4"
    fmt = str(_flag(kw, "format", "fmt", default="image") or "image")
    ext = str(_flag(kw, "compression", "c", default="png") or "png").lower()
    ext = {"jpeg": "jpg", "iff": "png", "tif": "tif", "tiff": "tif"}.get(ext, ext)
    if ext not in ("png", "jpg", "tif", "bmp"):
        ext = "png"
    frames = _flag(kw, "frame", "fr")
    if frames is not None:
        frames = [int(round(float(f))) for f in _list(frames)]
    else:
        r = B.time_range() or (playbackOptions(q=True, min=True), playbackOptions(q=True, max=True))
        st = int(round(float(_flag(kw, "startTime", "st", default=r[0]))))
        en = int(round(float(_flag(kw, "endTime", "et", default=r[1]))))
        frames = list(range(st, en + 1))
    pad = int(_flag(kw, "framePadding", "fp", default=4) or 4)
    filename = _flag(kw, "filename", "f")
    if not filename:
        import tempfile
        filename = os.path.join(tempfile.mkdtemp(prefix="toolanim_playblast_"), "playblast")
    filename = str(filename)
    if filename.lower().endswith("." + ext):
        filename = filename[:-(len(ext) + 1)]
    folder = os.path.dirname(os.path.abspath(filename)) or "."
    os.makedirs(folder, exist_ok=True)
    pct = float(_flag(kw, "percent", "p", default=100) or 100) / 100.0
    w_, h_ = _flag(kw, "width", "w"), _flag(kw, "height", "h")
    hud = bool(_flag(kw, "showOrnaments", "os", default=True))
    vp = a.viewport
    keep = s.frame
    old_overlay = getattr(vp, "hide_overlay", False)
    vp.hide_overlay = not hud
    q = int(_flag(kw, "quality", "qlt", default=90) or 90)
    try:
        for f in frames:
            s.set_frame(f)
            vp.update()
            img = vp.grabFramebuffer()
            W = int(w_) if w_ else img.width()
            H = int(h_) if h_ else img.height()
            W, H = max(1, int(W * pct)), max(1, int(H * pct))
            if (W, H) != (img.width(), img.height()):
                img = img.scaled(W, H, QtCore.Qt.IgnoreAspectRatio, QtCore.Qt.SmoothTransformation)
            img.save("%s.%0*d.%s" % (filename, pad, f, ext), None, q)
    finally:
        vp.hide_overlay = old_overlay
        s.set_frame(keep)
        vp.update()
    if fmt != "image":
        try:
            from ..ui import extras
            mp4 = extras.encode_mp4(a, folder, os.path.basename(filename), frames[0], ext)
            return mp4
        except Exception:
            pass
    return "%s.%s.%s" % (filename, "#" * pad, ext)


def bluePencilFrame(*args, **kw):
    """-importArchive zip: a Blue Pencil archive becomes toolanim Grease Pencil drawings (one layer per drawing
    layer, View strokes on the current camera's framing). The vector strokes come from the archive's
    sketchboard.json (AnimKey's Brush writes it); an archive with only images is not read."""
    import json
    import zipfile
    path = _flag(kw, "importArchive", "ia")
    if not path:
        _unsupported("bluePencilFrame", ",".join(kw) or "no flag")
    a = _app()
    with zipfile.ZipFile(str(path)) as zf:
        js = [n for n in zf.namelist() if n.endswith("sketchboard.json")]
        if not js:
            _unsupported("bluePencilFrame", "importArchive (images only)")
        d = json.loads(zf.read(js[0]).decode("utf-8"))
    from ..ui import grease
    s = B.scene()
    g = grease.data(s)
    vp = a.viewport if a is not None else None
    cam = vp.cam.name if vp is not None else "persp"
    cw, ch = float(d.get("canvas_width") or 1920), float(d.get("canvas_height") or 1080)
    cx, cy, w, h = vp.cam.region(cw / ch) if vp is not None else (0.0, 0.0, 36.0, 36.0 * ch / cw)
    base = os.path.splitext(os.path.basename(str(path)))[0]
    layers = {}
    s.checkpoint()
    n = 0
    for fs, strokes in (d.get("frames") or {}).items():
        if isinstance(strokes, dict):
            strokes = strokes.get("strokes") or []
        f = int(fs)
        for st in strokes:
            pts = st.get("points") or []
            if len(pts) < 2:
                continue
            ln = st.get("layer", 0)
            lay = layers.get(ln)
            if lay is None:
                col = [float(x) for x in (st.get("color") or [255, 255, 255])[:3]]
                lay = layers[ln] = {"name": "%s %s" % (base, ln), "color": [c / 255.0 if max(col) > 1 else c for c in col],
                                    "visible": True, "frames": {}}
                g["layers"].append(lay)
            col = [float(x) for x in (st.get("color") or [255, 255, 255, 255])]
            col = [c / 255.0 for c in col] if max(col) > 1 else col
            film = [[round(cx + (p["nx"] - 0.5) * w, 4), round(cy - (p["ny"] - 0.5) * h, 4)] for p in pts]
            lay["frames"].setdefault(f, []).append({
                "cam": cam, "pts": film, "p": [float(p.get("pressure", 1.0)) for p in pts],
                "color": col[:3], "width": max(0.5, float(st.get("base_size", 3.0)) * (vp.height() if vp else ch) / ch),
                "brush": "pencil" if st.get("tool") == "pencil" else "pen", "taper": 0.35, "mat": None,
                "opacity": float(st.get("opacity", 1.0))})
            n += 1
    if a is not None:
        a.viewport.update()
        gp = getattr(a, "grease_panel", None)
        if gp is not None and hasattr(gp, "sync"):
            gp.sync()
    return n


def listSets(*a, **kw):
    return []


def channelBox(name=None, **kw):
    ap = _app()
    if _q(kw):
        if _has(kw, "exists", "ex"):
            return True
        if _has(kw, "selectedMainAttributes", "sma"):
            cb = getattr(ap, "channelbox", None)
            cids = cb.selected_cids() if cb is not None and hasattr(cb, "selected_cids") else []
            out = []
            for item in cids or []:
                cid = item[1] if isinstance(item, tuple) else item
                out.append(B.LONG2SHORT.get(cid.split(".", 1)[1], cid.split(".", 1)[1]))
            return list(dict.fromkeys(out)) or None
        if _has(kw, "selectedShapeAttributes", "ssa", "selectedHistoryAttributes", "sha", "selectedOutputAttributes", "soa"):
            return None
        if _has(kw, "mainObjectList", "mol"):
            return [B.maya_name(*x) for x in B.selection()] or None
        return None
    return None


def getPanel(*args, **kw):
    if _has(kw, "withFocus", "wf", "underPointer", "up"):
        return "modelPanel4"
    if _has(kw, "typeOf", "to"):
        p = str(_flag(kw, "typeOf", "to"))
        return "modelPanel" if p.startswith("modelPanel") else ("scriptedPanel" if "graph" in p.lower() else "modelPanel")
    if _has(kw, "type", "typ"):
        t = _flag(kw, "type", "typ")
        return ["modelPanel4"] if t == "modelPanel" else []
    if _has(kw, "scriptType", "sty"):
        return ["graphEditor1"] if "graph" in str(_flag(kw, "scriptType", "sty")).lower() else []
    if _has(kw, "visiblePanels", "vis", "allPanels", "all"):
        return ["modelPanel4"]
    return []


def modelPanel(*args, **kw):
    if _q(kw):
        if _has(kw, "camera", "cam"):
            return "persp"
        if _has(kw, "modelEditor", "me"):
            return "modelPanel4"
        if _has(kw, "exists", "ex"):
            return True
    return None


def modelEditor(*args, **kw):
    if _q(kw):
        return False
    return None


def animCurveEditor(*args, **kw):
    if _q(kw):
        if _has(kw, "exists", "ex"):
            return True
        return None
    return None


def selectionConnection(*args, **kw):
    if _q(kw):
        return []
    return "toolanimSelectionConnection"


def currentCtx(*a, **kw):
    ap = _app()
    tool = getattr(getattr(ap, "viewport", None), "tool", "rotate") if ap else "rotate"
    return {"translate": "moveSuperContext", "rotate": "RotateSuperContext", "scale": "scaleSuperContext"}.get(tool, "selectSuperContext")


def setToolTo(ctx, *a, **kw):
    ap = _app()
    if ap is None:
        return
    tool = {"moveSuperContext": "translate", "RotateSuperContext": "rotate", "scaleSuperContext": "scale",
            "selectSuperContext": "select"}.get(ctx)
    if tool:
        ap.set_tool(tool)


def contextInfo(*a, **kw):
    if _has(kw, "exists", "ex"):
        return True
    return None


def manipMoveContext(*a, **kw):
    if _q(kw):
        if _has(kw, "mode", "m"):
            return 2
        return None
    return None


manipRotateContext = manipMoveContext
manipScaleContext = manipMoveContext


def manipPivot(*a, **kw):
    if _q(kw):
        return None
    _unsupported("manipPivot")


def scriptJob(*args, **kw):
    """Events: SelectionChanged, timeChanged, idle (toolanim signals); others are accepted and never fire."""
    from . import ui
    if _has(kw, "kill", "k"):
        jid = _flag(kw, "kill", "k")
        ui.kill_job(_SCRIPT_JOBS.pop(jid, None))
        return None
    if _has(kw, "exists", "ex"):
        return _flag(kw, "exists", "ex") in _SCRIPT_JOBS
    if _has(kw, "listJobs", "lj"):
        return ["%d: toolanim job" % j for j in _SCRIPT_JOBS]
    if _has(kw, "killAll", "ka"):
        for j in list(_SCRIPT_JOBS):
            ui.kill_job(_SCRIPT_JOBS.pop(j))
        return None
    ev = _flag(kw, "event", "e")
    jid = _NEXT_JOB[0]
    _NEXT_JOB[0] += 1
    if ev:
        name, fn = ev[0], ev[1]
        _SCRIPT_JOBS[jid] = ui.add_job(name, fn, run_once=_has(kw, "runOnce", "ro"))
    else:
        _SCRIPT_JOBS[jid] = None
        for k in ("uiDeleted", "uid", "attributeChange", "ac", "nodeDeleted", "nd", "conditionChange", "cc"):
            if k in kw:
                note_unsupported("scriptJob -%s" % k)
    return jid


# ---------------------------------------------------------------------- UI (real Qt widgets in toolanim)
def workspaceControl(name, **kw):
    from . import ui
    return ui.workspace_control(name, **kw)


def window(*args, **kw):
    from . import ui
    return ui.window(*args, **kw)


def showWindow(name=None, **kw):
    from . import ui
    return ui.show_window(name)


def deleteUI(*names, **kw):
    from . import ui
    for n in _list(names):
        ui.delete_ui(n)


def lsUI(*args, **kw):
    from . import ui
    return list(ui.registry())


def objectTypeUI(name, **kw):
    from . import ui
    return ui.type_of(name)


def setParent(*args, **kw):
    from . import ui
    if _has(kw, "menu", "m"):
        ui.set_parent_menu(args[0] if args else None)
    return None


def menu(*args, **kw):
    from . import ui
    return ui.menu(*args, **kw)


def menuItem(*args, **kw):
    from . import ui
    return ui.menu_item(*args, **kw)


def popupMenu(*args, **kw):
    from . import ui
    return ui.popup_menu(*args, **kw)


# ---------------------------------------------------------------------- more commands animation scripts use
def isolateSelect(panel=None, **kw):
    ap = _app()
    on = getattr(ap, "_isolate", None) is not None if ap is not None else False
    if _q(kw):
        if _has(kw, "state", "s"):
            return on
        if _has(kw, "viewObjects", "vo"):
            return "modelPanel4ViewSelectedSet" if on else ""
        return None
    st = _flag(kw, "state", "s")
    if ap is not None and st is not None and bool(st) != on:
        ap.isolate_select()
    if ap is not None and _has(kw, "addSelected", "as", "loadSelected", "ls", "update", "u"):
        if on:
            ap.isolate_select()
        ap.isolate_select()
    return True


_SM = {9: "nurbsCurve", 12: "mesh", 10: "nurbsSurface", 22: "locator", 31: "vertex", 32: "edge", 34: "face",
       28: "cv", 68: "meshComponents"}


def filterExpand(*args, **kw):
    """Selection masks (-sm): 9 curves (rig controls), 12 polygon meshes."""
    items = _list(args) or [B.maya_name(*x) for x in B.selection()]
    masks = set(int(m) for m in _list(_flag(kw, "selectionMask", "sm")))
    out = []
    for n in items:
        hit = B.find_node(n)
        if hit is None:
            continue
        node = B.scene().rigs[hit[0]].rig.nodes[hit[1]]
        kinds = set()
        if getattr(node, "is_control", False):
            kinds.add(9)
        if getattr(node, "type", "") == "mesh":
            kinds.add(12)
        if not masks or masks & kinds:
            out.append(B.long_name(*hit) if _has(kw, "fullPath", "fp") else B.maya_name(*hit))
    return out or None


def connectionInfo(plug, **kw):
    p = B.find_plug(plug) if "." in str(plug) else None
    c = B.curve(*p) if p else None
    keyed = bool(c is not None and c.keys)
    if _has(kw, "isDestination", "id", "isExactDestination", "ied"):
        return keyed
    if _has(kw, "sourceFromDestination", "sfd"):
        return (B.curve_name(*p) + ".output") if keyed else ""
    if _has(kw, "isSource", "is", "isExactSource", "ies"):
        cv = B.find_curve(str(plug).split(".")[0])
        return cv is not None
    if _has(kw, "destinationFromSource", "dfs"):
        cv = B.find_curve(str(plug).split(".")[0])
        return [B.plug_name(*cv)] if cv else []
    if _has(kw, "getExactDestination", "ged", "getExactSource", "ges"):
        return str(plug)
    return None


def scaleKey(*args, **kw):
    tg = _targets(args, kw)
    ts = float(_flag(kw, "timeScale", "ts", default=1.0))
    tp = float(_flag(kw, "timePivot", "tp", default=0.0))
    vs = float(_flag(kw, "valueScale", "vs", default=1.0))
    vp = float(_flag(kw, "valuePivot", "vp", default=0.0))
    _checkpoint()
    n = 0
    for ri, cid in tg:
        c = B.curve(ri, cid)
        if c is None:
            continue
        vpi = B.to_internal(ri, cid, vp)
        for k in _keys_in(c, kw):
            k.t = tp + (k.t - tp) * ts
            k.v = vpi + (k.v - vpi) * vs
            if vs < 0:
                k.islope, k.oslope = -k.islope, -k.oslope
            n += 1
        c._sync(); c.recompute()
    _done()
    return n


def file(*args, **kw):
    s = B.scene()
    if _q(kw):
        if _has(kw, "sceneName", "sn", "location", "loc"):
            p = getattr(s, "path", None) or ""
            if _has(kw, "shortName", "shn"):
                return os.path.basename(p)
            return p.replace("\\", "/")
        if _has(kw, "modified", "amf", "anyModified"):
            return False
        if _has(kw, "reference", "r"):
            return [getattr(r, "source", None) or getattr(r, "path", "") for r in s.rigs]
        if _has(kw, "list", "l"):
            return [getattr(s, "path", "") or ""]
        if _has(kw, "type", "typ"):
            return ["mayaAscii"]
        return None
    _unsupported("file", ",".join(kw) or "edit")


def fileDialog2(*args, **kw):
    """Qt file dialog as Maya's (fileMode 0 save, 1 existing file, 2 / 3 directory, 4 several files)."""
    from PySide6 import QtWidgets
    from .ui import main_window
    mode = int(_flag(kw, "fileMode", "fm", default=0))
    caption = str(_flag(kw, "caption", "cap", default="") or "")
    start = str(_flag(kw, "startingDirectory", "dir", default="") or "")
    flt = str(_flag(kw, "fileFilter", "ff", default="") or "").replace(";;", ";;")
    parent = main_window()
    if mode in (2, 3):
        r = QtWidgets.QFileDialog.getExistingDirectory(parent, caption, start)
        return [r] if r else None
    if mode == 4:
        r, _ = QtWidgets.QFileDialog.getOpenFileNames(parent, caption, start, flt)
        return r or None
    if mode == 1:
        r, _ = QtWidgets.QFileDialog.getOpenFileName(parent, caption, start, flt)
    else:
        r, _ = QtWidgets.QFileDialog.getSaveFileName(parent, caption, start, flt)
    return [r] if r else None


def confirmDialog(*args, **kw):
    from PySide6 import QtWidgets
    from .ui import main_window
    buttons = _list(_flag(kw, "button", "b")) or ["OK"]
    box = QtWidgets.QMessageBox(main_window())
    box.setWindowTitle(str(_flag(kw, "title", "t", default="Confirm")))
    box.setText(str(_flag(kw, "message", "m", default="")))
    bs = [box.addButton(str(b), QtWidgets.QMessageBox.ActionRole) for b in buttons]
    d = _flag(kw, "defaultButton", "db")
    if d in buttons:
        box.setDefaultButton(bs[buttons.index(d)])
    box.exec()
    c = box.clickedButton()
    if c in bs:
        return buttons[bs.index(c)]
    return _flag(kw, "dismissString", "ds", default=buttons[-1])


def promptDialog(*args, **kw):
    from PySide6 import QtWidgets
    from .ui import main_window
    if _q(kw):
        return _PROMPT[0]
    txt, ok = QtWidgets.QInputDialog.getText(main_window(), str(_flag(kw, "title", "t", default="")),
                                             str(_flag(kw, "message", "m", default="")),
                                             text=str(_flag(kw, "text", "tx", default="")))
    _PROMPT[0] = txt
    buttons = _list(_flag(kw, "button", "b")) or ["OK", "Cancel"]
    return buttons[0] if ok else _flag(kw, "dismissString", "ds", default=buttons[-1])


_PROMPT = [""]


def listCameras(*a, **kw):
    from .. import api
    return api.cameras()


def keyframeStats(*a, **kw):
    return None


def snapKey(*args, **kw):
    tg = _targets(args, kw)
    _checkpoint()
    for ri, cid in tg:
        c = B.curve(ri, cid)
        if c is None:
            continue
        for k in _keys_in(c, kw):
            k.t = float(round(k.t))
        c._sync(); c.recompute()
    _done()


def copyKey(*args, **kw):
    tg = _targets(args, kw)
    _CLIP[:] = []
    for ri, cid in tg:
        c = B.curve(ri, cid)
        if c is not None:
            _CLIP.append([(k.t, B.to_user(ri, cid, k.v), k.itype, k.otype) for k in _keys_in(c, kw)])
    return len(_CLIP)


_CLIP = []


def pasteKey(*args, **kw):
    tg = _targets(args, kw, keyed_only=False)
    if not _CLIP:
        return 0
    t = _range(kw)
    at = t[0] if t else float(B.scene().frame)
    _checkpoint()
    for i, (ri, cid) in enumerate(tg):
        keys = _CLIP[i % len(_CLIP)]
        if not keys:
            continue
        off = at - keys[0][0]
        c = B.curve(ri, cid, create=True)
        for kt, kv, it, ot in keys:
            c.set_key(kt + off, B.to_internal(ri, cid, kv), ot)
    _done()
    return len(tg)


def spaceLocator(*a, **kw):
    _unsupported("spaceLocator")


def createNode(*a, **kw):
    _unsupported("createNode")


def tumbleCtx(*a, **kw):
    if _q(kw):
        return False
    return None


def filterCurve(*args, **kw):
    """Maya's Euler filter on rotation curves (nodes, plugs or animCurve names): each key takes the equivalent
    rotation, (x+180, 180-y, z+180) and whole turns, closest to the key before, so rotations stop flipping."""
    import math
    f = _flag(kw, "filter", "f") or "euler"
    if f != "euler":
        _unsupported("filterCurve", "filter %s" % f)
    want = {}
    for a in _list(args):
        a = str(a)
        hit = B.find_plug(a) if "." in B.leaf(a) else None
        hit = hit or B.find_curve(a)
        if hit is not None:
            ri, cid = hit
            node, attr = cid.split(".", 1)
            if attr in ("rotateX", "rotateY", "rotateZ"):
                want.setdefault((ri, node), set()).add(attr)
            continue
        nd = B.find_node(a)
        if nd is not None:
            want.setdefault(nd, set()).update(("rotateX", "rotateY", "rotateZ"))
    if not want:
        return 0
    _checkpoint()
    n = 0
    pi, tau = math.pi, 2 * math.pi
    for (ri, node), attrs in want.items():
        axes = ["%s.%s" % (node, a) for a in ("rotateX", "rotateY", "rotateZ")]
        curves = [B.curve(ri, c) for c in axes]
        if not any(c is not None and c.keys for c in curves):
            continue
        times = sorted({k.t for c in curves if c is not None for k in c.keys})
        prev = None
        for t in times:
            keyed = [c is not None and any(abs(k.t - t) < 1e-6 for k in c.keys) for c in curves]
            cur = [c.evaluate(t) if c is not None and c.keys else 0.0 for c in curves]
            if prev is None:
                prev = cur
                continue
            cands = [cur]
            if all(keyed):                           # the flipped equivalent needs the three axes keyed here
                cands.append([cur[0] + pi, pi - cur[1], cur[2] + pi])
            best, bd = None, None
            for cand in cands:
                v = [x + tau * round((p - x) / tau) for x, p in zip(cand, prev)]
                d = sum((x - p) ** 2 for x, p in zip(v, prev))
                if bd is None or d < bd - 1e-12:
                    best, bd = v, d
            for i, c in enumerate(curves):
                if keyed[i] and axes[i].split(".", 1)[1] in attrs and abs(best[i] - cur[i]) > 1e-9:
                    c.set_key(t, best[i])
                    n += 1
            prev = [best[i] if keyed[i] else cur[i] for i in range(3)]
    if n:
        B.changed(True)
    return n


def _xyz_and_objects(args):
    nums = [a for a in args if isinstance(a, (int, float))]
    objs = [str(o) for o in _list([a for a in args if not isinstance(a, (int, float))])]
    return [float(x) for x in (nums + [0.0, 0.0, 0.0])[:3]], objs or [str(x) for x in ls(sl=True)]


def move(*args, **kw):
    """move x y z [objects] (-relative, -worldSpace / -objectSpace): the selection when no object is given."""
    v, objs = _xyz_and_objects(args)
    rel = _has(kw, "relative", "r")
    for o in objs:
        if _has(kw, "objectSpace", "os") and rel:
            import numpy as np
            m = np.asarray(xform(o, q=True, ws=True, m=True), float).reshape(4, 4)
            d = np.asarray(v) @ m[:3, :3]
            cur = xform(o, q=True, ws=True, t=True)
            xform(o, ws=True, t=[c + x for c, x in zip(cur, d)])
        elif rel:
            cur = xform(o, q=True, ws=True, t=True) if _has(kw, "worldSpace", "ws") else getAttr(o + ".translate")[0]
            new = [c + x for c, x in zip(cur, v)]
            if _has(kw, "worldSpace", "ws"):
                xform(o, ws=True, t=new)
            else:
                setAttr(o + ".translate", *new)
        elif _has(kw, "worldSpace", "ws"):
            xform(o, ws=True, t=v)
        else:
            setAttr(o + ".translate", *v)


def rotate(*args, **kw):
    """rotate x y z [objects] (-relative, -objectSpace): degrees, the selection when no object is given."""
    import numpy as np
    from ..core import mathutil as mu
    v, objs = _xyz_and_objects(args)
    for o in objs:
        if not _has(kw, "relative", "r"):
            setAttr(o + ".rotate", *v)
            continue
        cur = getAttr(o + ".rotate")[0]
        try:
            ro = int(getAttr(o + ".rotateOrder"))
        except Exception:
            ro = 0
        D = mu.euler_to_mat([np.radians(x) for x in v], ro)[:3, :3]
        C = mu.euler_to_mat([np.radians(x) for x in cur], ro)[:3, :3]
        R = D @ C if _has(kw, "objectSpace", "os") else C @ D      # row vectors: object space applies first
        setAttr(o + ".rotate", *[float(np.degrees(x)) for x in mu.rot3_to_euler(R, ro)])


def scale(*args, **kw):
    """scale x y z [objects] (-relative multiplies): the selection when no object is given."""
    nums = [a for a in args if isinstance(a, (int, float))]
    v = [float(x) for x in (nums + [1.0, 1.0, 1.0])[:3]]
    objs = [str(o) for o in _list([a for a in args if not isinstance(a, (int, float))])] or [str(x) for x in ls(sl=True)]
    for o in objs:
        if _has(kw, "relative", "r"):
            cur = getAttr(o + ".scale")[0]
            v2 = [c * x for c, x in zip(cur, v)]
        else:
            v2 = v
        setAttr(o + ".scale", *v2)


def ctxEditMode(*args, **kw):
    """Maya toggles the manipulator's pivot edit mode (the Insert key): toolanim's move tool has no such mode yet,
    so it does nothing (listed in the compatibility report)."""
    note_unsupported("ctxEditMode (no pivot edit mode)")
    return None


def lookThru(*args, **kw):
    """lookThru [panel] camera: the viewport looks through persp / top / front / side or a scene camera."""
    a = _app()
    if a is None or not args:
        return None
    if _has(kw, "query", "q"):
        sc = a.viewport.scene_cam
        return sc.name if sc is not None else "persp"
    cam = B.leaf(str(args[-1])).rpartition(":")[2]
    if cam.endswith("Shape"):
        cam = cam[:-5]
    if cam in ("persp", "top", "front", "side"):
        a.viewport.set_view(cam)
        a._cam_changed()
        return None
    names = list(a.scene.camera_names())
    hit = next((i for i, n in enumerate(names) if n == cam or n.rpartition(":")[2] == cam or n.split("|")[-1] == cam), None)
    if hit is None:
        _unsupported("lookThru", "camera %s" % cam)
    a.look_through(hit)
    return None


def _visibility(args, on):
    for a in (_list(args) if args else [x for x in ls(sl=True)]):
        p = "%s.visibility" % a
        if objExists(p):
            try:
                setAttr(p, 1 if on else 0)
            except Exception:
                pass


def hide(*args, **kw):
    """Maya: visibility off on the objects (the selection when none are given)."""
    _visibility(args, False)


def showHidden(*args, **kw):
    """Maya: visibility on on the objects (the selection when none are given)."""
    _visibility(args, True)


# nodes made by tools on the rigs (clusters, softMods, groups, constraints...) and mesh components
from . import graphwrap as _graphwrap  # noqa: E402

_graphwrap.install(sys.modules[__name__])

from . import meshcmds as _meshcmds  # noqa: E402

_meshcmds.install(sys.modules[__name__])
