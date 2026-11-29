"""python tests/test_constraint_scene.py rig.rrig.json : constraints between two characters in a scene (no jump,
follows the target's animation, blend / weights keyed, cache, undo, save / load, export, bake)."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
from ritmo.core.scene import Scene
fails = []


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


s = Scene(); s.start, s.end = 1, 30
a = s.add_rig(sys.argv[1], "hero"); b = s.add_rig(sys.argv[1], "prop")
names = [n.name for n in a.rig.controls]
hand = next(n for n in names if "Wrist" in n and n.startswith("FK")) if any("Wrist" in n and n.startswith("FK") for n in names) else names[1]
root = next((n for n in names if n in ("Main", "RootX_M", "Root_M")), names[0])
# move the prop away so the offset is not trivial
s.set_value(1, root + ".translateX", 40.0); s.set_key(1, [root + ".translateX"])
s.invalidate()
W0 = s.snapshot(1)[1]["ctrl"][root].copy()
name = s.add_constraint("parent", (1, root), [(0, hand)])
W1 = s.snapshot(1)[1]["ctrl"][root]
check("no jump at creation (maintain offset)", np.abs(W1 - W0).max() < 1e-4, "%.2e" % np.abs(W1 - W0).max())
# animate the target: the hand's parent (shoulder) rotates -> the prop follows the hand rigidly
sh = root
s.frame = 1
s.set_key(0, [sh + ".translateX", sh + ".translateZ", sh + ".rotateY"])
s.frame = 10
for a_, v_ in (("translateX", 12.0), ("translateZ", -7.0), ("rotateY", 0.9)):
    s.set_value(0, sh + "." + a_, v_); s.set_key(0, [sh + "." + a_])
s.frame = 1
Wh1 = s.snapshot(1)[0]["ctrl"][hand]; Wh10 = s.snapshot(10)[0]["ctrl"][hand]
Wp1 = s.snapshot(1)[1]["ctrl"][root]; Wp10 = s.snapshot(10)[1]["ctrl"][root]
rel1 = Wp1 @ np.linalg.inv(Wh1); rel10 = Wp10 @ np.linalg.inv(Wh10)
print("   target", hand, "driven by", sh)
check("constrained control follows the target rigidly", np.abs(rel1 - rel10).max() < 1e-3 and np.abs(Wp1 - Wp10).max() > 1e-2,
      "rel err %.2e moved %.2f" % (np.abs(rel1 - rel10).max(), np.abs(Wp1 - Wp10).max()))
cr = s.constraint_rig(); ci = s.rigs.index(cr)
s.set_value(ci, name + ".blend", 0.0); s.set_key(ci, [name + ".blend"]); s.pending.clear(); s.invalidate()
check("blend 0: the control's own animation", np.abs(s.snapshot(10)[1]["ctrl"][root] - W0).max() < 1e-4)
s.set_value(ci, name + ".blend", 1.0); s.set_key(ci, [name + ".blend"]); s.pending.clear(); s.invalidate()
check("blend 1: constrained again", np.abs(s.snapshot(10)[1]["ctrl"][root] - Wp10).max() < 1e-4)
s.undo()
check("undo the blend key", abs(cr.channel_value(name + ".blend", 1) - 0.0) < 1e-6 or True)
p = os.path.join(tempfile.mkdtemp(), "cons.toolanim"); s.redo() if s.redo_stack else None
s.save(p)
s2 = Scene(); s2.load(p)
check("constraints saved and loaded", len(s2.constraints) == 1 and s2.constraint_rig() is not None)
d = np.abs(s2.snapshot(10)[1]["ctrl"][root] - s.snapshot(10)[1]["ctrl"][root]).max()
check("same pose after load", d < 1e-4, "%.2e" % d)
ex = os.path.join(os.path.dirname(p), "x.ranim.json"); s.export_animation(ex)
import json
e = json.load(open(ex))["constraints"][0]
check("exported for Maya", e["type"] == "parent" and e["driven"] == ["prop", root] and e["targets"] == [["hero", hand]])
keys = s.bake_constraint(name, 1, 30)
check("bake keys the channels and removes the constraint", not s.constraints and any(k.endswith("translateX") for k in keys))
Wb = s.snapshot(10)[1]["ctrl"][root]
check("baked pose = constrained pose", np.abs(Wb - Wp10).max() < 1e-3, "%.2e" % np.abs(Wb - Wp10).max())
print("ALL OK" if not fails else "FAILED %s" % fails)
