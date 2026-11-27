"""python tests/test_tools.py rig.rrig.json : mirror / flip / Euler filter / pose library (headless)."""
import math
import os
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ritmo.core.scene import Scene  # noqa
from ritmo.core import tools  # noqa

sc = Scene()
inst = sc.add_rig(sys.argv[1])
rig = inst.rig
ok = True


def report(name, good, info=""):
    global ok
    ok &= bool(good)
    print("%-50s %s %s" % (name, "OK  " if good else "FAIL", info))


def world(name):
    snap = sc.evaluate()[0]
    return snap["ctrl"][name]


X = np.diag([-1.0, 1.0, 1.0])
pairs = [("FKShoulder_L", "FKShoulder_R"), ("FKElbow_L", "FKElbow_R"), ("IKLeg_L", "IKLeg_R"), ("IKToes_L", "IKToes_R"), ("Eye_L", "Eye_R")]
report("mirror_name", tools.mirror_name("FKShoulder_L") == "FKShoulder_R" and tools.mirror_name("Root_M") == "Root_M")

for src, dst in pairs:
    if src not in rig.nodes or src not in [n.name for n in rig.controls]:
        continue
    vals = {"rotateX": 0.3, "rotateY": -0.2, "rotateZ": 0.45, "translateX": 1.2, "translateY": -0.7, "translateZ": 0.4}
    for a, v in vals.items():
        cid = "%s.%s" % (src, a)
        if cid in rig.channels:
            sc.set_value(0, cid, v)
    writes = tools.mirror_pose(sc, 0, [src], "mirror")
    for cid, v in writes.items():
        sc.set_value(0, cid, v)
    A = world(src); B = world(dst)
    # B must be A reflected across X: positions mirrored, axes mirrored (up to per-axis sign)
    pa = A[3, :3] * np.array([-1, 1, 1]); pb = B[3, :3]
    ra = A[:3, :3] @ X; rb = B[:3, :3]
    axis_err = max(min(np.linalg.norm(ra[i] - rb[i]), np.linalg.norm(ra[i] + rb[i])) for i in range(3))
    report("mirror %s -> %s" % (src, dst), np.linalg.norm(pa - pb) < 1e-3 and axis_err < 1e-3,
           "pos err %.5f axis err %.5f" % (np.linalg.norm(pa - pb), axis_err))
    sc.reset_channels(0, [c for c in rig.channels if c.split(".")[0] in (src, dst)])

# flip: center control
cid = "FKNeck_M.rotateY"
if cid in rig.channels:
    sc.set_value(0, cid, 0.4)
    w = tools.mirror_pose(sc, 0, ["FKNeck_M"], "flip")
    report("flip center rotateY negated", abs(w.get(cid, 0) + 0.4) < 1e-9, str(w.get(cid)))
    sc.reset_channels(0, [cid])

# Euler filter: keys 170 deg then -170 deg -> 190
cid = "FKShoulder_L.rotateX"
sc.frame = 1; sc.set_value(0, cid, math.radians(170)); sc.set_key(0, [cid])
sc.frame = 5; sc.set_value(0, cid, math.radians(-170)); sc.set_key(0, [cid])
n = tools.euler_filter(sc, 0, ["FKShoulder_L"])
v = math.degrees(inst.curves[cid].key_at(5).v)
report("euler filter unwraps -170 -> 190", abs(v - 190) < 1e-6, "%.3f (%d keys)" % (v, n))

# pose library round trip (temp folder)
folder = tempfile.mkdtemp()
sc.frame = 1
sc.set_value(0, "FKElbow_L.rotateZ", 0.8)
p = tools.save_pose(sc, 0, ["FKElbow_L"], "bend", folder)
sc.reset_channels(0, ["FKElbow_L.rotateZ"])
vals = tools.pose_values(sc, 0, p, amount=0.5)
report("pose blend 50%", abs(vals["FKElbow_L.rotateZ"] - 0.4) < 1e-9, str(vals.get("FKElbow_L.rotateZ")))
vals = tools.pose_values(sc, 0, p, amount=1.0, mirror=True)
report("pose mirrored onto R", "FKElbow_R.rotateZ" in vals)
report("list poses", len(tools.list_poses(folder)) == 1)

# space switch keeps the world transform
sc.frame = 1
for ctrl, attr in (("PoleLeg_L", "followLeg"), ("FKHead_M", "Global"), ("IKSpine3_M", "followRoot"), ("AimEye_M", "follow")):
    cid = "%s.%s" % (ctrl, attr)
    if cid not in rig.channels:
        continue
    ch = rig.channels[cid]
    for c, v in (("%s.rotateY" % ctrl, 0.3), ("%s.translateX" % ctrl, 0.5)):
        if c in rig.channels:
            sc.set_value(0, c, v)
    before = sc.evaluate()[0]["ctrl"][ctrl].copy()
    old = sc.current_value(0, cid)
    hi = ch.maxv if ch.maxv is not None else 10.0
    lo = ch.minv if ch.minv is not None else 0.0
    new = hi if abs(old - hi) > abs(old - lo) else lo
    tools.space_switch(sc, 0, ctrl, cid, new, key=False)
    after = sc.evaluate()[0]["ctrl"][ctrl]
    err = float(np.abs(after - before).max())
    report("space switch %s %.2f->%.2f" % (cid, old, new), err < 1e-4 and abs(sc.current_value(0, cid) - new) < 1e-9, "world err %.2e" % err)

# rotate order switch keeps the orientation on every key
ctrl = "FKShoulder_L"
cids = ["%s.rotate%s" % (ctrl, a) for a in "XYZ"]
for f, vals in ((1, (0.3, 1.2, -0.4)), (12, (-0.8, 0.6, 1.0))):
    sc.frame = f
    for c, v in zip(cids, vals):
        sc.set_value(0, c, v)
    sc.set_key(0, cids)
before = {}
for f in (1, 6, 12):
    before[f] = sc.evaluate(f, use_pending=False)[0]["ctrl"][ctrl].copy()
sc.frame = 1
best = tools.best_rotate_order(sc, 0, ctrl)
tools.rotate_order_switch(sc, 0, ctrl, 2)
errs = [float(np.abs(sc.evaluate(f, use_pending=False)[0]["ctrl"][ctrl] - before[f]).max()) for f in (1, 12)]
report("rotate order switch keeps keys' orientation", max(errs) < 1e-9, "err %.1e (best order %s)" % (max(errs), tools.ORDER_NAMES[best]))
report("rotate order stored", sc.rigs[0].rotate_orders.get(ctrl) == 2)

print("ALL OK" if ok else "FAILURES")
sys.exit(0 if ok else 1)
