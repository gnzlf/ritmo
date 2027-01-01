"""python tests/test_native.py : the Rust module (native/) gives the same numbers as the Python code it replaces.

The same cases run in two processes, one with the module and one with TOOLANIM_NO_NATIVE=1, and the results are
compared bit for bit. Without the module installed the test passes and says so (--need: it fails).
"""
import copy
import json
import math
import os
import pickle
import random
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def cases():
    """Everything the module does, as a list of numbers and lists."""
    import numpy as np
    from ritmo.core import animation as A
    from ritmo.core.scene import RigInstance
    from ritmo.io.alembic_write import PolyMesh
    rnd = random.Random(5)
    out = []
    infs = ("constant", "linear") + A.CYCLES
    tans = A.TANGENTS + ("plateau",)
    curves = {}
    for i in range(400):
        n = rnd.choice((0, 1, 2, 3, 8, 30))
        ks, t = [], rnd.uniform(-20, 20)
        for _ in range(n):
            t += rnd.choice((1, 1, 2.5, 7, 0.01))
            k = A.Key(t, rnd.choice((0, 1, rnd.uniform(-90, 90), rnd.uniform(-1e-3, 1e-3))), rnd.choice(tans),
                      rnd.choice(tans), rnd.uniform(-3, 3), rnd.uniform(-3, 3), rnd.random() < 0.3)
            if rnd.random() < 0.3:
                k.iw = rnd.uniform(0, 5)
            if rnd.random() < 0.3:
                k.ow = rnd.uniform(0, 5)
            if rnd.random() < 0.2:
                k.tick = "green"
            ks.append(k)
        rnd.shuffle(ks)
        c = A.AnimCurve(ks, rnd.choice(infs), rnd.choice(infs))
        if rnd.random() < 0.5:
            c.weighted = True
        curves["c%d" % i] = c
        ts = [rnd.uniform(-60, 200) for _ in range(12)] + [k.t for k in c.keys[:6]]
        out.append([c.evaluate(t) for t in ts])
        d = c.to_dict()
        out.append(d)
        c2 = A.AnimCurve.from_dict(json.loads(json.dumps(d)))
        c3 = c.copy()
        fr = A.FrozenCurve(c)
        assert c3.to_dict() == d and c3._times == c._times
        if n:
            c3.keys[0].v += 5                             # a copy is independent
            assert c.to_dict() == d
            keep = c.keys[0].v
            c.keys[0].v += 5                              # an undo step is not touched by later edits
            c4 = fr.copy(); c4.keys[-1].t += 1
            c.keys[0].v = keep
            fc = fr.copy()
            assert fc.to_dict() == d and fc._times == c._times and fc.weighted == c.weighted
            k = c.keys[0]
            for other in (copy.copy(k), copy.deepcopy(k), pickle.loads(pickle.dumps(k))):
                assert other is not k and other.to_list() == k.to_list()
            c3.set_key(k.t, 3); c3.set_key(k.t + 0.37, 4, "linear"); c3.remove_key(c3.keys[-1].t)
        out.append([c2.to_dict(), c3.to_dict(), [c2.evaluate(t) for t in ts]])
    inst = RigInstance.__new__(RigInstance)
    inst.__dict__.update(layer_curves=[curves, {k: curves[k] for k in list(curves)[:50]}], static={}, muted={"c3": 7.0},
                         layers_meta=[{"weight": 0.4}], active=0, attr_edits={})
    for stepped in (False, True):
        inst.stepped = stepped
        for f in (-30, 0, 3.25, 40):
            out.append(inst.anim_values(f))
    out.append(A.eval_curves(curves, 4, {"c1": 9.5}))
    g = np.random.RandomState(3)
    P = g.rand(300, 3) * 50
    counts = g.randint(3, 8, 500)
    faces = np.concatenate([g.permutation(300)[:c] for c in counts])
    m = PolyMesh.__new__(PolyMesh)
    m._counts, m._faces = counts.astype(np.int32), faces.astype(np.int64)
    m.order = np.arange(len(faces))[::-1]
    for p in (P, P.astype(np.float32), np.zeros_like(P)):
        out.append(m._normals(p).tolist())
    from ritmo.core import gather                          # drawing: same up to rounding
    G = g.rand(600); cnt = g.randint(1, 5, 400)
    ptr = np.r_[0, np.cumsum(cnt)].astype(np.int64)
    S = gather.sample_rows(G, ptr, g.randint(0, 598, ptr[-1]).astype(np.int64), g.rand(ptr[-1]))
    M = g.rand(20, 4, 4); M[:, :, 3] = [0, 0, 0, 1]
    W = gather.transform_rows(S, M, g.randint(0, 20, 400).astype(np.int64))
    assert W.dtype == np.float32 and W.shape == (400, 3)
    D = np.zeros((50, 6), np.float32)
    gather.copy_rows(D, 10, W, g.randint(0, 400, 30).astype(np.int64))
    out.append([[round(float(x), 4) for x in a.ravel()] for a in (S, W, D)])
    return out


def bits(x):
    """-0.0 and 0.0 are the same value for toolanim; everything else has to match to the last bit."""
    if isinstance(x, dict):
        return [(k, bits(x[k])) for k in x]
    if isinstance(x, (list, tuple)):
        return [bits(v) for v in x]
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        return "nan" if math.isnan(x) else (float(x) + 0.0).hex()
    return x


def main():
    if "--cases" in sys.argv:
        print(json.dumps(bits(cases())))
        return 0
    from ritmo import native
    if native.mod is None:
        print("native module", native.status)
        return 1 if "--need" in sys.argv else 0
    res = []
    for off in ("", "1"):
        p = subprocess.run([sys.executable, os.path.abspath(__file__), "--cases"], capture_output=True, text=True,
                           env=dict(os.environ, TOOLANIM_NO_NATIVE=off))
        if p.returncode:
            print(p.stderr)
            return 1
        res.append(json.loads(p.stdout))
    bad = [i for i, (a, b) in enumerate(zip(*res)) if a != b]
    assert len(res[0]) == len(res[1])
    print("%d results, %d differ" % (len(res[0]), len(bad)))
    for i in bad[:3]:
        print("  rust  ", str(res[0][i])[:400]); print("  python", str(res[1][i])[:400])
    print("FAILED" if bad else "ALL OK")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
