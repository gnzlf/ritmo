"""Shading networks (Maya Hypershade): nodes of every Maya and Arnold shading type, their attributes and connections.

Two layers, like a Maya reference and its edits:
  scene.shade_base    {name: {"type", "attrs", "in"}}: the networks read from the Maya shot / rigs
  overlay             what was made or changed in toolanim: materials in scene.materials, every other node in
                      scene.shade_nodes ({name: {"type", "attrs", "in", "new"}}); "in" of None = disconnected
Attribute values are keyed by plug ("color", "colorEntryList[0].color"); only what differs from the default is kept.
"""
import copy
import json
import os
import re
from collections import namedtuple

Attr = namedtuple("Attr", "name kind default range enum io multi parent children")
_CAT = None
NUM = {"float", "int", "bool", "enum"}
VEC = {"color": 3, "float3": 3, "float2": 2}
SURFACE = {("Maya", "Surface"), ("Arnold", "Surface")}
VOLUME = {("Maya", "Volumetric"), ("Arnold", "Volume")}
EXTRA_SURFACE = {"aiHair", "aiSkin", "aiStandard"}
LEGACY = {"lambert": {"colorTex": "color", "normalTex": "normalCamera"},
          "aiStandardSurface": {"baseColorTex": "baseColor", "normalTex": "normalCamera"}}


def _enum(txt):
    """"A:B=4:C" -> [("A", 0), ("B", 4), ("C", 5)]"""
    if not txt:
        return None
    out, k = [], 0
    for x in txt.split(":"):
        nm, eq, v = x.rpartition("=")
        if eq and v.lstrip("-").isdigit():
            x, k = nm, int(v)
        out.append((x, k))
        k += 1
    return out


class _Type:
    def __init__(self, name, d):
        self.name, self.group = name, tuple(d["group"])
        self.attrs = {}
        for a, k, dv, rng, en, io, multi, par, ch in d["attrs"]:
            self.attrs["%s.%s" % (par, a) if par else a] = Attr(a, k, dv, rng, _enum(en), io, bool(multi), par, ch)
        self.kids = {}
        for a in self.attrs.values():
            if a.parent:
                self.kids.setdefault(a.parent, []).append(a)

    @property
    def is_material(self):
        return self.group in SURFACE or self.group in VOLUME or self.name in EXTRA_SURFACE or self.group[1:] == ("Displacement",)


def catalog():
    global _CAT
    if _CAT is None:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "shading_nodes.json"), encoding="utf-8") as f:
            d = json.load(f)
        _CAT = {k: _Type(k, v) for k, v in d["types"].items()}
    return _CAT


def ntype(typ):
    return catalog().get(typ)


def is_material(typ):
    t = ntype(typ)
    return t is not None and t.is_material


_IDX = re.compile(r"\[\d+\]")


def attr(typ, plug):
    """(Attr, child index or None) of a plug: "color", "colorR", "colorEntryList[0].color"."""
    t = ntype(typ)
    if t is None:
        return None, None
    key = _IDX.sub("", plug)
    parts = key.split(".")
    for cand in (key, parts[-1], ".".join(parts[-2:])):
        if cand in t.attrs:
            return t.attrs[cand], None
    for a in t.attrs.values():
        if a.children and parts[-1] in a.children:
            return a, a.children.index(parts[-1])
    return None, None


def parent_plug(typ, plug):
    """("color", 0) for "colorR"; (plug, None) when it is not a component."""
    a, k = attr(typ, plug)
    if a is None or k is None:
        return plug, None
    head = plug.rpartition(".")[0]
    return (head + "." if head else "") + a.name, k


# ------------------------------------------------------------------------------------------ reading
def base(scene):
    return getattr(scene, "shade_base", None) or {}


def overlay(scene, name):
    e = getattr(scene, "shade_nodes", {}).get(name)
    if e is not None:
        return e
    return next((m for m in scene.materials if m["name"] == name), None)


def exists(scene, name):
    return name in base(scene) or overlay(scene, name) is not None


def node_type(scene, name):
    o = overlay(scene, name)
    b = base(scene).get(name)
    return (b or o or {}).get("type")


def inputs(scene, name):
    """{plug: "node.plug"} of a node, edits applied."""
    out = dict((base(scene).get(name) or {}).get("in") or {})
    o = overlay(scene, name)
    for p, s in ((o or {}).get("in") or {}).items():
        if s is None:
            out.pop(p, None)
        else:
            out[p] = s
    return out


def values(scene, name):
    out = dict((base(scene).get(name) or {}).get("attrs") or {})
    out.update((overlay(scene, name) or {}).get("attrs") or {})
    return out


def value(scene, name, plug):
    v = values(scene, name)
    typ = node_type(scene, name)
    if plug in v:
        return v[plug]
    p, k = parent_plug(typ, plug)
    if k is not None:
        pv = value(scene, name, p)
        return pv[k] if isinstance(pv, (list, tuple)) and k < len(pv) else None
    a, _k = attr(typ, plug)
    return copy.copy(a.default) if a is not None else None


def elements(scene, name, plug):
    """Indices of an array attribute that hold a value or a connection."""
    pre = plug + "["
    ids = set()
    for p in list(values(scene, name)) + list(inputs(scene, name)):
        if p.startswith(pre):
            ids.add(int(p[len(pre):].split("]")[0]))
    return sorted(ids)


def names(scene):
    out = dict.fromkeys(base(scene))
    out.update(dict.fromkeys(getattr(scene, "shade_nodes", {})))
    out.update(dict.fromkeys(m["name"] for m in scene.materials))
    return list(out)


def upstream(scene, name, limit=4000):
    """The node and everything that feeds it, nearest first."""
    out, todo = [], [name]
    seen = {name}
    while todo and len(out) < limit:
        n = todo.pop(0)
        if not exists(scene, n):
            continue
        out.append(n)
        for s in inputs(scene, n).values():
            sn = s.split(".")[0]
            if sn not in seen:
                seen.add(sn); todo.append(sn)
    return out


def outputs(scene, name):
    """[(node, plug, source plug)] a node feeds."""
    pre = name + "."
    out = []
    for n in names(scene):
        for p, s in inputs(scene, n).items():
            if s.startswith(pre):
                out.append((n, p, s[len(pre):]))
    return out


def shading_groups(scene, mat):
    return [n for n, p, _s in outputs(scene, mat) if node_type(scene, n) == "shadingEngine"]


def touched(scene, name):
    """Was any node of this network made or changed here? (else the look Maya gave it stays)"""
    return any(overlay(scene, n) is not None for n in upstream(scene, name))


def canon(scene, name, ns=None):
    """The network node of a shader as a mesh names it: rig files have no namespace, Alembics name the shading
    group instead of the material."""
    b = base(scene)
    idx = getattr(scene, "_shade_index", None)
    if idx is None or idx[0] != (id(b), len(b)):
        d = {}
        for n in b:
            d.setdefault(n.split(":")[-1], []).append(n)
        idx = scene._shade_index = ((id(b), len(b)), d)
    hit = name if name in b else None
    if ns and ns + ":" + name in b:
        hit = ns + ":" + name
    if hit is None:
        if overlay(scene, name) is not None:
            return name
        c = idx[1].get((name or "").split(":")[-1])
        hit = next((x for x in c if ns and x.startswith(ns + ":")), c[0]) if c else None
    if hit is None:
        return name
    if b[hit]["type"] == "shadingEngine":
        ins = inputs(scene, hit)
        s = ins.get("aiSurfaceShader") or ins.get("surfaceShader") or ins.get("volumeShader") or ins.get("aiVolumeShader")
        return s.split(".")[0] if s else hit
    return hit


# ------------------------------------------------------------------------------------------ editing
def bump(scene):
    scene.mat_rev = getattr(scene, "mat_rev", 0) + 1


def edit(scene, name):
    """The editable entry of a node (a shot node gets an empty set of edits the first time)."""
    o = overlay(scene, name)
    if o is None:
        b = base(scene).get(name)
        if b is None:
            return None
        o = {"type": b["type"], "attrs": {}, "in": {}}
        if is_material(b["type"]):
            o = dict(o, name=name, ref=True)
            scene.materials.append(o)
        else:
            scene.shade_nodes[name] = o
    o.setdefault("attrs", {}); o.setdefault("in", {})
    return o


def unique(scene, stem):
    stem = stem.rstrip("0123456789") or "node"
    used = set(names(scene)) | {"lambert1", "standardSurface1", "particleCloud1", "shaderGlow1"}
    k = 1
    while "%s%d" % (stem, k) in used:
        k += 1
    return "%s%d" % (stem, k)


RAMPS = {"ramp": [("colorEntryList[0].position", 0.0), ("colorEntryList[0].color", [0.0, 0.0, 0.0]),
                  ("colorEntryList[1].position", 1.0), ("colorEntryList[1].color", [1.0, 1.0, 1.0])],
         "aiRampRgb": [("ramp[0].ramp_Position", 0.0), ("ramp[0].ramp_Color", [0.0, 0.0, 0.0]), ("ramp[0].ramp_Interp", 1),
                       ("ramp[1].ramp_Position", 1.0), ("ramp[1].ramp_Color", [1.0, 1.0, 1.0]), ("ramp[1].ramp_Interp", 1)],
         "aiRampFloat": [("ramp[0].ramp_Position", 0.0), ("ramp[0].ramp_FloatValue", 0.0), ("ramp[0].ramp_Interp", 1),
                         ("ramp[1].ramp_Position", 1.0), ("ramp[1].ramp_FloatValue", 1.0), ("ramp[1].ramp_Interp", 1)],
         "layeredTexture": [("inputs[0].color", [0.5, 0.5, 0.5]), ("inputs[0].alpha", 1.0), ("inputs[0].blendMode", 0),
                            ("inputs[0].isVisible", 1)],
         "layeredShader": [("inputs[0].color", [0.5, 0.5, 0.5]), ("inputs[0].transparency", [0.0, 0.0, 0.0])],
         "rampShader": [("color[0].color_Position", 0.0), ("color[0].color_Color", [0.5, 0.5, 0.5]), ("color[0].color_Interp", 1)]}
P2D = ("coverage", "translateFrame", "rotateFrame", "mirrorU", "mirrorV", "stagger", "wrapU", "wrapV", "repeatUV",
       "offset", "rotateUV", "noiseUV")


def create(scene, typ, name=None, place=True):
    """Maya: Create Render Node. 2D / 3D textures come with their placement, materials with a shading group."""
    t = ntype(typ)
    if t is None:
        raise ValueError("unknown shading node type %s" % typ)
    nm = name if name and not exists(scene, name) else unique(scene, name or typ)
    e = {"type": typ, "attrs": dict(copy.deepcopy(RAMPS.get(typ, []))), "in": {}, "new": True}
    if t.is_material and typ != "displacementShader":
        scene.materials.append(dict(e, name=nm))
    else:
        scene.shade_nodes[nm] = e
    if place and t.group == ("Maya", "2D Textures") and "uvCoord" in t.attrs:
        p = create(scene, "place2dTexture", place=False)
        e["in"]["uvCoord"] = p + ".outUV"
        e["in"]["uvFilterSize"] = p + ".outUvFilterSize"
        if typ in ("file", "movie", "psdFileTex"):
            for a in P2D:
                if a in t.attrs or typ == "file":
                    e["in"][a] = "%s.%s" % (p, a)
    elif place and "placementMatrix" in t.attrs:
        p = create(scene, "place3dTexture", place=False)
        e["in"]["placementMatrix"] = p + ".worldInverseMatrix[0]"
    bump(scene)
    return nm


def set_value(scene, name, plug, v):
    e = edit(scene, name)
    if e is None:
        return
    typ = e["type"]
    p, k = parent_plug(typ, plug)
    if k is not None:
        cur = list(value(scene, name, p) or [0.0, 0.0, 0.0])
        cur[k] = float(v)
        plug, v = p, cur
    e["attrs"][plug] = list(v) if isinstance(v, (list, tuple)) else v
    bump(scene)


def _kin(scene, name, plug):
    """Plugs that cannot be connected together with this one (a colour and its components)."""
    typ = node_type(scene, name)
    p, k = parent_plug(typ, plug)
    head = plug.rpartition(".")[0]
    a, _ = attr(typ, plug)
    kids = [(head + "." if head else "") + c for c in (a.children or ())] if a is not None else []
    return [p] if k is not None else kids


def disconnect(scene, name, plug):
    if plug not in inputs(scene, name):
        return False
    e = edit(scene, name)
    if plug in ((base(scene).get(name) or {}).get("in") or {}):
        e["in"][plug] = None
    else:
        e["in"].pop(plug, None)
    bump(scene)
    return True


def out_plugs(typ):
    t = ntype(typ)
    return [a for a in t.attrs.values() if "o" in a.io and not a.parent] if t else []


def main_out(typ):
    """The output a node is connected with when none is picked."""
    ks = out_plugs(typ)
    for want in ("outColor", "output", "outValue", "outUV", "outNormal", "outRgb", "outFloat", "output3D", "displacement", "outMatrix"):
        for a in ks:
            if a.name == want:
                return a.name
    if typ == "place3dTexture":
        return "worldInverseMatrix[0]"
    return ks[0].name if ks else None


def pairs(scene, src, sp, dst, dp):
    """The connections Maya makes for src.sp -> dst.dp: a float into a colour drives its three components, a
    colour into a float gives its alpha (or first component). Empty when they cannot be connected."""
    st, dt = node_type(scene, src), node_type(scene, dst)
    a, ak = attr(st, sp)
    b, bk = attr(dt, dp)
    if b is None or (a is None and not sp.startswith("worldInverseMatrix")):
        return []
    if st and dt == "shadingEngine":
        return [(sp, dp)] if is_material(st) else []
    sk = "matrix" if a is None else ("float" if ak is not None or a.kind in NUM else a.kind)
    dk = "float" if bk is not None or b.kind in NUM else b.kind
    if sk == dk and sk not in ("compound", "other"):
        return [(sp, dp)]
    if sk in VEC and dk in VEC:
        if VEC[sk] == VEC[dk]:
            return [(sp, dp)]
        hs, hd = sp.rpartition(".")[0], dp.rpartition(".")[0]
        return [((hs + "." if hs else "") + x, (hd + "." if hd else "") + y) for x, y in zip(a.children or (), b.children or ())]
    if sk == "float" and dk in VEC:
        hd = dp.rpartition(".")[0]
        return [(sp, (hd + "." if hd else "") + c) for c in b.children or ()]
    if sk in VEC and dk == "float":
        t = ntype(st)
        if a.name == "outColor" and "outAlpha" in t.attrs:
            return [("outAlpha", dp)]
        return [(a.children[0], dp)] if a.children else []
    return []


def connect(scene, src, sp, dst, dp):
    """src.sp -> dst.dp (Maya: connectAttr -force). False when the types do not fit or it would make a cycle."""
    if src == dst or dst in upstream(scene, src):
        return False
    ps = pairs(scene, src, sp, dst, dp)
    if not ps:
        return False
    e = edit(scene, dst)
    for s, d in ps:
        for k in _kin(scene, dst, d):
            disconnect(scene, dst, k)
        e["in"][d] = "%s.%s" % (src, s)
    bump(scene)
    return True


def delete(scene, name):
    """Only nodes made here can go: a node of the Maya reference stays (as in Maya), it can be disconnected."""
    o = overlay(scene, name)
    if name in base(scene) or o is None:
        return False
    for n, p, _s in outputs(scene, name):
        disconnect(scene, n, p)
    scene.shade_nodes.pop(name, None)
    if any(m["name"] == name for m in scene.materials):
        scene.materials[:] = [m for m in scene.materials if m["name"] != name]
        scene.mat_assign[:] = [a for a in scene.mat_assign if a["material"] != name]
    bump(scene)
    return True


def rename(scene, old, new):
    new = re.sub(r"[^A-Za-z0-9_:]", "_", new.strip())
    if not new or new == old or exists(scene, new) or old in base(scene) or overlay(scene, old) is None:
        return False
    uses = outputs(scene, old)
    if old in scene.shade_nodes:
        scene.shade_nodes[new] = scene.shade_nodes.pop(old)
    for m in scene.materials:
        if m["name"] == old:
            m["name"] = new
    for a in scene.mat_assign:
        if a["material"] == old:
            a["material"] = new
    for n, p, s in uses:
        edit(scene, n)["in"][p] = "%s.%s" % (new, s)
    bump(scene)
    return True


def duplicate(scene, name, network=False):
    """A copy of a node (its inputs stay connected to the same nodes) or of its whole network."""
    todo = upstream(scene, name) if network else [name]
    new = {}
    for n in todo:
        typ = node_type(scene, n)
        if typ is None or ntype(typ) is None:
            continue
        new[n] = create(scene, typ, n.split(":")[-1], place=False)
    for n, c in new.items():
        e = overlay(scene, c)
        e["attrs"] = copy.deepcopy(values(scene, n))
        e["in"] = {p: ("%s.%s" % (new[s.split(".")[0]], s.split(".", 1)[1]) if s.split(".")[0] in new else s)
                   for p, s in inputs(scene, n).items()}
    bump(scene)
    return new.get(name)


def upgrade(scene, m):
    """A material whose textures are paths on the material itself (older toolanim scenes, scripts): real nodes."""
    slots = LEGACY.get(m["type"], {})
    for tex, plug in slots.items():
        path = m["attrs"].pop(tex, None)
        if not path or plug in (m.get("in") or {}):
            continue
        f = create(scene, "file", m["name"].split(":")[-1] + "_" + ("normal" if tex == "normalTex" else plug) + "1")
        fe = scene.shade_nodes[f]["attrs"]
        fe["fileTextureName"] = path
        if "<UDIM>" in path:
            fe["uvTilingMode"] = 3
        ins = m.setdefault("in", {})
        if tex == "normalTex":
            fe["colorSpace"] = "Raw"
            b = create(scene, "bump2d", m["name"].split(":")[-1] + "_bump1")
            scene.shade_nodes[b]["attrs"]["bumpInterp"] = 1
            scene.shade_nodes[b]["in"]["bumpValue"] = f + ".outAlpha"
            ins[plug] = b + ".outNormal"
        else:
            ins[plug] = f + ".outColor"


# ------------------------------------------------------------------------------------------ files
def merge_base(scene, net, ns=None):
    """Networks read from Maya (ritmo_shading.networks) into the scene; ns: the namespace of a rig on its own."""
    if not net:
        return 0
    if getattr(scene, "shade_base", None) is None:
        scene.shade_base = {}
    nodes = net.get("nodes") or {}
    pre = ns + ":" if ns else ""
    new = dict(scene.shade_base)
    for n, e in nodes.items():
        if pre and pre + n not in new:
            e = dict(e, **{"in": {p: pre + s for p, s in (e.get("in") or {}).items()}})
        if pre + n not in new or not pre:
            new[pre + n] = e
    scene.shade_base = new                        # a new dict: indexes built on the old one are dropped
    scene._shade_index = None
    bump(scene)
    return len(nodes)


def export_nodes(scene):
    """What ritmo_shading.apply_network needs: new nodes whole, edits of shot nodes."""
    out = {}
    for n, e in scene.shade_nodes.items():
        out[n] = {"type": e["type"], "attrs": copy.deepcopy(e.get("attrs") or {}), "in": dict(e.get("in") or {}),
                  "new": bool(e.get("new"))}
    return out
