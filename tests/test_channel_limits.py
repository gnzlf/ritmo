"""python tests/test_channel_limits.py rig.rrig.json : channels with limits (attribute min / max, transform limits)
stop at them however they are animated (keys past the limit, a tween, a layer), as in Maya: the evaluated pose and the
channel value hold at the limit, the keys keep what was typed. Skipped when the rig has no limited translate / rotate."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import numpy as np
from ritmo.core.scene import Scene
from ritmo.core.animation import AnimCurve

fails = []


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


s = Scene()
s.add_rig(sys.argv[1])
inst = s.rigs[0]
cands = [(c, ch) for c, ch in inst.rig.channels.items() if ch.plug in ("translate", "rotate")
         and ch.maxv is not None and ch.maxv < 1e20 and c.split(".")[0] in {x.name for x in inst.rig.controls}]
if not cands:
    print("no limited translate / rotate channel: skipped")
    print("ALL OK")
    sys.exit(0)
cid, ch = cands[0]
node = cid.split(".")[0]
print("channel", cid, ch.minv, ch.maxv)


def world(frame):
    s.frame = frame
    s.invalidate()
    snap = s.snapshot(frame)[0]
    return np.asarray(snap["ctrl"][node], float)


c = inst.curves[cid] = AnimCurve()
c.set_key(1, ch.maxv)
c.set_key(10, ch.maxv + 5.0)
s.invalidate()
at_max = world(1)
past = world(10)
check("evaluated pose stops at the max", np.allclose(at_max, past, atol=1e-6), "%s" % np.abs(at_max - past).max())
check("channel value holds at the max", abs(inst.channel_value(cid, 10) - ch.maxv) < 1e-9, str(inst.channel_value(cid, 10)))
check("the key keeps its value", abs(c.keys[-1].v - (ch.maxv + 5.0)) < 1e-9)
print("ALL OK" if not fails else "FAILED %s" % fails)
