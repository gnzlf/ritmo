"""mayapy tests/maya_lights_probe.py out.json : ritmo_maya.import_lights creates Maya lights with keys."""
import json, os, sys
import maya.standalone
maya.standalone.initialize(name="python")
import maya.cmds as cmds
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "maya_plugin"))
import ritmo_maya
cmds.file(new=True, force=True)
d = [{"name": "spotLight1", "type": "spot", "curves": {"intensity": [[1, 0.2, "linear", "linear"], [10, 1.5, "linear", "linear"]]},
      "static": {"translateX": 10.0, "translateY": 50.0, "translateZ": 5.0, "rotateX": -60.0, "rotateY": 20.0, "rotateZ": 0.0,
                 "scaleX": 1.0, "scaleY": 1.0, "scaleZ": 1.0, "colorR": 1.0, "colorG": 0.5, "colorB": 0.2,
                 "coneAngle": 35.0, "penumbraAngle": 5.0, "emitShadows": 1.0}},
     {"name": "directionalLight1", "type": "directional", "curves": {}, "static": {"rotateX": -45.0, "rotateY": 45.0, "intensity": 0.8}}]
made = ritmo_maya.import_lights(d)
cmds.currentTime(10)
sh = cmds.listRelatives("spotLight1", shapes=True)[0]
res = {"made": made, "type": cmds.nodeType(sh), "intensity10": cmds.getAttr(sh + ".intensity"),
       "cone": cmds.getAttr(sh + ".coneAngle"), "color": cmds.getAttr(sh + ".color")[0],
       "t": cmds.getAttr("spotLight1.t")[0], "r": cmds.getAttr("spotLight1.r")[0],
       "shadows": cmds.getAttr(sh + ".useDepthMapShadows"),
       "dirType": cmds.nodeType(cmds.listRelatives("directionalLight1", shapes=True)[0])}
json.dump(res, open(sys.argv[1], "w")); print("DONE", res)
