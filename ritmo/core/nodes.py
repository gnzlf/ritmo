"""Node implementations mirroring a subset of Maya's DG nodes.

Every compute function receives the runtime Node and writes into node.out.
Values are in Maya internal units (radians, centimeters).
"""
import math
import numpy as np
from . import mathutil as mu

V3 = lambda v: np.asarray(v, dtype=float).reshape(-1)[:3] if v is not None else np.zeros(3)


def _vec(node, key, default=(0.0, 0.0, 0.0)):
    v = node.values.get(key)
    if v is None:
        return np.array(default, dtype=float)
    a = np.asarray(v, dtype=float).reshape(-1)
    if a.size < 3:
        a = np.concatenate([a, np.zeros(3 - a.size)])
    return a[:3]


def _f(node, key, default=0.0):
    v = node.values.get(key)
    if v is None:
        return default
    if isinstance(v, (list, tuple, np.ndarray)):
        return float(np.asarray(v).reshape(-1)[0])
    return float(v)


def _m(node, key):
    return mu.as_mat(node.values.get(key))


def _indexed(node, prefix):
    """Collect array plug values like 'matrixIn[3]' -> sorted list of (idx, value)."""
    out = []
    p = prefix + "["
    for k, v in node.values.items():
        if k.startswith(p) and k.endswith("]"):
            try:
                out.append((int(k[len(p):-1]), v))
            except ValueError:
                pass
    out.sort(key=lambda x: x[0])
    return out


# ------------------------------------------------------------------ DAG

def local_matrix(node):
    t = _vec(node, "translate")
    r = _vec(node, "rotate")
    s = _vec(node, "scale", (1, 1, 1))
    ro = int(_f(node, "rotateOrder", 0))
    ra = _vec(node, "rotateAxis")
    if node.type == "joint":
        jo = _vec(node, "jointOrient")
        m = mu.scale_mat(s) @ mu.euler_to_mat(ra, 0) @ mu.euler_to_mat(r, ro) @ mu.euler_to_mat(jo, 0)
        if _f(node, "segmentScaleCompensate", 1.0) > 0.5:
            isc = _vec(node, "inverseScale", (1, 1, 1))
            isc = np.where(np.abs(isc) < 1e-12, 1.0, isc)
            m = m @ mu.scale_mat(1.0 / isc)
        return m @ mu.translate_mat(t)
    sh = _vec(node, "shear")
    rp = _vec(node, "rotatePivot")
    rpt = _vec(node, "rotatePivotTranslate")
    sp = _vec(node, "scalePivot")
    spt = _vec(node, "scalePivotTranslate")
    m = mu.translate_mat(-sp) @ mu.scale_mat(s) @ mu.shear_mat(sh) @ mu.translate_mat(sp) @ mu.translate_mat(spt)
    m = m @ mu.translate_mat(-rp) @ mu.euler_to_mat(ra, 0) @ mu.euler_to_mat(r, ro) @ mu.translate_mat(rp)
    m = m @ mu.translate_mat(rpt) @ mu.translate_mat(t)
    return m


def compute_transform(node):
    m = local_matrix(node)
    opm = node.values.get("offsetParentMatrix")
    local = m @ mu.as_mat(opm) if opm is not None else m
    if node.parent is not None and _f(node, "inheritsTransform", 1.0) > 0.5:
        world = local @ node.parent.out["worldMatrix"]
    else:
        world = local
    o = node.out
    o["matrix"] = m
    o["inverseMatrix"] = mu.inv(m)
    o["worldMatrix"] = world
    o["worldInverseMatrix"] = mu.inv(world)


# ------------------------------------------------------------------ math nodes

def compute_multiplyDivide(node):
    a = _vec(node, "input1"); b = _vec(node, "input2", (1, 1, 1))
    op = int(_f(node, "operation", 1))
    if op == 0:
        r = a
    elif op == 1:
        r = a * b
    elif op == 2:
        bb = np.where(np.abs(b) < 1e-12, 1e-12, b)
        r = a / bb
    else:
        with np.errstate(all="ignore"):
            r = np.nan_to_num(np.power(a, b))
    node.out["output"] = r


def compute_plusMinusAverage(node):
    op = int(_f(node, "operation", 1))
    for key, size in (("input1D", 1), ("input2D", 2), ("input3D", 3)):
        items = _indexed(node, key)
        outk = {"input1D": "output1D", "input2D": "output2D", "input3D": "output3D"}[key]
        if not items:
            node.out[outk] = 0.0 if size == 1 else np.zeros(size)
            continue
        vals = [np.asarray(v, float).reshape(-1)[:size] if size > 1 else float(np.asarray(v).reshape(-1)[0]) for _, v in items]
        if op == 0:
            r = vals[0] * 0
        elif op == 1:
            r = sum(vals[1:], vals[0])
        elif op == 2:
            r = vals[0]
            for v in vals[1:]:
                r = r - v
        else:
            r = sum(vals[1:], vals[0]) / len(vals)
        node.out[outk] = r


def compute_reverse(node):
    node.out["output"] = 1.0 - _vec(node, "input")


def compute_condition(node):
    a = _f(node, "firstTerm"); b = _f(node, "secondTerm")
    op = int(_f(node, "operation", 0))
    res = [a == b, a != b, a > b, a >= b, a < b, a <= b][op] if 0 <= op <= 5 else False
    node.out["outColor"] = _vec(node, "colorIfTrue") if res else _vec(node, "colorIfFalse")


def compute_blendColors(node):
    b = _f(node, "blender", 0.5)
    node.out["output"] = _vec(node, "color1") * b + _vec(node, "color2") * (1 - b)


def compute_blendTwoAttr(node):
    b = _f(node, "attributesBlender", 0.0)
    items = dict(_indexed(node, "input"))
    a0 = float(np.asarray(items.get(0, 0.0)).reshape(-1)[0])
    a1 = float(np.asarray(items.get(1, 0.0)).reshape(-1)[0])
    node.out["output"] = a0 * (1 - b) + a1 * b


def compute_clamp(node):
    node.out["output"] = np.minimum(np.maximum(_vec(node, "input"), _vec(node, "min")), _vec(node, "max"))


def compute_setRange(node):
    v = _vec(node, "value"); mn = _vec(node, "min"); mx = _vec(node, "max")
    omn = _vec(node, "oldMin"); omx = _vec(node, "oldMax")
    d = omx - omn
    d = np.where(np.abs(d) < 1e-12, 1e-12, d)
    node.out["outValue"] = mn + (v - omn) / d * (mx - mn)


def compute_remapValue(node):
    x = _f(node, "inputValue")
    imn = _f(node, "inputMin", 0.0); imx = _f(node, "inputMax", 1.0)
    omn = _f(node, "outputMin", 0.0); omx = _f(node, "outputMax", 1.0)
    t = (x - imn) / (imx - imn) if abs(imx - imn) > 1e-12 else 0.0
    pts = node.extra.get("valueCurve") or [[0.0, 0.0], [1.0, 1.0]]
    pts = sorted(pts)
    if t <= pts[0][0]:
        y = pts[0][1]
    elif t >= pts[-1][0]:
        y = pts[-1][1]
    else:
        y = pts[-1][1]
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            if x0 <= t <= x1:
                y = y0 + (y1 - y0) * ((t - x0) / (x1 - x0) if x1 > x0 else 0)
                break
    node.out["outValue"] = omn + y * (omx - omn)


def compute_unitConversion(node):
    v = node.values.get("input", 0.0)
    f = _f(node, "conversionFactor", 1.0)
    node.out["output"] = np.asarray(v, float) * f if isinstance(v, (list, np.ndarray)) else float(v) * f


def compute_addDoubleLinear(node):
    node.out["output"] = _f(node, "input1") + _f(node, "input2")


def compute_multDoubleLinear(node):
    node.out["output"] = _f(node, "input1") * _f(node, "input2")


def compute_distanceBetween(node):
    p1 = np.append(_vec(node, "point1"), 1.0) @ _m(node, "inMatrix1")
    p2 = np.append(_vec(node, "point2"), 1.0) @ _m(node, "inMatrix2")
    node.out["distance"] = float(np.linalg.norm(p1[:3] - p2[:3]))


def compute_vectorProduct(node):
    a = _vec(node, "input1"); b = _vec(node, "input2")
    op = int(_f(node, "operation", 1)); nrm = _f(node, "normalizeOutput", 0) > 0.5
    m = _m(node, "matrix")
    if op == 0:
        r = a
    elif op == 1:
        r = np.array([np.dot(a, b)] * 3)
    elif op == 2:
        r = np.cross(a, b)
    elif op == 3:
        r = (np.append(a, 0) @ m)[:3]
    else:
        r = (np.append(a, 1) @ m)[:3]
    if nrm and op != 1:
        n = np.linalg.norm(r)
        if n > 1e-12:
            r = r / n
    node.out["output"] = r


def compute_choice(node):
    sel = int(_f(node, "selector", 0))
    items = dict(_indexed(node, "input"))
    node.out["output"] = items.get(sel, 0.0)


def compute_pairBlend(node):
    w = _f(node, "weight", 1.0)
    t1 = _vec(node, "inTranslate1"); t2 = _vec(node, "inTranslate2")
    r1 = _vec(node, "inRotate1"); r2 = _vec(node, "inRotate2")
    node.out["outTranslate"] = t1 * (1 - w) + t2 * w
    if int(_f(node, "rotInterpolation", 0)) == 1:
        q = mu.quat_slerp(mu.mat_to_quat(mu.euler_to_mat(r1)), mu.mat_to_quat(mu.euler_to_mat(r2)), w)
        node.out["outRotate"] = np.array(mu.rot3_to_euler(mu.quat_to_mat(q)[:3, :3]))
    else:
        node.out["outRotate"] = r1 * (1 - w) + r2 * w


# ------------------------------------------------------------------ matrix nodes

def compute_multMatrix(node):
    m = np.identity(4)
    for _, v in _indexed(node, "matrixIn"):
        m = m @ mu.as_mat(v)
    node.out["matrixSum"] = m


def compute_wtAddMatrix(node):
    acc = np.zeros((4, 4))
    vals = {}
    for k, v in node.values.items():
        if k.startswith("wtMatrix["):
            idx = int(k[9:k.index("]")])
            vals.setdefault(idx, {})[k.split(".")[-1]] = v
    for idx, d in vals.items():
        acc += mu.as_mat(d.get("matrixIn")) * float(np.asarray(d.get("weightIn", 0.0)).reshape(-1)[0])
    node.out["matrixSum"] = acc


def compute_inverseMatrix(node):
    node.out["outputMatrix"] = mu.inv(_m(node, "inputMatrix"))


def compute_decomposeMatrix(node):
    m = _m(node, "inputMatrix")
    ro = int(_f(node, "inputRotateOrder", 0))
    t, r, s = mu.decompose(m, ro)
    node.out["outputTranslate"] = t
    node.out["outputRotate"] = np.array(r)
    node.out["outputScale"] = s
    node.out["outputQuat"] = mu.mat_to_quat(m)
    m3 = m[:3, :3]
    node.out["outputShear"] = np.zeros(3)


def compute_composeMatrix(node):
    t = _vec(node, "inputTranslate"); s = _vec(node, "inputScale", (1, 1, 1))
    if _f(node, "useEulerRotation", 1) > 0.5:
        r = mu.euler_to_mat(_vec(node, "inputRotate"), int(_f(node, "inputRotateOrder", 0)))
    else:
        q = node.values.get("inputQuat", [0, 0, 0, 1])
        r = mu.quat_to_mat(np.asarray(q, float).reshape(-1)[:4])
    node.out["outputMatrix"] = mu.scale_mat(s) @ r @ mu.translate_mat(t)


def compute_pickMatrix(node):
    m = _m(node, "inputMatrix")
    t, r, s = mu.decompose(m)
    useT = _f(node, "useTranslate", 1) > 0.5
    useR = _f(node, "useRotate", 1) > 0.5
    useS = _f(node, "useScale", 1) > 0.5
    out = (mu.scale_mat(s) if useS else np.identity(4)) @ (mu.euler_to_mat(r) if useR else np.identity(4))
    out = out @ (mu.translate_mat(t) if useT else np.identity(4))
    node.out["outputMatrix"] = out


def compute_blendMatrix(node):
    m = _m(node, "inputMatrix")
    t0, r0, s0 = mu.decompose(m)
    q0 = mu.mat_to_quat(m)
    vals = {}
    for k, v in node.values.items():
        if k.startswith("target["):
            idx = int(k[7:k.index("]")])
            vals.setdefault(idx, {})[k.split(".")[-1]] = v
    for idx in sorted(vals):
        d = vals[idx]
        w = float(np.asarray(d.get("weight", 1.0)).reshape(-1)[0])
        tm = mu.as_mat(d.get("targetMatrix"))
        t1, _, s1 = mu.decompose(tm)
        t0 = t0 + (t1 - t0) * w
        s0 = s0 + (s1 - s0) * w
        q0 = mu.quat_slerp(q0, mu.mat_to_quat(tm), w)
    node.out["outputMatrix"] = mu.scale_mat(s0) @ mu.quat_to_mat(q0) @ mu.translate_mat(t0)


def compute_quatToEuler(node):
    q = np.asarray(node.values.get("inputQuat", [0, 0, 0, 1]), float).reshape(-1)[:4]
    node.out["outputRotate"] = np.array(mu.rot3_to_euler(mu.quat_to_mat(q)[:3, :3], int(_f(node, "inputRotateOrder", 0))))


def compute_eulerToQuat(node):
    r = _vec(node, "inputRotate")
    node.out["outputQuat"] = mu.mat_to_quat(mu.euler_to_mat(r, int(_f(node, "inputRotateOrder", 0))))


# ------------------------------------------------------------------ anim curves (driven keys)

def compute_animCurveU(node):
    x = _f(node, "input", 0.0)
    node.out["output"] = node.extra["curve"].evaluate(x)


# ------------------------------------------------------------------ constraints

def _targets(node):
    """Returns list of (worldMatrix, weight, idx) for constraint targets."""
    res = []
    for i, t in enumerate(node.extra.get("targets", [])):
        w = _f(node, "target[%d].targetWeight" % t["index"], 1.0)
        m = mu.as_mat(node.values.get("target[%d].tw" % t["index"]))
        res.append((m, w, t))
    return res


def _to_local_rotation(node, world_rot3):
    """World rotation -> constrained rotate attr (removes parent, jointOrient)."""
    pinv = _m(node, "constraintParentInverseMatrix")
    pr = mu.normalize_rows(pinv[:3, :3].copy())
    local = world_rot3 @ pr
    jo = _vec(node, "constraintJointOrient")
    if np.any(jo):
        local = local @ mu.euler_to_mat(jo)[:3, :3].T
    ro = int(_f(node, "constraintRotateOrder", 0))
    return np.array(mu.rot3_to_euler(local, ro))


def compute_parentConstraint(node):
    tg = _targets(node)
    tot = sum(w for _, w, _ in tg)
    if not tg or tot < 1e-9:
        node.out["constraintTranslate"] = _vec(node, "restTranslate")
        node.out["constraintRotate"] = _vec(node, "restRotate")
        return
    pos = np.zeros(3); quats = []; ws = []
    for m, w, t in tg:
        off = mu.euler_to_mat(t.get("offR", [0, 0, 0])) @ mu.translate_mat(t.get("offT", [0, 0, 0]))
        r = off @ m
        pos += r[3, :3] * (w / tot)
        quats.append(mu.mat_to_quat(r)); ws.append(w / tot)
    q = mu.quat_blend(quats, ws)
    world = mu.quat_to_mat(q)
    pinv = _m(node, "constraintParentInverseMatrix")
    lp = np.append(pos, 1.0) @ pinv
    rp = _vec(node, "constraintRotatePivot")
    rpt = _vec(node, "constraintRotateTranslate")
    node.out["constraintTranslate"] = lp[:3] - rp - rpt
    node.out["constraintRotate"] = _to_local_rotation(node, world[:3, :3])


def compute_pointConstraint(node):
    tg = _targets(node)
    tot = sum(w for _, w, _ in tg)
    if not tg or tot < 1e-9:
        node.out["constraintTranslate"] = _vec(node, "restTranslate")
        return
    pos = np.zeros(3)
    for m, w, t in tg:
        piv = np.append(np.asarray(t.get("pivot", [0, 0, 0]), float), 1.0) @ m
        pos += piv[:3] * (w / tot)
    lp = (np.append(pos, 1.0) @ _m(node, "constraintParentInverseMatrix"))[:3]
    lp = lp + _vec(node, "offset")
    node.out["constraintTranslate"] = lp - _vec(node, "constraintRotatePivot") - _vec(node, "constraintRotateTranslate")


def compute_orientConstraint(node):
    tg = _targets(node)
    tot = sum(w for _, w, _ in tg)
    if not tg or tot < 1e-9:
        node.out["constraintRotate"] = _vec(node, "restRotate")
        return
    quats = [mu.mat_to_quat(m) for m, _, _ in tg]
    q = mu.quat_blend(quats, [w / tot for _, w, _ in tg])
    world = mu.quat_to_mat(q)[:3, :3]
    off = mu.euler_to_mat(_vec(node, "offset"))[:3, :3]
    node.out["constraintRotate"] = _to_local_rotation(node, off @ world)


def compute_scaleConstraint(node):
    tg = _targets(node)
    tot = sum(w for _, w, _ in tg)
    if not tg or tot < 1e-9:
        node.out["constraintScale"] = _vec(node, "restScale", (1, 1, 1))
        return
    s = np.zeros(3)
    for m, w, _ in tg:
        s += np.linalg.norm(m[:3, :3], axis=1) * (w / tot)
    pinv = _m(node, "constraintParentInverseMatrix")
    ps = np.linalg.norm(pinv[:3, :3], axis=1)
    node.out["constraintScale"] = s * ps * _vec(node, "offset", (1, 1, 1))


def compute_aimConstraint(node):
    tg = _targets(node)
    tot = sum(w for _, w, _ in tg)
    pinv = _m(node, "constraintParentInverseMatrix")
    pw = mu.inv(pinv)
    if not tg or tot < 1e-9:
        node.out["constraintRotate"] = _vec(node, "restRotate")
        return
    tgt = np.zeros(3)
    for m, w, t in tg:
        tgt += m[3, :3] * (w / tot)
    ct = _vec(node, "constraintTranslate") + _vec(node, "constraintRotatePivot") + _vec(node, "constraintRotateTranslate")
    src = (np.append(ct, 1.0) @ pw)[:3]
    aim_w = tgt - src
    n = np.linalg.norm(aim_w)
    if n < 1e-9:
        node.out["constraintRotate"] = _vec(node, "restRotate")
        return
    aim_w /= n
    a = _vec(node, "aimVector", (1, 0, 0)); a = a / (np.linalg.norm(a) or 1)
    u = _vec(node, "upVector", (0, 1, 0)); u = u / (np.linalg.norm(u) or 1)
    wut = int(_f(node, "worldUpType", 0))
    wu = _vec(node, "worldUpVector", (0, 1, 0))
    wum = _m(node, "worldUpMatrix")
    if wut == 0:
        up_w = np.array([0.0, 1.0, 0.0])
    elif wut == 1:
        up_w = wum[3, :3] - src
    elif wut == 2:
        up_w = (np.append(wu, 0) @ wum)[:3]
    elif wut == 3:
        up_w = wu
    else:
        up_w = None
    # Build frames: local frame (a, u', c) -> world frame (aim_w, up', c')
    def frame(x, y):
        z = np.cross(x, y)
        nz = np.linalg.norm(z)
        if nz < 1e-9:
            y = np.array([0, 1, 0]) if abs(x[1]) < 0.9 else np.array([1, 0, 0])
            z = np.cross(x, y); nz = np.linalg.norm(z)
        z /= nz
        y = np.cross(z, x)
        return np.array([x, y, z])
    if up_w is None:
        rot = mu.rotation_between(a, aim_w)[:3, :3]
    else:
        L = frame(a, u)
        W = frame(aim_w, up_w)
        # rows of L map to rows of W: M such that L @ M = W -> M = L^T W
        rot = L.T @ W
        tw = _vec(node, "offset")
    off = mu.euler_to_mat(_vec(node, "offset"))[:3, :3]
    node.out["constraintRotate"] = _to_local_rotation(node, off @ rot)


def compute_poleVectorConstraint(node):
    tg = _targets(node)
    tot = sum(w for _, w, _ in tg)
    if not tg or tot < 1e-9:
        node.out["constraintTranslate"] = _vec(node, "restTranslate")
        return
    pos = np.zeros(3)
    for m, w, _ in tg:
        pos += m[3, :3] * (w / tot)
    start = (np.append(_vec(node, "startTranslate"), 1.0) @ _m(node, "startParentWorld"))[:3]
    v = pos - start
    pinv = _m(node, "constraintParentInverseMatrix")
    node.out["constraintTranslate"] = (np.append(v, 0.0) @ pinv)[:3]


# ------------------------------------------------------------------ IK

def _ik_local(j, t, r):
    ra = mu.euler_to_mat(np.asarray(j.values.get("rotateAxis", [0, 0, 0]), float))
    jo = mu.euler_to_mat(np.asarray(j.values.get("jointOrient", [0, 0, 0]), float))
    ro = int(_f(j, "rotateOrder", 0))
    return ra @ mu.euler_to_mat(r, ro) @ jo @ mu.translate_mat(t), ra, jo, ro


def compute_ikSolver(node):
    """Rotate-plane (2 bone) or single-chain IK. Outputs joint rotate values."""
    ex = node.extra
    chain = ex["chain"]
    rootP = _m(node, "rootParentWorld")
    goal = _m(node, "handleWorld")[3, :3]
    blend = _f(node, "ikBlend", 1.0)
    rest = ex.get("restRotate") or [[0, 0, 0]] * len(chain)
    parent = rootP
    P, W, parts = [], [], []
    for i, j in enumerate(chain):
        t = node.values.get("jt%d" % i)
        if t is None:
            t = j.values.get("translate", [0, 0, 0])
        m, ra, jo, ro = _ik_local(j, np.asarray(t, float).reshape(-1)[:3], np.asarray(rest[i], float))
        m = m @ parent
        P.append(m[3, :3].copy()); W.append(mu.normalize_rows(m[:3, :3].copy())); parts.append((ra, jo, ro))
        parent = m
    if len(chain) == 2:
        R = mu.rotation_between(P[1] - P[0], goal - P[0])[:3, :3]
        world_rots = [W[0] @ R]
    else:
        a, b, c = P[0], P[1], P[2]
        l1 = np.linalg.norm(b - a); l2 = np.linalg.norm(c - b)
        tgt = goal - a
        d = np.linalg.norm(tgt)
        d = min(max(d, abs(l1 - l2)), l1 + l2)
        axis = np.cross(b - a, c - b)
        if np.linalg.norm(axis) < 1e-8:
            axis = np.asarray(ex.get("bendAxisWorld", [0, 0, 1]), float)
        axis = axis / np.linalg.norm(axis)

        def interior(x):
            v = (l1 * l1 + l2 * l2 - x * x) / (2 * l1 * l2)
            return math.acos(max(-1.0, min(1.0, v)))
        delta = interior(np.linalg.norm(c - a)) - interior(d)
        Rb = mu.axis_angle_mat(axis, delta)[:3, :3]
        new_c = b + (c - b) @ Rb
        W1 = W[1] @ Rb
        Ra = mu.rotation_between(new_c - a, tgt)[:3, :3]
        b2 = a + (b - a) @ Ra
        W0 = W[0] @ Ra
        W1 = W1 @ Ra
        pv = _vec(node, "poleVector", (0, 0, 0))
        hpw = node.values.get("handleParentWorld")
        pvw = (np.append(pv, 0.0) @ mu.as_mat(hpw))[:3] if hpw is not None else pv
        tn = tgt / (np.linalg.norm(tgt) or 1)
        perp = lambda v: v - np.dot(v, tn) * tn
        # Align the chain plane normal (robust even when the chain is straight)
        cur_n = perp(axis @ Ra)
        want_n = np.cross(perp(pvw), tn)
        Rt = np.identity(3)
        if np.linalg.norm(cur_n) > 1e-8 and np.linalg.norm(want_n) > 1e-8:
            ang = math.atan2(np.dot(np.cross(cur_n, want_n), tn), np.dot(cur_n, want_n))
            Rt = mu.axis_angle_mat(tn, ang)[:3, :3]
        twist = _f(node, "twist", 0.0)
        if twist:
            Rt = Rt @ mu.axis_angle_mat(tn, twist)[:3, :3]
        world_rots = [W0 @ Rt, W1 @ Rt]

    parent_rot = mu.normalize_rows(rootP[:3, :3].copy())
    for i, wr in enumerate(world_rots):
        ra, jo, ro = parts[i]
        r3 = ra[:3, :3].T @ (wr @ parent_rot.T) @ jo[:3, :3].T
        e = np.array(mu.rot3_to_euler(r3, ro))
        if blend < 1.0:
            qa = mu.mat_to_quat(mu.euler_to_mat(rest[i], ro))
            qb = mu.mat_to_quat(mu.euler_to_mat(e, ro))
            e = np.array(mu.rot3_to_euler(mu.quat_to_mat(mu.quat_slerp(qa, qb, blend))[:3, :3], ro))
        node.out["outRotate%d" % i] = e
        parent_rot = wr


COMPUTE = {
    "transform": compute_transform,
    "joint": compute_transform,
    "ikHandle": compute_transform,
    "multiplyDivide": compute_multiplyDivide,
    "plusMinusAverage": compute_plusMinusAverage,
    "reverse": compute_reverse,
    "condition": compute_condition,
    "blendColors": compute_blendColors,
    "blendTwoAttr": compute_blendTwoAttr,
    "clamp": compute_clamp,
    "setRange": compute_setRange,
    "remapValue": compute_remapValue,
    "unitConversion": compute_unitConversion,
    "addDoubleLinear": compute_addDoubleLinear,
    "multDoubleLinear": compute_multDoubleLinear,
    "distanceBetween": compute_distanceBetween,
    "vectorProduct": compute_vectorProduct,
    "choice": compute_choice,
    "pairBlend": compute_pairBlend,
    "multMatrix": compute_multMatrix,
    "wtAddMatrix": compute_wtAddMatrix,
    "inverseMatrix": compute_inverseMatrix,
    "decomposeMatrix": compute_decomposeMatrix,
    "composeMatrix": compute_composeMatrix,
    "pickMatrix": compute_pickMatrix,
    "blendMatrix": compute_blendMatrix,
    "quatToEuler": compute_quatToEuler,
    "eulerToQuat": compute_eulerToQuat,
    "animCurveUA": compute_animCurveU,
    "animCurveUL": compute_animCurveU,
    "animCurveUU": compute_animCurveU,
    "animCurveUT": compute_animCurveU,
    "parentConstraint": compute_parentConstraint,
    "pointConstraint": compute_pointConstraint,
    "orientConstraint": compute_orientConstraint,
    "scaleConstraint": compute_scaleConstraint,
    "aimConstraint": compute_aimConstraint,
    "poleVectorConstraint": compute_poleVectorConstraint,
    "ikSolver": compute_ikSolver,
}

DAG_TYPES = {"transform", "joint", "ikHandle"}

OUTPUTS = {
    "transform": {"matrix", "inverseMatrix", "worldMatrix", "worldInverseMatrix"},
    "multiplyDivide": {"output"},
    "plusMinusAverage": {"output1D", "output2D", "output3D"},
    "reverse": {"output"},
    "condition": {"outColor"},
    "blendColors": {"output"},
    "blendTwoAttr": {"output"},
    "clamp": {"output"},
    "setRange": {"outValue"},
    "remapValue": {"outValue"},
    "unitConversion": {"output"},
    "addDoubleLinear": {"output"},
    "multDoubleLinear": {"output"},
    "distanceBetween": {"distance"},
    "vectorProduct": {"output"},
    "choice": {"output"},
    "pairBlend": {"outTranslate", "outRotate"},
    "multMatrix": {"matrixSum"},
    "wtAddMatrix": {"matrixSum"},
    "inverseMatrix": {"outputMatrix"},
    "decomposeMatrix": {"outputTranslate", "outputRotate", "outputScale", "outputQuat", "outputShear"},
    "composeMatrix": {"outputMatrix"},
    "pickMatrix": {"outputMatrix"},
    "blendMatrix": {"outputMatrix"},
    "quatToEuler": {"outputRotate"},
    "eulerToQuat": {"outputQuat"},
    "animCurve": {"output"},
    "parentConstraint": {"constraintTranslate", "constraintRotate"},
    "pointConstraint": {"constraintTranslate"},
    "orientConstraint": {"constraintRotate"},
    "scaleConstraint": {"constraintScale"},
    "aimConstraint": {"constraintRotate"},
    "poleVectorConstraint": {"constraintTranslate"},
    "ikSolver": {"outRotate0", "outRotate1"},
}


def outputs_for(t):
    if t in DAG_TYPES:
        return OUTPUTS["transform"]
    if t.startswith("animCurveU"):
        return OUTPUTS["animCurve"]
    return OUTPUTS.get(t, set())
