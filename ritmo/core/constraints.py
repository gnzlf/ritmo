"""Constraints made in toolanim (Maya parent / point / orient / scale constraints), read back by Maya.

A constraint drives channels of one control (the constrained object) from the world matrices of one or more
targets (controls or joints of any character). Offsets follow Maya's maintainOffset:

* parent: per target, offset_i = W_driven0 @ inv(W_target_i0) (target space); the world matrix is the weighted
  blend of offset_i @ W_target_i (translation averaged, rotation by quaternion blend); scale is not driven.
* point: translate = blend(target positions) in the driven's parent space + offset (parent space).
* orient: rotate = offset @ blend(target rotations) in the driven's parent space.
* scale: scale = blend(target world scales) * offset.

Row-vector matrices (world = local @ parent), like the rest of toolanim. Each constraint has a node in the
"constraints" helper rig with keyable weights (w0, w1, ...) and a blend (Maya's blendParent / pairBlend: 0 = the
control's own animation, 1 = fully constrained).
"""
import math

import numpy as np

from . import mathutil as mu

TYPES = ("parent", "point", "orient", "scale")
_T = ["translate" + a for a in "XYZ"]
_R = ["rotate" + a for a in "XYZ"]
_S = ["scale" + a for a in "XYZ"]
DRIVES = {"parent": _T + _R, "point": _T, "orient": _R, "scale": _S}


def _rot3(M):
    return mu.normalize_rows(np.asarray(M, float)[:3, :3])


def _pre(W, t, r, s, order):
    """Everything above the control's own TRS: W = compose(t, r, s) @ pre (parent, offsetParentMatrix...)."""
    return np.linalg.inv(mu.compose(t, r, s, order)) @ W


def _near(a, ref):
    """Euler angle closest to ref (keeps rotation curves continuous)."""
    return a + 2 * math.pi * round((ref - a) / (2 * math.pi))


def _euler_near(R3, order, ref):
    """Euler angles of R3 closest to ref: both solutions (a, b, c) / (a + pi, pi - b, c + pi), each angle
    wrapped to the nearest turn of the reference."""
    e = mu.rot3_to_euler(R3, order)
    o = mu.ORDERS[int(order)]
    idx = {"x": 0, "y": 1, "z": 2}
    i, j, k = idx[o[0]], idx[o[1]], idx[o[2]]
    alt = list(e)
    alt[i] += math.pi; alt[j] = math.pi - alt[j]; alt[k] += math.pi
    best, bd = None, None
    for cand in (e, alt):
        if cand is alt and np.abs(mu.euler_to_mat(alt, order)[:3, :3] - R3).max() > 1e-6:
            continue
        c = [_near(cand[n], ref[n]) for n in range(3)]
        d = sum((c[n] - ref[n]) ** 2 for n in range(3))
        if bd is None or d < bd:
            best, bd = c, d
    return best


def _blend_rot(mats, ws):
    if len(mats) == 1:
        return _rot3(mats[0])
    q = mu.quat_blend([mu.mat_to_quat(m) for m in mats], ws)
    return mu.quat_to_mat(q)[:3, :3]


def offsets(c, W_driven, t, r, s, order, W_targets):
    """Maintain-offset data at creation (Maya maintainOffset=True)."""
    pre = _pre(W_driven, t, r, s, order)
    typ = c["type"]
    if typ == "parent":
        return {"mats": [(W_driven @ np.linalg.inv(Wt)).reshape(-1).tolist() for Wt in W_targets]}
    ws = [1.0 / len(W_targets)] * len(W_targets)
    if typ == "point":
        p = sum(w * np.asarray(Wt)[3, :3] for w, Wt in zip(ws, W_targets))
        tl = (np.r_[p, 1.0] @ np.linalg.inv(pre))[:3]
        return {"vec": (np.asarray(t, float) - tl).tolist()}
    if typ == "orient":
        Rt = _blend_rot(W_targets, ws) @ np.linalg.inv(_rot3(pre))
        R0 = mu.euler_to_mat(r, order)[:3, :3]
        return {"rot": (R0 @ np.linalg.inv(mu.normalize_rows(Rt))).reshape(-1).tolist()}
    if typ == "scale":
        st = sum(w * np.linalg.norm(np.asarray(Wt)[:3, :3], axis=1) for w, Wt in zip(ws, W_targets))
        return {"vec": (np.asarray(s, float) / np.maximum(st, 1e-9)).tolist()}
    raise ValueError(typ)


def solve(c, W_driven, t, r, s, order, W_targets, weights):
    """Channel values {attr: value} the constraint wants this frame (rotations in radians)."""
    ws = np.maximum(np.asarray(weights, float), 0.0)
    if ws.sum() <= 1e-9:
        return {}
    ws = ws / ws.sum()
    pre = _pre(W_driven, t, r, s, order)
    ipre = np.linalg.inv(pre)
    off = c.get("offset") or {}
    typ = c["type"]
    out = {}
    if typ == "parent":
        mats = off.get("mats") or [np.identity(4).reshape(-1).tolist()] * len(W_targets)
        D = [np.asarray(m, float).reshape(4, 4) @ np.asarray(Wt, float) for m, Wt in zip(mats, W_targets)]
        R = _blend_rot(D, ws)
        p = sum(w * d[3, :3] for w, d in zip(ws, D))
        want = np.identity(4); want[:3, :3] = R; want[3, :3] = p
        sm = mu.scale_mat(s)
        local = np.linalg.inv(sm) @ (want @ ipre)               # rotation + translation of the control
        tl = local[3, :3]
        rl = _euler_near(mu.normalize_rows(local[:3, :3]), order, r)
        for k in range(3):
            out[_T[k]] = float(tl[k])
            out[_R[k]] = float(rl[k])
    elif typ == "point":
        p = sum(w * np.asarray(Wt)[3, :3] for w, Wt in zip(ws, W_targets))
        tl = (np.r_[p, 1.0] @ ipre)[:3] + np.asarray(off.get("vec", [0, 0, 0]), float)
        for k in range(3):
            out[_T[k]] = float(tl[k])
    elif typ == "orient":
        Rt = mu.normalize_rows(_blend_rot(W_targets, ws) @ np.linalg.inv(_rot3(pre)))
        O = np.asarray(off.get("rot", np.identity(3).reshape(-1).tolist()), float).reshape(3, 3)
        rl = _euler_near(mu.normalize_rows(O @ Rt), order, r)
        for k in range(3):
            out[_R[k]] = float(rl[k])
    elif typ == "scale":
        st = sum(w * np.linalg.norm(np.asarray(Wt)[:3, :3], axis=1) for w, Wt in zip(ws, W_targets))
        sl = st * np.asarray(off.get("vec", [1, 1, 1]), float)
        for k in range(3):
            out[_S[k]] = float(sl[k])
    return out


# ----------------------------------------------------------------------------- helper rig (weights / blend)
def build_rig_data(cons):
    nodes = [{"name": "toolanim_constraints", "type": "transform", "values": _ident_values(), "attrs": {}, "shapes": []}]
    for c in cons:
        vals = _ident_values()
        attrs = {"blend": {"plug": "blend", "comp": -1, "nice": "Blend (constraint on)", "type": "double",
                           "min": 0.0, "max": 1.0}}
        vals["blend"] = float(c.get("blend", 1.0))
        for i, tg in enumerate(c["targets"]):
            a = "w%d" % i
            attrs[a] = {"plug": a, "comp": -1, "nice": "%s W%d" % (tg[1], i), "type": "double", "min": 0.0}
            vals[a] = 1.0
        nodes.append({"name": c["name"], "type": "transform", "parent": "toolanim_constraints", "values": vals,
                      "attrs": attrs, "isControl": True, "shapes": []})
    return {"format": "ritmo-rig", "version": 1, "name": "constraints", "nodes": nodes, "connections": []}


def _ident_values():
    return {"translate": [0.0, 0.0, 0.0], "rotate": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0], "rotateOrder": 0.0,
            "rotateAxis": [0.0, 0.0, 0.0], "shear": [0.0, 0.0, 0.0], "rotatePivot": [0.0, 0.0, 0.0],
            "rotatePivotTranslate": [0.0, 0.0, 0.0], "scalePivot": [0.0, 0.0, 0.0],
            "scalePivotTranslate": [0.0, 0.0, 0.0], "inheritsTransform": 1.0,
            "offsetParentMatrix": np.identity(4).reshape(-1).tolist(), "visibility": 1.0}


def make_rig(cons):
    from .graph import Rig

    class ConstraintRig(Rig):
        is_constraint_rig = True

        def snapshot(self):
            snap = Rig.snapshot(self)
            snap["params"] = {c["name"]: {a: float(self.nodes[c["name"]].values.get(a, 1.0))
                                          for a in ["blend"] + ["w%d" % i for i in range(len(c["targets"]))]}
                              for c in cons if c["name"] in self.nodes}
            return snap
    rig = ConstraintRig()
    rig.build(build_rig_data(cons))
    rig.path = None
    return rig
