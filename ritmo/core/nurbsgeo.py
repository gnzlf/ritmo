"""NURBS geometry made in toolanim (Maya: Create > NURBS Primitives, CV Curve Tool, EP Curve Tool).

A NURBS model keeps its control vertices in model["mesh"]["points"] (so the component tools select and move CVs
like vertices) and its description in model["nurbs"]:

    curve:   {"type": "curve", "degree": p, "form": "open" | "periodic", "knots": [...] (open only)}
    surface: {"type": "surface", "degreeU", "degreeV", "formU", "formV", "nu", "nv", "knotsU", "knotsV"}

Surface CVs are stored u-major (index iu * nv + iv). Periodic directions store each CV once; evaluation wraps
the first `degree` CVs (uniform knots). Parameters run 0..spans like Maya. Primitives follow Maya's defaults
(Y axis, radius 1, 8 sections / 4 spans, cubic).
"""
import math

import numpy as np

# Maya creation nodes (Channel Box INPUTS): kind -> (node type, [(attribute, key, default)])
INPUTS = {
    "nurbsSphere": ("makeNurbSphere", [("radius", "r", 1.0), ("sections", "sections", 8), ("spans", "spans", 4)]),
    "nurbsCylinder": ("makeNurbCylinder", [("radius", "r", 1.0), ("heightRatio", "hr", 2.0),
                                           ("sections", "sections", 8), ("spans", "spans", 1)]),
    "nurbsCone": ("makeNurbCone", [("radius", "r", 1.0), ("heightRatio", "hr", 2.0),
                                   ("sections", "sections", 8), ("spans", "spans", 1)]),
    "nurbsPlane": ("makeNurbPlane", [("width", "w", 1.0), ("lengthRatio", "lr", 1.0),
                                     ("patchesU", "pu", 1), ("patchesV", "pv", 1)]),
    "nurbsTorus": ("makeNurbTorus", [("radius", "r", 1.0), ("heightRatio", "hr", 0.5),
                                     ("sections", "sections", 8), ("spans", "spans", 4)]),
    "nurbsCircle": ("makeNurbCircle", [("radius", "r", 1.0), ("sections", "sections", 8)]),
}
PRIMITIVES = ("sphere", "cylinder", "cone", "plane", "torus", "circle")
MIN_INT = {"sections": 3, "spans": 1, "pu": 1, "pv": 1}
LENGTHS = {"r", "w"}


def is_nurbs(m):
    return bool(m and m.get("nurbs"))


def primitive_params(kind, size=1.0, **params):
    out = {}
    for _a, key, dv in INPUTS[kind][1]:
        v = params.get(key, dv * size if key in LENGTHS else dv)
        out[key] = int(max(MIN_INT.get(key, 1), round(v))) if isinstance(dv, int) else float(v)
    if kind == "nurbsSphere":
        out["spans"] = max(2, out["spans"])
    if kind == "nurbsTorus":
        out["spans"] = max(3, out["spans"])
    return out


# ----------------------------------------------------------------------------- knots / basis
def clamped_knots(n, p):
    """Open uniform knot vector (full, n + p + 1 values), parameter 0..n-p (Maya: 0..spans)."""
    p = min(p, n - 1)
    inner = list(range(1, n - p))
    return [0.0] * (p + 1) + [float(k) for k in inner] + [float(n - p)] * (p + 1)


def periodic_knots(n, p):
    """Uniform knots of a periodic direction with n unique CVs (n + p extended CVs), domain 0..n."""
    return [float(i - p) for i in range(n + 2 * p + 1)]


def basis(U, p, ncv, t):
    """B-spline basis matrix (len(t), ncv) for the full knot vector U (Cox-de Boor)."""
    U = np.asarray(U, float)
    t = np.atleast_1d(np.asarray(t, float))
    lo, hi = U[p], U[ncv]
    t = np.clip(t, lo, hi)
    m = len(U) - 1
    N = np.zeros((len(t), m))
    for i in range(m):
        N[:, i] = (U[i] <= t) & (t < U[i + 1])
    k_end = max(i for i in range(m) if U[i] < U[i + 1] and U[i + 1] <= hi + 1e-12)
    N[t >= hi, :] = 0.0                                          # t == end belongs to the last span
    N[t >= hi, k_end] = 1.0
    for d in range(1, p + 1):
        M = np.zeros((len(t), m - d))
        for i in range(m - d):
            a = U[i + d] - U[i]
            b = U[i + d + 1] - U[i + 1]
            if a > 0:
                M[:, i] += (t - U[i]) / a * N[:, i]
            if b > 0:
                M[:, i] += (U[i + d + 1] - t) / b * N[:, i + 1]
        N = M
    return N[:, :ncv]


def _dir_basis(form, p, n, knots, t):
    """Basis on the unique CVs of one direction (periodic: the wrapped columns added back)."""
    if form == "periodic":
        B = basis(periodic_knots(n, p), p, n + p, t)
        out = B[:, :n].copy()
        for k in range(p):
            out[:, k] += B[:, n + k]
        return out
    return basis(knots, p, n, t)


def _domain(form, p, n, knots):
    if form == "periodic":
        return 0.0, float(n)
    return float(knots[p]), float(knots[n])


# ----------------------------------------------------------------------------- evaluation
def curve_points(nb, cvs, per_span=16):
    cvs = np.asarray(cvs, float)
    n = len(cvs)
    if n < 2:
        return cvs.copy()
    p = min(nb["degree"], n - 1) if nb["form"] != "periodic" else nb["degree"]
    lo, hi = _domain(nb["form"], p, n, nb.get("knots"))
    spans = max(1, int(round(hi - lo)))
    t = np.linspace(lo, hi, spans * per_span + 1)
    B = _dir_basis(nb["form"], p, n, nb.get("knots"), t)
    P = B @ cvs
    if nb["form"] == "periodic":
        P[-1] = P[0]
    return P


def surface_grid(nb, cvs, per_span=8):
    """(P (su, sv, 3)) evaluated on a regular parameter grid."""
    nu, nv = nb["nu"], nb["nv"]
    G = np.asarray(cvs, float).reshape(nu, nv, 3)
    out = []
    Bs = []
    for d, n in (("U", nu), ("V", nv)):
        form, p = nb["form" + d], nb["degree" + d]
        lo, hi = _domain(form, p, n, nb.get("knots" + d))
        spans = max(1, int(round(hi - lo)))
        t = np.linspace(lo, hi, spans * per_span + 1)
        Bs.append(_dir_basis(form, p, n, nb.get("knots" + d), t))
    Bu, Bv = Bs
    for c in range(3):
        out.append(Bu @ G[:, :, c] @ Bv.T)
    return np.stack(out, -1)


def tessellate(m, per_span=8):
    """Shaded display of a NURBS surface: points, normals, triangles, isoparm lines (pairs of points)."""
    nb = m["nurbs"]
    S = surface_grid(nb, m["mesh"]["points"], per_span)
    su, sv = S.shape[:2]
    P = S.reshape(-1, 3)
    du = np.gradient(S, axis=0)
    dv = np.gradient(S, axis=1)
    if nb["formU"] == "periodic":
        du[0] = du[-1] = (S[1] - S[-2]) * 0.5
    if nb["formV"] == "periodic":
        dv[:, 0] = dv[:, -1] = (S[:, 1] - S[:, -2]) * 0.5
    N = np.cross(du, dv).reshape(-1, 3)
    ln = np.linalg.norm(N, axis=1)
    bad = ln < 1e-12
    if bad.any():                                  # poles: the average normal of the neighbours
        N[bad] = 0.0
    N[~bad] /= ln[~bad, None]
    if bad.any():
        idx = np.nonzero(bad)[0]
        for i in idx:
            iu, iv = divmod(i, sv)
            ring = N[[min(su - 1, max(0, iu + k)) * sv + j for k in (-1, 1) for j in range(sv)]]
            v = ring.sum(0)
            N[i] = v / (np.linalg.norm(v) or 1.0)
    T = []
    for i in range(su - 1):
        for j in range(sv - 1):
            a, b, c, d = i * sv + j, (i + 1) * sv + j, (i + 1) * sv + j + 1, i * sv + j + 1
            T.append((a, b, c)); T.append((a, c, d))
    T = np.asarray(T, np.int64).reshape(-1, 3)
    iso = []                                       # Maya draws the isoparms at the span boundaries
    for i in range(0, su, per_span):
        row = S[i]
        iso += [x for k in range(sv - 1) for x in (row[k], row[k + 1])]
    for j in range(0, sv, per_span):
        col = S[:, j]
        iso += [x for k in range(su - 1) for x in (col[k], col[k + 1])]
    return P, N, T, np.asarray(iso, float).reshape(-1, 3)


def hull_lines(m):
    """Maya's hull: lines between neighbouring CVs (pairs of point indices)."""
    nb = m["nurbs"]
    n = len(m["mesh"]["points"])
    if nb["type"] == "curve":
        pairs = [(i, i + 1) for i in range(n - 1)]
        if nb["form"] == "periodic" and n > 2:
            pairs.append((n - 1, 0))
        return pairs
    nu, nv = nb["nu"], nb["nv"]
    pairs = []
    for i in range(nu):
        for j in range(nv):
            k = i * nv + j
            if j + 1 < nv:
                pairs.append((k, k + 1))
            elif nb["formV"] == "periodic":
                pairs.append((k, i * nv))
            if i + 1 < nu:
                pairs.append((k, k + nv))
            elif nb["formU"] == "periodic":
                pairs.append((k, j))
    return pairs


# ----------------------------------------------------------------------------- fitting helpers
def _ring_factor(n, p=3):
    """Radius of the CVs of a periodic uniform cubic ring with n CVs that passes through radius 1 at its knots."""
    return 6.0 / (4.0 + 2.0 * math.cos(2.0 * math.pi / n)) if p == 3 else 1.0


def _greville(knots, p, n):
    return np.array([sum(knots[i + 1:i + p + 1]) / p for i in range(n)])


def _fit_open(fn, n, p=3, samples=200):
    """CVs (n, k) of an open clamped curve fitted to fn(s), s in 0..1 (ends interpolated)."""
    U = clamped_knots(n, p)
    s = np.linspace(0.0, 1.0, samples)
    t = s * (n - min(p, n - 1))
    B = basis(U, min(p, n - 1), n, t)
    Y = np.asarray([fn(x) for x in s], float)
    w = np.ones(samples); w[0] = w[-1] = 1e4
    C, *_ = np.linalg.lstsq(B * w[:, None], Y * w[:, None], rcond=None)
    return C, U


def _revolve(profile_cvs, sections):
    """Surface of revolution around Y: u = around (periodic), v = along the profile (rho, y)."""
    f = _ring_factor(sections)
    cv = []
    for i in range(sections):
        a = 2.0 * math.pi * i / sections
        c, s = math.cos(a), -math.sin(a)
        for rho, y in profile_cvs:
            cv.append([rho * f * c, y, rho * f * s])
    return cv


# ----------------------------------------------------------------------------- primitives
def make_primitive(kind, **params):
    """(nurbs description, CVs) of a Maya NURBS primitive (kind: nurbsSphere, nurbsCircle...)."""
    q = primitive_params(kind, 1.0, **params)
    p = 3
    if kind == "nurbsCircle":
        n = q["sections"]; f = _ring_factor(n) * q["r"]
        cvs = [[f * math.cos(2 * math.pi * i / n), 0.0, -f * math.sin(2 * math.pi * i / n)] for i in range(n)]
        return {"type": "curve", "degree": p, "form": "periodic"}, cvs
    if kind == "nurbsPlane":
        pu, pv = q["pu"], q["pv"]
        nu, nv = pu + p, pv + p
        Ku, Kv = clamped_knots(nu, p), clamped_knots(nv, p)
        gu, gv = _greville(Ku, p, nu) / pu, _greville(Kv, p, nv) / pv
        W, L = q["w"], q["w"] * q["lr"]
        cvs = [[(a - 0.5) * W, 0.0, (0.5 - b) * L] for a in gu for b in gv]
        return {"type": "surface", "degreeU": p, "degreeV": p, "formU": "open", "formV": "open",
                "nu": nu, "nv": nv, "knotsU": Ku, "knotsV": Kv}, cvs
    sec = q["sections"]
    if kind == "nurbsTorus":
        R, r = q["r"], q["r"] * q["hr"]
        sp = q["spans"]; g = _ring_factor(sp)
        prof = [(R + r * g * math.cos(2 * math.pi * j / sp), r * g * math.sin(2 * math.pi * j / sp)) for j in range(sp)]
        cvs = _revolve(prof, sec)
        return {"type": "surface", "degreeU": p, "degreeV": p, "formU": "periodic", "formV": "periodic",
                "nu": sec, "nv": sp}, cvs
    spans = q["spans"]
    nv = spans + p
    if kind == "nurbsSphere":
        r = q["r"]
        C, Kv = _fit_open(lambda s: (r * math.sin(math.pi * s), -r * math.cos(math.pi * s)), nv)
        C[0, 0] = C[-1, 0] = 0.0
    elif kind == "nurbsCylinder":
        r, h = q["r"], q["r"] * q["hr"]
        Kv = clamped_knots(nv, p); g = _greville(Kv, p, nv) / spans
        C = np.array([(r, -h / 2 + h * a) for a in g])
    elif kind == "nurbsCone":
        r, h = q["r"], q["r"] * q["hr"]
        Kv = clamped_knots(nv, p); g = _greville(Kv, p, nv) / spans
        C = np.array([(r * (1 - a), -h / 2 + h * a) for a in g])
    else:
        raise ValueError("NURBS primitives: %s" % ", ".join(PRIMITIVES))
    cvs = _revolve([tuple(x) for x in C], sec)
    return {"type": "surface", "degreeU": p, "degreeV": p, "formU": "periodic", "formV": "open",
            "nu": sec, "nv": nv, "knotsV": [float(k) for k in Kv]}, cvs


# ----------------------------------------------------------------------------- curve tools
def cv_curve(points, degree=3):
    """Maya CV Curve Tool: the clicked points are the CVs (open, clamped)."""
    P = [list(map(float, x)) for x in points]
    n = len(P)
    if n < 2:
        raise ValueError("a curve needs two points or more")
    p = min(int(degree), n - 1)
    return {"type": "curve", "degree": p, "form": "open", "knots": clamped_knots(n, p)}, P


def ep_curve(points, degree=3):
    """Maya EP Curve Tool: the curve passes through the clicked points (edit points; cubic: N + 2 CVs)."""
    Q = np.asarray(points, float)
    N = len(Q)
    if N < 2:
        raise ValueError("a curve needs two points or more")
    p = min(int(degree), 3)
    if N == 2 or p == 1:
        return cv_curve(Q, 1)
    d = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(Q, axis=0), axis=1))]
    u = d / (d[-1] or 1.0) * (N - 1)                  # Maya: one span between edit points
    U = [u[0]] * (p + 1) + list(u[1:-1]) + [u[-1]] * (p + 1)
    n = N + p - 1
    B = basis(U, p, n, u)
    rows = [B]
    # natural ends (no curvature at the ends): P0 - 2P1 + P2 = 0, Pn-1 - 2Pn-2 + Pn-3 = 0
    if n - N > 0:
        e0 = np.zeros((1, n)); e0[0, :3] = [1, -2, 1]
        e1 = np.zeros((1, n)); e1[0, -3:] = [1, -2, 1]
        extra = [e0, e1][:n - N]
        rows += extra
    A = np.vstack(rows)
    Y = np.vstack([Q, np.zeros((A.shape[0] - N, 3))])
    C = np.linalg.solve(A, Y) if A.shape[0] == A.shape[1] else np.linalg.lstsq(A, Y, rcond=None)[0]
    return {"type": "curve", "degree": p, "form": "open", "knots": [float(k) for k in U]}, C.tolist()


# ----------------------------------------------------------------------------- Maya
def maya_data(nb, cvs):
    """Maya's own lists: knots without the first and last value, periodic CVs repeated."""
    cvs = [list(map(float, c)) for c in cvs]
    if nb["type"] == "curve":
        p, n = nb["degree"], len(cvs)
        if nb["form"] == "periodic":
            return {"degree": p, "form": "periodic", "cvs": cvs + cvs[:p], "knots": periodic_knots(n, p)[1:-1]}
        return {"degree": p, "form": "open", "cvs": cvs, "knots": list(nb["knots"])[1:-1]}
    nu, nv = nb["nu"], nb["nv"]
    G = [cvs[i * nv:(i + 1) * nv] for i in range(nu)]
    out = {"degreeU": nb["degreeU"], "degreeV": nb["degreeV"], "formU": nb["formU"], "formV": nb["formV"]}
    if nb["formV"] == "periodic":
        G = [row + row[:nb["degreeV"]] for row in G]
    if nb["formU"] == "periodic":
        G = G + G[:nb["degreeU"]]
    out["cvs"] = [c for row in G for c in row]          # u-major: all of v for each u
    out["nu"], out["nv"] = len(G), len(G[0])
    for d, n in (("U", nu), ("V", nv)):
        if nb["form" + d] == "periodic":
            out["knots" + d] = periodic_knots(n, nb["degree" + d])[1:-1]
        else:
            out["knots" + d] = list(nb["knots" + d])[1:-1]
    return out
