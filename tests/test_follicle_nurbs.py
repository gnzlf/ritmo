"""python tests/test_follicle_nurbs.py : follicles on NURBS surfaces like Maya. parameterU / V are normalized
(0..1 over the surface range, whatever its knots: a belt surface goes 0..8), and periodic surfaces keep their
wrapped CVs equal to the first ones (deformers only move the unique CVs; follicles near u = 1 fell to the origin).
Prints ALL OK / FAILED."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import numpy as np  # noqa: E402
from ritmo.engine.vm import op_follicle  # noqa: E402
from ritmo.engine.compiler import _periodic_copies  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


# bilinear plane, U range 0..2 (knots 0 1 2), V range 0..1; CVs x = 0, 10, 20 along U, y = 0 / 5 along V
pu = pv = 1
fu = [0.0, 0.0, 1.0, 2.0, 2.0]
fv = [0.0, 0.0, 1.0, 1.0]
D = np.array([pu, pv, 3, 2, len(fu), len(fv)] + fu + fv, float)
pts = [[x, y, 0.0] for x in (0.0, 10.0, 20.0) for y in (0.0, 5.0)]
G = np.array(pts, float).reshape(-1)
V = np.zeros(64)
ident = np.identity(4).reshape(-1)
V[20:36] = ident
V[0], V[1] = 0.5, 0.5                      # parameterU, parameterV (normalized)
a = np.array([0, 0, 0, 1, 2, 5, 0, 20], np.int64)        # g topo u v outT outR mode worldMatrix
op_follicle(V, G, D, a)
check("normalized U 0.5 is the middle of a 0..2 surface", abs(V[2] - 10.0) < 1e-9 and abs(V[3] - 2.5) < 1e-9,
      str(V[2:5]))
V[0], V[1] = 1.0, 1.0
op_follicle(V, G, D, a)
check("U = V = 1 is the far corner", abs(V[2] - 20.0) < 1e-9 and abs(V[3] - 5.0) < 1e-9, str(V[2:5]))
cp = _periodic_copies({"kind": "surface", "n": 44, "degreeU": 3, "degreeV": 3, "nu": 11, "nv": 4, "formU": 3, "formV": 1})
check("periodic U surface: its last 3 CV rows copy the first ones", cp == [(0, 32, 12)], str(cp))
cc = _periodic_copies({"kind": "curve", "n": 11, "degree": 3, "form": 3})
check("periodic curve: its last 3 CVs copy the first ones", cc == [(0, 8, 3)], str(cc))
check("open surface: nothing to copy", _periodic_copies({"kind": "surface", "n": 6, "degreeU": 1, "degreeV": 1,
                                                          "nu": 3, "nv": 2, "formU": 0, "formV": 0}) == [])
print("ALL OK" if not fails else "FAILED %s" % fails)
