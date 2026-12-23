"""python tests/test_pose_table.py : Maya poseInterpolator outputs come from a table the exporter samples in Maya over
the driver joint's rotate; the engine's POSETABLE op interpolates it (trilinear, angles wrapped to -180..180).
Prints ALL OK / FAILED."""
import math, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import numpy as np  # noqa: E402
from ritmo.engine.vm import op_posetable  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


n, start, step = 25, -180, 15
ang = np.arange(n) * step + start
# two outputs: a linear function of the rotation and a bump
X, Y, Z = np.meshgrid(ang, ang, ang, indexing="ij")
tab = np.stack([0.01 * X + 0.02 * Y - 0.005 * Z, np.cos(np.radians(Y))], -1).reshape(-1)
D = tab.astype(float)
V = np.zeros(32)
a = np.array([0, 0, n, start, step, 2, 10, 11], np.int64)
for rot in ([7.5, -23.0, 40.0], [0.0, 0.0, 0.0], [190.0, 5.0, -365.0]):
    V[0:3] = np.radians(rot)
    op_posetable(V, D, a)
    w = [((r + 180) % 360) - 180 for r in rot]
    exp = 0.01 * w[0] + 0.02 * w[1] - 0.005 * w[2]
    check("linear output at %s" % rot, abs(V[10] - exp) < 1e-9, "%.4f vs %.4f" % (V[10], exp))
V[0:3] = np.radians([0.0, 45.0, 0.0]); op_posetable(V, D, a)
check("a sampled point is exact", abs(V[11] - math.cos(math.radians(45))) < 1e-9)
print("ALL OK" if not fails else "FAILED %s" % fails)
