"""python tests/test_dynamics.py rig.rrig.json chain_ctrl1 chain_ctrl2 ... : dynamics layer on an FK chain."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
from ritmo.core.scene import Scene
from ritmo.core import dynamics
sc = Scene(); inst = sc.add_rig(sys.argv[1]); rig = inst.rig
names = sys.argv[2:]
chans = {}
for n in names:
    m = {}
    for cid, ch in rig.channels.items():
        if cid.startswith(n + ".") and ch.plug == "rotate":
            m["rxyz"[ch.comp + 1 if False else 0] if False else ("rx", "ry", "rz")[ch.comp]] = cid
    chans[n] = m
# animate the chain root: a fast swing between frames 1 and 10, held afterwards
root_cid = chans[names[0]].get("ry") or chans[names[0]].get("rz")
sc.start, sc.end = 1, 40
for f, v in ((1, 0.0), (10, 1.2), (40, 1.2)):
    sc.frame = f; sc.set_key(0, [root_cid]); inst.curves[root_cid].set_key(f, v)
sc.invalidate()
res = dynamics.simulate(sc, 0, names, 1, 40, 0.25, 0.15, 0.0, 4, chan_map=lambda n: chans[n])
li = dynamics.bake_to_layer(sc, 0, res, lambda n: chans[n])
ok = True
def check(name, cond, info=""):
    global ok
    ok &= bool(cond); print("%-44s %s %s" % (name, "OK" if cond else "FAIL", info))
check("layer created with keys", li >= 1 and any(inst.layer_curves[li].values()))
# the tip lags behind while the root swings, then settles back to the animated pose
off = lambda f: max(abs(inst.layer_curves[li][c].evaluate(f)) for c in chans[names[-1]].values() if c in inst.layer_curves[li]) \
    if any(c in inst.layer_curves[li] for c in chans[names[-1]].values()) else 0.0
lag = max(off(f) for f in range(3, 15))
settle = off(40)
check("chain lags during the swing", lag > 1e-3, "max offset %.3f rad" % lag)
check("chain settles at the end", settle < lag * 0.5, "end offset %.4f" % settle)
w0 = [np.asarray(s["ctrl"][names[-1]][3, :3]).copy() for s in [sc.evaluate(8, use_pending=False)[0]]][0]
sc.layers[li - 1]["mute"] = True; sc.invalidate()
w1 = np.asarray(sc.evaluate(8, use_pending=False)[0]["ctrl"][names[-1]][3, :3])
check("muting the layer removes the overlap", np.linalg.norm(w0 - w1) > 1e-4, "tip moved %.3f" % np.linalg.norm(w0 - w1))
print("ALL OK" if ok else "SOME FAILED")
for n in names:
    cs = [c for c in chans[n].values() if c in inst.layer_curves[li]]
    print("  %-14s max layer offset %.3f rad" % (n, max((abs(inst.layer_curves[li][c].evaluate(f)) for c in cs for f in range(1, 41)), default=0.0)))
