"""mayapy tests/maya_probe.py scene poses pi out.json plug1 plug2 ..."""
import json, sys
import maya.standalone
maya.standalone.initialize(name="python")
import maya.cmds as cmds
scene, poses, pi, out = sys.argv[1:5]
plugs = sys.argv[5:]
if len(plugs) == 1 and plugs[0].endswith(".txt"):
    plugs = [l.strip() for l in open(plugs[0]) if l.strip()]
cmds.file(scene, open=True, force=True, prompt=False, ignoreVersion=True)
for k, v in json.load(open(poses))["poses"][int(pi)]["values"].items():
    try: cmds.setAttr(k, v)
    except Exception: pass
res = {}
for p in plugs:
    try:
        v = cmds.getAttr(p)
        if isinstance(v, list) and v and isinstance(v[0], tuple): v = list(v[0])
        res[p] = v
    except Exception as e:
        res[p] = "ERR %s" % e
json.dump(res, open(out, "w"))
print("DONE")
