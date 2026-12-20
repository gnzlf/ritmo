"""UVs of the polygon models made in toolanim (Maya: UV menu and UV Editor).

A model's mesh dict carries Maya's map1:
    "uvs": [[u, v], ...]                 the UV points
    "fuv": [[uv id per face corner], ...]  parallel to "faces" (shared ids = connected UVs, a shell)

Projections (planar / cylindrical / spherical / automatic) act on some faces and cut them into their own
shells, like Maya. Cut / Sew / Move and Sew / Merge rebuild which corners share a UV. Unfold is least squares
conformal maps (Maya's Unfold3D gives similar results on clean shells); Layout packs shells in 0-1 keeping
the same texel density.
"""
import math

import numpy as np


# ----------------------------------------------------------------------------- data
def valid(md):
    uv, fuv, F = md.get("uvs"), md.get("fuv"), md.get("faces") or []
    return (bool(uv) and fuv is not None and len(fuv) == len(F)
            and all(len(a) == len(b) for a, b in zip(fuv, F)))


def arrays(md):
    return np.asarray(md["uvs"], float).reshape(-1, 2), [list(map(int, f)) for f in md["fuv"]]


def points(md):
    return np.asarray(md["points"], float).reshape(-1, 3)


def _store(md, uvs, fuv):
    """Write back, dropping UV points no face uses."""
    uvs = np.asarray(uvs, float).reshape(-1, 2)
    used = sorted({i for f in fuv for i in f})
    remap = {o: n for n, o in enumerate(used)}
    md["uvs"] = np.round(uvs[used], 6).tolist() if used else []
    md["fuv"] = [[remap[i] for i in f] for f in fuv]


def _newell(P):
    n = np.zeros(3)
    for i in range(len(P)):
        a, b = P[i], P[(i + 1) % len(P)]
        n += [(a[1] - b[1]) * (a[2] + b[2]), (a[2] - b[2]) * (a[0] + b[0]), (a[0] - b[0]) * (a[1] + b[1])]
    L = np.linalg.norm(n)
    return n / L if L > 1e-12 else np.array([0.0, 1.0, 0.0])


def _set_corners(md, corner):
    """corner: {face: [(u, v) per corner]} -> those faces get new UVs (welded per vertex within them)."""
    F = md["faces"]
    if valid(md):
        uvs, fuv = arrays(md)
        uvs = [list(x) for x in uvs]
    else:                                             # no UVs yet: every face must be given
        uvs, fuv = [], [[] for _ in F]
    key = {}
    for fi, cs in corner.items():
        ids = []
        for v, (u, w) in zip(F[fi], cs):
            k = (v, round(float(u), 6), round(float(w), 6))
            if k not in key:
                key[k] = len(uvs)
                uvs.append([float(u), float(w)])
            ids.append(key[k])
        fuv[fi] = ids
    _store(md, uvs, fuv)


def face_uv_area(uvs, f):
    q = uvs[f]
    return 0.5 * float(np.sum(q[:, 0] * np.roll(q[:, 1], -1) - np.roll(q[:, 0], -1) * q[:, 1]))


def face_area(P, f):
    q = P[f]
    return 0.5 * float(np.linalg.norm(np.sum(np.cross(q, np.roll(q, -1, axis=0)), axis=0)))


def shells(md):
    """[(uv ids set, [faces])]: UV pieces connected through shared UV ids (Maya: UV shells)."""
    uvs, fuv = arrays(md)
    parent = list(range(len(uvs)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    for f in fuv:
        for i in f[1:]:
            ra, rb = find(f[0]), find(i)
            if ra != rb:
                parent[rb] = ra
    out = {}
    for fi, f in enumerate(fuv):
        r = find(f[0]) if f else -1
        s = out.setdefault(r, (set(), []))
        s[0].update(f)
        s[1].append(fi)
    return list(out.values())


# ----------------------------------------------------------------------------- projections
def _fit(cs, keep_ratio=True, box=(0.0, 0.0, 1.0, 1.0)):
    """Scale corner UVs {face: [(u, v)]} into box (Maya projections fit to 0-1)."""
    allc = np.array([c for cc in cs.values() for c in cc], float).reshape(-1, 2)
    if not len(allc):
        return cs
    lo, hi = allc.min(0), allc.max(0)
    span = np.maximum(hi - lo, 1e-9)
    bw, bh = box[2] - box[0], box[3] - box[1]
    if keep_ratio:
        s = min(bw / span[0], bh / span[1])
        sc = np.array([s, s])
        off = np.array([box[0], box[1]]) + (np.array([bw, bh]) - span * s) / 2
    else:
        sc = np.array([bw, bh]) / span
        off = np.array([box[0], box[1]])
    return {fi: [tuple((np.asarray(c) - lo) * sc + off) for c in cc] for fi, cc in cs.items()}


def _basis(n):
    n = np.asarray(n, float)
    n = n / (np.linalg.norm(n) or 1.0)
    ax = int(np.argmax(np.abs(n)))
    if ax == 1:                                       # Maya: planar Y -> U along X, V along -Z
        u = np.array([1.0, 0.0, 0.0]) if n[1] > 0 else np.array([1.0, 0.0, 0.0])
        v = np.cross(n, u)
    else:
        up = np.array([0.0, 1.0, 0.0])
        u = np.cross(up, n)
        u /= np.linalg.norm(u) or 1.0
        v = np.cross(n, u)
    v /= np.linalg.norm(v) or 1.0
    u = np.cross(v, n)
    return u, v


def planar(md, faces=None, axis="best", fit=True):
    """Maya: UV > Planar (X / Y / Z / best plane = average normal of the faces)."""
    P, F = points(md), md["faces"]
    faces = list(range(len(F))) if faces is None else list(faces)
    if not faces:
        return
    if axis in ("x", "y", "z"):
        n = np.eye(3)["xyz".index(axis)]
    else:
        n = np.sum([_newell(P[F[fi]]) * max(face_area(P, F[fi]), 1e-9) for fi in faces], axis=0)
        if np.linalg.norm(n) < 1e-9:
            n = np.array([0.0, 1.0, 0.0])
    u, v = _basis(n)
    cs = {fi: [(float(P[i] @ u), float(P[i] @ v)) for i in F[fi]] for fi in faces}
    _set_corners(md, _fit(cs) if fit else cs)


def _wrap(us, poles=()):
    """Angles as 0-1 U around a seam: a face crossing it goes past 1; pole corners take the face's mean."""
    us = list(us)
    real = [i for i in range(len(us)) if i not in poles]
    if real and max(us[i] for i in real) - min(us[i] for i in real) > 0.5:
        for i in real:
            if us[i] < 0.5:
                us[i] += 1.0
    if poles and real:
        m = sum(us[i] for i in real) / len(real)
        for i in poles:
            us[i] = m
    return us


def _ang(x, z):
    return (math.atan2(-z, x) / (2 * math.pi)) % 1.0


def cylindrical(md, faces=None, center=None, v_range=(0.0, 1.0), caps=False):
    """Maya: UV > Cylindrical (around Y through the faces' centre). caps: flat faces facing +-Y get circles."""
    P, F = points(md), md["faces"]
    faces = list(range(len(F))) if faces is None else list(faces)
    if not faces:
        return
    vs = sorted({i for fi in faces for i in F[fi]})
    c = P[vs].mean(0) if center is None else np.asarray(center, float)
    y0, y1 = P[vs, 1].min(), P[vs, 1].max()
    h = max(y1 - y0, 1e-9)
    rad = max(float(np.max(np.hypot(P[vs, 0] - c[0], P[vs, 2] - c[2]))), 1e-9)
    cs = {}
    for fi in faces:
        f = F[fi]
        n = _newell(P[f])
        if caps and abs(n[1]) > 0.99:
            cy = 0.84375 if n[1] > 0 else 0.15625
            sgn = 1.0 if n[1] > 0 else -1.0
            cs[fi] = [(0.5 + 0.15625 * (P[i, 0] - c[0]) / rad, cy - sgn * 0.15625 * (P[i, 2] - c[2]) / rad) for i in f]
            continue
        poles = [k for k, i in enumerate(f) if math.hypot(P[i, 0] - c[0], P[i, 2] - c[2]) < 1e-6 * rad]
        us = _wrap([_ang(P[i, 0] - c[0], P[i, 2] - c[2]) for i in f], poles)
        cs[fi] = [(us[k], v_range[0] + (v_range[1] - v_range[0]) * (P[i, 1] - y0) / h) for k, i in enumerate(f)]
    _set_corners(md, cs)


def spherical(md, faces=None, center=None):
    """Maya: UV > Spherical (around Y, latitude as V)."""
    P, F = points(md), md["faces"]
    faces = list(range(len(F))) if faces is None else list(faces)
    if not faces:
        return
    vs = sorted({i for fi in faces for i in F[fi]})
    c = P[vs].mean(0) if center is None else np.asarray(center, float)
    cs = {}
    for fi in faces:
        f = F[fi]
        d = P[f] - c
        rr = np.hypot(d[:, 0], d[:, 2])
        scale = max(float(np.linalg.norm(d, axis=1).max()), 1e-9)
        poles = [k for k in range(len(f)) if rr[k] < 1e-6 * scale]
        us = _wrap([_ang(x, z) for x, _y, z in d], poles)
        cs[fi] = [(us[k], math.atan2(d[k, 1], rr[k]) / math.pi + 0.5) for k in range(len(f))]
    _set_corners(md, cs)


def _face_adjacency(F, faces):
    sel = set(faces)
    em = {}
    for fi in faces:
        f = F[fi]
        for k in range(len(f)):
            e = (min(f[k], f[(k + 1) % len(f)]), max(f[k], f[(k + 1) % len(f)]))
            em.setdefault(e, []).append(fi)
    adj = {fi: set() for fi in sel}
    for fs in em.values():
        for a in fs:
            for b in fs:
                if a != b:
                    adj[a].add(b)
    return adj


def automatic(md, faces=None, pad=0.02):
    """Maya: UV > Automatic: faces grouped by the closest of 6 directions, each group projected flat (world
    size), then laid out in 0-1."""
    P, F = points(md), md["faces"]
    faces = list(range(len(F))) if faces is None else list(faces)
    if not faces:
        return
    dirs = np.vstack([np.eye(3), -np.eye(3)])
    group = {fi: int(np.argmax(dirs @ _newell(P[F[fi]]))) for fi in faces}
    adj = _face_adjacency(F, faces)
    seen, cs = set(), {}
    for fi in faces:
        if fi in seen:
            continue
        comp, stack = [], [fi]
        seen.add(fi)
        while stack:
            a = stack.pop()
            comp.append(a)
            for b in adj[a]:
                if b not in seen and group[b] == group[fi]:
                    seen.add(b)
                    stack.append(b)
        u, v = _basis(dirs[group[fi]])
        for a in comp:
            cs[a] = [(float(P[i] @ u), float(P[i] @ v)) for i in F[a]]
    _set_corners(md, cs)
    # each group became its own shell (welded per vertex only inside a face group): cut them apart
    rebuild(md, cut=_group_borders(F, faces, group))
    layout(md, faces=faces, pad=pad)


def _group_borders(F, faces, group):
    em = {}
    for fi in faces:
        f = F[fi]
        for k in range(len(f)):
            e = (min(f[k], f[(k + 1) % len(f)]), max(f[k], f[(k + 1) % len(f)]))
            em.setdefault(e, []).append(fi)
    return {e for e, fs in em.items() if len({group[x] for x in fs}) > 1}


# ----------------------------------------------------------------------------- Maya default UVs of primitives
def default_for(kind, md):
    """UVs like Maya's primitives: plane fills 0-1, cube as a cross, cylinder / cone sides and cap circles,
    sphere spherical, torus wrapped both ways."""
    P, F = points(md), md["faces"]
    if not F:
        return
    if kind == "plane":
        cs = {fi: [(P[i, 0], -P[i, 2]) for i in f] for fi, f in enumerate(F)}
        _set_corners(md, _fit(cs, keep_ratio=False))
    elif kind == "cube":
        lo, hi = P.min(0), P.max(0)
        span = np.maximum(hi - lo, 1e-9)
        N = lambda p: (p - lo) / span                 # 0-1 in each axis
        cells = {(2, 1): (1, 1, lambda q: (q[0], q[1])),          # front: below top, above bottom
                 (1, 1): (1, 2, lambda q: (q[0], 1 - q[2])),      # top
                 (2, -1): (1, 3, lambda q: (q[0], 1 - q[1])),     # back
                 (1, -1): (1, 0, lambda q: (q[0], q[2])),         # bottom
                 (0, 1): (2, 1, lambda q: (1 - q[2], q[1])),      # right
                 (0, -1): (0, 1, lambda q: (q[2], q[1]))}         # left
        cs = {}
        for fi, f in enumerate(F):
            n = _newell(P[f])
            ax = int(np.argmax(np.abs(n)))
            col, row, fn = cells[(ax, 1 if n[ax] > 0 else -1)]
            cs[fi] = [(0.125 + 0.25 * (col + fn(N(P[i]))[0]), 0.25 * (row + fn(N(P[i]))[1])) for i in f]
        _set_corners(md, cs)
    elif kind == "cylinder":
        cylindrical(md, center=[0.0, 0.0, 0.0], v_range=(0.3125, 0.6875), caps=True)
    elif kind == "cone":
        cylindrical(md, center=[0.0, 0.0, 0.0], v_range=(0.5, 1.0), caps=True)
        uvs, fuv = arrays(md)                        # the base circle sits below the sides
        for fi, f in enumerate(F):
            if abs(_newell(P[f])[1]) > 0.99:
                for k in fuv[fi]:
                    uvs[k, 1] = 0.25 + (uvs[k, 1] - 0.15625) * 1.5
                    uvs[k, 0] = 0.5 + (uvs[k, 0] - 0.5) * 1.5
        _store(md, uvs, fuv)
    elif kind == "sphere":
        spherical(md, center=[0.0, 0.0, 0.0])
    elif kind == "torus":
        R = float(np.mean(np.hypot(P[:, 0], P[:, 2])))
        cs = {}
        for fi, f in enumerate(F):
            us = _wrap([_ang(P[i, 0], P[i, 2]) for i in f])
            vs = _wrap([(math.atan2(P[i, 1], math.hypot(P[i, 0], P[i, 2]) - R) / (2 * math.pi)) % 1.0 for i in f])
            cs[fi] = list(zip(us, vs))
        _set_corners(md, cs)
    else:
        automatic(md)


def ensure(md):
    if md.get("faces") and not valid(md):
        automatic(md)


def carry(old, new):
    """A modelling operation made `new` (without UVs) from `old`: faces still there (same corner positions)
    keep their UVs; new faces get an automatic projection, placed in the next tile (U 1-2) to lay out."""
    if not new.get("faces") or valid(new):
        return
    if not valid(old):
        automatic(new)
        return
    Po, Pn = points(old), points(new)
    ouv, ofuv = arrays(old)
    rk = lambda p: (round(float(p[0]), 5), round(float(p[1]), 5), round(float(p[2]), 5))
    look = {}
    for fi, f in enumerate(old["faces"]):
        look.setdefault(frozenset(rk(Po[i]) for i in f), (f, ofuv[fi]))
    cs, rest = {}, []
    for fi, f in enumerate(new["faces"]):
        hit = look.get(frozenset(rk(Pn[i]) for i in f))
        if hit is not None and len(hit[0]) == len(f):
            pos = {rk(Po[i]): ouv[k] for i, k in zip(hit[0], hit[1])}
            cs[fi] = [tuple(pos[rk(Pn[i])]) for i in f]
        else:
            rest.append(fi)
    if not cs:
        automatic(new)
        return
    # same corners keep their old UV ids (connection) too: weld through the old id
    new["uvs"], new["fuv"] = [], [[] for _ in new["faces"]]
    uvs, key = [], {}
    for fi, c in cs.items():
        ids = []
        for i, uv in zip(new["faces"][fi], c):
            k = (i, round(uv[0], 6), round(uv[1], 6))
            if k not in key:
                key[k] = len(uvs)
                uvs.append(list(uv))
            ids.append(key[k])
        new["fuv"][fi] = ids
    for fi in rest:                                   # placeholders, projected just below
        new["fuv"][fi] = [0] * len(new["faces"][fi])
    new["uvs"] = uvs
    if rest:
        automatic(new, faces=rest)
        u2, f2 = arrays(new)
        ids = sorted({i for fi in rest for i in f2[fi]})
        u2[ids, 0] += 1.0
        _store(new, u2, f2)


# ----------------------------------------------------------------------------- cut / sew / merge
def mesh_edge(F, fi, k):
    f = F[fi]
    a, b = f[k], f[(k + 1) % len(f)]
    return (min(a, b), max(a, b))


def rebuild(md, cut=(), sew=(), move_sew=False):
    """Which face corners share a UV, again: corners of one vertex join across an edge unless it is cut; sewn
    edges join them even if they had different UVs (averaged, or the smaller shell moved onto the other)."""
    uvs, fuv = arrays(md)
    F = md["faces"]
    cut, sew = set(cut), set(sew)
    corners = [(fi, k) for fi, f in enumerate(F) for k in range(len(f))]
    cid = {c: i for i, c in enumerate(corners)}
    parent = list(range(len(corners)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra
    em = {}
    for fi, f in enumerate(F):
        for k in range(len(f)):
            em.setdefault(mesh_edge(F, fi, k), []).append((fi, k))
    if move_sew and sew:
        uvs = _move_for_sew(md, uvs, fuv, em, sew)
    for e, occ in em.items():
        if e in cut:
            continue
        for x in range(len(occ)):
            for y in range(x + 1, len(occ)):
                (f1, k1), (f2, k2) = occ[x], occ[y]
                for v in e:
                    c1 = cid[(f1, F[f1].index(v))]
                    c2 = cid[(f2, F[f2].index(v))]
                    if e in sew or fuv[f1][F[f1].index(v)] == fuv[f2][F[f2].index(v)]:
                        union(c1, c2)
    groups = {}
    for i, (fi, k) in enumerate(corners):
        groups.setdefault(find(i), []).append(uvs[fuv[fi][k]])
    newid = {r: n for n, r in enumerate(groups)}
    nu = [np.mean(groups[r], axis=0).tolist() for r in groups]
    nf = [[newid[find(cid[(fi, k)])] for k in range(len(f))] for fi, f in enumerate(F)]
    _store(md, nu, nf)


def _move_for_sew(md, uvs, fuv, em, sew):
    """Maya Move and Sew: the smaller shell is moved / rotated / scaled onto the other along the sewn edges."""
    sh = shells(md)
    of = {}
    for si, (_ids, fs) in enumerate(sh):
        for fi in fs:
            of[fi] = si
    F = md["faces"]
    pairs = {}
    for e in sew:
        occ = em.get(e, [])
        if len(occ) != 2:
            continue
        (f1, _), (f2, _) = occ
        s1, s2 = of[f1], of[f2]
        if s1 == s2:
            continue
        if len(sh[s1][1]) < len(sh[s2][1]):
            f1, f2, s1, s2 = f2, f1, s2, s1
        for v in e:
            pairs.setdefault((s2, s1), []).append((uvs[fuv[f2][F[f2].index(v)]], uvs[fuv[f1][F[f1].index(v)]]))
    uvs = uvs.copy()
    for (sb, _sa), pr in pairs.items():
        zb = np.array([complex(*p[0]) for p in pr])
        za = np.array([complex(*p[1]) for p in pr])
        mb, ma = zb.mean(), za.mean()
        db, da = zb - mb, za - ma
        den = np.sum(np.abs(db) ** 2)
        s = np.sum(da * np.conj(db)) / den if den > 1e-14 else 1.0
        ids = sorted(sh[sb][0])
        z = uvs[ids, 0] + 1j * uvs[ids, 1]
        z = (z - mb) * s + ma
        uvs[ids, 0], uvs[ids, 1] = z.real, z.imag
    return uvs


def merge(md, ids, tol=0.01):
    """Maya Merge UVs: UVs of one vertex closer than tol become one."""
    uvs, fuv = arrays(md)
    F = md["faces"]
    ids = set(ids)
    by_v = {}
    for fi, f in enumerate(F):
        for k, v in enumerate(f):
            if fuv[fi][k] in ids:
                by_v.setdefault(v, set()).add(fuv[fi][k])
    remap = {}
    for v, s in by_v.items():
        s = sorted(s)
        for i in s:
            if i in remap:
                continue
            grp = [j for j in s if j not in remap and np.linalg.norm(uvs[i] - uvs[j]) <= tol]
            c = uvs[grp].mean(0)
            for j in grp:
                remap[j] = i
            uvs[i] = c
    _store(md, uvs, [[remap.get(i, i) for i in f] for f in fuv])


def split_faces(md, faces):
    """Maya: Cut UVs around the faces (Create UV Shell): they become their own shell."""
    faces = set(faces)
    F = md["faces"]
    em = {}
    for fi, f in enumerate(F):
        for k in range(len(f)):
            em.setdefault(mesh_edge(F, fi, k), set()).add(fi)
    rebuild(md, cut={e for e, fs in em.items() if (fs & faces) and (fs - faces)})


# ----------------------------------------------------------------------------- unfold (LSCM) / layout
def unfold(md, ids=None, iters=3000):
    """Maya Unfold on the shells holding ids (all when None): least squares conformal map, started from the
    current UVs, kept at the same size and place."""
    uvs, fuv = arrays(md)
    P, F = points(md), md["faces"]
    for sids, sf in shells(md):
        if ids is not None and not (sids & set(ids)):
            continue
        loc = sorted(sids)
        if len(loc) < 3:
            continue
        li = {g: i for i, g in enumerate(loc)}
        rows, cols, vals = [], [], []
        r = 0
        for fi in sf:
            f, q = F[fi], fuv[fi]
            for k in range(1, len(f) - 1):
                tri = (0, k, k + 1)
                p = [P[f[t]] for t in tri]
                e1 = p[1] - p[0]
                L1 = np.linalg.norm(e1)
                nrm = np.cross(e1, p[2] - p[0])
                A2 = np.linalg.norm(nrm)
                if L1 < 1e-12 or A2 < 1e-14:
                    continue
                x = e1 / L1
                y = np.cross(nrm / A2, x)
                z = [0j, complex(L1, 0.0), complex(float((p[2] - p[0]) @ x), float((p[2] - p[0]) @ y))]
                sq = math.sqrt(A2)
                for j in range(3):
                    W = (z[(j + 2) % 3] - z[(j + 1) % 3]) / sq
                    c = li[q[tri[j]]]
                    # real: a u - b v ; imag: b u + a v
                    rows += [r, r, r + 1, r + 1]
                    cols += [2 * c, 2 * c + 1, 2 * c, 2 * c + 1]
                    vals += [W.real, -W.imag, W.imag, W.real]
                r += 2
        if not r:
            continue
        rows, cols, vals = np.array(rows), np.array(cols), np.array(vals)
        n = 2 * len(loc)
        U0 = uvs[loc].copy()
        x0 = U0.reshape(-1)
        # pins: the two UVs farthest apart in 3D (through any of their vertices)
        vpos = {}
        for fi in sf:
            for v, g in zip(F[fi], fuv[fi]):
                vpos.setdefault(g, P[v])
        X = np.array([vpos[g] for g in loc])
        a = int(np.argmax(np.linalg.norm(X - X[0], axis=1)))
        b = int(np.argmax(np.linalg.norm(X - X[a], axis=1)))
        if a == b:
            continue
        pin = np.zeros(n, bool)
        pin[[2 * a, 2 * a + 1, 2 * b, 2 * b + 1]] = True
        # pins placed at their 3D distance along the current direction (shell rescaled after)
        d0 = U0[b] - U0[a]
        L = np.linalg.norm(d0)
        d0 = d0 / L if L > 1e-12 else np.array([1.0, 0.0])
        xp = x0.copy()
        xp[2 * b:2 * b + 2] = U0[a] + d0 * np.linalg.norm(X[b] - X[a])
        m = int(rows.max()) + 1
        Av = lambda xx: np.bincount(rows, vals * xx[cols], minlength=m)
        ATv = lambda yy: np.bincount(cols, vals * yy[rows], minlength=n)
        free = ~pin
        bvec = -Av(np.where(pin, xp, 0.0))
        xf = np.where(free, xp, 0.0)
        # CGLS on the free unknowns
        res = bvec - Av(xf)
        s = ATv(res) * free
        pdir = s.copy()
        gamma = s @ s
        tol = 1e-12 * max(gamma, 1e-30)
        for _ in range(iters):
            q = Av(pdir)
            qq = q @ q
            if qq < 1e-30:
                break
            alpha = gamma / qq
            xf += alpha * pdir
            res -= alpha * q
            s = ATv(res) * free
            g2 = s @ s
            if g2 < tol:
                break
            pdir = s + (g2 / gamma) * pdir
            gamma = g2
        Xn = np.where(pin, xp, xf).reshape(-1, 2)
        # orientation like before, same area and centre as before
        sa = sum(face_uv_area(np.vstack([uvs, Xn]), [len(uvs) + li[g] for g in fuv[fi]]) for fi in sf)
        sb = sum(face_uv_area(uvs, fuv[fi]) for fi in sf)
        if sa * sb < 0:
            Xn[:, 0] = -Xn[:, 0]
            sa = -sa
        k = math.sqrt(abs(sb) / abs(sa)) if abs(sa) > 1e-14 and abs(sb) > 1e-14 else 1.0
        c0 = U0.mean(0)
        uvs[loc] = (Xn - Xn.mean(0)) * k + c0
    _store(md, uvs, fuv)


def layout(md, faces=None, pad=0.02, box=(0.0, 0.0, 1.0, 1.0)):
    """Maya Layout: the shells (of faces, or all) scaled to one texel density and packed in rows in 0-1."""
    uvs, fuv = arrays(md)
    P, F = points(md), md["faces"]
    sel = None if faces is None else set(faces)
    items = []
    for sids, sf in shells(md):
        if sel is not None and not (set(sf) & sel):
            continue
        a3 = sum(face_area(P, F[fi]) for fi in sf)
        a2 = abs(sum(face_uv_area(uvs, fuv[fi]) for fi in sf))
        ids = sorted(sids)
        q = uvs[ids]
        if a2 < 1e-14:
            continue
        q = (q - q.min(0)) * math.sqrt(max(a3, 1e-14) / a2)
        w, h = q.max(0)
        if w > h * 1.05:                             # stand them up: rows pack better
            q = np.c_[q[:, 1], w - q[:, 0]]
            w, h = h, w
        items.append([ids, q, w, h])
    if not items:
        return
    total = sum(w * h for _, _, w, h in items)
    W = max(math.sqrt(total) * 1.15, max(w for _, _, w, _ in items))
    gap = pad * W
    items.sort(key=lambda it: -it[3])
    x = y = rowh = 0.0
    maxw = 0.0
    for it in items:
        if x > 0 and x + it[2] > W:
            x, y, rowh = 0.0, y + rowh + gap, 0.0
        it.append((x, y))
        x += it[2] + gap
        rowh = max(rowh, it[3])
        maxw = max(maxw, x - gap)
    H = y + rowh
    s = min((box[2] - box[0]) * (1 - 2 * pad) / max(maxw, 1e-12), (box[3] - box[1]) * (1 - 2 * pad) / max(H, 1e-12))
    for ids, q, _w, _h, (ox, oy) in items:
        uvs[ids] = (q + [ox, oy]) * s + [box[0] + pad * (box[2] - box[0]), box[1] + pad * (box[3] - box[1])]
    _store(md, uvs, fuv)


def tile_of(uv):
    """Maya UDIM number of a UV position (1001 + U tile + 10 * V tile; U tiles 0-9)."""
    tu = min(9, max(0, int(math.floor(uv[0]))))
    return 1001 + tu + 10 * max(0, int(math.floor(uv[1])))


def tile_origin(md, faces=None):
    """Lower-left corner of the tile the faces' UVs are in (by their centre), or None without UVs."""
    if not valid(md):
        return None
    uvs, fuv = arrays(md)
    ids = sorted({i for fi in (range(len(fuv)) if faces is None else faces) for i in fuv[fi]})
    if not ids:
        return None
    return np.floor(uvs[ids].mean(0))


def shift_faces(md, faces, d):
    uvs, fuv = arrays(md)
    ids = sorted({i for fi in (range(len(fuv)) if faces is None else faces) for i in fuv[fi]})
    uvs[ids] += np.asarray(d, float)
    _store(md, uvs, fuv)


def in_tile(md, faces, fn):
    """Run a projection that fits in 0-1 and put the result back in the UDIM tile the faces were in."""
    o = tile_origin(md, faces)
    fn()
    if o is not None and np.any(o != 0):
        if faces is None:
            shift_faces(md, None, o)
        else:
            shift_faces(md, faces, o)


def layout_tiles(md, faces=None, pad=0.02):
    """Layout keeping UDIM tiles: every shell stays in the tile its centre is in, packed there."""
    uvs, fuv = arrays(md)
    sel = None if faces is None else set(faces)
    by_tile = {}
    for _ids, sf in shells(md):
        if sel is not None and not (set(sf) & sel):
            continue
        c = np.floor(uvs[sorted(_ids)].mean(0))
        by_tile.setdefault((int(c[0]), int(c[1])), []).extend(sf)
    for (tu, tv), fs in by_tile.items():
        layout(md, faces=fs, pad=pad, box=(tu, tv, tu + 1.0, tv + 1.0))


def tiles_used(md):
    if not valid(md):
        return set()
    uvs, fuv = arrays(md)
    return {tile_of(uvs[f].mean(0)) for f in fuv if f}


def normalize(md, ids, each=True):
    """Maya Normalize: fit the UVs (each shell on its own, or all together) to 0-1 keeping the ratio."""
    uvs, fuv = arrays(md)
    ids = set(ids)
    groups = [sorted(s & ids) for s, _ in shells(md) if s & ids] if each else [sorted(ids)]
    for g in groups:
        q = uvs[g]
        lo, hi = q.min(0), q.max(0)
        s = 1.0 / max(float((hi - lo).max()), 1e-12)
        uvs[g] = (q - lo) * s + np.floor(q.mean(0))     # stays in its UDIM tile
    _store(md, uvs, fuv)
