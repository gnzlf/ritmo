"""python tests/maya_scene_build_test.py rig.rrig.json set.abc out_dir : toolanim -> Maya scene (needs Maya).

Two copies of a rig (its Maya file, the rrig's "source", must exist) with different keys and one set are written
as a Maya scene; Maya then opens it and the references, namespaces, frame range and keys are checked."""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from ritmo.core.scene import Scene
from ritmo.core.animation import AnimCurve
from ritmo import mayashot

R, SET, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(OUT, exist_ok=True)
fails = []


def check(name, ok, info=""):
    print("%-60s %s %s" % (name, "OK" if ok else "FAIL", info))
    if not ok:
        fails.append(name)


src = json.load(open(R, encoding="utf-8"))["source"]
s = Scene(); s.start, s.end = 1, 20
cid = None
for ns, v in (("rigA", 10.0), ("rigB", -25.0)):
    inst = s.add_rig(R, ns); inst.source = src
    cid = cid or next(c for c in inst.rig.channels if c.endswith(".translateX"))
    c = inst.curves[cid] = AnimCurve(); c.set_key(1, 0.0); c.set_key(20, v)
st = s.add_set(SET); st["name"] = "my set"
from ritmo.io import sets as setio
paths = [m["path"] for m in setio.load(SET)[0] if m.get("anim") is None]
st["hidden"] = [paths[0]]
st["overrides"] = {paths[1]: {"t": [10.0, 0.0, 0.0], "r": [0.0, 0.0, 0.0], "s": [1.0, 1.0, 1.0]}}

before = os.path.getmtime(src)
try:
    mayashot.build_maya_scene(s, src)
    refused = False
except Exception:
    refused = True
check("refuses to overwrite a referenced rig file", refused and os.path.getmtime(src) == before)

res = mayashot.build_maya_scene(s, os.path.join(OUT, "built_scene.ma"))
check("scene written", os.path.exists(res["out"]), res["out"])
check("both rigs referenced", res["rigs"] == ["rigA", "rigB"], res["rigs"])
check("set referenced", res["sets"] == ["my set"], res["sets"])
check("no warnings", not res["warnings"], res["warnings"])
check("set edits applied", res.get("setEdits") == 2, res.get("setEdits"))

probe = os.path.join(OUT, "_probe.py")
with open(probe, "w") as f:
    f.write('''import sys, json
import maya.standalone; maya.standalone.initialize()
import maya.cmds as cmds
cmds.file(sys.argv[1], open=True, force=True, prompt=False)
out = {"ns": sorted(cmds.referenceQuery(r, namespace=True) for r in cmds.ls(type="reference")
                    if "sharedReferenceNode" not in r),
       "unit": cmds.currentUnit(q=True, time=True),
       "range": [cmds.playbackOptions(q=True, min=True), cmds.playbackOptions(q=True, max=True)]}
for ns in ("rigA", "rigB"):
    out[ns] = cmds.keyframe(ns + ":" + sys.argv[2], q=True, valueChange=True)
strip = lambda p: "|".join(x.split(":")[-1] for x in p.replace("/", "|").split("|") if x)
idx = {strip(t): t for t in cmds.ls("my_set:*", type="transform", long=True)}
h, m = idx.get(strip(sys.argv[3])), idx.get(strip(sys.argv[4]))
out["hiddenVis"] = cmds.getAttr(h + ".visibility") if h else None
out["movedBB"] = cmds.exactWorldBoundingBox(m) if m else None
cmds.file(sys.argv[5], reference=True, namespace="orig")
idx2 = {strip(t): t for t in cmds.ls("orig:*", type="transform", long=True)}
o = idx2.get(strip(sys.argv[4]))
out["origBB"] = cmds.exactWorldBoundingBox(o) if o else None
print("PROBE " + json.dumps(out))
''')
r = subprocess.run([mayashot.find_mayapy(), probe, res["out"], cid, paths[0], paths[1], SET], capture_output=True, text=True)
line = [l for l in r.stdout.splitlines() if l.startswith("PROBE ")]
d = json.loads(line[0][6:]) if line else {}
check("Maya opens it with the namespaces", d.get("ns") == [":my_set", ":rigA", ":rigB"], d.get("ns"))
check("probe ran", bool(d), r.stderr[-600:] if not d else "")
check("frame rate and range", d.get("unit") == "film" and d.get("range") == [1.0, 20.0], (d.get("unit"), d.get("range")))
check("each rig got its own keys", d.get("rigA") == [0.0, 10.0] and d.get("rigB") == [0.0, -25.0], (d.get("rigA"), d.get("rigB")))
check("set object hidden in Maya", d.get("hiddenVis") is False, d.get("hiddenVis"))
mb, ob = d.get("movedBB"), d.get("origBB")
check("set object moved +10 in X", bool(mb and ob) and abs((mb[0] - ob[0]) - 10) < 1e-3 and abs(mb[1] - ob[1]) < 1e-3,
      (mb and ob) and [round(mb[i] - ob[i], 3) for i in range(6)])

# ---- blendParent: a shot whose control has keys and a parent constraint (Maya's pairBlend)
shot = os.path.join(OUT, "blend_shot.ma")
mk = os.path.join(OUT, "_make_shot.py")
with open(mk, "w") as f:
    f.write('''import sys
import maya.standalone; maya.standalone.initialize()
import maya.cmds as cmds
cmds.file(new=True, force=True)
cmds.file(sys.argv[1], reference=True, namespace="hero")
node = "hero:" + sys.argv[3]
cmds.setKeyframe(node, attribute="translateX", time=1, value=0)
cmds.setKeyframe(node, attribute="translateX", time=10, value=5)
loc = cmds.spaceLocator(name="driver")[0]
cmds.parentConstraint(loc, node, maintainOffset=True, skipRotate=["x", "y", "z"])
cmds.setKeyframe(loc, attribute="translateX", time=1, value=0)
cmds.setKeyframe(loc, attribute="translateX", time=10, value=-8)
cmds.setAttr(node + ".blendParent1", 0.5)
cmds.playbackOptions(min=1, max=10)
cmds.file(rename=sys.argv[2]); cmds.file(save=True, type="mayaAscii")
cmds.currentTime(10)
print("MAYA10", cmds.getAttr(node + ".translateX"))
print("MADE", cmds.listConnections(node + ".translateX", s=True, d=False, type="pairBlend"))
''')
node = cid.rsplit(".", 1)[0]
r = subprocess.run([mayashot.find_mayapy(), mk, src, shot, node], capture_output=True, text=True)
check("test shot with blendParent made", "MADE [" in r.stdout and os.path.exists(shot), r.stderr[-400:] if "MADE" not in r.stdout else "")
sh = mayashot.open_maya_scene(shot, progress=lambda m: None)
s2 = Scene()
for ns, rig in sh["rig_files"]:
    s2.add_rig(rig, ns).source = sh["rig_sources"][ns]
s2.maya_reference = {"scene": shot, "anim": sh["anim"]}
s2.import_animation(sh["anim"], reference=True)
inst = s2.rigs[0]
maya10 = float([l for l in r.stdout.splitlines() if l.startswith("MAYA10")][0].split()[1])
c = inst.curves.get(cid)
check("blendParent channel keys read from the pairBlend", bool(c) and [round(k.v, 4) for k in c.keys] == [0.0, 5.0],
      c and [(k.t, k.v) for k in c.keys])
slot = inst.rig.prog.compiler.vslots[(node, "translate")][0]


def tx(frame):
    s2.set_frame(frame)
    s2.evaluate(frame)
    return float(inst.rig.prog.V[slot])
check("blended value matches Maya (blendParent 0.5)", abs(tx(10) - maya10) < 1e-3, (tx(10), maya10))
v2 = inst.driven[node]["pb"]["translateX"]["v2"][9]
c.set_key(10, 33.0); s2.invalidate()
check("editing the blended channel moves it", abs(tx(10) - (0.5 * 33.0 + 0.5 * v2)) < 1e-3, (tx(10), 0.5 * 33.0 + 0.5 * v2))
c.keys[0].v = 0.0
res2 = mayashot.build_maya_scene(s2, os.path.join(OUT, "blend_built.ma"))
check("blendParent channel not skipped", not any("driven" in w for w in res2["warnings"]), res2["warnings"])
probe2 = os.path.join(OUT, "_probe2.py")
with open(probe2, "w") as f:
    f.write('''import sys, json
import maya.standalone; maya.standalone.initialize()
import maya.cmds as cmds
cmds.file(sys.argv[1], open=True, force=True, prompt=False)
node = "hero:" + sys.argv[2]
pb = cmds.listConnections(node + ".translateX", s=True, d=False, type="pairBlend") or []
keys = cmds.keyframe(pb[0] + ".inTranslateX1", q=True, valueChange=True) if pb else None
con = cmds.listConnections(node, type="parentConstraint") or []
print("PROBE " + json.dumps({"pb": pb, "keys": keys, "constraint": bool(con)}))
''')
r = subprocess.run([mayashot.find_mayapy(), probe2, res2["out"], node], capture_output=True, text=True)
line = [l for l in r.stdout.splitlines() if l.startswith("PROBE ")]
d2 = json.loads(line[0][6:]) if line else {}
check("blendParent kept (pairBlend + constraint)", bool(d2.get("pb")) and d2.get("constraint"), d2)
check("new keys on the pairBlend's animation input", d2.get("keys") == [0.0, 33.0], d2.get("keys"))
print("FAILED: %s" % fails if fails else "ALL OK")
