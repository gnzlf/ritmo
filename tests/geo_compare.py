"""python tests/geo_compare.py rig poses pi node.plug ...  : compares geometry plug points Ritmo vs Maya, stage by stage"""
import json, os, subprocess, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ritmo.engine.runtime import RigProgram
from ritmo.engine.compiler import norm_plug

MAYAPY = r"C:\Program Files\Autodesk\Maya2024\bin\mayapy.exe"
SCENE = os.environ.get("RITMO_TEST_SCENE", "")   # Maya scene of the production rig under test
rig, poses, pi = sys.argv[1:4]
plugs = sys.argv[4:]
subprocess.run([MAYAPY, "tests/maya_geo_probe.py", SCENE, poses, pi, "work/geo_probe.json"] + plugs,
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
maya = json.load(open("work/geo_probe.json"))
rp = RigProgram(rig); c = rp.compiler
rp.reset()
for k, v in json.load(open(poses))["poses"][int(pi)]["values"].items():
    rp.set_channel(k, v, degrees=True)
rp.run(); rp.run()
for p in plugs:
    node, plug = p.split(".", 1)
    plug = norm_plug(plug)
    g = c.gslots.get(("go", node, plug)) or c.gslots.get(("g", node, plug))
    mv = maya.get(p)
    if g is None or isinstance(mv, str):
        print("%-55s ritmo=%s maya=%s" % (p, "?" if g is None else "ok", mv if isinstance(mv, str) else "ok"))
        continue
    off, desc = g
    mine = rp.G[off:off + 3 * desc["n"]].reshape(-1, 3)
    ref = np.array(mv)
    if ref.shape != mine.shape:
        print("%-55s shape %s vs %s" % (p, mine.shape, ref.shape)); continue
    e = np.linalg.norm(mine - ref, axis=1)
    d = (mine - ref).mean(0)
    print("%-55s max %.4f mean %.4f  mean offset %s  ritmo[0] %s maya[0] %s" % (p, e.max(), e.mean(), np.round(d, 3), np.round(mine[0], 3), np.round(ref[0], 3)))
