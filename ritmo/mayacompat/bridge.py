"""Maya names <-> the toolanim scene.

node   "ns:ctrl" (or "|ns:grp|ns:ctrl", or "ctrl" when unique)   -> (rig index, rig node name)
plug   "ns:ctrl.tx" / "ns:ctrl.translateX"                      -> (rig index, channel id "ctrl.translateX")
curve  "ns:ctrl_translateX" (Maya's default animCurve name)     -> the channel's curve on the active layer
"""
import math
import uuid as _uuid

from . import app as _app

SHORT = {"tx": "translateX", "ty": "translateY", "tz": "translateZ", "rx": "rotateX", "ry": "rotateY",
         "rz": "rotateZ", "sx": "scaleX", "sy": "scaleY", "sz": "scaleZ", "v": "visibility"}
LONG2SHORT = {v: k for k, v in SHORT.items()}
NICE = {"translateX": "Translate X", "translateY": "Translate Y", "translateZ": "Translate Z",
        "rotateX": "Rotate X", "rotateY": "Rotate Y", "rotateZ": "Rotate Z",
        "scaleX": "Scale X", "scaleY": "Scale Y", "scaleZ": "Scale Z", "visibility": "Visibility"}


def scene():
    a = _app()
    if a is not None:
        return a.scene
    from .. import api
    return api._scene()


def leaf(name):
    return str(name).split("|")[-1]


def maya_name(ri, node):
    return "%s:%s" % (scene().rigs[ri].namespace, node)


def long_name(ri, node):
    s = scene()
    inst = s.rigs[ri]
    memo = inst.rig.__dict__.setdefault("_maya_long_names", {})   # the hierarchy of a loaded rig does not change
    key = (inst.namespace, node)
    hit = memo.get(key)
    if hit is None:
        hit = memo[key] = _long_name(inst, node)
    return hit


def _long_name(inst, node):
    nodes = getattr(inst.rig, "nodes", {})
    path = []
    n = nodes.get(node)
    seen = 0
    while n is not None and seen < 256:
        path.append("%s:%s" % (inst.namespace, n.name))
        n = getattr(n, "parent", None)
        seen += 1
    if not path:
        path = ["%s:%s" % (inst.namespace, node)]
    return "|" + "|".join(reversed(path))


def find_node(name):
    """(rig index, node) or None."""
    s = scene()
    nm = leaf(name)
    ns, _, n = nm.rpartition(":")
    for ri, inst in enumerate(s.rigs):
        nodes = getattr(inst.rig, "nodes", {})
        if ns:
            if inst.namespace == ns and n in nodes:
                return ri, n
        elif n in nodes:
            return ri, n
    return None


def node_attrs(ri, node):
    """Keyable channel attribute names of a node, in the rig's order."""
    pre = node + "."
    return [cid[len(pre):] for cid in scene().rigs[ri].rig.channels if cid.startswith(pre)]


_UUID_NS = _uuid.UUID("6f1c2b4e-9a57-4d1e-8c3a-2b7f0e5d9a41")


def node_uuid(name):
    """Maya's node UUID: stable for a node (or animCurve) whatever name form a script uses for it, or None."""
    hit = find_node(name)
    if hit is not None:
        key = "node:" + maya_name(*hit)
    else:
        c = find_curve(name)
        if c is None:
            return None
        key = "curve:" + curve_name(*c)
    return str(_uuid.uuid5(_UUID_NS, key)).upper()


def find_plug(plug):
    """(rig index, channel id) or None."""
    plug = str(plug)
    node, _, attr = plug.rpartition(".")
    if not node:
        return None
    hit = find_node(node)
    if hit is None:
        return None
    ri, n = hit
    a = SHORT.get(attr, attr)
    cid = "%s.%s" % (n, a)
    if cid in scene().rigs[ri].rig.channels:
        return ri, cid
    for cand in scene().rigs[ri].rig.channels:          # nice / short name of a custom attribute
        if cand.startswith(n + ".") and cand.split(".", 1)[1].lower() == a.lower():
            return ri, cand
    return None


def plug_name(ri, cid, short=False):
    node, attr = cid.split(".", 1)
    return "%s.%s" % (maya_name(ri, node), LONG2SHORT.get(attr, attr) if short else attr)


def curve_name(ri, cid):
    node, attr = cid.split(".", 1)
    return "%s_%s" % (maya_name(ri, node), attr)


def find_curve(name):
    """(rig index, channel id) of an animCurve name, or None."""
    nm = leaf(name)
    ns, _, rest = nm.rpartition(":")
    s = scene()
    for ri, inst in enumerate(s.rigs):
        if ns and inst.namespace != ns:
            continue
        for cid, c in inst.curves.items():
            node, attr = cid.split(".", 1)
            if "%s_%s" % (node, attr) == rest and c is not None and c.keys:
                return ri, cid
    return None


def curve(ri, cid, create=False):
    inst = scene().rigs[ri]
    c = inst.curves.get(cid)
    if c is None and create:
        from ..core.animation import AnimCurve
        c = inst.curves[cid] = AnimCurve()
    return c


def is_angle(ri, cid):
    return getattr(scene().rigs[ri].rig.channels[cid], "kind", "") == "angle"


def to_user(ri, cid, v):
    return math.degrees(v) if is_angle(ri, cid) else float(v)


def to_internal(ri, cid, v):
    return math.radians(float(v)) if is_angle(ri, cid) else float(v)


def curve_type(ri, cid):
    if is_angle(ri, cid):
        return "animCurveTA"
    attr = cid.split(".", 1)[1]
    if attr.startswith("translate"):
        return "animCurveTL"
    return "animCurveTU"


def selection():
    """[(ri, node)] selected controls."""
    a = _app()
    if a is not None:
        return list(a.selection)
    from .. import api
    return list(api._STATE.get("selection", []))


def set_selection(items):
    a = _app()
    if a is not None:
        a.set_selection(list(items))
    else:
        from .. import api
        api._STATE["selection"] = list(items)


def changed(final=True):
    a = _app()
    s = scene()
    s.invalidate()
    if a is not None:
        a.pose_changed(final)


def graph_canvas():
    a = _app()
    return getattr(getattr(a, "graph", None), "canvas", None) if a is not None else None


def graph_selection():
    """{(ri, cid): [key times]} of the keys selected in the Graph Editor."""
    cv = graph_canvas()
    out = {}
    if cv is None:
        return out
    s = scene()
    for ri, cid, i in sorted(getattr(cv, "sel_keys", ())):
        try:
            c = s.rigs[ri].curves.get(cid)
            out.setdefault((ri, cid), []).append(float(c.keys[i].t))
        except Exception:
            continue
    return out


def set_graph_selection(items, add=False):
    """items: [(ri, cid, key index)]"""
    cv = graph_canvas()
    if cv is None:
        return
    if not add:
        cv.sel_keys = set()
    cv.sel_keys.update(items)
    cv.update()


def time_range():
    """(first, last) frames selected on the time slider, or None."""
    a = _app()
    r = getattr(getattr(a, "timeline", None), "range", None) if a is not None else None
    return tuple(r) if r else None
