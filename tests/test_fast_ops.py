"""The allocation-free constraint operations give the same numbers as the array versions they replace."""
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ritmo.engine import consfast, mathk, nurbs, vm  # noqa: E402

rng = np.random.default_rng(7)
TOL = 1e-9
bad = total = 0


def matrix(kind):
    """plain, scaled, sheared, mirrored, and axis aligned (gimbal and sign ties)"""
    e = rng.uniform(-np.pi, np.pi, 3) if kind != 4 else rng.integers(-2, 3, 3) * np.pi / 2
    R = mathk.euler_mat(e[0], e[1], e[2], 0)
    s = rng.uniform(0.3, 2.5, 3) if kind else np.ones(3)
    if kind == 3:
        s[rng.integers(0, 3)] *= -1
    sh = rng.uniform(-0.4, 0.4, 3) if kind == 2 else np.zeros(3)
    return mathk.smat(*s) @ mathk.shmat(*sh) @ R @ mathk.tmat(*rng.uniform(-50, 50, 3))


class Slots:
    def __init__(self):
        self.v = []

    def add(self, x):
        o = len(self.v)
        self.v += [float(c) for c in np.ravel(x)]
        return o

    def mat(self):
        return self.add(matrix(rng.integers(0, 5)))

    def vec(self, a=3.0):
        return self.add(rng.uniform(-a, a, 3) if rng.random() < 0.7 else np.zeros(3))

    def num(self, *choices):
        return self.add(rng.choice(choices))


def weights(s, n):
    """usual cases: one target on, all on, all off"""
    k = rng.integers(0, 4)
    return [s.add(0.0 if k == 0 else rng.random() if k == 1 else float(i == 0)) for i in range(n)]


def parentcon(s):
    n = int(rng.integers(0, 5)); w = weights(s, n)
    a = [s.mat(), s.vec(), s.vec(), s.vec(), s.num(*range(6)), s.vec(), s.vec(), s.vec(), s.vec(9), n]
    for i in range(n):
        a += [s.mat(), w[i], s.vec(20), s.vec(), s.vec()]
    return a


def orientcon(s):
    n = int(rng.integers(0, 5)); w = weights(s, n)
    a = [s.mat(), s.vec(), s.num(*range(6)), s.vec(), s.vec(), s.vec(9), n]
    for i in range(n):
        a += [s.mat(), w[i]]
    return a


def scalecon(s):
    n = int(rng.integers(0, 5)); w = weights(s, n)
    a = [s.mat(), s.vec(), s.vec(), s.vec(), s.num(0, 1), s.vec(), n]
    for i in range(n):
        a += [s.mat(), w[i]]
    return a


def decompose(s):
    return [s.mat(), s.num(*range(6)), s.vec(), s.vec(), s.vec(), s.add(np.zeros(4)), s.vec()]


def pickmatrix(s):
    return [s.mat(), s.num(0, 1), s.num(0, 1), s.num(0, 1), s.num(0, 1), s.mat()]


def blendmatrix(s):
    n = int(rng.integers(0, 4)); w = weights(s, n)
    a = [s.mat(), s.mat(), n]
    for i in range(n):
        a += [s.mat(), w[i]] + [s.add(rng.random()) for _ in range(4)]
    return a


for make in (parentcon, orientcon, scalecon, decompose, pickmatrix, blendmatrix):
    name = make.__name__
    old = getattr(vm, "op_" + name); new = getattr(vm, "op_%s_fast" % name)
    worst = 0.0; cases = []; ties = 0
    for _ in range(3000):
        s = Slots(); a = np.array(make(s), dtype=np.int64)
        V = np.array(s.v); W = V.copy()
        cases.append((V.copy(), a))
        old(V, a); new(W, a)
        if name == "decompose":                 # exactly at 180 degrees, +pi and -pi are the same pose: rounding picks
            k = slice(a[3], a[3] + 3)
            turn = np.round((V[k] - W[k]) / (2 * np.pi)) * 2 * np.pi
            ties += bool(turn.any())
            W[k] += np.where(np.abs(np.abs(V[k]) - np.pi) < 1e-9, turn, 0.0)
        d = float(np.nanmax(np.abs(V - W))) if np.array_equal(np.isnan(V), np.isnan(W)) else np.inf
        worst = max(worst, d); total += 1; bad += d > TOL
    t = []
    for f in (old, new):
        t0 = time.perf_counter()
        for V, a in cases:
            f(V, a)
        t.append((time.perf_counter() - t0) / len(cases) * 1e6)
    print("  %-12s worst difference %.1e   %.2f -> %.2f us (call included)" % (name, worst, *t)
          + ("   %d at +-180" % ties if ties else ""))

# curve points: [degree, ?, ncv, ?, knots...] as the engine stores them
sc = np.empty(16), np.empty(16), np.empty(16)
worst = 0.0
for _ in range(500):
    p = int(rng.integers(1, 4)); ncv = int(rng.integers(p + 1, 12))
    inner = np.sort(rng.uniform(0, 5, ncv - p - 1))
    D = np.concatenate([[p, 0, ncv, 0], np.zeros(p + 1), inner, np.full(p + 1, 5.0)])
    G = rng.uniform(-10, 10, 3 * ncv)
    for u in (0.0, 5.0, rng.uniform(0, 5)):
        x = nurbs.curve_eval(D, 0, G, 0, u, 0)[0]
        y = consfast.curve_point(D, 0, G, 0, u, *sc)
        d = float(np.abs(x - np.array(y)).max()); worst = max(worst, d); total += 1; bad += d > TOL
print("  curve point  worst difference %.1e" % worst)
print("%d results, %d differ: %s" % (total, bad, "ALL OK" if not bad else "FAILED"))
sys.exit(1 if bad else 0)
