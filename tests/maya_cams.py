"""mayapy tests/maya_cams.py file.ranim.json out.rcam.json : the cameras of tests/test_cams.py in Maya, twice (the second
time they are updated), then an edit on a camera of the scene, then read back by the shot exporter."""
import json, os, sys
import maya.standalone; maya.standalone.initialize()
import maya.cmds as cmds
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "maya_plugin"))
import ritmo_maya, ritmo_shot
src, out = sys.argv[1:3]
d = json.load(open(src)); truth = json.load(open(src + ".truth"))
for turn in (1, 2):
    ritmo_maya.import_animation(src)
    worst, bad = 0, []
    for f, nodes in truth.items():
        cmds.currentTime(int(f))
        for n, m in nodes.items():
            worst = max(worst, max(abs(a - b) for a, b in zip(m, cmds.xform(n, q=True, ws=True, m=True))))
    cmds.currentTime(10)
    count = 0
    for e in d["cameras"]:
        for a, v in e["nodes"][e["name"]]["static"].items():
            if a[:5] in ("trans", "rotat", "scale") or e["type"] != "camera" and a == "centerOfInterest":
                continue
            count += 1
            if abs(cmds.getAttr(e["name"] + "Shape." + a) - v) > 1e-4 * max(1, abs(v)):
                bad.append((e["name"], a, v, cmds.getAttr(e["name"] + "Shape." + a)))
    print("TURN", turn, "matrix error %.2g" % worst, count, "attributes, different:", bad, cmds.ls(type="camera"))
print("KEYS", cmds.keyframe("shotCamShape.focalLength", q=True, vc=True), cmds.keyframe("shotCamShape.aiExposure", q=True, vc=True),
      cmds.getAttr("shotCamShape.aiTranslator"))
ritmo_maya.import_camera_edits({"shotCam": {"focalLength": 80.0, "filmRollValue": 5.0}})
print("EDIT", cmds.getAttr("shotCamShape.focalLength"), cmds.getAttr("shotCamShape.filmRollValue"))
ritmo_shot.export_cameras(out, 1, 20)
