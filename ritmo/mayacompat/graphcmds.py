"""maya.cmds that build Maya nodes on referenced rigs (cluster, softMod, circle, group, parent, pointConstraint,
connectAttr, makeIdentity, percent...) the way Maya builds them in a shot: the nodes become graph edits of the rig
(see core/mayagraph.py, Scene.edit_graph), toolanim evaluates them with the rig and they go back to Maya as the
same nodes.

A tool makes many nodes in a row: they wait in a queue (pending) and the rig compiles once, when the script ends
(next idle moment) or when something asks for the deformed result (pointPosition, the mesh API...). A node that
is not tied to a rig yet (an empty group, a control before it is parented or connected) waits until it is.
Values are Maya internal units (cm, radians), as in the rig format.
"""
import copy
import math

import numpy as np

from . import bridge as B
from ..core import mathutil as mu
from ..core import mayagraph as mg

IDENT = list(mg.IDENT)
# Maya's default index colours (Drawing Overrides > Color)
INDEX_COLORS = [
    None, (0.0, 0.0, 0.0), (0.25, 0.25, 0.25), (0.6, 0.6, 0.6), (0.608, 0.0, 0.157), (0.0, 0.016, 0.376),
    (0.0, 0.0, 1.0), (0.0, 0.275, 0.098), (0.149, 0.0, 0.263), (0.784, 0.0, 0.784), (0.541, 0.282, 0.2),
    (0.247, 0.137, 0.122), (0.6, 0.149, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.255, 0.6), (1.0, 1.0, 1.0),
    (1.0, 1.0, 0.0), (0.388, 0.863, 1.0), (0.263, 1.0, 0.639), (1.0, 0.69, 0.69), (0.894, 0.675, 0.475),
    (1.0, 1.0, 0.388), (0.0, 0.6, 0.329), (0.631, 0.416, 0.188), (0.62, 0.631, 0.188), (0.408, 0.631, 0.188),
    (0.188, 0.631, 0.365), (0.188, 0.631, 0.631), (0.188, 0.404, 0.631), (0.435, 0.188, 0.631), (0.631, 0.188, 0.416)]
TRANSFORM_PLUGS = {"t": "translate", "r": "rotate", "s": "scale", "tx": "translateX", "ty": "translateY",
                   "tz": "translateZ", "rx": "rotateX", "ry": "rotateY", "rz": "rotateZ", "sx": "scaleX",
                   "sy": "scaleY", "sz": "scaleZ", "v": "visibility", "rp": "rotatePivot", "sp": "scalePivot"}
_COMP = {"X": 0, "Y": 1, "Z": 2}

# pending nodes: name -> {"node": rig-format dict, "ri": rig index or None}
PENDING = {}
PCONN = []          # pending connections [src, srcPlug, srcComp, dst, dstPlug, dstComp(, value)]
PDISC = []          # pending disconnects (ri, [dst, plug])
WEIGHTS = {}        # rig -> deformers whose painted weights changed (no need to compile for those)
DIRTY = set()       # rigs whose committed graph nodes changed values (compile again)
_IDLE = [False]


# ----------------------------------------------------------------------------- lookup
def leaf(name):
    return str(name).split("|")[-1]


def committed(name):
    """(ri, node dict) of a graph-edit node already compiled into a rig, or None."""
    nm = leaf(name)
    ns, _, short = nm.rpartition(":")
    for ri, inst in enumerate(B.scene().rigs):
        if ns and inst.namespace != ns:
            continue
        g = inst.attr_edits.get("graph")
        if not g:
            continue
        for n in g.get("nodes") or ():
            if n["name"] == short:
                return ri, n
            for s in n.get("shapes") or ():
                if s.get("node") == short:
                    return ri, n
    return None


def gnode(name):
    """(ri or None, node dict, pending?) of a node made by a tool (pending or compiled), or None."""
    nm = leaf(name)
    if nm in PENDING:
        return PENDING[nm]["ri"], PENDING[nm]["node"], True
    for p in PENDING.values():
        for s in p["node"].get("shapes") or ():
            if s.get("node") == nm:
                return p["ri"], p["node"], True
    c = committed(nm)
    if c is not None:
        return c[0], c[1], False
    return None


def is_shape_name(name, node):
    return any(s.get("node") == leaf(name) for s in node.get("shapes") or ()) or \
        (node["type"] in ("clusterHandle", "softModHandle") and node["name"] == leaf(name))


def exists(name):
    return gnode(name) is not None


def all_names():
    out = list(PENDING)
    for inst in B.scene().rigs:
        out += [n["name"] for n in (inst.attr_edits.get("graph") or {}).get("nodes") or ()]
    return out


def unique(base):
    taken = set(all_names())
    for inst in B.scene().rigs:
        taken |= set(getattr(inst.rig, "nodes", {}))
    if base not in taken:
        return base
    stem = base.rstrip("0123456789")
    i = 1
    while "%s%d" % (stem, i) in taken:
        i += 1
    return "%s%d" % (stem, i)


def rig_mesh(name):
    """(ri, rig mesh name, mesh index) of a referenced mesh given as Maya names it (transform or shape)."""
    nm = leaf(str(name).split(".")[0])
    ns, _, short = nm.rpartition(":")
    for ri, inst in enumerate(B.scene().rigs):
        if ns and inst.namespace != ns:
            continue
        names = [m["name"] for m in inst.rig.meshes]
        for cand in (short, short + "Shape", short + "ShapeDeformed", short.replace("Shape", "ShapeDeformed")):
            if cand in names:
                return ri, cand, names.index(cand)
        for i, m in enumerate(names):
            if m.startswith(short + "Shape"):
                return ri, m, i
    return None


def display(ri):
    """Display meshes of the rig file (name, transform, staticWorld...)."""
    try:
        return B.scene().rigs[ri].rig.prog.compiler.data.get("display") or ()
    except AttributeError:
        return ()


def mesh_xform_name(ri, mesh):
    """The rig's transform of a mesh (from the rig file), or None."""
    for d in display(ri):
        if d.get("name") == mesh:
            return d.get("transform")
    return None


# ----------------------------------------------------------------------------- queue
def _schedule():
    """Compile the queued nodes when the script is done (next idle moment of the event loop)."""
    if _IDLE[0]:
        return
    _IDLE[0] = True
    try:
        from PySide6 import QtCore
        if QtCore.QCoreApplication.instance() is not None:
            QtCore.QTimer.singleShot(0, flush)
            return
    except Exception:
        pass
    _IDLE[0] = False


def begin():
    """The undo step of a batch of node edits: taken before its first change (unless a script opened a chunk)."""
    if PENDING_WORK():
        return
    from . import cmds
    if cmds._UNDO_DEPTH[0] == 0:
        B.scene().checkpoint()


def PENDING_WORK():
    return bool(_IDLE[0] or DIRTY or WEIGHTS or PCONN or PDISC or any(p["ri"] is not None for p in PENDING.values()))


def reset():
    """Another scene: nothing waits any more."""
    from . import graphwrap as W
    PENDING.clear(); PCONN[:] = []; PDISC[:] = []; DIRTY.clear(); WEIGHTS.clear()
    from . import meshcmds as M
    W.COMPONENTS[:] = []; W.COLORS.clear()
    M.GEOSEL[:] = []; M.SG.clear(); M._HIDDEN.clear()


def add_node(node, ri=None):
    begin()
    PENDING[node["name"]] = {"node": node, "ri": ri}
    _schedule()
    return node["name"]


def tie(a, b):
    """a and b are connected / parented: they end in the same rig (a pending node takes the rig of the other)."""
    ra, rb = _rig_of(a), _rig_of(b)
    r = ra if ra is not None else rb
    if r is None:
        return
    for nm in (a, b):
        p = PENDING.get(leaf(nm))
        if p is not None and p["ri"] is None:
            _assign(leaf(nm), r)


def _assign(nm, ri):
    """Give a waiting node and everything tied to it (parents, children, connections) to rig ri."""
    todo = [nm]
    while todo:
        n = todo.pop()
        p = PENDING.get(n)
        if p is None or p["ri"] is not None:
            continue
        p["ri"] = ri
        par = p["node"].get("parent")
        if par:
            todo.append(par)
        for o, q in PENDING.items():
            if q["node"].get("parent") == n:
                todo.append(o)
        for c in PCONN:
            if c[0] == n:
                todo.append(leaf(c[3]))
            elif leaf(c[3]) == n:
                todo.append(c[0])


def _rig_of(name):
    nm = leaf(name)
    if nm.startswith("@in:"):
        return None
    g = gnode(nm)
    if g is not None:
        return g[0]
    hit = B.find_node(nm)
    if hit is not None:
        return hit[0]
    m = rig_mesh(nm)
    return m[0] if m else None


def connect(src, sp, sc, dst, dp, dc, value=None):
    c = [leaf(src), sp, sc, leaf(dst), dp, dc]
    if value is not None:
        c.append(value)
    for k, o in enumerate(PCONN):          # one source per destination plug
        if o[3] == c[3] and o[4] == dp and o[5] == dc:
            PCONN[k] = c
            break
    else:
        PCONN.append(c)
    if not c[0].startswith("@in:"):
        tie(c[0], c[3])
    _schedule()


def flush(*_):
    """Compile the queued nodes into their rigs (one compile per rig)."""
    _IDLE[0] = False
    sc = B.scene()
    by = {}
    for nm, p in list(PENDING.items()):
        if p["ri"] is not None:
            by.setdefault(p["ri"], {"nodes": [], "connect": [], "disconnect": []})["nodes"].append(p["node"])
    for c in list(PCONN):
        r = _rig_of(c[3]) if not c[3].startswith("@in:") else None
        if r is None:
            r = _rig_of(c[0])
        if r is None or (leaf(c[0]) in PENDING and PENDING[leaf(c[0])]["ri"] is None) \
                or (leaf(c[3]) in PENDING and PENDING[leaf(c[3])]["ri"] is None):
            continue
        by.setdefault(r, {"nodes": [], "connect": [], "disconnect": []})["connect"].append(c)
        PCONN.remove(c)
    for ri, d in list(PDISC):
        by.setdefault(ri, {"nodes": [], "connect": [], "disconnect": []})["disconnect"].append(d)
    PDISC[:] = []
    for ri in list(DIRTY):
        by.setdefault(ri, {"nodes": [], "connect": [], "disconnect": []})
    DIRTY.clear()
    painted = []
    for ri, names in list(WEIGHTS.items()):
        if ri not in by:
            inst = sc.rigs[ri]
            ok = True
            for nm in names:
                g = committed("%s:%s" % (inst.namespace, nm)) or committed(nm)
                ok = ok and g is not None and inst.rig.prog.set_weights(nm, g[1]["data"]["w0"]["array"])
            if ok:
                inst.rig.prog.edits = copy.deepcopy(inst.engine_edits())
                painted.append(ri)
            else:
                by[ri] = {"nodes": [], "connect": [], "disconnect": []}
    WEIGHTS.clear()
    if painted and not by:
        sc.invalidate(rigs=painted)
        B.changed(True)
        return
    if not by:
        return
    for ri, d in sorted(by.items()):
        for n in d["nodes"]:
            PENDING.pop(n["name"], None)
        sc.edit_graph(ri, nodes=d["nodes"], connect=d["connect"], disconnect=d["disconnect"])
    refresh_ui()


_REFRESH = [False]


def refresh_ui():
    """Nodes or models changed: the viewports, the outliner and the pickers show them, once, when the script ends."""
    sc, a = B.scene(), B._app()
    sc.invalidate()
    if a is None or _REFRESH[0]:
        return
    for k, v in enumerate(list(a.selection)):        # nothing selected that is gone
        if v[0] >= len(sc.rigs) or v[1] not in sc.rigs[v[0]].rig.nodes:
            a.selection = [x for x in a.selection if x != v]
    a._chan_cache = {}
    _REFRESH[0] = True

    def now():
        _REFRESH[0] = False
        try:
            a._after_load_light()                    # first: the selection may name nodes that are gone
            a.viewport.rebuild(sets=False)
            B.changed(True)
            a.viewport.update()
        except Exception as e:
            print("toolanim: refresh after node edits: %s" % e)
    from PySide6 import QtCore
    QtCore.QTimer.singleShot(0, now)


def need_eval(*names):
    """Something asks for evaluated results: compile what is queued first (the next edit is a new undo step)."""
    flush()


def touch(ri):
    """A compiled graph node changed: compile its rig again (once, at idle)."""
    if ri is not None:
        DIRTY.add(ri)
        _schedule()


# ----------------------------------------------------------------------------- transforms
class _N:
    def __init__(self, values, typ="transform"):
        self.values = values
        self.type = typ


def local(node):
    from ..core.nodes import local_matrix
    v = node.get("values") or {}
    return local_matrix(_N(v, "joint" if node["type"] == "joint" else "transform"))


def world(name):
    """World matrix (4x4 row vectors) of a tool node, a rig node or a rig mesh's transform."""
    nm = leaf(name)
    g = gnode(nm)
    if g is not None:
        ri, n, pend = g
        if n["type"] in ("clusterHandle", "softModHandle") or is_shape_name(nm, n) and n["name"] != nm:
            return world(n.get("parent") or n["name"]) if n.get("parent") else np.identity(4)
        if not pend and n["name"] in getattr(B.scene().rigs[ri].rig.prog.compiler, "nodes", {}) and not DIRTY:
            return mg.world_matrix(B.scene().rigs[ri], n["name"])
        L = local(n)
        par = n.get("parent")
        if par:
            return L @ world(par)
        pw = (n.get("values") or {}).get("parentWorld")
        return L @ (np.asarray(pw, float).reshape(4, 4) if pw is not None else np.identity(4))
    hit = B.find_node(nm)
    if hit is not None:
        return mg.world_matrix(B.scene().rigs[hit[0]], hit[1])
    m = rig_mesh(nm)
    if m is not None:
        for d in display(m[0]):
            if d.get("name") == m[1] and d.get("staticWorld") is not None:
                return np.asarray(d["staticWorld"], float).reshape(4, 4)
        return np.identity(4)
    raise RuntimeError("No object matches name: %s" % name)


def parent_world(n):
    par = n.get("parent")
    if par:
        return world(par)
    pw = (n.get("values") or {}).get("parentWorld")
    return np.asarray(pw, float).reshape(4, 4) if pw is not None else np.identity(4)


def _no_t(v):
    w = dict(v)
    w["translate"] = [0.0, 0.0, 0.0]
    return w


def set_local_from(n, D):
    """Set translate / rotate / scale of node n so its local matrix is D, keeping its pivots (Maya parent / xform)."""
    v = n["values"]
    ra = mu.euler_to_mat(v.get("rotateAxis", [0, 0, 0]), 0)[:3, :3]
    A = D[:3, :3]
    s = np.linalg.norm(A, axis=1)
    if np.linalg.det(A) < 0:
        s[0] = -s[0]
    R = (A / np.where(np.abs(s) < 1e-12, 1.0, s)[:, None])
    R = ra.T @ R                                        # A = S Ra R (row vectors, no shear)
    ro = int(v.get("rotateOrder", 0) or 0)
    v["rotate"] = [float(x) for x in mu.rot3_to_euler(R, ro)]
    v["scale"] = [float(x) for x in s]
    M0 = local({"type": n["type"], "values": _no_t(v)})
    v["translate"] = [float(x) for x in D[3, :3] - M0[3, :3]]


# ----------------------------------------------------------------------------- node builders
def make_transform(name, control=False, shape_points=None, parent=None, color=None):
    n = mg.transform_node(name, control=control, shape_points=shape_points, shape_name=name + "Shape" if control else None)
    if parent:
        n["parent"] = parent
        n["values"].pop("parentWorld", None)
    if control and color is not None:
        n["shapes"][0]["color"] = list(color)
    return n


def _sync_channels(n):
    """Channel Box rows of a tool control follow its values (they are the channels' rest values)."""
    v = n["values"]
    for row in n.get("channelBox") or ():
        plug, comp = row[7], row[8]
        cur = v.get(plug)
        if isinstance(cur, list) and comp is not None and comp >= 0:
            row[4] = float(cur[comp])
        elif cur is not None and not isinstance(cur, list):
            row[4] = float(cur)


def deformer_input(ri, mesh):
    """What feeds a rig mesh now (the last tool deformer on it, or the rig's own history): [src, plug, comp]."""
    for c in reversed(PCONN):
        if c[3] == mesh and c[4] == "inMesh":
            return c
    g = B.scene().rigs[ri].attr_edits.get("graph") or {}
    for c in reversed(g.get("connect") or []):
        if c[3] == mesh and c[4] == "inMesh":
            return c
    return None


def insert_deformer(ri, mesh, dfm):
    """Put deformer dfm last in the history of a rig mesh (Maya: deformers on a referenced mesh go after the skin)."""
    prev = deformer_input(ri, mesh)
    if prev is None:
        connect("@in:" + mesh, "out", -1, dfm, "input[0].inputGeometry", -1)
        PDISC.append((ri, [mesh, "inMesh"]))
    else:
        connect(prev[0], prev[1], prev[2], dfm, "input[0].inputGeometry", -1)
    connect(dfm, "outputGeometry[0]", -1, mesh, "inMesh", -1)
    if dfm in PENDING:
        PENDING[dfm]["ri"] = ri


def mesh_points_now(ri, idx):
    need_eval()
    inst = B.scene().rigs[ri]
    snap = B.scene().snapshot(B.scene().frame)
    pts = snap[ri]["mesh"][idx] if ri < len(snap) and snap[ri] else None
    if pts is None:
        return mg.mesh_points(inst, inst.rig.meshes[idx]["name"])
    return np.asarray(pts, float)


# ----------------------------------------------------------------------------- commands
def _flag(kw, *names, default=None):
    for n in names:
        if n in kw:
            return kw[n]
    return default


def _need(name):
    g = gnode(name)
    if g is None:
        raise RuntimeError("No object matches name: %s" % name)
    return g


def _edit_values(name):
    """The (ri, node) to change; a compiled node is marked so its rig compiles again (once, at idle)."""
    ri, n, pend = _need(name)
    if not pend:
        begin()
        touch(ri)
    return ri, n


def circle(*args, **kw):
    """circle -name -normal -radius -constructionHistory: a control curve (animatable, shown as a controller)."""
    nm = unique(_flag(kw, "name", "n", default="nurbsCircle1"))
    r = float(_flag(kw, "radius", "r", default=1.0))
    nrm = _flag(kw, "normal", "nr", default=(0.0, 0.0, 1.0))
    c = _flag(kw, "center", "c", default=(0.0, 0.0, 0.0))
    pts = (np.asarray(mg.circle_points(r, nrm)) + np.asarray(c, float)).tolist()
    add_node(make_transform(nm, control=True, shape_points=pts))
    return [nm] if _flag(kw, "constructionHistory", "ch", default=True) is False else [nm, "make" + nm]


def curve(*args, **kw):
    pts = [list(map(float, p)) for p in _flag(kw, "point", "p", default=[])]
    nm = unique(_flag(kw, "name", "n", default="curve1"))
    add_node(make_transform(nm, control=True, shape_points=pts))
    return nm


def group(*args, **kw):
    """group -em -name [-parent]: an empty group; with objects, they are parented under it."""
    nm = unique(_flag(kw, "name", "n", default="group1"))
    add_node(make_transform(nm))
    par = _flag(kw, "parent", "p")
    if par:
        parent(nm, par)
    objs = [a for a in args if a]
    if objs and not _flag(kw, "empty", "em", default=False):
        parent(*(list(objs) + [nm]))
    return nm


def spaceLocator(*args, **kw):
    nm = unique(_flag(kw, "name", "n", default="locator1"))
    n = make_transform(nm)
    n["shapes"] = [{"type": "locator", "node": nm + "Shape", "points": []}]
    add_node(n)
    return [nm]


def parent(*args, **kw):
    """parent child... newParent (-world): the child keeps its place in the world (unless -relative)."""
    names = []
    for a in args:
        names += list(a) if isinstance(a, (list, tuple)) else [a]
    to_world = _flag(kw, "world", "w", default=False)
    if not to_world:
        dst, kids = names[-1], names[:-1]
    else:
        dst, kids = None, names
    out = []
    for k in kids:
        ri, n = _edit_values(k)
        W = world(k)
        if dst is None:
            n.pop("parent", None)
            n["values"]["parentWorld"] = IDENT[:]
            P = np.identity(4)
        else:
            g = gnode(dst)
            n["parent"] = g[1]["name"] if g else leaf(dst).rpartition(":")[2]
            n["values"].pop("parentWorld", None)
            P = world(dst)
        if not _flag(kw, "relative", "r", default=False):
            set_local_from(n, W @ np.linalg.inv(P))
            _sync_channels(n)
        if dst is not None:
            tie(n["name"], dst)
        out.append(n["name"])
    _schedule()
    return out


def xform(*args, **kw):
    """Translate / rotate / scale / pivots of a tool node, in local or world space."""
    name = args[0] if args else None
    ws = _flag(kw, "worldSpace", "ws", default=False)
    if _flag(kw, "query", "q", default=False):
        W = world(name)
        g = _need(name)[1]
        if _flag(kw, "translation", "t") is not None:
            if ws:
                return [float(x) for x in W[3, :3]]
            return [float(x) for x in g["values"].get("translate", [0, 0, 0])]
        if _flag(kw, "matrix", "m") is not None:
            return [float(x) for x in (W if ws else local(g)).reshape(-1)]
        rp = _flag(kw, "rotatePivot", "rp") is not None or _flag(kw, "pivots", "piv") is not None
        if rp or _flag(kw, "scalePivot", "sp") is not None:
            p = np.asarray(g["values"].get("rotatePivot" if rp else "scalePivot", [0, 0, 0]), float)
            if ws:
                p = np.append(p, 1.0) @ W
                p = p[:3]
            return [float(x) for x in p] * (2 if _flag(kw, "pivots", "piv") is not None else 1)
        if _flag(kw, "rotation", "ro") is not None:
            return [math.degrees(x) for x in g["values"].get("rotate", [0, 0, 0])]
        if _flag(kw, "scale", "s") is not None:
            return [float(x) for x in g["values"].get("scale", [1, 1, 1])]
        raise RuntimeError("xform -query: flag not available in toolanim")
    ri, n = _edit_values(name)
    v = n["values"]
    t = _flag(kw, "translation", "t")
    if t is not None:
        t = [float(x) for x in t]
        if ws:
            PW = parent_world(n)
            cur = world(name)[3, :3]
            d = (np.asarray(t) - cur) if not _flag(kw, "relative", "r", default=False) else np.asarray(t)
            v["translate"] = [float(x) for x in np.asarray(v.get("translate", [0, 0, 0])) + d @ np.linalg.inv(PW[:3, :3])]
        elif _flag(kw, "relative", "r", default=False):
            v["translate"] = [float(a + b) for a, b in zip(v.get("translate", [0, 0, 0]), t)]
        else:
            v["translate"] = t
    ro = _flag(kw, "rotation", "ro")
    if ro is not None:
        v["rotate"] = [math.radians(float(x)) for x in ro]
    sc = _flag(kw, "scale", "s")
    if sc is not None:
        v["scale"] = [float(x) for x in sc]
    piv = _flag(kw, "pivots", "piv")
    for flag, plug in ((_flag(kw, "rotatePivot", "rp"), "rotatePivot"), (_flag(kw, "scalePivot", "sp"), "scalePivot")):
        p = piv if piv is not None else flag
        if p is None:
            continue
        p = np.append(np.asarray(p, float), 1.0)
        if ws:
            # the pivot moves, the object stays: Maya puts the compensation in rotatePivotTranslate
            W = world(name)
            Lp = p @ np.linalg.inv(W)
            old = np.asarray(v.get(plug, [0, 0, 0]), float)
            L0 = local(n)
            v[plug] = [float(x) for x in Lp[:3]]
            L1 = local(n)
            comp = L0[3, :3] - L1[3, :3]
            key = "rotatePivotTranslate" if plug == "rotatePivot" else "scalePivotTranslate"
            v[key] = [float(a + b) for a, b in zip(v.get(key, [0, 0, 0]), comp)]
            del old
        else:
            v[plug] = [float(x) for x in p[:3]]
    _sync_channels(n)
    _schedule()


def makeIdentity(*args, **kw):
    """Freeze: the shape takes the transform, translate / rotate go to 0 and scale to 1, the pivots keep their
    place (Maya makeIdentity -apply)."""
    for a in args:
        ri, n = _edit_values(a)
        v = n["values"]
        ft = _flag(kw, "translate", "t", default=True)
        fr = _flag(kw, "rotate", "r", default=True)
        fs = _flag(kw, "scale", "s", default=True)
        if not _flag(kw, "apply", "a", default=False):
            if ft: v["translate"] = [0.0] * 3
            if fr: v["rotate"] = [0.0] * 3
            if fs: v["scale"] = [1.0] * 3
            _sync_channels(n)
            continue
        L = local(n)
        rp = np.append(np.asarray(v.get("rotatePivot", [0, 0, 0]), float), 1.0) @ L
        sp = np.append(np.asarray(v.get("scalePivot", [0, 0, 0]), float), 1.0) @ L
        if ft: v["translate"] = [0.0] * 3
        if fr: v["rotate"] = [0.0] * 3; v["rotateAxis"] = [0.0] * 3
        if fs: v["scale"] = [1.0] * 3; v["shear"] = [0.0] * 3
        v["rotatePivotTranslate"] = [0.0] * 3; v["scalePivotTranslate"] = [0.0] * 3
        v["rotatePivot"] = [float(x) for x in rp[:3]]; v["scalePivot"] = [float(x) for x in sp[:3]]
        D = L @ np.linalg.inv(local(n))                  # what is baked into the shape and the children
        for sh in n.get("shapes") or ():
            P = np.asarray(sh["points"], float)
            if len(P):
                sh["points"] = (np.c_[P, np.ones(len(P))] @ D)[:, :3].tolist()
        for q in PENDING.values():
            if q["node"].get("parent") == n["name"]:
                set_local_from(q["node"], local(q["node"]) @ D)
        _sync_channels(n)
    _schedule()


def _deformer(kind, args, kw):
    """cluster / softMod on a referenced mesh, as Maya's command makes them: the deformer after the rig's
    history, a handle transform (or the -weightedNode control) with the handle shape under it."""
    geo = [a for a in args if a]
    if not geo:
        from . import cmds
        geo = [x for x in cmds.ls(selection=True)]
    target = rig_mesh(str(geo[0]).split(".")[0]) if geo else None
    if target is None:
        raise RuntimeError("%s: nothing to deform (a mesh of a referenced rig)" % kind)
    ri, mesh, mi = target
    nm = unique(_flag(kw, "name", "n", default=kind + "1"))
    some = any(".vtx[" in str(c) for c in geo)
    if kind == "cluster" and some and PENDING_WORK():
        # several clusters in a row on some vertices (sculpt tools): one compile for all of them; the points are
        # only used to place the handle's pivot
        pts = np.asarray(B.scene().snapshot(B.scene().frame)[ri]["mesh"][mi], float)
    else:
        pts = mesh_points_now(ri, mi)
    nv = len(pts)
    MW = world(mesh_xform_name(ri, mesh) or mesh) if mesh_xform_name(ri, mesh) else world(mesh)
    wn = _flag(kw, "weightedNode", "wn")
    members = sorted({i for c in geo if ".vtx[" in str(c) for i in comp_indices(c)})     # on some vertices only
    if kind == "cluster":
        n = mg.cluster_node(nm, np.ones(nv), geom_matrix=MW.reshape(-1).tolist())
        n["values"]["relative"] = 1.0 if _flag(kw, "relative", "rel", default=False) else 0.0
        mp = pts[members] if members else pts
        piv = 0.5 * (mp.min(0) + mp.max(0)) if members else pts.mean(0)
    else:
        c = _flag(kw, "falloffCenter", "fc")
        c = [float(x) for x in (c if c is not None else pts.mean(0))]
        n = mg.softmod_node(nm, np.ones(nv), c, float(_flag(kw, "falloffRadius", "fr", default=5.0)),
                            geom_matrix=MW.reshape(-1).tolist(), mode=float(_flag(kw, "falloffMode", "fom", default=0)))
        n["values"].pop("preMatrix", None)
        piv = np.asarray(c)
    if members and len(members) < nv:
        n["data"]["m0"] = {"array": members, "dtype": "i4", "shape": [len(members)]}
    add_node(n, ri)
    if wn:
        ctl = leaf((wn if isinstance(wn, (list, tuple)) else (wn,))[0])
        ctl = gnode(ctl)[1]["name"] if gnode(ctl) else ctl
        hname = unique(nm + "HandleShape")
    else:
        ctl = unique(nm + "Handle")
        h = make_transform(ctl)
        h["values"]["rotatePivot"] = [float(x) for x in piv]
        h["values"]["scalePivot"] = [float(x) for x in piv]
        add_node(h, ri)
        hname = ctl + "Shape"
    add_node(mg.handle_node(hname, ctl, kind), ri)
    for c in mg.handle_connections(hname, ctl, nm, kind):
        connect(*c)
    insert_deformer(ri, mesh, nm)
    return [nm, ctl]


def cluster(*args, **kw):
    return _deformer("cluster", args, kw)


def softMod(*args, **kw):
    return _deformer("softMod", args, kw)


def percent(*args, **kw):
    """percent deformer component... -value w: painted weights (queued, compiled once)."""
    dfm = args[0]
    ri, n, pend = _need(dfm)
    query = _flag(kw, "query", "q", default=False)
    if not pend and not query:
        begin()
        WEIGHTS.setdefault(ri, set()).add(n["name"])
        _schedule()
    w = n["data"].get("w0")
    if w is None:
        raise RuntimeError("%s has no weights" % dfm)
    v = _flag(kw, "value", "v")
    if query:
        return [float(w["array"][i]) for c in args[1:] for i in comp_indices(c)]
    painted = set(n["data"].get("set0") or ())          # Maya stores only the weights somebody set (the rest are 1)
    for c in args[1:]:
        for i in comp_indices(c):
            if i < len(w["array"]):
                w["array"][i] = float(v)
                painted.add(i)
    n["data"]["set0"] = sorted(painted)


def comp_indices(comp):
    """Vertex indices of 'mesh.vtx[3]' / 'mesh.vtx[3:7]' / 'mesh.vtx[*]'."""
    c = str(comp)
    if ".vtx[" not in c:
        return []
    body = c.split(".vtx[", 1)[1].split("]")[0]
    if body in ("*", ":"):
        m = rig_mesh(c.split(".")[0])
        return list(range(B.scene().rigs[m[0]].rig.meshes[m[2]]["n"])) if m else []
    if ":" in body:
        a, b = body.split(":")[:2]
        return list(range(int(a), int(b) + 1))
    return [int(body)]


def pointConstraint(*args, **kw):
    """pointConstraint target... object (-maintainOffset): as Maya builds it, the object under a tool node."""
    tgts, obj = list(args[:-1]), args[-1]
    mo = _flag(kw, "maintainOffset", "mo", default=False)
    ri, n = _edit_values(obj)
    if n is None:
        raise RuntimeError("pointConstraint: %s is not a tool node" % obj)
    nm = unique(_flag(kw, "name", "n", default=n["name"] + "_pointConstraint1"))
    W0 = world(obj)
    ct, pivs = [], []
    for t in tgts:
        tg = gnode(t)
        if tg is not None:
            rp = np.asarray(tg[1]["values"].get("rotatePivot", [0, 0, 0]), float)
            tname = tg[1]["name"]
            TW = world(t)
        else:
            m = rig_mesh(t)
            hit = B.find_node(leaf(t))
            if m is not None and hit is None:
                tname = mesh_xform_name(m[0], m[1]) or m[1]
                rp = _mesh_pivot(m[0], m[1])
                TW = world(t)
            elif hit is not None:
                tname = hit[1]
                rp = np.asarray((getattr(B.scene().rigs[hit[0]].rig.nodes[hit[1]], "values", {}) or {}).get("rotatePivot", [0, 0, 0]), float)
                TW = world(t)
            else:
                raise RuntimeError("No object matches name: %s" % t)
        ct.append((tname, TW))
        pivs.append(rp)
    P = np.array([(np.append(p, 1.0) @ W)[:3] for p, (_, W) in zip(pivs, ct)])
    cen = P.mean(0)
    rpo = np.asarray(n["values"].get("rotatePivot", [0, 0, 0]), float)
    off = [float(x) for x in ((np.append(rpo, 1.0) @ W0)[:3] - cen)] if mo else [0.0, 0.0, 0.0]
    vals = {"offset": off, "constraintParentInverseMatrix": np.linalg.inv(parent_world(n)).reshape(-1).tolist(),
            "constraintRotatePivot": [float(x) for x in rpo], "constraintRotateTranslate": [0.0] * 3,
            "constraintOffsetPolarity": 1.0, "lockOutput": 0.0, "restTranslate": [0.0] * 3, "enableRestPosition": 1.0}
    data = {"targets": []}
    cn = {"name": nm, "type": "pointConstraint", "values": vals, "data": data,
          "mayaCmd": {"cmd": "pointConstraint", "targets": [t for t, _ in ct], "object": n["name"], "maintainOffset": bool(mo)}}
    add_node(cn, ri)
    for i, ((tname, TW), rp) in enumerate(zip(ct, pivs)):
        vals["target[%d].targetWeight" % i] = 1.0
        data["targets"].append({"index": i, "pivot": [float(x) for x in rp]})
        connect(tname, "worldMatrix", -1, nm, "target[%d].tw" % i, -1, TW.reshape(-1).tolist())
    for i in range(3):
        connect(nm, "constraintTranslate", i, n["name"], "translate", i)
    connect(n["name"], "parentInverseMatrix[0]", -1, nm, "constraintParentInverseMatrix", -1)
    if ri is not None:
        _assign(nm, ri)
    return [nm]


def _mesh_pivot(ri, mesh):
    """Rotate pivot of a rig mesh's transform: from the rig file if it is a rig node, else the origin."""
    x = mesh_xform_name(ri, mesh)
    nd = B.scene().rigs[ri].rig.prog.compiler.nodes.get(x) if x else None
    return np.asarray((nd or {}).get("values", {}).get("rotatePivot", [0.0, 0.0, 0.0]), float)


def connectAttr(src, dst, **kw):
    """connectAttr between tool nodes / rig controls (translate, rotate, scale channels and plain plugs)."""
    sn, sp = str(src).split(".", 1)
    dn, dp = str(dst).split(".", 1)
    a = _plug(sn, sp)
    b = _plug(dn, dp)
    if a is None or b is None:
        raise RuntimeError("connectAttr: %s -> %s is not available in toolanim" % (src, dst))
    for x, y in zip(a, b):
        connect(x[0], x[1], x[2], y[0], y[1], y[2])
        g = gnode(y[0])
        if g is not None:                              # a driven channel is not animatable any more
            for row in g[1].get("channelBox") or ():
                if row[7] == y[1] and row[8] == y[2]:
                    row[2] = "connected"
                    g[1].get("attrs", {}).pop(row[0], None)
    _schedule()


def _plug(node, attr):
    """[(node, plug, comp)] of a plug name (compounds give their three children)."""
    attr = TRANSFORM_PLUGS.get(attr, attr)
    nm = leaf(node)
    g = gnode(nm)
    name = g[1]["name"] if g is not None else (B.find_node(nm) or (None, None))[1]
    if name is None and rig_mesh(nm) is not None:            # an attribute added on a rig mesh
        from . import graphwrap as W
        m = rig_mesh(nm)
        name = W.mesh_name(m[0], m[2]).rpartition(":")[2]
    if name is None:
        return None
    base = attr.split(".")[-1]
    if base in ("translate", "rotate", "scale"):
        return [(name, base, i) for i in range(3)]
    if base[:-1] in ("translate", "rotate", "scale") and base[-1] in "XYZ":
        return [(name, base[:-1], _COMP[base[-1]])]
    return [(name, attr, -1)]


def disconnectAttr(src, dst, **kw):
    dn, dp = str(dst).split(".", 1)
    b = _plug(dn, dp)
    nm = leaf(dn)
    for y in b or ():
        PCONN[:] = [c for c in PCONN if not (c[3] == y[0] and c[4] == y[1] and c[5] == y[2])]
        for inst in B.scene().rigs:
            g = inst.attr_edits.get("graph")
            if g:
                keep = [c for c in g["connect"] if not (c[3] == y[0] and c[4] == y[1] and c[5] == y[2])]
                if len(keep) != len(g["connect"]):
                    g["connect"][:] = keep
    g = gnode(nm)
    if g is not None and not g[2]:
        touch(g[0])
    _schedule()


def isConnected(src, dst, **kw):
    dn, dp = str(dst).split(".", 1)
    a, b = _plug(*str(src).split(".", 1)), _plug(dn, dp)
    if not a or not b:
        return False
    cs = list(PCONN)
    for inst in B.scene().rigs:
        cs += (inst.attr_edits.get("graph") or {}).get("connect") or []
    have = {(c[0], c[1], c[2], c[3], c[4], c[5]) for c in cs}
    return all((x[0], x[1], x[2], y[0], y[1], y[2]) in have for x, y in zip(a, b))


def delete(*names):
    """Delete tool nodes and their connections; the rig's own nodes stay (they are referenced)."""
    begin()
    gone = {}
    for nm in names:
        g = gnode(nm)
        if g is None:
            raise RuntimeError("%s: cannot delete (only nodes made in the shot)" % nm)
        gone.setdefault(g[0], set()).add(g[1]["name"])
    for ri, ns in gone.items():
        # children and handle shapes go with their parent
        more = True
        while more:
            more = False
            for q in [p["node"] for p in PENDING.values()] + ((B.scene().rigs[ri].attr_edits.get("graph") or {}).get("nodes") or [] if ri is not None else []):
                if q.get("parent") in ns and q["name"] not in ns:
                    ns.add(q["name"])
                    more = True
        for n in list(ns):
            PENDING.pop(n, None)
        PCONN[:] = [c for c in PCONN if leaf(c[0]) not in ns and leaf(c[3]) not in ns]
        if ri is not None:
            B.scene().edit_graph(ri, remove=list(ns), reload=False)
            touch(ri)
    _schedule()
