"""python tests/test_uvpin_rig.py out_dir : Maya uvPin rivets on NURBS ribbons (tests/maya_uvpin_rig.py) in the engine."""
import json, math, os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ritmo.engine.adapter import EngineRig
out = sys.argv[1]
# NURBS surfaces are exact; on meshes Maya's in-polygon interpolation is not fully reproduced (pin within ~1% of an
# edge length on coarse, non-planar quads), so the mesh rig gets a looser bound
MESH = len(sys.argv) > 2 and sys.argv[2] == "mesh"
TOL_P, TOL_R = (0.06, 0.05) if MESH else (1e-3, 1e-3)
rig = EngineRig(os.path.join(out, "pin_rig.rrig.json"))
poses = json.load(open(os.path.join(out, "pin_poses.json")))
rest = {cid: ch.get() for cid, ch in rig.channels.items()}
fails = []
for pi, pose in enumerate(poses):
    for cid, v in rest.items():
        rig.channels[cid].set(v)
    for cid, v in pose["values"].items():
        ch = rig.channels[cid]
        ch.set(math.radians(v) if ch.kind == "angle" else v)
    rig.evaluate(); rig.evaluate()
    snap = rig.snapshot()
    worst = 0.0; wn = None
    for name, m in pose["worlds"].items():
        got = snap["ctrl"].get(name)
        if got is None:
            fails.append((pi, name, "missing")); continue
        A = np.asarray(got); B = np.asarray(m).reshape(4, 4)
        e = max(float(np.abs(A[3, :3] - B[3, :3]).max()) / TOL_P, float(np.abs(A[:3, :3] - B[:3, :3]).max()) / TOL_R)
        if e > worst:
            worst, wn = e, name
    ok = worst < 1.0
    print("pose %d: %d rivets, worst %.2f of tolerance (%s) %s" % (pi, len(pose["worlds"]), worst, wn, "OK" if ok else "FAIL"))
    if not ok:
        fails.append((pi, wn))
print("ALL OK" if not fails else "FAILED %s" % fails[:5])
