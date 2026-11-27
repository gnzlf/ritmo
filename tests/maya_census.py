"""mayapy tests/maya_census.py <scene.mb> <out.json>
Node-type census + Maya evaluation timing for a production rig."""
import json
import sys
import time
from collections import Counter

import maya.standalone
maya.standalone.initialize(name="python")
import maya.cmds as cmds

path, out = sys.argv[1], sys.argv[2]
t0 = time.time()
for p in ("matrixNodes", "quatNodes", "lookdevKit", "mtoa", "bifrostGraph", "AbcImport", "fbxmaya"):
    try:
        cmds.loadPlugin(p, quiet=True)
    except Exception:
        pass
cmds.file(path, open=True, force=True, ignoreVersion=True, prompt=False)
load_s = time.time() - t0

types = Counter(cmds.nodeType(n) for n in cmds.ls())
meshes = []
for m in cmds.ls(type="mesh", noIntermediate=True):
    hist = cmds.listHistory(m, pruneDagObjects=True) or []
    defs = [(h, cmds.nodeType(h)) for h in hist if "geometryFilter" in (cmds.nodeType(h, inherited=True) or [])]
    meshes.append({"name": m, "verts": cmds.polyEvaluate(m, vertex=True), "deformers": defs})
ctrls = [cmds.listRelatives(c, parent=True, fullPath=True)[0] for c in cmds.ls(type="nurbsCurve", noIntermediate=True)]
roots = cmds.ls(assemblies=True)
plugins = cmds.pluginInfo(q=True, listPlugins=True)

# Maya timing: evaluate all deformed meshes while changing a control value
ctrl_candidates = [c for c in set(ctrls) if cmds.listAttr(c, keyable=True, unlocked=True)]
timing = {}
try:
    cmds.evaluationManager(mode="parallel")
except Exception:
    pass
for mode in ("dg", "parallel"):
    try:
        cmds.evaluationManager(mode="off" if mode == "dg" else "parallel")
    except Exception:
        continue
    # key a bunch of controls so time changes dirty the rig
    keyed = 0
    for c in ctrl_candidates[:200]:
        for a in ("rotateX", "rotateY", "translateY"):
            if cmds.objExists(c + "." + a) and cmds.getAttr(c + "." + a, settable=True):
                cmds.setKeyframe(c, attribute=a, time=1, value=0)
                cmds.setKeyframe(c, attribute=a, time=10, value=5)
                keyed += 1
    vis = [m["name"] for m in meshes if m["deformers"]]
    t = time.time()
    n = 20
    for f in range(1, n + 1):
        cmds.currentTime(f, update=True)
        for m in vis:
            cmds.getAttr(m + ".outMesh", silent=True) if False else cmds.pointPosition(m + ".vtx[0]")
    timing[mode] = (time.time() - t) / n
    cmds.cutKey(ctrl_candidates[:200], clear=True)

data = {"load_s": load_s, "types": types.most_common(), "meshes": meshes, "n_ctrls": len(set(ctrls)),
        "roots": roots, "plugins": plugins, "maya_frame_s": timing, "total_nodes": len(cmds.ls())}
json.dump(data, open(out, "w"), indent=1)
print("DONE")
