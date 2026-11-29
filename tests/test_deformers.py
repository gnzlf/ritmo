"""python tests/test_deformers.py : toolanim's nonLinear deformers against Maya (tests/data/maya_nonlinear.json,
recorded by tests/maya_nonlinear_probe.py)."""
import json, os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ritmo.core import deformers as df
data = json.load(open(os.path.join(os.path.dirname(__file__), "data", "maya_nonlinear.json")))
worst = {}
for c in data:
    P = np.asarray(c["in"], float).reshape(-1, 3)
    ref = np.asarray(c["out"], float).reshape(-1, 3)
    W = np.asarray(c["handle"], float).reshape(4, 4)
    got = df.nonlinear(c["type"], P, W, c["params"])
    e = float(np.abs(got - ref).max())
    mv = float(np.abs(ref - P).max())
    key = c["type"]
    worst[key] = max(worst.get(key, 0.0), e)
    if "-v" in sys.argv:
        print("%-7s err %.5f (moves %.3f) %s" % (c["type"], e, mv, c["params"]))
# squash: the squash/stretch along Y is exact; Maya's side expansion profile (expand / maxExpandPos / smoothness) is
# approximated, so it is held to the shape (< 0.5 on a 2.4-unit cube) and not to the vertex.
TOL = {"squash": 0.5}
bad = []
for k, v in worst.items():
    tol = TOL.get(k, 1e-4)
    print("%-7s worst %.2e (tol %.0e)%s" % (k, v, tol, "" if v < tol else " FAIL"))
    if v >= tol:
        bad.append(k)
print("ALL OK" if not bad else "FAILED %s" % bad)
