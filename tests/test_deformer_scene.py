"""python tests/test_deformer_scene.py engine_rig.rrig.json : deformers made in toolanim on a rig's meshes."""
import os, sys, tempfile
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ritmo.core.scene import Scene
from ritmo.core import deformers as dfm
fails = []
def check(name, cond, extra=""):
    print("%-52s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)
s = Scene(); inst = s.add_rig(sys.argv[1]); s.start, s.end = 1, 20
mi = max(range(len(inst.rig.meshes)), key=lambda i: inst.rig.meshes[i]["n"])
base = np.asarray(s.snapshot(1)[0]["mesh"][mi], float).copy()
name = s.add_deformer("bend", [(0, mi)])
dr = s.deformer_rig()
check("deformer rig with a control per deformer", dr is not None and name in dr.rig.nodes)
s.set_value(s.rigs.index(dr), name + ".curvature", 60.0)
snap = s.snapshot(1)
got = np.asarray(snap[0]["mesh"][mi], float)
W = snap[s.rigs.index(dr)]["ctrl"][name]
exp = dfm.nonlinear("bend", base, W, {"curvature": 60.0})
check("bend deforms the mesh like Maya's math", np.abs(got - exp).max() < 1e-3 and np.abs(got - base).max() > 1e-2,
      "moved %.2f err %.2e" % (np.abs(got - base).max(), np.abs(got - exp).max()))
check("rig cache stays undeformed", np.abs(np.asarray(s._rig_cache(inst)[1]["mesh"][mi], float) - base).max() < 1e-6)
di = s.rigs.index(dr)
s.frame = 1; s.set_key(di, [name + ".curvature"])
s.frame = 10; s.set_value(di, name + ".curvature", -30.0, autokey=True)
check("curvature animated", abs(dr.channel_value(name + ".curvature", 10) + 30) < 1e-6 and abs(dr.channel_value(name + ".curvature", 1) - 60) < 1e-6)
c = s.add_deformer("cluster", [(0, mi)])
dr = s.deformer_rig(); di = s.rigs.index(dr)
s.set_value(di, c + ".translateY", dr.channel_value(c + ".translateY", 1) + 5.0)
g2 = np.asarray(s.snapshot(1)[0]["mesh"][mi], float)
check("cluster moves the points with its handle", abs((g2 - got)[:, 1].mean() - 5.0) < 1e-3, "%.3f" % (g2 - got)[:, 1].mean())
g2f = np.asarray(s.snapshot(s.frame)[0]["mesh"][mi], float)
dm = s.add_deformer("deltaMush", [(0, mi)])
g3 = np.asarray(s.snapshot(s.frame)[0]["mesh"][mi], float)
check("delta mush at its rest frame keeps the shape", np.abs(g3 - g2f).max() < 0.05, "%.4f" % np.abs(g3 - g2f).max())
p = os.path.join(tempfile.mkdtemp(), "dfm.toolanim"); s.save(p)
s2 = Scene(); s2.load(p)
g4 = np.asarray(s2.snapshot(10)[0]["mesh"][mi], float)
g5 = np.asarray(s.snapshot(10)[0]["mesh"][mi], float)
check("deformers + their animation saved with the scene", np.abs(g4 - g5).max() < 1e-3, "%.2e" % np.abs(g4 - g5).max())
s.undo()
check("undo removes the last deformer", [d["name"] for d in s.deformers] == [name, c])
ex = s.export_deformers()
check("export lists deformers with curves", ex[0]["curves"].get("curvature") and ex[0]["type"] == "bend")
s.delete_deformer(c)
check("delete deformer", [d["name"] for d in s.deformers] == [name])
print("ALL OK" if not fails else "FAILED %s" % fails)
