"""Array loops of every drawn frame (control curves): in Rust (native/src/mesh.rs) when the module is installed, else
numpy. Same numbers up to rounding (tests/test_native.py)."""
import numpy as np

from ..native import mod as _native


def _sample_rows(G, ptr, cols, vals):
    """Points of deformed curves: row i is the sum of vals[k] * G[cols[k]:cols[k] + 3], k in ptr[i]:ptr[i + 1]
    (no row is empty)."""
    return np.add.reduceat(G[cols[:, None] + np.arange(3)] * vals[:, None], ptr[:-1], axis=0)


def _transform_rows(P, mats, which):
    """Points P (n, 3) times their own matrix mats[which[i]] (row vectors), as float32."""
    M = mats[which]
    return (np.einsum("ni,nij->nj", P, M[:, :3, :3]) + M[:, 3, :3]).astype(np.float32)


def _copy_rows(dst, first, src, idx):
    """dst[first:first + len(idx), :3] = src[idx]"""
    dst[first:first + len(idx), :3] = src[idx]


if _native is not None:
    sample_rows, transform_rows, copy_rows = _native.sample_rows, _native.transform_rows, _native.copy_rows
else:
    sample_rows, transform_rows, copy_rows = _sample_rows, _transform_rows, _copy_rows
