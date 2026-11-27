"""mayapy tests/maya_per_control.py scene rig.json out.json
Moves each control alone (one attr) and records all control world matrices + body/shoes points."""
import json, math, sys
import maya.standalone
maya.standalone.initialize(name="python")
import maya.cmds as cmds
import maya.api.OpenMaya as om
scene, rig, out = sys.argv[1:4]
cmds.file(scene, open=True, force=True, prompt=False, ignoreVersion=True)
d = json.load(open(rig))
ctrls = {n["name"]: n["attrs"] for n in d["nodes"] if n.get("isControl")}
meshes = [m["name"] for m in d["display"]]


def pts(m):
    fn = om.MFnMesh(om.MSelectionList().add(m).getDagPath(0))
    return [round(c, 4) for p in fn.getPoints(om.MSpace.kWorld) for c in (p.x, p.y, p.z)]


tests = []
CUSTOM = len(sys.argv) > 4 and sys.argv[4] == "custom"
jobs = []
for c, attrs in sorted(ctrls.items()):
    if CUSTOM:
        for an, meta in attrs.items():
            if an.startswith(("translate", "rotate", "scale", "visibility")) or meta["type"] in ("bool", "enum"):
                continue
            jobs.append((c, an))
    else:
        for an in ("rotateX", "rotateZ", "rotateY", "translateY", "translateX"):
            if an in attrs:
                jobs.append((c, an))
                break
for c, pick in jobs:
    attrs = ctrls[c]
    meta = attrs[pick]
    lo0, hi0 = meta.get("min"), meta.get("max")
    if CUSTOM and lo0 is not None and hi0 is not None:
        v = (hi0 - lo0) * 0.5 if hi0 - lo0 < 1000 else 1.0
    else:
        v = 25.0 if meta["type"] == "angle" else (0.7 if CUSTOM else 1.5)
    lo, hi = meta.get("min"), meta.get("max")
    if meta["type"] == "angle":
        lo = math.degrees(lo) if lo is not None else None
        hi = math.degrees(hi) if hi is not None else None
    if hi is not None and v > hi:
        v = hi
    if lo is not None and v < lo:
        v = lo
    old = cmds.getAttr(c + "." + pick)
    try:
        cmds.setAttr(c + "." + pick, old + v)
    except Exception:
        continue
    worlds = {k: cmds.xform(k, q=True, worldSpace=True, matrix=True) for k in ctrls}
    tests.append({"ctrl": c, "attr": pick, "value": old + v, "worlds": worlds,
                  "points": {m: pts(m) for m in meshes}})
    cmds.setAttr(c + "." + pick, old)
json.dump(tests, open(out, "w"))
print("DONE", len(tests))
