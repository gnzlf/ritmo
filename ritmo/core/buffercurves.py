"""Graph Editor buffer curves (Maya: View > Buffer Curve Snapshot / Swap Buffer Curve): a copy of a curve's
keys kept on the scene, drawn in grey behind the curve, that can be swapped with it."""
from .animation import AnimCurve, Key


def _store(scene):
    d = getattr(scene, "buffer_curves", None)
    if d is None:
        d = scene.buffer_curves = {}
    return d


def _k(scene, ri, cid):
    return (scene.rigs[ri].namespace, cid)


def _copy(k):
    return Key(k.t, k.v, k.itype, k.otype, k.islope, k.oslope, k.broken, getattr(k, "iw", None), getattr(k, "ow", None))


def snapshot(scene, pairs):
    st = _store(scene)
    n = 0
    for ri, cid in pairs:
        c = scene.rigs[ri].curves.get(cid)
        if c is not None and c.keys:
            st[_k(scene, ri, cid)] = AnimCurve([_copy(k) for k in c.keys], c.pre, c.post)
            n += 1
    return n


def get(scene, ri, cid):
    return _store(scene).get(_k(scene, ri, cid))


def exists(scene, ri, cid):
    return _k(scene, ri, cid) in _store(scene)


def swap(scene, pairs):
    st = _store(scene)
    n = 0
    for ri, cid in pairs:
        key = _k(scene, ri, cid)
        c = scene.rigs[ri].curves.get(cid)
        b = st.get(key)
        if c is None or b is None:
            continue
        old = AnimCurve([_copy(k) for k in c.keys], c.pre, c.post)
        c.keys = [_copy(k) for k in b.keys]
        c._sync(); c.recompute()
        st[key] = old
        n += 1
    if n:
        scene.invalidate()
    return n
