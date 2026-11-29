"""mayapy tests/maya_crowd_probe.py outdir : ritmo_maya.import_crowd references a variant per agent, places it
and keys the clip (time offset / loop already applied by toolanim)."""
import json, os, sys
import maya.standalone
maya.standalone.initialize(name="python")
import maya.cmds as cmds
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "maya_plugin"))
import ritmo_maya
out = sys.argv[1]
cmds.file(new=True, force=True)
g = cmds.group(empty=True, name="rig_grp"); m = cmds.group(empty=True, name="Main", parent=g)
cmds.polyCube(name="body")[0]; cmds.parent("body", m)
rig = os.path.join(out, "variant.ma")
cmds.file(rename=rig); cmds.file(save=True, type="mayaAscii", force=True)
cmds.file(new=True, force=True)
M = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 100, 0, 50, 1]
d = {"sources": [{"name": "kid", "maya": rig, "rig": "x"}],
     "agents": [{"id": 7, "source": 0, "matrix": M, "frames": [1, 2, 3], "keys": {"Main.rotateY": [0, 45, 90], "Main.translateX": [0, 1, 2]}}]}
n = ritmo_maya.import_crowd(d)
res = {"made": n, "grp": cmds.xform("crowd_kid_0007_grp", q=True, ws=True, t=True)}
cmds.currentTime(2)
res["ry2"] = cmds.getAttr("crowd_kid_0007:Main.rotateY")
res["tx3"] = cmds.getAttr("crowd_kid_0007:Main.translateX", time=3)
res["ref"] = cmds.referenceQuery("crowd_kid_0007:Main", isNodeReferenced=True)
json.dump(res, open(os.path.join(out, "crowd_probe.json"), "w"))
print("DONE", res)
