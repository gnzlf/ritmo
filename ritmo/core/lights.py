"""Lights made in toolanim (Maya ambient / directional / point / spot lights), read back by Maya.

Each light is a node of the "lights" helper rig: its transform (translate / rotate / scale, keyable, moved with
the manipulators) plus intensity, colour, cone / penumbra angle and emit shadows. Like Maya, a light shines
down its local -Z axis. The viewport uses them in "Use All Lights" (Lighting menu, 7) with the shadow of the
first light that emits shadows.
"""
import math

import numpy as np

TYPES = ("ambient", "directional", "point", "spot")
PARAMS = {"intensity": 1.0, "colorR": 1.0, "colorG": 1.0, "colorB": 1.0, "emitShadows": 1.0,
          "coneAngle": 40.0, "penumbraAngle": 0.0}


def _circle(r, n=24, plane="xy", z=0.0):
    t = np.linspace(0, 2 * math.pi, n + 1)
    if plane == "xy":
        return [[r * math.cos(a), r * math.sin(a), z] for a in t]
    if plane == "xz":
        return [[r * math.cos(a), z, r * math.sin(a)] for a in t]
    return [[z, r * math.cos(a), r * math.sin(a)] for a in t]


def shapes(typ, size=10.0):
    """Viewport icon of a light (curves), Maya-like: arrows for directional, a cone for spot, a star for point."""
    s = size
    col = [1.0, 0.85, 0.35]
    out = []
    if typ == "directional":
        for x in (-0.4, 0.0, 0.4):
            out.append([[x * s, 0, 0], [x * s, 0, -1.6 * s]])
            out.append([[x * s - 0.15 * s, 0, -1.3 * s], [x * s, 0, -1.6 * s], [x * s + 0.15 * s, 0, -1.3 * s]])
        out.append(_circle(0.5 * s, plane="xy"))
    elif typ == "spot":
        r = s * 0.8
        out.append(_circle(r, plane="xy", z=-1.6 * s))
        for a in range(4):
            ang = a * math.pi / 2
            out.append([[0, 0, 0], [r * math.cos(ang), r * math.sin(ang), -1.6 * s]])
        out.append([[0, 0, 0], [0, 0, -2.4 * s]])
    elif typ == "point":
        for v in ([1, 0, 0], [0, 1, 0], [0, 0, 1], [0.7, 0.7, 0], [0.7, -0.7, 0], [0, 0.7, 0.7], [0, 0.7, -0.7]):
            v = np.asarray(v, float) * 0.6 * s
            out.append([(-v).tolist(), v.tolist()])
        out.append(_circle(0.3 * s, plane="xy"))
    else:                                                     # ambient: a sphere-ish of circles
        for pl in ("xy", "xz", "yz"):
            out.append(_circle(0.5 * s, plane=pl))
    return [{"type": "curve", "points": p, "color": col} for p in out]


def build_rig_data(lights):
    from .deformers import _xform_values
    nodes = [{"name": "toolanim_lights", "type": "transform", "values": _xform_values([0, 0, 0], [0, 0, 0], [1, 1, 1]),
              "attrs": {}, "shapes": []}]
    for L in lights:
        vals = _xform_values(L["t"], L["r"], L.get("s", [1, 1, 1]))
        attrs = {}
        for a in ("translate", "rotate", "scale"):
            for j, ax in enumerate("XYZ"):
                attrs[a + ax] = {"plug": a, "comp": j, "nice": "%s %s" % (a.capitalize(), ax),
                                 "type": "angle" if a == "rotate" else "double"}
        for k, v in PARAMS.items():
            if k in ("coneAngle", "penumbraAngle") and L["type"] != "spot":
                continue
            if k == "emitShadows" and L["type"] == "ambient":
                continue
            vals[k] = float(L.get("params", {}).get(k, v))
            meta = {"plug": k, "comp": -1, "nice": {"colorR": "Color R", "colorG": "Color G", "colorB": "Color B",
                                                    "emitShadows": "Emit Shadows", "coneAngle": "Cone Angle",
                                                    "penumbraAngle": "Penumbra Angle"}.get(k, k.capitalize()),
                    "type": "double"}
            if k == "emitShadows":
                meta.update(type="bool", min=0.0, max=1.0)
            if k.startswith("color"):
                meta.update(min=0.0)
            attrs[k] = meta
        nodes.append({"name": L["name"], "type": "transform", "parent": "toolanim_lights", "values": vals,
                      "attrs": attrs, "isControl": True, "shapes": shapes(L["type"], L.get("icon", 10.0))})
    return {"format": "ritmo-rig", "version": 1, "name": "lights", "nodes": nodes, "connections": []}


def make_rig(lights):
    from .graph import Rig

    class LightRig(Rig):
        is_light_rig = True

        def snapshot(self):
            snap = Rig.snapshot(self)
            snap["params"] = {L["name"]: {k: float(self.nodes[L["name"]].values.get(k, v)) for k, v in PARAMS.items()}
                              for L in lights if L["name"] in self.nodes}
            return snap
    rig = LightRig()
    rig.build(build_rig_data(lights))
    rig.path = None
    return rig


def viewport_lights(lights, snap, limit=8):
    """[(type id, position, direction the light travels, colour * intensity, cos outer, cos inner, shadows)]
    for the viewport shader (Maya: lights shine down their -Z)."""
    out = []
    if snap is None:
        return out
    for L in lights[:limit]:
        W = snap["ctrl"].get(L["name"])
        p = (snap.get("params") or {}).get(L["name"])
        if W is None or p is None:
            continue
        W = np.asarray(W, float)
        d = -W[2, :3]
        d = d / max(np.linalg.norm(d), 1e-9)
        col = np.array([p["colorR"], p["colorG"], p["colorB"]]) * p["intensity"]
        outer = math.radians(max(1.0, p.get("coneAngle", 40.0)) * 0.5)
        pen = math.radians(p.get("penumbraAngle", 0.0))
        inner = max(0.0, outer - abs(pen)) if pen < 0 else outer
        outer2 = outer + max(pen, 0.0)
        out.append((TYPES.index(L["type"]), W[3, :3].copy(), d, col, math.cos(outer2), math.cos(inner),
                    bool(p.get("emitShadows", 1.0) > 0.5) and L["type"] in ("directional", "spot", "point")))
    return out
