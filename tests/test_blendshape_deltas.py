"""python tests/test_blendshape_deltas.py : blendShape targets whose stored deltas are garbage (rigs exported before
v26 could keep memory Maya had freed: denormal / astronomic floats that sent vertices to infinity) are left out
instead of exploding the mesh; real deltas pass. Prints ALL OK / FAILED."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import numpy as np  # noqa: E402
from ritmo.engine.compiler import _sane_deltas  # noqa: E402

fails = []


def check(name, cond):
    print("%-56s %s" % (name, "OK" if cond else "FAIL"))
    if not cond:
        fails.append(name)


check("real deltas pass", _sane_deltas(np.array([0.0, 0.12, -3.5, 1e-6, 25.0, 0.0])))
check("infinite deltas rejected", not _sane_deltas(np.array([0.0, np.inf, 1.0])))
check("astronomic deltas rejected", not _sane_deltas(np.array([0.0, 7.8e247, 1.0])))
check("denormal garbage rejected", not _sane_deltas(np.array([3.2e-322, 1.7e-315, 0.0])))
print("ALL OK" if not fails else "FAILED %s" % fails)
