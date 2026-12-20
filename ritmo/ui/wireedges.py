"""Polygon edges for the wireframe: the triangle diagonals inside a polygon are left out (Maya draws the faces'
edges, not the triangles the graphics card is given)."""
import numpy as np


def tri_face_from_counts(counts, n_tris):
    """Triangle -> polygon index for Maya-ordered triangles (each n-gon gives n-2 in order), or None."""
    if counts is None:
        return None
    c = np.asarray(counts, np.int64).reshape(-1)
    per = np.maximum(c - 2, 0)
    if int(per.sum()) != int(n_tris):
        return None
    return np.repeat(np.arange(len(c)), per)


def poly_edges(tris, tri_face=None):
    """(E, 2) unique edges of a triangle list; with tri_face, the edges shared by two triangles of the same
    polygon (its triangulation diagonals) are dropped."""
    T = np.asarray(tris, np.int64).reshape(-1, 3)
    if not len(T):
        return np.zeros((0, 2), np.int64)
    E = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
    E.sort(1)
    n = int(T.max()) + 1
    key = E[:, 0] * n + E[:, 1]
    if tri_face is not None and len(tri_face) == len(T):
        f = np.tile(np.asarray(tri_face, np.int64), 3)
        kf = np.stack([key, f], 1)
        u, cnt = np.unique(kf, axis=0, return_counts=True)
        diag = np.unique(u[cnt > 1, 0])
        keep = ~np.isin(key, diag)
        key = key[keep]
    key = np.unique(key)
    return np.stack([key // n, key % n], 1)


def render_edges(tris, tri_face, remap):
    """Edge index pairs in the render buffer's vertex numbering (remap: render vertex -> source vertex)."""
    E = poly_edges(tris, tri_face)
    if remap is None or not len(E):
        return E.astype(np.uint32)
    remap = np.asarray(remap, np.int64)
    inv = np.full(int(max(remap.max(), E.max())) + 1, -1, np.int64)
    inv[remap[::-1]] = np.arange(len(remap))[::-1]          # first render copy of every source vertex
    R = inv[E]
    return R[(R >= 0).all(1)].astype(np.uint32)
