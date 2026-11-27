"""python tests/chain_cmp.py rig poses pi dump node... : per-node position/rotation error vs Maya dump"""
import json, os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ritmo.engine.runtime import RigProgram
rig, poses, pi, dump = sys.argv[1:5]
names = sys.argv[5:]
rp = RigProgram(rig); c = rp.compiler
ref = json.load(open(dump))
rp.reset()
for k, v in json.load(open(poses))["poses"][int(pi)]["values"].items():
    rp.set_channel(k, v, degrees=True)
rp.run(); rp.run()
for nm in names:
    if (nm, "worldMatrix") not in c.oslots or nm not in ref:
        print(nm, "missing"); continue
    s = c.oslots[(nm, "worldMatrix")][0]
    A = rp.V[s:s + 16].reshape(4, 4); B = np.array(ref[nm]).reshape(4, 4)
    ra = A[:3, :3] / np.linalg.norm(A[:3, :3], axis=1)[:, None]
    rb = B[:3, :3] / np.linalg.norm(B[:3, :3], axis=1)[:, None]
    ang = np.degrees(np.arccos(np.clip((np.trace(ra @ rb.T) - 1) / 2, -1, 1)))
    print("%-34s pos %8.3f  rot %7.2f deg  scale %s vs %s  mine %s maya %s" % (nm, np.linalg.norm(A[3, :3] - B[3, :3]), ang,
          np.round(np.linalg.norm(A[:3, :3], axis=1), 3), np.round(np.linalg.norm(B[:3, :3], axis=1), 3), np.round(A[3, :3], 2), np.round(B[3, :3], 2)))
