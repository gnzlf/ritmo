"""Cameras made in toolanim: the same camera as Maya's (Create > Cameras), read back by Maya as a real camera.

Each one is a node of the "cameras" helper rig: its transform (keyable, moved with the manipulators or by navigating
while looking through it) plus every attribute of Maya's camera shape, Arnold's included, each one a channel that takes
keys. A camera and aim also has its aim (and up) locators: the camera then turns by itself, like Maya's lookAt group.
Angles of the shape (film roll, shutter...) are kept in degrees. Text attributes live in scene.cams[i]["strings"].
"""
import math

import numpy as np

from . import cameramodel as cm
from . import mathutil as mu

TYPES = ("camera", "aim", "up")
NUMERIC = [a for a, e in cm.CATALOG.items() if e["type"] != "string"]
KEYABLE = [a for a, e in cm.CATALOG.items() if e.get("key")]          # what Maya's Channel Box shows
XFORM = [a + x for a in ("translate", "rotate", "scale") for x in "XYZ"]
COLOR = [0.0, 0.016, 0.376]


def shapes(size=1.0):
    """Maya's camera icon: body, two reels and the lens pointing down -Z."""
    s = size
    out = []

    def box(x, y0, y1, z0, z1):
        a = [[-x, y0, z0], [x, y0, z0], [x, y1, z0], [-x, y1, z0], [-x, y0, z0]]
        b = [[p[0], p[1], z1] for p in a]
        out.extend([a, b])
        out.extend([[a[i], b[i]] for i in range(4)])
    box(0.22, -0.35, 0.35, 0.25, 1.35)
    for cz in (0.5, 1.1):
        t = np.linspace(0, 2 * math.pi, 17)
        out.append([[0.0, 0.65 + 0.3 * math.sin(a), cz + 0.3 * math.cos(a)] for a in t])
    n, f = 0.12, 0.32                                           # lens hood
    near = [[-n, -n, 0.25], [n, -n, 0.25], [n, n, 0.25], [-n, n, 0.25], [-n, -n, 0.25]]
    far = [[-f, -f, -0.15], [f, -f, -0.15], [f, f, -0.15], [-f, f, -0.15], [-f, -f, -0.15]]
    out.extend([near, far])
    out.extend([[near[i], far[i]] for i in range(4)])
    return [{"type": "curve", "points": [[c * s for c in p] for p in pts], "color": COLOR} for pts in out]


def _cross(s):
    s *= 0.5
    return [{"type": "curve", "points": p, "color": COLOR} for p in
            ([[-s, 0, 0], [s, 0, 0]], [[0, -s, 0], [0, s, 0]], [[0, 0, -s], [0, 0, s]])]


def _xform_attrs(skip=()):
    return {a + x: {"plug": a, "comp": j, "nice": "%s %s" % (a.capitalize(), x), "type": "angle" if a == "rotate" else "double"}
            for a in ("translate", "rotate", "scale") if a not in skip for j, x in enumerate("XYZ")}


def extra_nodes(c):
    """Names of the nodes that come with a camera: group, aim, up."""
    n = c["name"]
    return {"camera": [], "aim": [n + "_group", n + "_aim"], "up": [n + "_group", n + "_aim", n + "_up"]}[c.get("type", "camera")]


def build_rig_data(cams):
    from .deformers import _xform_values
    nodes = [{"name": "toolanim_cameras", "type": "transform", "values": _xform_values([0, 0, 0], [0, 0, 0], [1, 1, 1]),
              "attrs": {}, "shapes": []}]
    for c in cams:
        icon = float(c.get("icon", 1.0))
        ex = extra_nodes(c)
        parent = "toolanim_cameras"
        if ex:
            nodes.append({"name": ex[0], "type": "transform", "parent": parent, "isControl": True, "shapes": [],
                          "values": _xform_values([0, 0, 0], [0, 0, 0], [1, 1, 1]), "attrs": _xform_attrs()})
            parent = ex[0]
        vals = _xform_values(c["t"], c["r"], c.get("s", [1, 1, 1]))
        attrs = _xform_attrs(("rotate",) if ex else ())
        par = c.get("params") or {}
        for a in NUMERIC:
            e = cm.CATALOG[a]
            vals[a] = float(par.get(a, e["default"]))
            m = {"plug": a, "comp": -1, "nice": cm.NICE.get(a, a), "default": float(e["default"]),
                 "type": e["type"] if e["type"] in ("bool", "enum") else "double"}
            for k in ("min", "max", "enum"):
                if k in e:
                    m[k] = e[k]
            if e["type"] in ("bool", "enum"):
                m["min"] = 0.0
                m["max"] = float(len(e["enum"]) - 1) if e["type"] == "enum" else 1.0
            attrs[a] = m
        nodes.append({"name": c["name"], "type": "transform", "parent": parent, "values": vals, "attrs": attrs,
                      "isControl": True, "shapes": shapes(icon)})
        for k, nm in enumerate(ex[1:]):
            nodes.append({"name": nm, "type": "transform", "parent": parent, "isControl": True, "shapes": _cross(icon),
                          "values": _xform_values(c["aim" if k == 0 else "up"], [0, 0, 0], [1, 1, 1]), "attrs": _xform_attrs()})
    return {"format": "ritmo-rig", "version": 1, "name": "cameras", "nodes": nodes, "connections": []}


def look_at(eye, target, up_dir, scale=(1, 1, 1)):
    """World matrix of a camera at eye looking at target (its -Z), Maya's lookAt."""
    z = np.asarray(eye, float) - np.asarray(target, float)
    n = np.linalg.norm(z)
    z = z / n if n > 1e-9 else np.array([0.0, 0.0, 1.0])
    x = np.cross(up_dir, z)
    n = np.linalg.norm(x)
    if n < 1e-9:
        x = np.cross([1.0, 0.0, 0.0] if abs(z[0]) < 0.9 else [0.0, 0.0, 1.0], z)
        n = np.linalg.norm(x)
    x = x / n
    W = np.identity(4)
    W[0, :3] = x * scale[0]; W[1, :3] = np.cross(z, x) * scale[1]; W[2, :3] = z * scale[2]
    W[3, :3] = eye
    return W


def make_rig(cams):
    from .graph import Rig

    class CameraRig(Rig):
        is_cam_rig = True

        def evaluate(self):
            Rig.evaluate(self)
            for c in cams:                                      # camera and aim: turned towards its aim
                ex = extra_nodes(c)
                n = self.nodes.get(c["name"])
                if not ex or n is None:
                    continue
                W = n.out["worldMatrix"]
                eye = W[3, :3]
                up = np.array([0.0, 1.0, 0.0])
                if len(ex) > 2:
                    up = self.nodes[ex[2]].out["worldMatrix"][3, :3] - eye
                n.out["worldMatrix"] = look_at(eye, self.nodes[ex[1]].out["worldMatrix"][3, :3], up,
                                               np.linalg.norm(W[:3, :3], axis=1))

        def snapshot(self):
            snap = Rig.snapshot(self)
            snap["params"] = {}
            for c in cams:
                n = self.nodes.get(c["name"])
                if n is None:
                    continue
                p = {a: float(n.values.get(a, 0.0)) for a in NUMERIC}
                ex = extra_nodes(c)
                if ex:                                          # Maya: the distance to the aim is the centre of interest
                    p["centerOfInterest"] = float(np.linalg.norm(
                        n.out["worldMatrix"][3, :3] - self.nodes[ex[1]].out["worldMatrix"][3, :3]))
                snap["params"][c["name"]] = p
            return snap
    rig = CameraRig()
    rig.build(build_rig_data(cams))
    rig.path = None
    # attributes that are in the Attribute Editor but not in the Channel Box (nor keyed with S), like Maya's
    rig.ae_only = {"%s.%s" % (c["name"], a) for c in cams for a in NUMERIC if a not in KEYABLE}
    return rig


# ----------------------------------------------------------------------------- shot camera -> editable camera
def from_samples(scene, name, samples, at):
    """An editable camera with the motion of one read from Maya / Alembic / USD (keys only where it changes).
    at(frame) -> (world matrix, {attr: value})."""
    from .animation import AnimCurve
    from .constraints import _euler_near
    fr = sorted(samples)
    rows = {}
    ref = None
    for f in fr:
        W, P = at(f)
        W = np.asarray(W, float)
        R = mu.normalize_rows(W[:3, :3].copy())
        ref = _euler_near(R, 0, ref if ref is not None else [0.0, 0.0, 0.0])
        vals = {"translate" + x: float(W[3, k]) for k, x in enumerate("XYZ")}
        vals.update({"rotate" + x: float(ref[k]) for k, x in enumerate("XYZ")})
        vals.update({a: float(v) for a, v in P.items() if a in cm.CATALOG and a not in cm.STRINGS})
        for a, v in vals.items():
            rows.setdefault(a, []).append((f, v))
    first = {a: r[0][1] for a, r in rows.items()}
    par = {a: v for a, v in first.items() if a in cm.CATALOG}
    nm = scene.add_camera("camera", t=[first["translate" + x] for x in "XYZ"],
                          r=[math.degrees(first["rotate" + x]) for x in "XYZ"], name=name, params=par)
    inst = scene.cam_rig()
    for a, r in rows.items():
        cid = "%s.%s" % (nm, a)
        if cid not in inst.rig.channels or max(v for _f, v in r) - min(v for _f, v in r) < 1e-7:
            continue
        it = "step" if a in cm.STEPPED else "linear"
        inst.layer_curves[0][cid] = AnimCurve.from_dict({"keys": [[f, v, it, it, 0.0, 0.0] for f, v in r]})
    scene.invalidate()
    return nm
