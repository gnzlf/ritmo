"""python tests/test_per_control.py rig.json per_control.json : per-control parity report"""
import json, os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ritmo.engine.runtime import RigProgram

rp = RigProgram(sys.argv[1])
tests = json.load(open(sys.argv[2]))
rows = []
for t in tests:
    rp.reset()
    rp.set_channel("%s.%s" % (t["ctrl"], t["attr"]), t["value"], degrees=True)
    rp.run()
    ce = 0.0; worst = ""
    for c, m in t["worlds"].items():
        w = rp.control_world(c)
        if w is None:
            continue
        e = float(np.abs(w - np.array(m).reshape(4, 4)).max())
        if e > ce:
            ce, worst = e, c
    me = 0.0; wm = ""
    for name, p in t["points"].items():
        mine = rp.mesh_world(name)
        ref = np.array(p).reshape(-1, 3)
        if mine is None or mine.shape != ref.shape:
            continue
        e = float(np.linalg.norm(mine - ref, axis=1).max())
        if e > me:
            me, wm = e, name
    rows.append((me, ce, t["ctrl"], t["attr"], worst, wm))
ok = sum(1 for r in rows if r[0] < 0.2 and r[1] < 0.01)
print("controls tested: %d   match (ctrl<0.01, mesh<0.2): %d" % (len(rows), ok))
for me, ce, c, a, w, wm in sorted(rows, reverse=True)[:int(sys.argv[3]) if len(sys.argv) > 3 else 40]:
    print("%-28s %-9s mesh %8.3f (%s)  ctrl %8.3f (%s)" % (c, a, me, wm[:18], ce, w))
