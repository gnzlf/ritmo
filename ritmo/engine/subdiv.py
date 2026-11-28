"""Catmull-Clark subdivision as a constant sparse matrix (fixed topology): smoothed = M @ cage points."""
import numpy as np
import scipy.sparse as sp


def cc_level(counts, verts, nv):
    """One Catmull-Clark level, boundaries creased (Maya "crease all"). Returns (M, quad counts, quad verts, n)."""
    faces = []
    k = 0
    for c in counts:
        faces.append(list(verts[k:k + c]))
        k += c
    edges = {}
    for fi, f in enumerate(faces):
        for i in range(len(f)):
            a, b = f[i], f[(i + 1) % len(f)]
            edges.setdefault((min(a, b), max(a, b)), []).append(fi)
    elist = list(edges)
    eidx = {e: i for i, e in enumerate(elist)}
    nf, ne = len(faces), len(elist)
    rows, cols, vals = [], [], []

    def add(r, c, v):
        rows.append(r); cols.append(c); vals.append(v)
    for fi, f in enumerate(faces):
        for v in f:
            add(nv + fi, v, 1.0 / len(f))
    for ei, (a, b) in enumerate(elist):
        r = nv + nf + ei
        fs = edges[(a, b)]
        if len(fs) == 2:
            add(r, a, 0.25); add(r, b, 0.25)
            for fi in fs:
                for v in faces[fi]:
                    add(r, v, 0.25 / len(faces[fi]))
        else:
            add(r, a, 0.5); add(r, b, 0.5)
    vfaces = [[] for _ in range(nv)]
    vedges = [[] for _ in range(nv)]
    for fi, f in enumerate(faces):
        for v in f:
            vfaces[v].append(fi)
    for (a, b), fs in edges.items():
        vedges[a].append((a, b, len(fs)))
        vedges[b].append((a, b, len(fs)))
    for v in range(nv):
        bnd = [e for e in vedges[v] if e[2] != 2]
        n = len(vedges[v])
        if bnd:
            if len(bnd) == 2 and n > 2:
                add(v, v, 0.75)
                for a, b, _ in bnd:
                    add(v, b if a == v else a, 0.125)
            else:
                add(v, v, 1.0)
            continue
        if n == 0:
            add(v, v, 1.0)
            continue
        for fi in vfaces[v]:
            for u in faces[fi]:
                add(v, u, 1.0 / len(vfaces[v]) / len(faces[fi]) / n)
        for a, b, _ in vedges[v]:
            add(v, a, 1.0 / (n * n)); add(v, b, 1.0 / (n * n))
        add(v, v, (n - 3.0) / n)
    M = sp.csr_matrix((vals, (rows, cols)), shape=(nv + nf + ne, nv))
    qc, qv = [], []
    for fi, f in enumerate(faces):
        L = len(f)
        for i in range(L):
            a = f[i]; b = f[(i + 1) % L]; p = f[(i - 1) % L]
            qc.append(4)
            qv += [a, nv + nf + eidx[(min(a, b), max(a, b))], nv + fi, nv + nf + eidx[(min(a, p), max(a, p))]]
    return M, qc, qv, nv + nf + ne


def subdivide(counts, verts, nv, levels):
    """Combined CSR matrix for `levels` Catmull-Clark levels and the triangles of the result."""
    M = sp.identity(nv, format="csr")
    for _ in range(levels):
        L, counts, verts, nv = cc_level(counts, verts, nv)
        M = (L @ M).tocsr()
    tris = []
    k = 0
    for c in counts:
        f = verts[k:k + c]
        k += c
        for i in range(1, c - 1):
            tris += [f[0], f[i], f[i + 1]]
    return M, np.asarray(tris, np.int64), nv
