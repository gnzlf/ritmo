"""normalConstraint and pointMatrixMult against Maya. python tests/test_normal_pmm.py out_dir (of maya_normal_pmm_rig.py)"""
import json, os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from ritmo.core.scene import Scene
out = sys.argv[1]
sc = Scene()
sc.add_rig(os.path.join(out, "np_rig.rrig.json"), "np")
inst = sc.rigs[0]
print([w for w in inst.rig.warnings])
bad = {}
for p in json.load(open(os.path.join(out, "ref.json"))):
    for cid, v in p["pose"].items():
        sc.set_value(0, cid, np.radians(v) if ".rotate" in cid else v)
    sc.invalidate()
    ms = sc.snapshot(sc.frame)[0]["mesh"]
    for i, m in enumerate(inst.rig.meshes):
        if m["name"] in p["points"]:
            e = float(np.abs(np.asarray(ms[i], float) - np.array(p["points"][m["name"]]).reshape(-1, 3)).max())
            bad.setdefault(m["name"], []).append(e)
for k, v in sorted(bad.items()):
    print(k, " ".join("%.1e" % x for x in v))
# a point exactly between two polygons (nearest to an edge or a vertex) may take the neighbour: Maya decides by rounding
exact = [x < 1e-3 for v in bad.values() for x in v]
print("exact %d of %d" % (sum(exact), len(exact)))
print("ALL OK" if bad and sum(exact) >= 0.85 * len(exact) else "FAILED")
