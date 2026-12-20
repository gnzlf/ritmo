"""maya.cmds on meshes, for the sculpt-polish tools: the rigs' meshes as Maya objects ("hero:body", its shape),
editable copies of them (duplicate: a polygon model at the deformed pose), attributes added on a referenced mesh
(addAttr: kept as reference edits, animatable), what is connected to them, materials (shadingNode / sets)."""
import copy
import fnmatch

import numpy as np

from . import bridge as B
from . import graphcmds as G
from . import graphwrap as GW
from .graphcmds import _flag

GEOSEL = []                  # selected meshes when there is no window: [(rig, mesh index)]
SG = {}                      # shading groups made by scripts: name -> material
_HIDDEN = {}                 # (namespace, mesh) -> visible before a script hid it
_flat = GW._flat


# ---------------------------------------------------------------------- names
def model_of(name):
    """The polygon model of a Maya name (transform or shape), or None."""
    nm = G.leaf(str(name).split(".")[0])
    ns, _, n = nm.rpartition(":")
    if ns and ns != "models":
        return None
    sc = B.scene()
    return sc.model(n) or (sc.model(n[:-5]) if n.endswith("Shape") else None)


def _xf(ri, mi):
    return GW.mesh_name(ri, mi).rpartition(":")[2]


def shape_name(ri, mi):
    inst = B.scene().rigs[ri]
    return "%s:%s" % (inst.namespace, inst.rig.meshes[mi]["name"])


def mesh_of(name):
    """(rig, mesh name, mesh index, is it the shape's name) of a rig mesh, or None."""
    nm = G.leaf(str(name).split(".")[0])
    if G.gnode(nm) is not None or model_of(nm) is not None:
        return None
    m = G.rig_mesh(nm)
    if m is None:
        return None
    short = nm.rpartition(":")[2]
    if short != m[1] and short != _xf(m[0], m[2]) and B.find_node(nm) is not None:
        return None                                   # a control whose name happens to start like a mesh
    return m + (short == m[1],)


# ---------------------------------------------------------------------- attributes added on rig nodes
def _attrs(ri, node, create=False):
    e = B.scene().rigs[ri].attr_edits
    g = e.get("graph")
    if create:
        if g is None:
            g = e["graph"] = {"nodes": [], "connect": [], "disconnect": []}
        return g.setdefault("attrs", {}).setdefault(node, {})
    return ((g or {}).get("attrs") or {}).get(node) or {}


def target_node(name):
    """(rig, node name) of a referenced object that can take attributes: a rig mesh's transform or a rig node."""
    m = mesh_of(name)
    if m is not None:
        return m[0], _xf(m[0], m[2])
    nm = G.leaf(str(name).split(".")[0])
    if G.gnode(nm) is not None or model_of(nm) is not None:
        return None
    hit = B.find_node(nm)
    if hit is not None and hasattr(B.scene().rigs[hit[0]].rig, "prog"):
        return hit
    return None


def added(plug):
    """(rig, node, attr, meta) of an attribute added on a rig node, or None."""
    node, _, attr = str(plug).partition(".")
    t = target_node(node) if attr else None
    m = _attrs(*t).get(attr) if t else None
    return (t[0], t[1], attr, m) if m is not None else None


def _live(a):
    return not G.PENDING_WORK() and "%s.%s" % (a[1], a[2]) in B.scene().rigs[a[0]].rig.channels


def all_connections():
    """[(source node, plug, comp, destination node, plug, comp, rig)] of the nodes made by tools."""
    out = []
    for ri, inst in enumerate(B.scene().rigs):
        for c in (inst.attr_edits.get("graph") or {}).get("connect") or ():
            out.append(tuple(c[:6]) + (ri,))
    for c in G.PCONN:
        out.append(tuple(c[:6]) + (G._rig_of(c[3]),))
    return out


def maya_node(ri, n):
    if n.startswith("@in:"):
        return None
    if ri is None or n in G.all_names():
        return n
    return "%s:%s" % (B.scene().rigs[ri].namespace, n)


def maya_plug(n, p, c):
    if p in ("translate", "rotate", "scale") and c >= 0:
        p += "XYZ"[c]
    return "%s.%s" % (n, p)


def _wplug(attr):
    """wl[0].w[3] -> weightList[0].weights[3]; ihi, io... -> long names."""
    if attr.startswith("wl["):
        attr = attr.replace("wl[", "weightList[", 1).replace("].w", "].weights", 1)
    return {"ihi": "isHistoricallyInteresting", "io": "intermediateObject", "en": "envelope",
            "nds": "nodeState"}.get(attr, attr)


def model_indices(comp):
    """Vertex indices of 'model.vtx[...]'."""
    body = str(comp).split(".vtx[", 1)[1].split("]")[0]
    if body in ("*", ":"):
        return list(range(len(model_of(comp)["mesh"]["points"])))
    a, _, b = body.partition(":")
    return list(range(int(a), int(b or a) + 1))


def model_world_points(m):
    sc = B.scene()
    mr = sc.model_rig()
    M = sc.snapshot(sc.frame)[sc.rigs.index(mr)]["ctrl"].get(m["name"])
    P = np.asarray(m["mesh"]["points"], float).reshape(-1, 3)
    return P if M is None else (np.c_[P, np.ones(len(P))] @ np.asarray(M, float))[:, :3]


def models_changed():
    G.refresh_ui()


def install(C):
    W = {}
    old = dict(C.__dict__)

    def cmd(fn):
        W[fn.__name__] = fn
        return fn

    def _long(n, long):
        return "|" + n if long and not n.startswith("|") else n

    # ------------------------------------------------------------------ existence, types, lists
    @cmd
    def objExists(name, **kw):
        from ..core import materials
        nm = str(name)
        node, _, attr = nm.partition(".")
        if attr and not GW._is_comp(nm):
            m = model_of(node)
            if m is not None:
                return attr in (m.get("userAttrs") or {}) or B.find_plug("models:%s.%s" % (m["name"], attr)) is not None
            if added(nm) is not None:
                return True
            if G.gnode(node) is None and mesh_of(node) is not None:
                if G.DIRTY:                          # an attribute just deleted is still in the compiled rig
                    G.need_eval()
                return B.find_plug(nm) is not None
            return old["objExists"](name, **kw)
        return model_of(nm) is not None or nm in SG or _shade(nm) is not None \
            or old["objExists"](name, **kw)

    @cmd
    def nodeType(name, **kw):
        from ..core import materials
        m = model_of(name)
        if m is not None:
            if G.leaf(name).rpartition(":")[2] == m["name"]:
                return "transform"
            nb = m.get("nurbs")
            return "mesh" if not nb else "nurbsCurve" if nb["type"] == "curve" else "nurbsSurface"
        r = mesh_of(name)
        if r is not None:
            return "mesh" if r[3] else "transform"
        if _shade(str(name)):
            return _shade(str(name)).node_type(B.scene(), str(name))
        if str(name) in SG:
            return "shadingEngine"
        return old["nodeType"](name, **kw)

    def _shade(node):
        """The shading networks' module when the name is a shading node of the scene."""
        from ..core import shadenet
        s = B.scene()
        return shadenet if s is not None and shadenet.exists(s, node) and model_of(node) is None else None

    def _geosel():
        a = B._app()
        if a is None:
            return list(GEOSEL)
        return list(getattr(a, "geo_selection", []) or []) if getattr(a, "_last_sel_kind", "") == "geo" else []

    def _bare_model(x, long):
        nm = G.leaf(x)
        return _long(nm[7:], long) if nm.startswith("models:") else x

    @cmd
    def ls(*args, **kw):
        long = bool(_flag(kw, "long", "l"))
        typ = set(_flat([_flag(kw, "type", "typ")]))
        sc = B.scene()
        if _flag(kw, "selection", "sl"):
            if not GW.COMPONENTS:
                geo = [GW.mesh_name(*x) for x in _geosel() if x[0] < len(sc.rigs)]
                if geo:
                    return [_long(x, long) for x in geo if not typ or typ & {"transform", "dagNode"}]
            return [_bare_model(x, long) for x in old["ls"](*args, **kw)]
        names = [str(a) for a in _flat(args)]
        if typ == {"mesh"}:
            out = [shape_name(ri, i) for ri, r in enumerate(sc.rigs) if hasattr(r.rig, "prog")
                   for i in range(len(r.rig.meshes))]
            out += [m["name"] + "Shape" for m in sc.models if not m.get("nurbs")]
            if names:
                out = [o for o in out if any(fnmatch.fnmatchcase(o, G.leaf(n)) for n in names)]
            return [_long(o, long) for o in out]
        out = []
        comps = [n for n in names if GW._is_comp(n) and (model_of(n) or mesh_of(n))]
        for n in comps:
            if _flag(kw, "flatten", "fl") and ".vtx[" in n:
                k = model_indices(n) if model_of(n) else G.comp_indices(n)
                out += ["%s.vtx[%d]" % (n.split(".")[0], i) for i in k]
            else:
                out.append(n)
        names = [n for n in names if n not in comps]
        if comps and not names:
            return out
        if not typ or typ & {"transform", "dagNode"}:
            for n in names:
                out += [_long(m["name"], long) for m in sc.models if fnmatch.fnmatchcase(m["name"], G.leaf(n))]
        for o in old["ls"](*names, **kw):
            o = _bare_model(o, long)
            if o not in out and _long(o, True) not in out:
                out.append(o)
        return out

    @cmd
    def listRelatives(*args, **kw):
        full = bool(_flag(kw, "fullPath", "f"))
        typ = set(_flat([_flag(kw, "type", "typ")]))
        out, rest = [], []
        for a in _flat(args) or ls(selection=True):
            m = model_of(a)
            r = None if m is not None else mesh_of(a)
            if m is None and r is None:
                rest.append(a)
                continue
            t = m["name"] if m is not None else GW.mesh_name(r[0], r[2])
            s = t + "Shape" if m is not None else shape_name(r[0], r[2])
            is_shape = G.leaf(a).rpartition(":")[2] != m["name"] if m is not None else r[3]
            if _flag(kw, "parent", "p"):
                if is_shape:
                    out.append(_long(t, full))
            elif not is_shape and (not typ or nodeType(s) in typ):
                out.append(_long(s, full))
        if rest:
            out += old["listRelatives"](*rest, **kw) or []
        return out or None

    # ------------------------------------------------------------------ selection
    @cmd
    def select(*args, **kw):
        items = [str(x) for x in _flat(args)]
        a = B._app()
        if any(GW._is_comp(x) for x in items) or _flag(kw, "clear", "cl"):
            GEOSEL[:] = []
            if a is not None and _flag(kw, "clear", "cl"):
                a.geo_selection = []
            return old["select"](*items, **kw)
        geo, rest = [], []
        for x in items:
            m = model_of(x)
            r = None if m is not None else mesh_of(x)
            if r is not None:
                geo.append((r[0], r[2]))
            else:
                rest.append("models:" + m["name"] if m is not None else x)
        GEOSEL[:] = geo
        if a is not None:
            a.geo_selection = []
        if rest or not geo:
            old["select"](*rest, **kw)
        if geo:
            G.need_eval()
            GW.COMPONENTS[:] = []
            if a is not None:
                if getattr(a, "rig_vtx", False):
                    a.set_model_mode("object")
                a.select_geometry(geo)
                a._last_sel_kind = "geo"

    # ------------------------------------------------------------------ attributes
    @cmd
    def addAttr(*args, **kw):
        objs = [str(x) for x in _flat(args)] or ls(selection=True)
        q = _flag(kw, "query", "q")
        if q or _flag(kw, "edit", "e"):
            a = added(objs[0])
            if a is None:
                p = B.find_plug(objs[0])
                if q and p is not None:
                    ch = B.scene().rigs[p[0]].rig.channels[p[1]]
                    return ch.minv if "min" in kw or "minValue" in kw else ch.maxv if "max" in kw or "maxValue" in kw else None
                raise RuntimeError("addAttr: no attribute %s" % objs[0])
            for k, flags in (("min", ("min", "minValue")), ("max", ("max", "maxValue")), ("nice", ("nn", "niceName")),
                             ("default", ("dv", "defaultValue"))):
                if any(f in kw for f in flags):
                    if q:
                        return a[3].get(k)
                    G.begin()
                    a[3][k] = _flag(kw, *flags)
                    G.touch(a[0])
            return None
        ln = _flag(kw, "longName", "ln", default=_flag(kw, "shortName", "sn"))
        dt = _flag(kw, "dataType", "dt")
        rest = []
        for o in objs:
            md = model_of(o)
            if md is not None:
                md.setdefault("userAttrs", {})[ln] = "" if dt == "string" else _flag(kw, "defaultValue", "dv", default=0.0)
                continue
            t = target_node(o)
            if t is None:
                rest.append(o)
                continue
            if dt:
                raise RuntimeError("addAttr: string attributes go on nodes made in the shot, not on %s" % o)
            if ln in _attrs(*t) or "%s.%s" % (t[1], ln) in B.scene().rigs[t[0]].rig.channels:
                raise RuntimeError("addAttr: %s.%s already exists" % (o, ln))
            G.begin()
            dv = float(_flag(kw, "defaultValue", "dv", default=0.0))
            _attrs(*t, create=True)[ln] = {
                "type": _flag(kw, "attributeType", "at", default="double"), "nice": _flag(kw, "niceName", "nn", default=ln),
                "default": dv, "value": dv, "keyable": bool(_flag(kw, "keyable", "k", default=False)),
                "min": _flag(kw, "minValue", "min"), "max": _flag(kw, "maxValue", "max")}
            G.touch(t[0])
        if rest:
            return old["addAttr"](*rest, **kw)

    @cmd
    def deleteAttr(*args, **kw):
        at = _flag(kw, "attribute", "at")
        for o in _flat(args):
            plug = "%s.%s" % (o, at) if at else str(o)
            attr = plug.split(".", 1)[1]
            md = model_of(plug)
            if md is not None:
                (md.get("userAttrs") or {}).pop(attr, None)
                continue
            g = G.gnode(plug.split(".")[0])
            if g is not None:
                (g[1].get("userAttrs") or {}).pop(attr, None)
                continue
            if added(plug) is None:
                raise RuntimeError("deleteAttr: %s cannot be deleted (only attributes added in the shot)" % plug)
            G.need_eval()                         # what was queued before is its own step
            G.begin()
            ri, node, attr, _m = added(plug)
            inst = B.scene().rigs[ri]
            ge = inst.attr_edits["graph"]
            ge["attrs"][node].pop(attr, None)
            if not ge["attrs"][node]:
                ge["attrs"].pop(node)
            ge["connect"] = [c for c in ge["connect"] if not (c[0] == node and c[1] == attr or c[3] == node and c[4] == attr)]
            cid = "%s.%s" % (node, attr)
            for lc in inst.layer_curves:
                lc.pop(cid, None)
            inst.static.pop(cid, None)
            G.touch(ri)

    @cmd
    def attributeName(plug, **kw):
        a = added(plug)
        attr = str(plug).split(".", 1)[-1]
        full = B.SHORT.get(attr, attr)
        if _flag(kw, "long", "l"):
            return full
        if _flag(kw, "short", "s"):
            return B.LONG2SHORT.get(attr, attr)
        return (a[3].get("nice") or attr) if a else B.NICE.get(full, attr[:1].upper() + attr[1:])

    @cmd
    def listAttr(*args, **kw):
        out = []
        keyable = _flag(kw, "keyable", "k")
        for a in _flat(args) or ls(selection=True):
            md = model_of(a)
            t = None if md is not None else target_node(a)
            if t is not None and (_attrs(*t) or mesh_of(a) is not None):
                cur = [] if mesh_of(a) is not None else (old["listAttr"](a, **kw) or [])
                out += cur + [x for x, m in _attrs(*t).items() if x not in cur and (m.get("keyable", True) or not keyable)]
                continue
            out += old["listAttr"]("models:" + md["name"] if md is not None else a, **kw) or []
            if md is not None and not keyable:
                out += list(md.get("userAttrs") or {})
        return out or None

    @cmd
    def attributeQuery(attr, node=None, **kw):
        nd = node or _flag(kw, "node", "n")
        a = added("%s.%s" % (nd, attr)) if nd else None
        if _flag(kw, "exists", "ex") and nd and (a is not None or model_of(nd) is not None or mesh_of(nd) is not None):
            return objExists("%s.%s" % (nd, attr))
        if a is None:
            return old["attributeQuery"](attr, node=nd, **{k: v for k, v in kw.items() if k not in ("node", "n")})
        m = a[3]
        if _flag(kw, "minExists", "mne"):
            return m.get("min") is not None
        if _flag(kw, "maxExists", "mxe"):
            return m.get("max") is not None
        if _flag(kw, "minimum", "min"):
            return [m.get("min")]
        if _flag(kw, "maximum", "max"):
            return [m.get("max")]
        if _flag(kw, "keyable", "k"):
            return bool(m.get("keyable", True))
        if _flag(kw, "niceName", "nn"):
            return m.get("nice") or attr
        if _flag(kw, "listDefault", "ld"):
            return [m.get("default", 0.0)]
        raise RuntimeError("attributeQuery: not available on %s.%s" % (nd, attr))

    def _driver(ri, node, attr):
        """Source plug (Maya name) feeding an attribute, when a tool connected it."""
        for c in all_connections():
            if c[3] == node and c[4] == attr and c[6] == ri and c[2] < 0 and not c[0].startswith("@in:"):
                return maya_plug(maya_node(ri, c[0]), c[1], c[2])
        return None

    @cmd
    def getAttr(plug, **kw):
        node, _, attr = str(plug).partition(".")
        if not kw and _shade(node):
            v = _shade(node).value(B.scene(), node, attr)
            if v is not None:
                return [tuple(v)] if isinstance(v, (list, tuple)) else v      # Maya: compounds are [(x, y, z)]
        attr = _wplug(attr)
        md = model_of(node)
        if md is not None:
            if attr in (md.get("userAttrs") or {}):
                return md["userAttrs"][attr]
            if attr == "intermediateObject":
                return False
            if attr in ("visibility", "v"):
                return not md.get("hidden", False)
            return old["getAttr"]("models:%s.%s" % (md["name"], attr), **kw)
        a = added(plug)
        if a is not None:
            if _flag(kw, "keyable", "k"):
                return bool(a[3].get("keyable", True))
            if _flag(kw, "lock", "l"):
                return B.scene().rigs[a[0]].is_locked("%s.%s" % (a[1], a[2]))
            if _flag(kw, "type", "typ"):
                return a[3].get("type", "double")
            d = _driver(a[0], a[1], a[2])
            if d is not None:
                return getAttr(d, **kw)
            return old["getAttr"](plug, **kw) if _live(a) else a[3].get("value", 0.0)
        r = mesh_of(node)
        if r is not None:
            if attr == "intermediateObject":
                return False
            if attr in ("visibility", "v"):
                return bool(B.scene().rigs[r[0]].rig.meshes[r[2]].get("visible", True))
        p = B.find_plug(plug)
        if p is not None and _flag(kw, "lock", "l"):
            return B.scene().rigs[p[0]].is_locked(p[1])
        if p is not None and _flag(kw, "keyable", "k"):
            return B.scene().rigs[p[0]].is_keyable(p[1])
        g = G.gnode(node)
        if g is not None:
            n = g[1]
            if attr == "weightList[0].weights" and _flag(kw, "multiIndices", "mi"):
                w = n["data"]["w0"]["array"]
                m0 = n["data"].get("m0")
                if "set0" in n["data"]:                  # weights a script set here; the others are Maya's default
                    return list(n["data"]["set0"])
                return [int(i) for i in (m0["array"] if m0 else range(len(w))) if w[int(i)] != 1.0]
            if attr in ("nodeState", "intermediateObject", "isHistoricallyInteresting"):
                return int(n["values"].get(attr, 0))
            d = _driver(g[0], n["name"], attr)
            if d is not None:
                return getAttr(d, **kw)
        return old["getAttr"]("%s.%s" % (node, attr), **kw)

    def _mesh_visible(r, on):
        inst = B.scene().rigs[r[0]]
        m, key = inst.rig.meshes[r[2]], (inst.namespace, r[1])
        if on:
            m["visible"] = _HIDDEN.pop(key, m.get("visible", True))
        elif m.get("visible", True) is not False:
            _HIDDEN.setdefault(key, m.get("visible", True))
            m["visible"] = False
        a = B._app()
        if a is not None:
            a.viewport._vis_base_key = a.viewport._vis_key = None
            a.viewport.update()

    @cmd
    def setAttr(plug, *values, **kw):
        from ..core import materials
        node, _, attr = str(plug).partition(".")
        attr = _wplug(attr)
        vals = _flat(values)
        md = model_of(node)
        if md is not None:
            if attr in (md.get("userAttrs") or {}):
                md["userAttrs"][attr] = vals[0]
                return
            if attr in ("visibility", "v", "intermediateObject"):
                return
            return old["setAttr"]("models:%s.%s" % (md["name"], attr), *values, **kw)
        a = added(plug)
        if a is not None:
            inst, cid = B.scene().rigs[a[0]], "%s.%s" % (a[1], a[2])
            if "lock" in kw or "l" in kw:
                inst.set_edit("lock", [cid], bool(_flag(kw, "lock", "l")))
            if "keyable" in kw or "k" in kw:
                a[3]["keyable"] = bool(_flag(kw, "keyable", "k"))
            if not vals:
                return
            if inst.is_locked(cid):
                raise RuntimeError("setAttr: The attribute '%s' is locked." % plug)
            v = float(vals[0])
            if a[3].get("min") is not None:
                v = max(v, float(a[3]["min"]))
            if a[3].get("max") is not None:
                v = min(v, float(a[3]["max"]))
            if _live(a):
                return old["setAttr"](plug, v)
            G.begin()
            a[3]["value"] = v
            return G.touch(a[0])
        r = mesh_of(node)
        if r is not None and attr in ("visibility", "v"):
            return _mesh_visible(r, not vals or bool(vals[0]))
        g = G.gnode(node)
        if g is not None and attr in ("nodeState", "intermediateObject", "isHistoricallyInteresting"):
            if vals and (attr != "isHistoricallyInteresting" or g[2]):
                if not g[2]:
                    G.begin()
                g[1]["values"][attr] = float(vals[0])
                if not g[2]:
                    G.touch(g[0])
            return
        if g is not None and attr.startswith("weightList[0].weights[") and vals:
            return G.percent(node, "x.vtx[%s]" % attr.split("[")[-1][:-1], value=float(vals[0]))
        if g is None and vals and _shade(node):
            v = [float(x) for x in vals] if len(vals) > 1 else vals[0] if isinstance(vals[0], str) else float(vals[0])
            return _shade(node).set_value(B.scene(), node, attr, v)
        return old["setAttr"]("%s.%s" % (node, attr), *values, **kw)

    # ------------------------------------------------------------------ connections
    @cmd
    def listConnections(*args, **kw):
        s, d = _flag(kw, "source", "s"), _flag(kw, "destination", "d")
        src = True if s is None else bool(s)
        dst = True if d is None else bool(d)
        plugs, typ = _flag(kw, "plugs", "p"), set(_flat([_flag(kw, "type", "t")]))
        out = []
        for x in _flat(args):
            node, _, attr = str(x).partition(".")
            attr = _wplug(G.TRANSFORM_PLUGS.get(attr, attr))
            g = G.gnode(node)
            me = (g[0], g[1]["name"]) if g is not None else target_node(node)
            if me is not None:
                base, comp = attr, None
                if attr[:-1] in ("translate", "rotate", "scale") and attr[-1:] in "XYZ":
                    base, comp = attr[:-1], "XYZ".index(attr[-1])
                for c in all_connections():
                    if c[6] != me[0]:
                        continue
                    for h, o, want in ((3, 0, src), (0, 3, dst)):
                        if not want or c[h] != me[1]:
                            continue
                        if attr and not (c[h + 1] == base and (comp is None or c[h + 2] == comp)):
                            continue
                        n = maya_node(c[6], c[o])
                        if n is None or typ and nodeType(n) not in typ:
                            continue
                        v = maya_plug(n, c[o + 1], c[o + 2]) if plugs else n
                        if v not in out:
                            out.append(v)
            if model_of(node) is None and (g is None or B.find_node(node) is not None) and B.find_plug(x) is not None or not attr:
                for v in old["listConnections"](x, **kw) or []:
                    if v not in out:
                        out.append(v)
        return out or None

    @cmd
    def connectAttr(src, dst, **kw):
        dn, _, dp = str(dst).partition(".")
        if dn in SG and dp in ("surfaceShader", "ss"):
            SG[dn] = str(src).split(".")[0]
            return
        if _shade(dn):
            sn_, _, sp = str(src).partition(".")
            if not _shade(dn).connect(B.scene(), sn_, sp, dn, dp):
                raise RuntimeError("connectAttr: could not connect %s to %s" % (src, dst))
            return
        a = added(dst)
        if a is not None and _driver(a[0], a[1], a[2]) is not None and not _flag(kw, "force", "f"):
            raise RuntimeError("connectAttr: %s already has an incoming connection" % dst)
        if a is not None:
            G.begin()
        r = old["connectAttr"](src, dst, **kw)
        if a is not None:
            G.touch(a[0])
        return r

    @cmd
    def disconnectAttr(src, dst, **kw):
        dn, _, dp = str(dst).partition(".")
        if _shade(dn):
            return _shade(dn).disconnect(B.scene(), dn, dp)
        a = added(dst)
        if a is not None:
            G.begin()
        r = old["disconnectAttr"](src, dst, **kw)
        if a is not None:
            G.touch(a[0])
        return r

    # ------------------------------------------------------------------ meshes
    memo = {}

    def _pts(name):
        """World points of a mesh, kept while a script reads it vertex by vertex."""
        sc = B.scene()
        m = model_of(name)
        r = None if m is not None else G.rig_mesh(str(name))
        if m is None and r is None:
            raise RuntimeError("No object matches name: %s" % name)
        G.need_eval()
        snap = sc.snapshot(sc.frame)
        kind = "m" if m is not None else "r"
        # the snapshot itself is remembered, so its id cannot be reused by another one
        key = (id(snap),) + ((m["name"], m.get("rev"), id(m["mesh"])) if m is not None else (r[0], r[2]))
        if memo.get(kind, (None,))[0] != key:
            P = model_world_points(m) if m is not None else G.mesh_points_now(r[0], r[2])
            memo[kind] = (key, P.tolist(), snap)
        return memo[kind][1]

    @cmd
    def pointPosition(comp, **kw):
        i = (model_indices(comp) if model_of(comp) is not None else G.comp_indices(comp))[0]
        return [float(x) for x in _pts(str(comp).split(".")[0])[i]]

    @cmd
    def polyEvaluate(*args, **kw):
        from ..core import polymesh as pm
        n = str((_flat(args) or ls(selection=True))[0])
        m = model_of(n)
        if m is None:
            return old["polyEvaluate"](n, **kw)
        mesh = pm.PolyMesh.from_dict(m["mesh"])
        if _flag(kw, "vertex", "v"):
            return len(mesh.points)
        if _flag(kw, "face", "f"):
            return len(mesh.faces)
        if _flag(kw, "triangle", "t"):
            return sum(len(f) - 2 for f in mesh.faces)
        ne = len({tuple(sorted((f[i - 1], f[i]))) for f in mesh.faces for i in range(len(f))})
        return ne if _flag(kw, "edge", "e") else {"vertex": len(mesh.points), "edge": ne, "face": len(mesh.faces)}

    def _rig_faces(ri, mi, mesh):
        c = B.scene().rigs[ri].rig.prog.compiler
        g = next((d["geo"] for d in c.data["display"] if d["name"] == mesh), {})
        if isinstance(g.get("polyCounts"), str) and isinstance(g.get("polyVerts"), str):
            pv, at, faces = c.blob[g["polyVerts"]].reshape(-1).tolist(), 0, []
            for k in c.blob[g["polyCounts"]].reshape(-1).tolist():
                faces.append(pv[at:at + k])
                at += k
            return faces
        return np.asarray(B.scene().rigs[ri].rig.meshes[mi]["tris"]).reshape(-1, 3).tolist()

    @cmd
    def duplicate(*args, **kw):
        """duplicate a character's mesh: an editable polygon copy at the pose it has now (Maya gives the same)."""
        out = []
        sc = B.scene()
        for a in _flat(args) or ls(selection=True):
            m = model_of(a)
            r = None if m is not None else mesh_of(a)
            if m is None and r is None:
                raise RuntimeError("duplicate: %s is not a mesh" % a)
            base = str(_flag(kw, "name", "n", default=(m["name"] if m is not None else _xf(r[0], r[2])) + "1"))
            nm, stem, k = base, base.rstrip("0123456789"), 1
            while sc.model(nm) is not None or G.exists(nm):
                nm, k = "%s%d" % (stem, k), k + 1
            if m is not None:
                new = copy.deepcopy(m)
                new["name"] = nm
            else:
                P = G.mesh_points_now(r[0], r[2])
                new = {"name": nm, "kind": "polyMesh", "mesh": {"points": P.tolist(), "faces": _rig_faces(r[0], r[2], r[1])},
                       "t": [0.0] * 3, "r": [0.0] * 3, "s": [1.0] * 3, "color": [0.62, 0.62, 0.62], "smooth": 0, "rev": 0,
                       "soft": True}
            C._checkpoint()
            sc.models.append(new)
            sc.rebuild_model_rig()
            out.append(nm)
        models_changed()
        return out

    @cmd
    def delete(*args, **kw):
        tool = []
        sc = B.scene()
        items = [str(y) for y in (_flat(args) or ls(selection=True))]
        for x in items:
            m = model_of(x)
            cv = B.find_curve(x) if m is None and G.gnode(x) is None else None
            if m is not None:
                a = B._app()
                if a is not None:
                    a.selection = [s for s in a.selection if s[1] != m["name"]]
                    if (getattr(a, "model_comp", None) or {}).get("name") == m["name"]:
                        a.set_model_mode("object")
                sc.delete_model(m["name"])
                models_changed()
            elif cv is not None:
                C._checkpoint()
                sc.rigs[cv[0]].curves.pop(cv[1], None)
                C._done()
            elif G.gnode(x) is not None:
                tool.append(x)
            elif x in SG:
                del SG[x]
            else:
                raise RuntimeError("%s: cannot delete (it belongs to the reference)" % x)
        if tool:
            G.delete(*tool)

    @cmd
    def undo(*a, **kw):
        """Undo with edits still queued: they are dropped with the step they belong to, nothing compiles twice."""
        if G.PENDING_WORK():
            G.PENDING.clear()
            G.PCONN[:] = []
            G.PDISC[:] = []
            G.DIRTY.clear()
            G.WEIGHTS.clear()
            G._IDLE[0] = False
        return old["undo"](*a, **kw)

    # ------------------------------------------------------------------ materials
    @cmd
    def shadingNode(typ, **kw):
        from ..core import materials
        from ..core import shadenet
        if typ in materials.TYPES:
            return materials.new(B.scene(), typ, _flag(kw, "name", "n"))["name"]
        if shadenet.ntype(typ) is None:
            raise RuntimeError("shadingNode: %s is not available in toolanim" % typ)
        return shadenet.create(B.scene(), typ, _flag(kw, "name", "n"), place=False)       # like the command: no placement

    @cmd
    def sets(*args, **kw):
        from ..core import materials
        fe = _flag(kw, "forceElement", "fe")
        if fe in SG:
            for o in _flat(args):
                m = model_of(o)
                if m is not None and SG[fe]:
                    materials.assign(B.scene(), ["model", m["name"]], SG[fe])
            return fe
        if _flag(kw, "renderable", "r") or _flag(kw, "noSurfaceShader", "nss"):
            nm = _flag(kw, "name", "n", default="set%d" % (len(SG) + 1))
            SG[nm] = None
            return nm
        if old.get("sets") is not None:
            return old["sets"](*args, **kw)
        raise RuntimeError("sets: only shading groups are available in toolanim")

    # keys on attributes that are still queued: compile them first
    def _keys(fn, name):
        def wrapped(*a, **kw):
            if G.PENDING_WORK():
                G.need_eval()
            return fn(*a, **kw)
        wrapped.__name__ = name
        return wrapped
    for k in ("setKeyframe", "keyframe", "keyTangent", "cutKey", "copyKey", "pasteKey"):
        if k in old:
            W[k] = _keys(old[k], k)

    C.__dict__.update(W)
