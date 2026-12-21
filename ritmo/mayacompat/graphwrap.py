"""Joins graphcmds (nodes made by tools on the rigs) and mesh components with the rest of maya.cmds: the commands
below look for a tool node or a component first and otherwise do what cmds.py already did."""
import fnmatch
import math

import numpy as np

from . import bridge as B
from . import graphcmds as G
from .graphcmds import _flag

COMPONENTS = []             # selected mesh components, Maya names ("hero:body.vtx[12]"), in selection order
COLORS = {}                 # (ri, mesh index) -> (n, 4) vertex colours shown by polyColorPerVertex


def _is_comp(x):
    return any(k in str(x) for k in (".vtx[", ".e[", ".f[", ".cv["))


def _flat(a):
    out = []
    for x in a:
        out += _flat(x) if isinstance(x, (list, tuple, set)) else ([x] if x is not None else [])
    return out


def mesh_name(ri, mi):
    """Maya name of a rig mesh's transform ("hero:body"), or of its shape when the rig file has no transform."""
    inst = B.scene().rigs[ri]
    m = inst.rig.meshes[mi]["name"]
    x = G.mesh_xform_name(ri, m) or (m.split("Shape")[0] if "Shape" in m else m)
    return "%s:%s" % (inst.namespace, x)


def select_vertices(ri, mi, verts, add=False):
    """The viewport's vertex selection (F9 on a rig mesh) as cmds.ls(selection=True) gives it."""
    nm = mesh_name(ri, mi)
    new = ["%s.vtx[%d]" % (nm, int(v)) for v in verts]
    COMPONENTS[:] = [c for c in COMPONENTS if add and c not in new] + new


def edges_of(ri, mi):
    """Polygon edges (n, 2) of a rig mesh: the triangle edges that are not inside one face."""
    m = B.scene().rigs[ri].rig.meshes[mi]
    memo = m.get("_edges")
    if memo is not None:
        return memo
    T = np.asarray(m["tris"], np.int64).reshape(-1, 3)
    tf = m.get("tri_face")
    tf = np.asarray(tf) if tf is not None and len(tf) == len(T) else np.arange(len(T))
    E = np.sort(np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), axis=1)
    F = np.concatenate([tf, tf, tf])
    u, inv, cnt = np.unique(np.c_[F, E], axis=0, return_inverse=True, return_counts=True)
    keep = u[cnt == 1][:, 1:]                       # twice in the same face = the face's diagonal
    memo = m["_edges"] = np.unique(keep, axis=0)
    return memo


def install(C):
    old = {k: C.__dict__.get(k) for k in ("objExists", "nodeType", "ls", "listRelatives", "getAttr", "setAttr", "addAttr",
                                          "attributeQuery", "xform", "select", "spaceLocator", "listConnections",
                                          "dgdirty", "listAttr")}
    W = {}
    old_menu = C.menu

    def cmd(fn):
        W[fn.__name__] = fn
        return fn

    for k in ("circle", "curve", "group", "spaceLocator", "parent", "cluster", "softMod", "percent", "pointConstraint",
              "connectAttr", "disconnectAttr", "isConnected", "makeIdentity", "parentConstraint", "orientConstraint",
              "scaleConstraint", "container", "rename", "createNode", "joint", "ikHandle", "poleVectorConstraint"):
        W[k] = getattr(G, k)

    @cmd
    def delete(*args, **kw):
        G.delete(*[str(x) for x in (_flat(args) or C.ls(selection=True))])

    @cmd
    def objExists(name, **kw):
        nm = str(name)
        if "." in G.leaf(nm) and not _is_comp(nm):
            node, attr = nm.split(".", 1)
            if G.exists(node):
                return _has_attr(node, attr)
        return G.exists(nm) or G.rig_mesh(nm) is not None or old["objExists"](name, **kw)

    @cmd
    def nodeType(name, **kw):
        g = G.gnode(str(name).split(".")[0])
        if g is not None:
            n = g[1]
            if G.leaf(name) != n["name"] and G.is_shape_name(name, n):
                return "nurbsCurve"
            return n["type"]
        try:
            return old["nodeType"](name, **kw)
        except RuntimeError:
            m = G.rig_mesh(name)
            if m is None:
                raise
            return "mesh" if G.leaf(name).rpartition(":")[2] == m[1] else "transform"

    @cmd
    def select(*args, **kw):
        items = [str(x) for x in _flat(args)]
        comp = [x for x in items if _is_comp(x)]
        if _flag(kw, "clear", "cl"):
            COMPONENTS[:] = []
            G.clear_joint_parent()
            return old["select"](clear=True)
        if items and not _flag(kw, "deselect", "d"):        # Maya: a new joint goes under the selected joint
            g = G.gnode(items[-1])
            G._LAST_JOINT[0] = g[1]["name"] if g is not None and g[1]["type"] == "joint" else None
        if comp:
            if _flag(kw, "add"):
                COMPONENTS.extend(c for c in comp if c not in COMPONENTS)
            elif _flag(kw, "deselect", "d"):
                COMPONENTS[:] = [c for c in COMPONENTS if c not in comp]
            else:
                COMPONENTS[:] = comp
            return
        COMPONENTS[:] = []
        a = B._app()
        if items and getattr(a, "rig_vtx", False):
            a.set_model_mode("object")           # an object is selected: back to the controls, ready to move it
        if any(G.exists(x) for x in items):
            G.need_eval()                        # a new control is selectable once its rig has compiled with it
        return old["select"](*items, **kw)

    @cmd
    def ls(*args, **kw):
        typ = set(_flat([_flag(kw, "type", "typ")]))
        if _flag(kw, "selection", "sl"):
            if COMPONENTS and not args and not typ:
                out = []
                for c in COMPONENTS:
                    if _flag(kw, "flatten", "fl") and ".vtx[" in c:
                        out += ["%s.vtx[%d]" % (c.split(".")[0], i) for i in G.comp_indices(c)]
                    else:
                        out.append(c)
                return out
            return [_bare(x) for x in old["ls"](*args, **kw)]
        out = []
        tool = G.all_names()
        for a in _flat(args):
            for n in tool:
                if (n == G.leaf(a) or fnmatch.fnmatchcase(n, str(a))) and n not in out:
                    out.append(n)
        if not args and typ:
            out = list(tool)
        if typ:
            out = [o for o in out if nodeType(o) in typ]
        for o in (old["ls"](*args, **kw) if args or typ else [_bare(x) for x in old["ls"](**kw)]):
            b = _bare(o)
            if b not in out:
                out.append(b)
        for a in _flat(args):                    # rig meshes by name
            if not any(ch in str(a) for ch in "*?[.") and not out and G.rig_mesh(a) is not None:
                out.append(str(a))
        return out

    def _bare(x):
        nm = G.leaf(x)
        n = nm.rpartition(":")[2]
        return n if ":" in nm and G.committed(nm) is not None else x

    @cmd
    def listRelatives(*args, **kw):
        out, rest = [], []
        for a in _flat(args) or C.ls(selection=True):
            g = G.gnode(a)
            if g is None:
                m = G.rig_mesh(a)
                if m is not None and B.find_node(a) is None and _flag(kw, "shapes", "s"):
                    out.append("%s:%s" % (B.scene().rigs[m[0]].namespace, m[1]))
                else:
                    rest.append(a)
                continue
            n = g[1]
            if _flag(kw, "parent", "p"):
                if G.leaf(a) != n["name"]:
                    out.append(n["name"])
                elif n.get("parent"):
                    out.append(n["parent"])
                continue
            if G.leaf(a) != n["name"]:
                continue
            typ = set(_flat([_flag(kw, "type", "typ")]))
            kids = [s["node"] for s in n.get("shapes") or () if s.get("node")]
            nodes = [p["node"] for p in G.PENDING.values()]
            for inst in B.scene().rigs:
                nodes += (inst.attr_edits.get("graph") or {}).get("nodes") or []
            sub = [c for c in nodes if c.get("parent") == n["name"]]
            kids += [c["name"] for c in sub if c["type"].endswith("Handle") and c["type"] != "ikHandle"]
            if not _flag(kw, "shapes", "s"):
                kids += [c["name"] for c in sub if not c["type"].endswith("Handle")]
            out += [k for k in kids if not typ or nodeType(k) in typ]
        if rest:
            out += old["listRelatives"](*rest, **kw) or []
        return out or None

    # ------------------------------------------------------------------ attributes
    def _row(n, attr):
        attr = G.TRANSFORM_PLUGS.get(attr, attr)
        return next((r for r in n.get("channelBox") or () if r[0] == attr), None), attr

    def _has_attr(node, attr):
        g = G.gnode(node)
        if g is None:
            return False
        n = g[1]
        row, attr = _row(n, attr)
        base = attr.split("[")[0].split(".")[0]
        return row is not None or attr in (n.get("userAttrs") or {}) or base in n["values"] or \
            attr[:-1] in n["values"] and attr[-1:] in "XYZ"

    def _live(g, node, attr):
        """A compiled control's keyable channel goes through the scene (keys, autokey, undo)."""
        return not g[2] and not G.DIRTY and G.leaf(node) == g[1]["name"] and \
            B.find_plug("%s.%s" % (g[1]["name"], attr)) is not None

    @cmd
    def addAttr(*args, **kw):
        ln = _flag(kw, "longName", "ln", default=_flag(kw, "shortName", "sn"))
        dt = _flag(kw, "dataType", "dt")
        for o in _flat(args) or C.ls(selection=True):
            g = G.gnode(o)
            if g is None:
                raise RuntimeError("addAttr: %s belongs to the reference; toolanim adds attributes to nodes made in the shot" % o)
            g[1].setdefault("userAttrs", {})[ln] = {
                "type": dt or _flag(kw, "attributeType", "at", default="double"),
                "value": "" if dt == "string" else _flag(kw, "defaultValue", "dv", default=0.0)}

    @cmd
    def attributeQuery(attr, node=None, **kw):
        nd = node or _flag(kw, "node", "n")
        g = G.gnode(nd) if nd else None
        if g is None or _live(g, nd, attr):
            try:
                return old["attributeQuery"](attr, node=nd, **{k: v for k, v in kw.items() if k not in ("node", "n")})
            except C.MayaCompatError:
                raise
        if _flag(kw, "exists", "ex"):
            return _has_attr(nd, attr)
        if _flag(kw, "keyable", "k"):
            return _row(g[1], attr)[0] is not None
        raise RuntimeError("attributeQuery: not available on %s.%s" % (nd, attr))

    def _driven_get(node, attr, g):
        """getAttr of a channel a constraint / connection drives: its evaluated value, as in Maya."""
        if g is not None:
            ri, nm = g[0], g[1]["name"]
        else:
            hit = B.find_node(node)
            if hit is None:
                return None
            ri, nm = hit
        if ri is None or not B.scene().rigs[ri].attr_edits.get("graph"):
            return None
        full = G.TRANSFORM_PLUGS.get(attr, attr)
        if full in ("translate", "rotate", "scale"):
            vs = [G.driven_value(ri, nm, full, i) for i in range(3)]
            if all(v is None for v in vs):
                return None
            cur = _orig_get(node + "." + full)[0]
            vs = [math.degrees(v) if full == "rotate" and v is not None else v for v in vs]
            return [tuple(c if v is None else v for v, c in zip(vs, cur))]
        if full[:-1] in ("translate", "rotate", "scale") and full[-1:] in "XYZ":
            v = G.driven_value(ri, nm, full[:-1], G._COMP[full[-1]])
            if v is None:
                return None
            return math.degrees(v) if full.startswith("rotate") else v
        return None

    def _orig_get(plug, **kw):
        node, _, attr = str(plug).partition(".")
        g = G.gnode(node)
        if g is None or _live(g, node, attr):
            return old["getAttr"](plug, **kw)
        return _tool_get(g, plug, attr, kw)

    @cmd
    def getAttr(plug, **kw):
        node, _, attr = str(plug).partition(".")
        g = G.gnode(node)
        if not kw:
            try:
                dv = _driven_get(node, attr, g)
            except Exception:
                dv = None
            if dv is not None:
                return dv
        if g is None or _live(g, node, attr):
            return old["getAttr"](plug, **kw)
        return _tool_get(g, plug, attr, kw)

    def _tool_get(g, plug, attr, kw):
        n = g[1]
        ua = (n.get("userAttrs") or {}).get(attr)
        if ua is not None:
            return ua["type"] if _flag(kw, "type", "typ") else ua["value"]
        full = G.TRANSFORM_PLUGS.get(attr, attr)
        if full in ("worldMatrix", "worldMatrix[0]"):
            return [float(x) for x in G.world(n["name"]).reshape(-1)]
        if full == "matrix" and n["type"] == "transform":
            return [float(x) for x in G.local(n).reshape(-1)]
        if full.startswith("weightList[0].weights["):
            return n["data"]["w0"]["array"][int(full.split("[")[-1][:-1])]
        v = n["values"].get(full)
        if v is None and full[-1:] in "XYZ":
            v = n["values"].get(full[:-1])
            v = v[G._COMP[full[-1]]] if isinstance(v, list) else None
        if v is None:
            raise ValueError("No object matches name: %s" % plug)
        ang = full.startswith("rotate") and "Pivot" not in full and full != "rotateOrder"
        if isinstance(v, list):
            return [tuple(math.degrees(x) if ang else x for x in v)] if len(v) == 3 else list(v)
        return math.degrees(v) if ang else v

    @cmd
    def setAttr(plug, *values, **kw):
        node, _, attr = str(plug).partition(".")
        g = G.gnode(node)
        if g is None:
            m = G.rig_mesh(node)
            if m is not None and attr == "displayColors":
                if values and not values[0]:
                    _clear_colors(m)
                return
            return old["setAttr"](plug, *values, **kw)
        if _live(g, node, attr):
            return old["setAttr"](plug, *values, **kw)
        ri, n, pend = g
        vals = _flat(values)
        if not vals:
            return
        if not pend:
            G.begin()
        ua = (n.get("userAttrs") or {}).get(attr)
        if ua is not None:
            ua["value"] = vals[0]
            return
        if attr in ("overrideEnabled", "overrideRGBColors"):
            return
        if attr == "overrideColor":
            for s in n.get("shapes") or ():
                s["color"] = list(G.INDEX_COLORS[int(vals[0])] or (0.0, 0.016, 0.376)) if int(vals[0]) < 32 else None
                s["colorIndex"] = int(vals[0])
            if not pend:
                G.touch(ri)
            return
        full = G.TRANSFORM_PLUGS.get(attr, attr)
        ang = full.startswith("rotate") and "Pivot" not in full and full != "rotateOrder"
        conv = (lambda x: math.radians(float(x))) if ang else float
        v = n["values"]
        if full[-1:] in "XYZ" and isinstance(v.get(full[:-1]), list):
            v[full[:-1]][G._COMP[full[-1]]] = conv(vals[0])
        elif len(vals) > 1:
            v[full] = [conv(x) for x in vals]
        elif full in v or full in ("falloffMode", "falloffRadius", "envelope", "relative"):
            v[full] = conv(vals[0])
        else:
            raise RuntimeError("setAttr: no attribute %s" % plug)
        G._sync_channels(n)
        if not pend:
            G.touch(ri)

    @cmd
    def xform(*args, **kw):
        names = _flat(args) or C.ls(selection=True)
        if names and G.exists(names[0]):
            g = G.gnode(names[0])
            if not g[2] and g[1].get("isControl") and not _flag(kw, "query", "q") \
                    and not any(k in kw for k in ("rotatePivot", "rp", "scalePivot", "sp", "pivots", "piv")):
                return old["xform"](*args, **kw)
            return G.xform(names[0], **kw)
        if names and _is_comp(names[0]) and _flag(kw, "query", "q"):
            return [x for nm in names for x in _points(nm)]
        return old["xform"](*args, **kw)

    # ------------------------------------------------------------------ meshes
    def _points(comp):
        m = G.rig_mesh(str(comp))
        if m is None:
            raise RuntimeError("No object matches name: %s" % comp)
        P = G.mesh_points_now(m[0], m[2])
        return [float(x) for i in G.comp_indices(comp) for x in P[i]]

    @cmd
    def pointPosition(comp, **kw):
        return _points(comp)[:3]

    @cmd
    def polyEvaluate(*args, **kw):
        m = G.rig_mesh(str((_flat(args) or C.ls(selection=True))[0]))
        if m is None:
            raise RuntimeError("polyEvaluate: no mesh")
        d = B.scene().rigs[m[0]].rig.meshes[m[2]]
        tf = d.get("tri_face")
        full = {"vertex": int(d["n"]), "triangle": len(np.asarray(d["tris"]).reshape(-1, 3))}
        if _flag(kw, "vertex", "v"):
            return full["vertex"]
        if _flag(kw, "triangle", "t"):
            return full["triangle"]
        if _flag(kw, "face", "f"):
            return int(np.max(tf)) + 1 if tf is not None and len(tf) else full["triangle"]
        if _flag(kw, "edge", "e"):
            return len(edges_of(m[0], m[2]))
        return full

    def _clear_colors(m):
        COLORS.pop((m[0], m[2]), None)
        _repaint()

    def _repaint():
        a = B._app()
        if a is not None:
            a.viewport.update()

    @cmd
    def polyColorPerVertex(*args, **kw):
        for c in _flat(args) or C.ls(selection=True):
            m = G.rig_mesh(str(c))
            if m is None:
                raise RuntimeError("polyColorPerVertex: no mesh %s" % c)
            if _flag(kw, "remove", "rem"):
                _clear_colors(m)
                continue
            rgb = _flag(kw, "colorRGB", "rgb")
            if rgb is None:
                continue
            n = int(B.scene().rigs[m[0]].rig.meshes[m[2]]["n"])
            arr = COLORS.setdefault((m[0], m[2]), np.zeros((n, 4), np.float32))
            arr[G.comp_indices(c) if _is_comp(c) else slice(None)] = (*[float(x) for x in rgb], 1.0)
        _repaint()

    @cmd
    def dgdirty(*args, **kw):
        _repaint()

    @cmd
    def bakeResults(*args, **kw):
        """Key every frame of the range with the channels' value there (Maya bakeResults -simulation)."""
        G.need_eval()
        sc = B.scene()
        t = _flag(kw, "time", "t", default=(sc.start, sc.end))
        ats = {G.TRANSFORM_PLUGS.get(a, a) for a in _flat([_flag(kw, "attribute", "at")])}
        by = max(1, int(_flag(kw, "sampleBy", "sb", default=1)))
        n = 0
        cur = sc.frame
        sc.checkpoint()
        for o in _flat(args) or C.ls(selection=True):
            hit = B.find_node(str(o))
            if hit is None:
                raise RuntimeError("No object matches name: %s" % o)
            ri, node = hit
            inst = sc.rigs[ri]
            cids = [c for c in inst.rig.channels if c.rsplit(".", 1)[0] == node and (not ats or c.rsplit(".", 1)[1] in ats)]
            frames = range(int(t[0]), int(t[1]) + 1, by)
            vals = {c: [inst.channel_value(c, f) for f in frames] for c in cids}
            for k, f in enumerate(frames):
                sc.frame = f
                for c in cids:
                    sc.set_value(ri, c, vals[c][k])
                sc.set_key(ri, cids)
                n += len(cids)
        sc.frame = cur
        B.changed(True)
        return n

    # ------------------------------------------------------------------ windows
    from . import uilayout as L
    for k in L.names():
        W[k] = getattr(L, k)
    win, par, item = C.window, C.setParent, C.menuItem

    @cmd
    def window(*args, **kw):
        kw = dict(kw)
        if not any(k in kw for k in ("widthHeight", "wh")) and ("w" in kw or "width" in kw):
            kw["wh"] = (_flag(kw, "width", "w"), _flag(kw, "height", "h", default=300))
        r = win(*args, **kw)
        if isinstance(r, str) and not any(kw.get(k) for k in ("query", "q", "edit", "e", "exists", "ex")):
            L.window_opened(r)
        return r

    @cmd
    def setParent(*args, **kw):
        if _flag(kw, "menu", "m"):
            return par(*args, **kw)
        return L.set_parent(args[0] if args else None, up=bool(_flag(kw, "upLevel", "u")))

    @cmd
    def menuItem(*args, **kw):
        return L.option_item(args, kw) or item(*args, **kw)

    @cmd
    def menu(*args, **kw):
        L._OPTION[0] = None
        return old_menu(*args, **kw)
    for k, fn in W.items():
        C.__dict__[k] = fn
