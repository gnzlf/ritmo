"""mayapy tests/maya_deformer_import_probe.py out.json : ritmo_maya.import_deformers on a cube (toolanim -> Maya)."""
import json, os, sys
import maya.standalone
maya.standalone.initialize(name="python")
import maya.cmds as cmds
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "maya_plugin"))
import ritmo_maya

DEFS = [
    {"name": "bend1", "type": "bend", "targets": [["", "pCubeShape1"]], "rest": None,
     "curves": {"curvature": [[1, 0.0, "linear", "linear"], [11, 60.0, "linear", "linear"]]},
     "static": {"translateX": 0.3, "translateY": -0.2, "translateZ": 0.1, "rotateX": 20.0, "rotateY": 10.0,
                "rotateZ": -35.0, "scaleX": 1.4, "scaleY": 1.1, "scaleZ": 0.9, "lowBound": -1.0, "highBound": 1.0,
                "envelope": 1.0}},
    {"name": "cluster1", "type": "cluster", "targets": [["", "pCubeShape2"]],
     "rest": [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0.5, 1.0, 0.0, 1],
     "curves": {"translateY": [[1, 1.0, "linear", "linear"], [11, 3.0, "linear", "linear"]]},
     "static": {"translateX": 0.5, "translateZ": 0.0, "rotateX": 0.0, "rotateY": 0.0, "rotateZ": 0.0,
                "scaleX": 1.0, "scaleY": 1.0, "scaleZ": 1.0, "envelope": 1.0}},
]
cmds.file(new=True, force=True)
a = cmds.polyCube(w=1.6, h=2.4, d=1.2, sx=6, sy=10, sz=5)[0]
b = cmds.polyCube(w=1.0, h=2.0, d=1.0, sx=3, sy=6, sz=3)[0]
cmds.xform(b, t=(0.5, 1.0, 0.0))
pin = {n: cmds.xform(n + ".vtx[*]", q=True, ws=True, t=True) for n in (a, b)}
made = ritmo_maya.import_deformers(DEFS)
res = {"made": made, "in": pin, "out": {}}
for f in (1, 6, 11):
    cmds.currentTime(f, edit=True)
    res["out"][str(f)] = {n: cmds.xform(n + ".vtx[*]", q=True, ws=True, t=True) for n in (a, b)}
    res.setdefault("handle", {})[str(f)] = cmds.xform(cmds.listConnections("bend1.matrix") or "bend1Handle", q=True, ws=True, m=True)
json.dump(res, open(sys.argv[1], "w"))
print("DONE", made)
