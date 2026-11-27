"""mayapy tests/maya_import_check.py scene.ma anim.ranim.json expected.json"""
import json, math, sys, os
import maya.standalone; maya.standalone.initialize()
import maya.cmds as cmds
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "maya_plugin"))
import ritmo_maya
cmds.file(sys.argv[1], open=True, force=True)
ritmo_maya.import_animation(sys.argv[2])
exp = json.load(open(sys.argv[3]))
worst = 0
for cid, samples in exp.items():
    node, attr = cid.rsplit(".", 1)
    for t, v in samples:
        mv = cmds.keyframe(node + "." + attr, q=True, eval=True, time=(t, t))[0]
        if "rotate" in attr:
            mv = math.radians(mv)
        worst = max(worst, abs(mv - v))
print("ROUNDTRIP max error:", worst)
