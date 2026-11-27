"""mayapy tests/maya_dump.py scene rig.json poses.json pose_index out.json : world matrices of all exported DAG nodes"""
import json, math, sys
import maya.standalone
maya.standalone.initialize(name="python")
import maya.cmds as cmds
scene, rig, poses, pi, out = sys.argv[1:6]
pi = int(pi)
cmds.file(scene, open=True, force=True, prompt=False, ignoreVersion=True)
d = json.load(open(rig))
pose = json.load(open(poses))["poses"][pi]
for k, v in pose["values"].items():
    try:
        cmds.setAttr(k, v)
    except Exception:
        pass
res = {}
for n in d["nodes"]:
    if n["type"] in ("transform", "joint") and cmds.objExists(n["name"]):
        try:
            res[n["name"]] = cmds.xform(n["name"], q=True, worldSpace=True, matrix=True)
        except Exception:
            pass
json.dump(res, open(out, "w"))
print("DONE", len(res))
