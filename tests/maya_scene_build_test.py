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
print("PROBE " + json.dumps(out))
''')
r = subprocess.run([mayashot.find_mayapy(), probe, res["out"], cid], capture_output=True, text=True)
line = [l for l in r.stdout.splitlines() if l.startswith("PROBE ")]
d = json.loads(line[0][6:]) if line else {}
check("Maya opens it with the namespaces", d.get("ns") == [":my_set", ":rigA", ":rigB"], d.get("ns"))
check("frame rate and range", d.get("unit") == "film" and d.get("range") == [1.0, 20.0], (d.get("unit"), d.get("range")))
check("each rig got its own keys", d.get("rigA") == [0.0, 10.0] and d.get("rigB") == [0.0, -25.0], (d.get("rigA"), d.get("rigB")))
print("FAILED: %s" % fails if fails else "ALL OK")
