"""python tests/test_crowd_c4d.py rig.rrig.json [outdir] : crowd for Cinema 4D (caches, script, time steps, axes).
Cinema 4D itself is not needed: its module is replaced by a few stand-ins, so only toolanim's side is checked."""
import os, sys, tempfile, types
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
from ritmo.core.scene import Scene
from ritmo.core import crowd as cr
from ritmo.io import crowd_c4d, alembic
fails = []


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


s = Scene()
s.start, s.end = 1, 10
c = cr.data(s)
rig = os.path.abspath(sys.argv[1])
cr.add_source(s, rig, "Hero")
R = cr._rig(rig)
ch = cr.root_control(R) + ".translateX"
c["clips"].append({"name": "slide", "start": 1, "end": 10, "values": {ch: [float(i) for i in range(10)]},
                   "from": "", "root": cr.root_control(R)})
cr.add_agents(s, [(i * 100.0, 0, i * 50.0) for i in range(30)], offset_range=(0, 9), seed=3)
out = sys.argv[2] if len(sys.argv) > 2 else tempfile.mkdtemp()
path = os.path.join(out, "crowd.py")
r = crowd_c4d.export(s, path, 0)
print("  ", r)
check("every offset kept with 0", r["exact"] and r["agents"] == 30 and
      r["characters"] == len({a["offset"] for a in c["agents"]}))
r4 = crowd_c4d.export(s, os.path.join(out, "few.py"), 4)
check("offsets limited to 4", not r4["exact"] and r4["characters"] <= 4)

# the script, with stand-ins for c4d
fake = types.ModuleType("c4d")
fake.Vector = lambda x, y, z: np.array([x, y, z], float)
fake.Matrix = lambda off, v1, v2, v3: (off, v1, v2, v3)
sys.modules["c4d"] = fake
ns = {"__name__": "crowd_script", "__file__": path}
exec(compile(open(path, encoding="utf-8").read(), path, "exec"), ns)
compile(ns["EFFECTOR"], "effector", "exec")
D = ns["DATA"]
check("the script finds its folder", ns["folder"]() == out)
a = D["agents"][3]
off, v1, v2, v3 = ns["matrix"](a["M"], 1, -1, 1.0)
M = np.array(a["M"]).reshape(4, 4)
p = np.array([1.0, 2.0, 3.0])
want = (np.r_[p, 1] @ M)[:3] * [1, 1, -1]
q = p * [1, 1, -1]
check("placement mirrored to Cinema 4D's axes", np.allclose(off + q[0] * v1 + q[1] * v2 + q[2] * v3, want, atol=1e-4))
pr = D["pairs"][0]
ok = True
for ag in c["agents"]:
    e = next(x for x in D["agents"] if x["id"] == ag["id"])
    st = pr["steps"][e["step"]]
    for f in (1, 7, 33):
        ok &= int((f + (st["offset"] - st["speed"]) % pr["frames"]) % pr["frames"]) == cr.agent_frame(ag, c["clips"][0], f)
check("same clip frame as toolanim at every time", ok)
b = cr.bake(c["sources"][0], c["clips"][0])
check("a cache per variant and clip, closed loop", os.path.getsize(os.path.join(out, "abc", pr["file"])) > 0
      and pr["frames"] == b["nf"] and len(pr["meshes"]) >= len(b["meshes"]))
print("ALL OK" if not fails else "FAILED %s" % fails)
sys.exit(1 if fails else 0)
