"""Rumba-style key tools: curve filters (smooth, simplify), progressive offset (overlap), stepped evaluation."""
import numpy as np


def evaluate_stepped(curve, t):
    """Blocking preview: the value of the last key at or before t (the first key before the curve starts)."""
    ks = curve.keys
    if not ks:
        return 0.0
    if t <= ks[0].t:
        return ks[0].v
    import bisect
    i = bisect.bisect_right(curve._times, t + 1e-9) - 1
    return ks[max(0, min(i, len(ks) - 1))].v


def smooth(curve, strength=0.5, start=None, end=None, iterations=1):
    """Pull every interior key toward the time-weighted line between its neighbours (removes jitter, keeps the
    first and last keys). Returns the number of keys changed."""
    ks = curve.keys
    n = 0
    for _ in range(max(1, int(iterations))):
        vals = [k.v for k in ks]
        for i in range(1, len(ks) - 1):
            k = ks[i]
            if (start is not None and k.t < start) or (end is not None and k.t > end):
                continue
            a, b = ks[i - 1], ks[i + 1]
            u = (k.t - a.t) / max(b.t - a.t, 1e-9)
            lin = vals[i - 1] + (vals[i + 1] - vals[i - 1]) * u
            nv = vals[i] + (lin - vals[i]) * float(strength)
            if abs(nv - k.v) > 1e-12:
                k.v = nv
                n += 1
    curve._sync(); curve.recompute()
    return n


def simplify(curve, tolerance=0.01, start=None, end=None):
    """Remove keys the curve does not need: a key goes when the curve without it stays within `tolerance` of
    the original on every frame (greedy, least important first). Returns the number of keys removed."""
    if len(curve.keys) < 3:
        return 0
    t0, t1 = curve.keys[0].t, curve.keys[-1].t
    frames = np.arange(np.floor(t0), np.ceil(t1) + 1)
    ref = np.array([curve.evaluate(f) for f in frames])
    removed = 0
    changed = True
    while changed and len(curve.keys) > 2:
        changed = False
        best = None
        for i in range(1, len(curve.keys) - 1):
            k = curve.keys[i]
            if (start is not None and k.t < start) or (end is not None and k.t > end):
                continue
            trial = curve.copy()
            del trial.keys[i]
            trial._sync(); trial.recompute()
            a, b = curve.keys[i - 1].t, curve.keys[i + 1].t
            m = (frames >= a) & (frames <= b)
            err = float(np.max(np.abs(np.array([trial.evaluate(f) for f in frames[m]]) - ref[m]))) if m.any() else 0.0
            if err <= tolerance and (best is None or err < best[1]):
                best = (i, err)
        if best is not None:
            del curve.keys[best[0]]
            curve._sync(); curve.recompute()
            removed += 1
            changed = True
    return removed


def offset_progressive(curves_by_item, step):
    """Overlap: item i (selection order) moves its keys by i * step frames. curves_by_item: [[curve, ...], ...]."""
    for i, curves in enumerate(curves_by_item):
        d = i * step
        if not d:
            continue
        for c in curves:
            for k in c.keys:
                k.t += d
            c._sync(); c.recompute()
