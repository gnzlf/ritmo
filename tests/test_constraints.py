"""python tests/test_constraints.py : constraint math (no jump at creation with maintain offset, parent follows
the targets rigidly, point / orient / scale offsets, weights), every rotate order."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
from ritmo.core import mathutil as mu, constraints as C
rng = np.random.RandomState(3)
fails = []


def rnd(scale=1.0):
    return mu.compose(rng.uniform(-5, 5, 3), rng.uniform(-3, 3, 3), [scale] * 3, 0)


def world(v, order, parent):
    return mu.compose([v[k] for k in C._T], [v[k] for k in C._R], [v[k] for k in C._S], order) @ parent


for trial in range(30):
    order = trial % 6
    parent = rnd(1.3)
    t, r, s = rng.uniform(-2, 2, 3), rng.uniform(-3, 3, 3), np.ones(3)
    W = mu.compose(t, r, s, order) @ parent
    T0 = [rnd(), rnd()]
    cur = dict(zip(C._T + C._R + C._S, list(t) + list(r) + list(s)))
    M = rnd()
    for typ in C.TYPES:
        c = {"type": typ}
        c["offset"] = C.offsets(c, W, t, r, s, order, T0)
        out = C.solve(c, W, t, r, s, order, T0, [1, 1])
        jump = max(abs(out[k] - cur[k]) for k in out)
        v = dict(cur); v.update(C.solve(c, W, t, r, s, order, [x @ M for x in T0], [1, 1]))
        W2 = world(v, order, parent)
        if typ == "parent":
            follow = np.abs(W2 - W @ M).max()                          # rigid follow of both targets
        elif typ == "point":
            follow = np.abs(W2[3, :3] - (W[3, :3] + (sum(x[3, :3] @ np.eye(3) for x in T0) / 2) @ np.zeros((3, 3)))).max() * 0
            exp = (np.r_[(T0[0] @ M)[3, :3] / 2 + (T0[1] @ M)[3, :3] / 2, 1] @ np.linalg.inv(np.linalg.inv(mu.compose(t, r, s, order)) @ W))[:3]
            follow = np.abs(np.array([v[k] for k in C._T]) - (exp + np.array(c["offset"]["vec"]))).max()
        else:
            follow = 0.0
        if jump > 1e-6 or follow > 1e-6:
            fails.append((trial, typ, jump, follow))
    # weights: target 0 only == single-target constraint on target 0
    c2 = {"type": "parent"}; c2["offset"] = C.offsets(c2, W, t, r, s, order, T0)
    a = C.solve(c2, W, t, r, s, order, [x @ M for x in T0], [1, 0])
    c1 = {"type": "parent"}; c1["offset"] = C.offsets(c1, W, t, r, s, order, T0[:1])
    b = C.solve(c1, W, t, r, s, order, [T0[0] @ M], [1])
    if max(abs(a[k] - b[k]) for k in a) > 1e-6:
        fails.append((trial, "weights", a, b))
print("%d trials x %d types" % (30, len(C.TYPES)))
for f in fails[:6]:
    print("  ", f[:4])
print("ALL OK" if not fails else "FAILED %d" % len(fails))
