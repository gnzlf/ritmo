"""python tests/first_diff.py rig.json poses.json pose_index dump.json [N]
Finds the first DAG nodes (in evaluation order) whose world matrix diverges from Maya."""
import json, math, os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ritmo.engine.runtime import RigProgram

rig, poses, pi, dump = sys.argv[1:5]
N = int(sys.argv[5]) if len(sys.argv) > 5 else 15
rp = RigProgram(rig)
c = rp.compiler
pose = json.load(open(poses))["poses"][int(pi)]
ref = json.load(open(dump))
rp.reset()
for k, v in pose["values"].items():
    rp.set_channel(k, v, degrees=True)
rp.run(); rp.run()
order = {}
for k, (name, part) in enumerate(c._order_cache):
    if part == "world" and name not in order:
        order[name] = k
bad = []
nbad = 0
for name, m in ref.items():
    if (name, "worldMatrix") not in c.oslots:
        continue
    s = c.oslots[(name, "worldMatrix")][0]
    mine = rp.V[s:s + 16].reshape(4, 4)
    e = float(np.abs(mine - np.array(m).reshape(4, 4)).max())
    if e > 1e-3:
        nbad += 1
        bad.append((order.get(name, 10 ** 9), name, e))
bad.sort()
print("mismatching DAG nodes: %d / %d" % (nbad, len(ref)))
for o, name, e in bad[:N]:
    n = c.nodes[name]
    ins = [(dp, sn, sp) for (dn, dp, dc), (sn, sp, sc) in c.incoming.items() if dn == name]
    print("%6d %-40s err %.4f  parent=%s  in=%s" % (o, name, e, n.get("parent"), ins[:6]))

print("\n--- bad nodes whose parent is OK (local root causes) ---")
badset = {b[1] for b in bad}
roots = [b for b in bad if c.nodes[b[1]].get("parent") not in badset]
print(len(roots))
for o, name, e in roots[:N]:
    n = c.nodes[name]
    ins = [(dp, sn, sp) for (dn, dp, dc), (sn, sp, sc) in c.incoming.items() if dn == name]
    pv = n["values"].get("parentWorld")
    print("%6d %-40s err %.4f parent=%s pw=%s in=%s" % (o, name, e, n.get("parent"), None if pv is None else [round(x, 2) for x in pv[12:15]], ins[:4]))
    s = c.oslots[(name, "worldMatrix")][0]
    print("        mine", np.round(rp.V[s + 12:s + 15], 3), "maya", np.round(np.array(ref[name][12:15]), 3))
