"""python tests/test_models_maya.py : a model made in toolanim (cube + extrude, keyed transform) is rebuilt in Maya
by ritmo_maya.import_models (runs mayapy) with the same points, faces, bounding box and keys."""
import json, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
from ritmo.core import polymesh as pm
MAYAPY = os.environ.get("RITMO_MAYAPY", r"C:/Program Files/Autodesk/Maya2024/bin/mayapy.exe")
c = pm.cube(2, 2, 2)
top = next(i for i in range(6) if c.face_normal(i)[1] > 0.9)
e, _ = pm.extrude(c, [top], 1.0)
d = [{"name": "pCube1", "points": e.points.tolist(), "faces": e.faces, "smooth": 0,
      "curves": {"translateX": [[1, 0, "linear", "linear"], [10, 5, "linear", "linear"]]},
      "static": {"translateY": 1.0, "rotateY": 30.0}}]
tmp = tempfile.mkdtemp()
inp, out = os.path.join(tmp, "in.json"), os.path.join(tmp, "out.json")
json.dump(d, open(inp, "w"))
subprocess.run([MAYAPY, os.path.join(os.path.dirname(__file__), "maya_models_probe.py"), inp, out], capture_output=True)
r = json.load(open(out))
fails = []
def check(name, cond, extra=""):
    print("%-48s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)
check("same topology in Maya", r["verts"] == len(e.points) and r["faces"] == len(e.faces), "%s / %s" % (r["verts"], r["faces"]))
check("keys and static values", abs(r["tx10"] - 5.0) < 1e-6 and abs(r["ry"] - 30.0) < 1e-6)
# bounding box: points rotated 30 deg about Y, moved (5, 1, 0)
R = np.radians(30.0)
M = np.array([[np.cos(R), 0, -np.sin(R)], [0, 1, 0], [np.sin(R), 0, np.cos(R)]])
W = e.points @ M + [5.0, 1.0, 0.0]
bb = list(W.min(0)) + list(W.max(0))
check("same world bounding box", np.abs(np.array(r["bbox"]) - bb).max() < 1e-4, str(np.round(r["bbox"], 3)))
print("ALL OK" if not fails else "FAILED %s" % fails)
