"""python tests/test_nonlinear_rig.py out_dir : Maya nonLinear deformers inside a rig (exported by
tests/maya_nonlinear_rig.py) evaluated by the engine, against Maya's own points."""
import json, math, os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ritmo.engine.adapter import EngineRig
out = sys.argv[1]
rig = EngineRig(os.path.join(out, "nl_rig.rrig.json"))
poses = json.load(open(os.path.join(out, "nl_poses.json")))
for w in rig.warnings if hasattr(rig, "warnings") else []:
    if "nonLinear" in str(w):
        print("warn:", w)
rest = {cid: ch.get() for cid, ch in rig.channels.items()}
names = [m.get("name", "") for m in rig.meshes]
fails = []
for pi, pose in enumerate(poses):
    for cid, v in rest.items():
        rig.channels[cid].set(v)
    for a, v in pose["values"].items():
        ch = rig.channels["ctrl." + a]
        ch.set(math.radians(v) if ch.kind == "angle" else v)
    rig.evaluate(); rig.evaluate()
    snap = rig.snapshot()
    for mname, pts in pose["meshes"].items():
        idx = next(i for i, n in enumerate(names) if n.split("|")[-1].startswith(mname))
        got = np.asarray(snap["mesh"][idx], float)
        ref = np.asarray(pts, float).reshape(-1, 3)
        e = float(np.abs(got - ref).max())
        ok = e < 2e-3
        print("pose %d %-10s err %.2e %s" % (pi, mname, e, "OK" if ok else "FAIL"))
        if not ok:
            fails.append((pi, mname))
print("ALL OK" if not fails else "FAILED %s" % fails)
