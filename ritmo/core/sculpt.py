"""Sculpt layer (Rumba style): per-frame corrective deltas on deformed meshes.

Deltas are stored per vertex in a local frame built from the deformed surface (normal, tangent,
bitangent), so a correction made on one frame keeps sticking to the surface when the character moves.
Keys interpolate linearly; before the first / after the last key the nearest key holds.
"""
import numpy as np


class MeshTopo:
    """Per-mesh neighbourhood data computed once from the triangles."""
    def __init__(self, tris, nv):
        tris = np.asarray(tris, np.int64).reshape(-1, 3)
        self.tris = tris
        self.nv = nv
        # one neighbour per vertex for the tangent direction, and the 1-ring for smoothing
        e = np.concatenate([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]])
        e = np.concatenate([e, e[:, ::-1]])
        order = np.lexsort((e[:, 1], e[:, 0]))
        e = e[order]
        keep = np.ones(len(e), bool)
        keep[1:] = np.any(e[1:] != e[:-1], axis=1)
        e = e[keep]
        self.ring_src, self.ring_dst = e[:, 0], e[:, 1]
        self.ring_count = np.bincount(self.ring_src, minlength=nv).astype(np.float64)
        first = np.full(nv, -1, np.int64)
        idx = np.unique(self.ring_src, return_index=True)
        first[idx[0]] = self.ring_dst[idx[1]]
        missing = first < 0
        first[missing] = np.nonzero(missing)[0]
        self.first_nb = first
        self.ring_ptr = np.searchsorted(self.ring_src, np.arange(nv + 1))      # CSR rows of the 1-ring

    def normals(self, P):
        from ..engine.adapter import vertex_normals            # numba: ~1 ms for a 50k-vertex mesh
        return vertex_normals(np.ascontiguousarray(P, np.float64), np.ascontiguousarray(self.tris))

    def frames(self, P, idx=None, N=None):
        """(nv, 3, 3) rows = tangent, bitangent, normal (only the vertices idx when given)."""
        N = self.normals(P) if N is None else N
        if idx is not None:
            N = N[idx]
            T = P[self.first_nb[idx]] - P[idx]
        else:
            T = P[self.first_nb] - P
        T -= (T * N).sum(1, keepdims=True) * N
        bad = np.linalg.norm(T, axis=1) < 1e-12
        if bad.any():
            alt = np.where(np.abs(N[bad, 1:2]) < 0.9, np.array([[0.0, 1.0, 0.0]]), np.array([[1.0, 0.0, 0.0]]))
            T[bad] = np.cross(N[bad], alt)
        T /= np.maximum(np.linalg.norm(T, axis=1, keepdims=True), 1e-12)
        B = np.cross(N, T)
        return np.stack([T, B, N], axis=1)

    def ring_mean(self, P, idx=None):
        """Mean of each vertex's neighbours (only for the vertices idx when given)."""
        if idx is None:
            idx = np.arange(self.nv)
        idx = np.asarray(idx, np.int64)
        cnt = (self.ring_ptr[idx + 1] - self.ring_ptr[idx]).astype(np.int64)
        tot = int(cnt.sum())
        seg = np.repeat(np.arange(len(idx)), cnt)
        start = np.repeat(self.ring_ptr[idx] - np.concatenate([[0], np.cumsum(cnt)[:-1]]), cnt)
        nb = P[self.ring_dst[start + np.arange(tot)]]
        acc = np.stack([np.bincount(seg, nb[:, k], minlength=len(idx)) for k in range(3)], 1)
        out = acc / np.maximum(cnt, 1)[:, None]
        lone = cnt == 0
        if lone.any():
            out[lone] = P[idx[lone]]
        return out


def interp(keys, frame):
    """keys: {frame: (nv, 3) local deltas} -> local deltas at frame (None if no keys)."""
    if not keys:
        return None
    fs = sorted(keys)
    if frame <= fs[0]:
        return keys[fs[0]]
    if frame >= fs[-1]:
        return keys[fs[-1]]
    for a, b in zip(fs[:-1], fs[1:]):
        if a <= frame <= b:
            w = (frame - a) / float(b - a)
            return keys[a] * (1.0 - w) + keys[b] * w
    return keys[fs[-1]]


def to_world(topo, P, local):
    """Local deltas -> world offsets; frames are only built for the vertices that carry a delta."""
    nz = np.nonzero(np.abs(local).sum(1) > 0.0)[0]
    out = np.zeros((len(P), 3))
    if len(nz) == 0:
        return out
    if len(nz) > 0.6 * len(P):
        return np.einsum("vk,vkj->vj", local, topo.frames(P))
    out[nz] = np.einsum("vk,vkj->vj", local[nz], topo.frames(P, nz))
    return out


def to_local(topo, P, world):
    F = topo.frames(P)
    return np.einsum("vj,vkj->vk", world, F)


def serialize(sculpt):
    """{mi: {frame: (nv,3)}} -> JSON-friendly sparse form."""
    out = {}
    for mi, keys in sculpt.items():
        mk = {}
        for f, d in keys.items():
            nz = np.nonzero(np.abs(d).sum(1) > 1e-9)[0]
            mk[str(f)] = [nz.tolist(), d[nz].round(6).ravel().tolist()]
        out[str(mi)] = mk
    return out


def deserialize(data, nv_of):
    out = {}
    for mi, keys in (data or {}).items():
        mi = int(mi)
        nv = nv_of(mi)
        mk = {}
        for f, (idx, vals) in keys.items():
            d = np.zeros((nv, 3))
            if idx:
                d[np.asarray(idx, np.int64)] = np.asarray(vals, float).reshape(-1, 3)
            mk[int(float(f))] = d
        out[mi] = mk
    return out
