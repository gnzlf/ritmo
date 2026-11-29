"""mayapy tests/maya_models_probe.py in.json out.json : ritmo_maya.import_models builds the meshes in Maya
(in.json: python -c "from ritmo.core import polymesh" output, made by tests/test_models_maya.py)."""
import json, os, sys
import maya.standalone
maya.standalone.initialize(name="python")
import maya.cmds as cmds
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "maya_plugin"))
import ritmo_maya
cmds.file(new=True, force=True)
d = json.load(open(sys.argv[1]))
made = ritmo_maya.import_models(d)
cmds.currentTime(10)
bb = cmds.exactWorldBoundingBox("pCube1")
res = {"made": made, "verts": cmds.polyEvaluate("pCube1", vertex=True), "faces": cmds.polyEvaluate("pCube1", face=True),
       "tx10": cmds.getAttr("pCube1.translateX"), "ry": cmds.getAttr("pCube1.rotateY"), "bbox": bb,
       "area": cmds.polyEvaluate("pCube1", worldArea=True)}
json.dump(res, open(sys.argv[2], "w")); print("DONE", res)
