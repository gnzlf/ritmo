"""mayapy tools/make_shading_catalog.py : writes ritmo/core/shading_nodes.json from the installed Maya + Arnold."""
import json, os, sys
import maya.standalone; maya.standalone.initialize()
import maya.cmds as cmds
here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(here, "maya_plugin"))
cmds.loadPlugin("mtoa", quiet=True)
for p in ("lookdevKit", "shaderFXPlugin"):
    try:
        cmds.loadPlugin(p, quiet=True)
    except Exception:
        pass
import ritmo_shading
cat = ritmo_shading.catalog()
with open(os.path.join(here, "ritmo", "core", "shading_nodes.json"), "w") as f:
    json.dump({"maya": cmds.about(version=True), "arnold": cmds.pluginInfo("mtoa", q=True, version=True), "types": cat}, f,
              separators=(",", ":"))
print("CATALOG", len(cat), sum(len(t["attrs"]) for t in cat.values()))
sys.stdout.flush()
os._exit(0)
