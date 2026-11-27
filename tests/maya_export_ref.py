"""mayapy tests/maya_export_ref.py <scene> <out.rrig.json> <poses.npz> [nposes]
Exports a production rig with ritmo_export and records Maya reference poses."""
import json
import math
import os
import random
import sys
import time

import maya.standalone
maya.standalone.initialize(name="python")
import maya.cmds as cmds
import maya.api.OpenMaya as om

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "maya_plugin"))
import ritmo_export  # noqa

scene, out, poses_path = sys.argv[1:4]
npos = int(sys.argv[4]) if len(sys.argv) > 4 else 4
cmds.file(scene, open=True, force=True, prompt=False, ignoreVersion=True)
roots = [r for r in cmds.ls(assemblies=True) if r not in ("persp", "top", "front", "side")]
data = ritmo_export.export_rig(roots, out)

ctrls = {n["name"]: n["attrs"] for n in data["nodes"] if n.get("isControl")}
meshes = [m["name"] for m in data["display"]]
random.seed(11)


def world_points(shape):
    fn = om.MFnMesh(om.MSelectionList().add(shape).getDagPath(0))
    return [c for p in fn.getPoints(om.MSpace.kWorld) for c in (p.x, p.y, p.z)]


def sample(attrs, an, meta):
    lo, hi = meta.get("min"), meta.get("max")
    t = meta["type"]
    if t in ("bool", "enum"):
        return None
    if an.startswith("scale") or an == "visibility":
        return None
    if lo is not None and hi is not None:
        if t == "angle":
            lo, hi = math.degrees(lo), math.degrees(hi)
        span = hi - lo
        return random.uniform(lo, lo + span * 0.6) if span < 1000 else None
    if t == "angle":
        return random.uniform(-25, 25)
    if t == "distance":
        return random.uniform(-1.5, 1.5)
    return random.uniform(-0.5, 0.5)


ref = {"meshes": meshes, "poses": []}
mats = {}
for pi in range(npos):
    vals = {}
    if pi > 0:
        for c, attrs in ctrls.items():
            for an, meta in attrs.items():
                v = sample(attrs, an, meta)
                if v is None:
                    continue
                try:
                    cmds.setAttr(c + "." + an, v)
                    vals[c + "." + an] = v
                except Exception:
                    pass
    t0 = time.time()
    worlds = {c: cmds.xform(c, q=True, worldSpace=True, matrix=True) for c in ctrls}
    pts = {m: world_points(m) for m in meshes}
    ref["poses"].append({"values": vals, "worlds": worlds, "points": pts, "maya_eval_s": time.time() - t0})
    print("pose", pi, "maya eval+query %.3fs" % (time.time() - t0))
    for c, attrs in ctrls.items():
        for an, meta in attrs.items():
            if c + "." + an in vals:
                try:
                    cmds.setAttr(c + "." + an, meta.get("default", 0.0) if meta["type"] != "angle" else math.degrees(meta.get("default", 0.0)))
                except Exception:
                    pass
with open(poses_path, "w") as f:
    json.dump(ref, f)
print("DONE")
