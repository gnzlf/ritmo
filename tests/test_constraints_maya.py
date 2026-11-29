"""python tests/test_constraints_maya.py [probe.json] : toolanim's constraint solve against Maya's constraints made
by ritmo_maya.import_constraints (tests/maya_constraint_probe.py)."""
import json, math, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
from ritmo.core import mathutil as mu, constraints as C
path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "data", "maya_constraints.json")
data = json.load(open(path))
fails = []
for case in data:
    typ, order = case["type"], case["order"]
    k = {int(f): v for f, v in case["keyed"].items()}
    def setup(f):
        P = np.asarray(k[f]["parent"], float).reshape(4, 4)
        t, r, s = k[f]["t"], [math.radians(x) for x in k[f]["r"]], k[f]["s"]
        W = mu.compose(t, r, s, order) @ P
        return P, t, r, s, W, [np.asarray(k[f]["hand"], float).reshape(4, 4)]
    P1, t1, r1, s1, W1, T1 = setup(1)
    c = {"type": typ}
    c["offset"] = C.offsets(c, W1, t1, r1, s1, order, T1)
    for f in (1, 10):
        P, t, r, s, W, T = setup(f)
        v = dict(zip(C._T + C._R + C._S, list(t) + list(r) + list(s)))
        v.update(C.solve(c, W, t, r, s, order, T, [1.0]))
        ours = mu.compose([v[a] for a in C._T], [v[a] for a in C._R], [v[a] for a in C._S], order) @ P
        maya = np.asarray(case["maya"][str(f)], float).reshape(4, 4)
        e = float(np.abs(ours - maya).max())
        print("%-7s order %d frame %2d  max diff %.2e" % (typ, order, f, e))
        if e > 1e-4:
            fails.append((typ, order, f, e))
print("ALL OK" if not fails else "FAILED %s" % fails)
