"""python tests/probe.py rig poses pi maya_probe.json : compare Ritmo plug values with Maya probe output"""
import json, math, os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ritmo.engine.runtime import RigProgram
from ritmo.engine.compiler import norm_plug
rig, poses, pi, mp = sys.argv[1:5]
rp = RigProgram(rig); c = rp.compiler
for k, v in json.load(open(poses))["poses"][int(pi)]["values"].items():
    rp.set_channel(k, v, degrees=True)
rp.run(); rp.run()
ANG = ("rotate", "Rotate", "jointOrient", "twist", "roll")
for p, mv in json.load(open(mp)).items():
    node, plug = p.split(".", 1)
    comp = -1
    if plug[-1] in "XYZ" and plug[:-1] in ("translate", "rotate", "scale", "outputRotate", "outputTranslate", "outputScale", "output", "output3D", "input1", "input2", "constraintRotate", "constraintTranslate", "jointOrient"):
        comp = "XYZ".index(plug[-1]); plug = plug[:-1]
    plug = norm_plug(plug)
    if (node, plug) in c.oslots:
        s, size = c.oslots[(node, plug)]
    elif (node, plug) in c.vslots:
        s, size = c.vslots[(node, plug)]
        if ("cmp", node, plug) in c.vslots: s, size = c.vslots[("cmp", node, plug)]
    else:
        try:
            s = c.inp(node, plug); size = 16 if "atrix" in plug else 3
        except Exception as e:
            print("%-60s ritmo: ? (%s)  maya: %s" % (p, e, mv)); continue
    v = rp.V[s:s + size] if comp < 0 else rp.V[s + comp:s + comp + 1]
    if any(a in plug for a in ANG) and "atrix" not in plug:
        v = np.degrees(v)
    print("%-60s ritmo: %s\n%-60s maya:  %s" % (p, np.round(v, 4).tolist(), "", np.round(np.array(mv, float), 4).tolist() if not isinstance(mv, str) else mv))
