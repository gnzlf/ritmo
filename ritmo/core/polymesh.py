"""Polygon meshes made in toolanim (Maya polygon primitives and basic hard-surface modelling).

A mesh is points (n, 3) and faces (lists of point indices, counter-clockwise seen from outside, like Maya).
Operations return new meshes (undo keeps the old ones):

* primitives: cube, plane, cylinder, cone, sphere, torus (Maya default proportions, any subdivisions)
* extrude faces (moved along their normals, Maya: Edit Mesh > Extrude), inset
* insert edge loop (split a ring of quads), delete faces, merge vertices, mirror, bevel (chamfer) edges
* smooth (Catmull-Clark, Maya smooth mesh preview)
* render data: triangles with corner normals hardened above a crease angle (hard edges stay sharp)
"""
import math

import numpy as np


class PolyMesh:
    def __init__(self, points, faces, uvs=None, fuv=None):
        self.points = np.asarray(points, float).reshape(-1, 3)
        self.faces = [list(map(int, f)) for f in faces]
        self.uvs = None if uvs is None else np.asarray(uvs, float).reshape(-1, 2)   # Maya map1
        self.fuv = None if fuv is None else [list(map(int, f)) for f in fuv]

    def has_uvs(self):
        return (self.uvs is not None and self.fuv is not None and len(self.uvs) and len(self.fuv) == len(self.faces)
                and all(len(a) == len(b) for a, b in zip(self.fuv, self.faces)))

    def copy(self):
        # operations change the faces: UVs are carried over by the scene (ritmo.core.uvs.carry)
        return PolyMesh(self.points.copy(), [list(f) for f in self.faces])

    def to_dict(self):
        d = {"points": np.round(self.points, 6).tolist(), "faces": self.faces}
        if self.has_uvs():
            d["uvs"] = np.round(self.uvs, 6).tolist()
            d["fuv"] = self.fuv
        return d

    @classmethod
    def from_dict(cls, d):
        from .uvs import valid
        if valid(d):
            return cls(d["points"], d["faces"], d["uvs"], d["fuv"])
        return cls(d["points"], d["faces"])

    def corner_uvs(self):
        """UV of every face corner in face order (what triangles() emits), or None."""
        if not self.has_uvs():
            return None
        return self.uvs[[i for f in self.fuv for i in f]].astype(np.float32).reshape(-1, 2)

    # ------------------------------------------------------------------ topology helpers
    def edges(self):
        """Unique edges (a, b) with a < b."""
        es = set()
        for f in self.faces:
            for i in range(len(f)):
                a, b = f[i], f[(i + 1) % len(f)]
                es.add((min(a, b), max(a, b)))
        return sorted(es)

    def edge_faces(self):
        m = {}
        for fi, f in enumerate(self.faces):
            for i in range(len(f)):
                a, b = f[i], f[(i + 1) % len(f)]
                m.setdefault((min(a, b), max(a, b)), []).append(fi)
        return m

    def face_normal(self, fi):
        P = self.points[self.faces[fi]]
        n = np.zeros(3)
        for i in range(len(P)):                       # Newell's method (any polygon)
            a, b = P[i], P[(i + 1) % len(P)]
            n += [(a[1] - b[1]) * (a[2] + b[2]), (a[2] - b[2]) * (a[0] + b[0]), (a[0] - b[0]) * (a[1] + b[1])]
        L = np.linalg.norm(n)
        return n / L if L > 1e-12 else n

    def face_center(self, fi):
        return self.points[self.faces[fi]].mean(0)

    # ------------------------------------------------------------------ render data
    def triangles(self, crease_deg=40.0):
        """(positions (m, 3), normals (m, 3), triangle indices (k, 3), tri -> face) with corners unwelded
        where faces meet at more than crease_deg (Maya: hard / soft edges)."""
        fn = np.array([self.face_normal(i) for i in range(len(self.faces))]) if self.faces else np.zeros((0, 3))
        vf = {}
        for fi, f in enumerate(self.faces):
            for v in f:
                vf.setdefault(v, []).append(fi)
        cos_c = math.cos(math.radians(crease_deg))
        pos, nrm, tris, owner = [], [], [], []
        for fi, f in enumerate(self.faces):
            base = len(pos)
            for v in f:
                acc = np.zeros(3)
                for g in vf[v]:
                    if np.dot(fn[g], fn[fi]) >= cos_c:
                        acc += fn[g]
                L = np.linalg.norm(acc)
                pos.append(self.points[v]); nrm.append(acc / L if L > 1e-12 else fn[fi])
            for k in range(1, len(f) - 1):                # fan (faces are convex in hard-surface work)
                tris.append([base, base + k, base + k + 1]); owner.append(fi)
        return (np.asarray(pos, np.float32).reshape(-1, 3), np.asarray(nrm, np.float32).reshape(-1, 3),
                np.asarray(tris, np.uint32).reshape(-1, 3), np.asarray(owner, np.int64))


# ============================================================================ primitives (Maya defaults)
# Maya's construction history (Channel Box INPUTS): node type and its attributes -> primitive parameters
INPUTS = {
    "cube": ("polyCube", [("width", "w", 1.0), ("height", "h", 1.0), ("depth", "d", 1.0),
                          ("subdivisionsWidth", "sx", 1), ("subdivisionsHeight", "sy", 1), ("subdivisionsDepth", "sz", 1)]),
    "plane": ("polyPlane", [("width", "w", 1.0), ("height", "h", 1.0),
                            ("subdivisionsWidth", "sx", 10), ("subdivisionsHeight", "sy", 10)]),
    "cylinder": ("polyCylinder", [("radius", "r", 1.0), ("height", "h", 2.0),
                                  ("subdivisionsAxis", "sa", 20), ("subdivisionsHeight", "sh", 1)]),
    "cone": ("polyCone", [("radius", "r", 1.0), ("height", "h", 2.0), ("subdivisionsAxis", "sa", 20)]),
    "sphere": ("polySphere", [("radius", "r", 1.0), ("subdivisionsAxis", "sa", 20), ("subdivisionsHeight", "sh", 20)]),
    "torus": ("polyTorus", [("radius", "R", 1.0), ("sectionRadius", "r", 0.5),
                            ("subdivisionsAxis", "sa", 20), ("subdivisionsHeight", "sh", 20)]),
}
LENGTHS = {"w", "h", "d", "r", "R"}
MIN_DIVS = {"sx": 1, "sy": 1, "sz": 1, "sa": 3, "sh": 1}


def primitive_params(kind, size=1.0, **params):
    """Full parameter set of a primitive (Maya defaults, lengths times size, overrides)."""
    out = {}
    for _attr, key, dv in INPUTS[kind][1]:
        v = params.get(key, dv * size if key in LENGTHS else dv)
        out[key] = int(max(MIN_DIVS.get(key, 1), round(v))) if isinstance(dv, int) else float(v)
    if kind == "sphere":
        out["sh"] = max(2, out["sh"])
    return out


def cube(w=1.0, h=1.0, d=1.0, sx=1, sy=1, sz=1):
    sx, sy, sz = max(1, int(sx)), max(1, int(sy)), max(1, int(sz))
    pts, idx, faces = [], {}, []

    def P(x, y, z):
        k = (round(x, 9), round(y, 9), round(z, 9))
        if k not in idx:
            idx[k] = len(pts); pts.append([x, y, z])
        return idx[k]
    hw, hh, hd = w / 2, h / 2, d / 2
    # (normal axis, sign, u axis, v axis, nu, nv)
    for ax, sg, ua, va, nu, nv in ((2, 1, 0, 1, sx, sy), (2, -1, 1, 0, sy, sx), (0, 1, 1, 2, sy, sz),
                                   (0, -1, 2, 1, sz, sy), (1, 1, 2, 0, sz, sx), (1, -1, 0, 2, sx, sz)):
        half = (hw, hh, hd)
        for i in range(nu):
            for j in range(nv):
                quad = []
                for di, dj in ((0, 0), (1, 0), (1, 1), (0, 1)):
                    c = [0.0, 0.0, 0.0]
                    c[ax] = sg * half[ax]
                    c[ua] = -half[ua] + 2 * half[ua] * (i + di) / nu
                    c[va] = -half[va] + 2 * half[va] * (j + dj) / nv
                    quad.append(P(*c))
                faces.append(quad)
    m = PolyMesh(pts, faces)
    return _outward(m)


def plane(w=1.0, h=1.0, sx=10, sy=10):
    sx, sy = max(1, int(sx)), max(1, int(sy))
    pts = [[-w / 2 + w * i / sx, 0.0, -h / 2 + h * j / sy] for j in range(sy + 1) for i in range(sx + 1)]
    faces = []
    for j in range(sy):
        for i in range(sx):
            a = j * (sx + 1) + i
            faces.append([a, a + (sx + 1), a + (sx + 1) + 1, a + 1])      # normal +Y
    return PolyMesh(pts, faces)


def cylinder(r=1.0, h=2.0, sa=20, sh=1, caps=True):
    sa, sh = max(3, int(sa)), max(1, int(sh))
    pts = []
    for j in range(sh + 1):
        y = -h / 2 + h * j / sh
        for i in range(sa):
            t = 2 * math.pi * i / sa
            pts.append([r * math.cos(t), y, -r * math.sin(t)])
    faces = []
    for j in range(sh):
        for i in range(sa):
            a = j * sa + i; b = j * sa + (i + 1) % sa
            faces.append([a, b, b + sa, a + sa])
    if caps:
        faces.append([i for i in range(sa)][::-1])
        faces.append([sh * sa + i for i in range(sa)])
    return _outward(PolyMesh(pts, faces))


def cone(r=1.0, h=2.0, sa=20):
    sa = max(3, int(sa))
    pts = [[r * math.cos(2 * math.pi * i / sa), -h / 2, -r * math.sin(2 * math.pi * i / sa)] for i in range(sa)]
    pts.append([0.0, h / 2, 0.0])
    faces = [[i, (i + 1) % sa, sa] for i in range(sa)] + [[i for i in range(sa)][::-1]]
    return _outward(PolyMesh(pts, faces))


def sphere(r=1.0, sa=20, sh=20):
    sa, sh = max(3, int(sa)), max(2, int(sh))
    pts = [[0.0, -r, 0.0]]
    for j in range(1, sh):
        ph = -math.pi / 2 + math.pi * j / sh
        for i in range(sa):
            t = 2 * math.pi * i / sa
            pts.append([r * math.cos(ph) * math.cos(t), r * math.sin(ph), -r * math.cos(ph) * math.sin(t)])
    pts.append([0.0, r, 0.0])
    top = len(pts) - 1
    faces = []
    for i in range(sa):
        faces.append([0, 1 + (i + 1) % sa, 1 + i])
    for j in range(sh - 2):
        for i in range(sa):
            a = 1 + j * sa + i; b = 1 + j * sa + (i + 1) % sa
            faces.append([a, b, b + sa, a + sa])
    last = 1 + (sh - 2) * sa
    for i in range(sa):
        faces.append([last + i, last + (i + 1) % sa, top])
    return _outward(PolyMesh(pts, faces))


def torus(R=1.0, r=0.5, sa=20, sh=20):
    sa, sh = max(3, int(sa)), max(3, int(sh))
    pts = []
    for i in range(sa):
        t = 2 * math.pi * i / sa
        for j in range(sh):
            p = 2 * math.pi * j / sh
            rr = R + r * math.cos(p)
            pts.append([rr * math.cos(t), r * math.sin(p), -rr * math.sin(t)])
    faces = []
    for i in range(sa):
        for j in range(sh):
            a = i * sh + j; b = i * sh + (j + 1) % sh
            c = ((i + 1) % sa) * sh + (j + 1) % sh; d = ((i + 1) % sa) * sh + j
            faces.append([a, d, c, b])
    m = PolyMesh(pts, faces)
    for fi, f in enumerate(m.faces):                   # outward from the tube, not the torus centre
        fc = m.face_center(fi)
        t = math.atan2(-fc[2], fc[0])
        if np.dot(m.face_normal(fi), fc - np.array([R * math.cos(t), 0.0, -R * math.sin(t)])) < 0:
            m.faces[fi] = f[::-1]
    return m


PRIMITIVES = {"cube": cube, "plane": plane, "cylinder": cylinder, "cone": cone, "sphere": sphere, "torus": torus}


def _outward(m):
    """Flip faces whose normal points toward the mesh centre (closed primitives built in either order)."""
    c = m.points.mean(0)
    for fi, f in enumerate(m.faces):
        if np.dot(m.face_normal(fi), m.face_center(fi) - c) < 0:
            m.faces[fi] = f[::-1]
    return m


# ============================================================================ modelling operations
def extrude(m, faces, offset=0.0, keep_together=True):
    """Maya Extrude: the selected faces are lifted off with side walls; offset moves them along the (average)
    normal. Returns (new mesh, new face indices of the lifted caps)."""
    m = m.copy()
    sel = sorted(set(faces))
    if not sel:
        return m, []
    groups = [sel] if keep_together else [[f] for f in sel]
    caps = []
    for grp in groups:
        gset = set(grp)
        ef = {}
        for fi in grp:
            f = m.faces[fi]
            for i in range(len(f)):
                a, b = f[i], f[(i + 1) % len(f)]
                ef.setdefault((min(a, b), max(a, b)), []).append((fi, a, b))
        border = [v[0] for k, v in ef.items() if len(v) == 1]          # (face, a, b) in face winding
        verts = sorted({v for fi in grp for v in m.faces[fi]})
        new = {}
        for v in verts:
            new[v] = len(m.points)
            m.points = np.vstack([m.points, m.points[v]])
        for fi, a, b in border:
            m.faces.append([a, b, new[b], new[a]])
        for fi in grp:
            m.faces[fi] = [new[v] for v in m.faces[fi]]
            caps.append(fi)
        if offset:
            n = np.mean([m.face_normal(fi) for fi in grp], axis=0)
            n /= max(np.linalg.norm(n), 1e-12)
            for v in set(new.values()):
                m.points[v] += n * offset
    return m, caps


def inset(m, faces, amount=0.2):
    """Maya Extrude with offset (inset): each face gets a smaller copy inside it, joined by a ring of quads."""
    m = m.copy()
    out = []
    for fi in sorted(set(faces)):
        f = m.faces[fi]
        c = m.points[f].mean(0)
        ins = []
        for v in f:
            ins.append(len(m.points))
            m.points = np.vstack([m.points, m.points[v] + (c - m.points[v]) * amount])
        for i in range(len(f)):
            j = (i + 1) % len(f)
            m.faces.append([f[i], f[j], ins[j], ins[i]])
        m.faces[fi] = ins
        out.append(fi)
    return m, out


def delete_faces(m, faces):
    """Remove faces and the points no face uses any more."""
    drop = set(faces)
    keep = [f for i, f in enumerate(m.faces) if i not in drop]
    used = sorted({v for f in keep for v in f})
    remap = {v: i for i, v in enumerate(used)}
    return PolyMesh(m.points[used] if used else np.zeros((0, 3)), [[remap[v] for v in f] for f in keep])


def insert_edge_loop(m, edge, t=0.5):
    """Maya Insert Edge Loop: split the ring of quads that crosses `edge` (a, b) at fraction t."""
    m = m.copy()
    ef = m.edge_faces()
    a, b = edge
    start = (min(a, b), max(a, b))
    if start not in ef:
        return m
    cut = {}                                                   # edge -> new point index

    def split(e, a_first):
        if e not in cut:
            p, q = (e[0], e[1]) if a_first else (e[1], e[0])
            cut[e] = len(m.points)
            m.points = np.vstack([m.points, m.points[p] + (m.points[q] - m.points[p]) * t])
        return cut[e]
    # walk both ways across quads: in a quad the opposite edge of the entry edge continues the ring
    todo = [(start, fi, a) for fi in ef[start]]
    done = set()
    new_faces = {}
    while todo:
        e, fi, anchor = todo.pop()
        if fi in done:
            continue
        f = m.faces[fi]
        if len(f) != 4:
            continue
        done.add(fi)
        i = next(k for k in range(4) if {f[k], f[(k + 1) % 4]} == set(e))
        o = ((f[(i + 2) % 4], f[(i + 3) % 4]))
        oe = (min(o), max(o))
        # keep the cut on the same side: the anchor end of e pairs with its neighbour across the quad
        a_is_i = f[i] == anchor
        n1 = split(e, f[i] == min(e) if a_is_i else f[(i + 1) % 4] == min(e))
        # point on the opposite edge, measured from the vertex adjacent to the anchor
        adj = f[(i + 3) % 4] if a_is_i else f[(i + 2) % 4]
        if oe not in cut:
            other = o[0] if o[1] == adj else o[1]
            cut[oe] = len(m.points)
            m.points = np.vstack([m.points, m.points[adj] + (m.points[other] - m.points[adj]) * t])
        n2 = cut[oe]
        v0, v1, v2, v3 = f[i], f[(i + 1) % 4], f[(i + 2) % 4], f[(i + 3) % 4]
        new_faces[fi] = ([v0, n1, n2, v3], [n1, v1, v2, n2])
        for nf in ef.get(oe, []):
            if nf not in done:
                todo.append((oe, nf, adj))
    # edges cut on faces that are not quads of the ring (triangles / n-gons at the end): add the point there
    for fi, (fa, fb) in new_faces.items():
        m.faces[fi] = fa
        m.faces.append(fb)
    for fi, f in enumerate(m.faces):
        if fi in new_faces:
            continue
        g = []
        for k in range(len(f)):
            g.append(f[k])
            e = (min(f[k], f[(k + 1) % len(f)]), max(f[k], f[(k + 1) % len(f)]))
            if e in cut and cut[e] not in f:
                g.append(cut[e])
        m.faces[fi] = g
    return m


def merge_vertices(m, tol=1e-4):
    """Weld points closer than tol (Maya Merge); faces that collapse are removed."""
    P = m.points
    remap = np.arange(len(P))
    key = np.round(P / max(tol, 1e-12)).astype(np.int64)
    seen = {}
    for i, k in enumerate(map(tuple, key)):
        if k in seen:
            remap[i] = seen[k]
        else:
            seen[k] = i
    faces = []
    for f in m.faces:
        g = []
        for v in f:
            r = int(remap[v])
            if not g or g[-1] != r:
                g.append(r)
        if len(g) > 1 and g[0] == g[-1]:
            g.pop()
        if len(set(g)) >= 3:
            faces.append(g)
    return delete_faces(PolyMesh(P, faces), [])


def mirror(m, axis=0, merge=True, tol=1e-4):
    """Maya Mirror: a flipped copy across the plane x = 0 (axis 0 / 1 / 2), welded on the seam."""
    n = len(m.points)
    P2 = m.points.copy(); P2[:, axis] *= -1
    faces = [list(f) for f in m.faces] + [[v + n for v in f[::-1]] for f in m.faces]
    out = PolyMesh(np.vstack([m.points, P2]), faces)
    return merge_vertices(out, tol) if merge else out


def bevel(m, edges, width=0.1):
    """Chamfer (Maya Bevel, 1 segment): each selected edge shared by two faces becomes a flat strip; its two
    points split in two, each moved `width` into one of the faces, and the faces at the ends get both."""
    m = m.copy()
    for a, b in edges:
        ef = m.edge_faces()
        e = (min(a, b), max(a, b))
        fs = ef.get(e, [])
        if len(fs) != 2:
            continue
        f1, f2 = fs
        ab = m.points[b] - m.points[a]
        ab_n = ab / max(np.linalg.norm(ab), 1e-12)
        newp = {}
        for fi in (f1, f2):
            d = m.face_center(fi) - (m.points[a] + m.points[b]) / 2
            d -= np.dot(d, ab_n) * ab_n                          # across the face, perpendicular to the edge
            d /= max(np.linalg.norm(d), 1e-12)
            for v in (a, b):
                newp[(fi, v)] = len(m.points)
                m.points = np.vstack([m.points, m.points[v] + d * width])
        ring = lambda f: {(min(x, y), max(x, y)) for x, y in zip(f, f[1:] + f[:1])}
        f1_edges, f2_edges = ring(m.faces[f1]), ring(m.faces[f2])
        # the two faces of the edge keep their own copies
        m.faces[f1] = [newp[(f1, v)] if v in (a, b) else v for v in m.faces[f1]]
        m.faces[f2] = [newp[(f2, v)] if v in (a, b) else v for v in m.faces[f2]]
        # the strip, wound like f1 (f1 goes a -> b or b -> a)
        g1 = m.faces[f1]
        ia, ib = g1.index(newp[(f1, a)]), g1.index(newp[(f1, b)])
        if (ia + 1) % len(g1) == ib:
            m.faces.append([newp[(f1, b)], newp[(f1, a)], newp[(f2, a)], newp[(f2, b)]])
        else:
            m.faces.append([newp[(f1, a)], newp[(f1, b)], newp[(f2, b)], newp[(f2, a)]])
        # faces around each end: a face touching both faces takes the two copies (corner of 3 faces); a face
        # touching one of them takes that copy next to the old point, and a triangle fills the gap
        for v in (a, b):
            n1, n2 = newp[(f1, v)], newp[(f2, v)]
            still = False
            for fi in range(len(m.faces)):
                g = m.faces[fi]
                if v not in g or fi in (f1, f2):
                    continue
                k = g.index(v)
                prev, nxt = g[k - 1], g[(k + 1) % len(g)]
                ep, en = (min(prev, v), max(prev, v)), (min(nxt, v), max(nxt, v))
                if ep in f1_edges and en in f2_edges:
                    rep = [n1, n2]
                elif ep in f2_edges and en in f1_edges:
                    rep = [n2, n1]
                elif ep in f1_edges:
                    rep = [n1, v]; still = True
                elif en in f1_edges:
                    rep = [v, n1]; still = True
                elif ep in f2_edges:
                    rep = [n2, v]; still = True
                elif en in f2_edges:
                    rep = [v, n2]; still = True
                else:
                    continue
                m.faces[fi] = g[:k] + rep + g[k + 1:]
            if still:                                          # gap triangle (n1, v, n2), wound against its neighbours
                uses = any(f[i] == n1 and f[(i + 1) % len(f)] == v for f in m.faces for i in range(len(f)))
                m.faces.append([v, n1, n2] if uses else [n1, v, n2])
    used = sorted({v for f in m.faces for v in f})
    remap = {v: i for i, v in enumerate(used)}
    return PolyMesh(m.points[used], [[remap[v] for v in f] for f in m.faces])


def _closed(m):
    return all(len(v) == 2 for v in m.edge_faces().values())


def smooth(m, levels=1):
    """Catmull-Clark subdivision (Maya Smooth / smooth mesh preview)."""
    for _ in range(max(0, int(levels))):
        P = m.points
        F = m.faces
        fp = np.array([P[f].mean(0) for f in F])
        ef = m.edge_faces()
        elist = list(ef)
        eidx = {e: i for i, e in enumerate(elist)}
        ep = np.zeros((len(elist), 3))
        for i, e in enumerate(elist):
            fs = ef[e]
            if len(fs) == 2:
                ep[i] = (P[e[0]] + P[e[1]] + fp[fs[0]] + fp[fs[1]]) / 4
            else:
                ep[i] = (P[e[0]] + P[e[1]]) / 2
        vf = [[] for _ in range(len(P))]
        ve = [[] for _ in range(len(P))]
        for fi, f in enumerate(F):
            for v in f:
                vf[v].append(fi)
        for e in elist:
            ve[e[0]].append(e); ve[e[1]].append(e)
        NP = P.copy()
        for v in range(len(P)):
            n = len(vf[v])
            border = [e for e in ve[v] if len(ef[e]) == 1]
            if border:                                  # boundary: keep the edge curve
                mids = [(P[e[0]] + P[e[1]]) / 2 for e in border]
                NP[v] = (P[v] * 2 + sum(mids)) / (2 + len(mids)) if len(mids) == 2 else P[v]
            elif n >= 3:
                Fv = fp[vf[v]].mean(0)
                Rv = np.mean([(P[e[0]] + P[e[1]]) / 2 for e in ve[v]], axis=0)
                NP[v] = (Fv + 2 * Rv + (n - 3) * P[v]) / n
        base_e = len(P); base_f = base_e + len(elist)
        pts = np.vstack([NP, ep, fp])
        faces = []
        for fi, f in enumerate(F):
            k = len(f)
            for i in range(k):
                v = f[i]
                e_next = eidx[(min(v, f[(i + 1) % k]), max(v, f[(i + 1) % k]))]
                e_prev = eidx[(min(v, f[i - 1]), max(v, f[i - 1]))]
                faces.append([v, base_e + e_next, base_f + fi, base_e + e_prev])
        uvs = fuv = None
        if m.has_uvs():                                 # UVs subdivided linearly (Maya: smooth UVs off)
            uvs, fuv = [], []
            for fi, f in enumerate(F):
                q = m.uvs[m.fuv[fi]]
                c = q.mean(0)
                k = len(f)
                for i in range(k):
                    b = len(uvs)
                    uvs += [q[i], (q[i] + q[(i + 1) % k]) / 2, c, (q[i] + q[i - 1]) / 2]
                    fuv.append([b, b + 1, b + 2, b + 3])
        m = PolyMesh(pts, faces, uvs, fuv)
    return m
