"""python tests/shot_compare.py shot.ma rig.rrig.json out_dir [frames...]
Exports a Maya shot for Ritmo, imports it, and compares controls / meshes / camera with Maya frame by frame."""
import json, os, subprocess, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ritmo import mayashot
from ritmo.core.scene import Scene
from ritmo.io.sets import load_cameras

shot, rig, out = sys.argv[1:4]
frames = [int(x) for x in sys.argv[4:]] or [1, 12, 24, 36, 48]
os.makedirs(out, exist_ok=True)
res = mayashot.export_shot(os.path.abspath(shot), os.path.abspath(out))

DUMP = r'''
import maya.standalone; maya.standalone.initialize()
import maya.cmds as cmds, maya.api.OpenMaya as om, json, sys
scene, out, frames, names, meshes, ns = sys.argv[1], sys.argv[2], json.loads(sys.argv[3]), json.loads(open(sys.argv[4]).read()), json.loads(open(sys.argv[5]).read()), sys.argv[6]
cmds.file(scene, open=True, force=True, prompt=False, ignoreVersion=True)
res = {}
for f in frames:
    cmds.currentTime(f, edit=True, update=True)
    w = {n: cmds.xform(ns + n, q=True, ws=True, m=True) for n in names if cmds.objExists(ns + n)}
    pts = {}
    for m in meshes:
        if cmds.objExists(ns + m):
            fn = om.MFnMesh(om.MSelectionList().add(ns + m).getDagPath(0))
            pts[m] = [c for p in fn.getPoints(om.MSpace.kWorld) for c in (p.x, p.y, p.z)]
    res[f] = {"ctrl": w, "pts": pts}
json.dump(res, open(out, "w"))
'''
sc = Scene()
inst = sc.add_rig(rig)
touched, n, missing = sc.import_animation(res["anim"])
print("imported %d channels on %d rig(s), %d missing" % (n, touched, len(missing)))
ns = [r[0] for r in res["rigs"] if r[1] == inst.rig.name or r[0] == inst.namespace]
ns = (ns[0] + ":") if ns and ns[0] else ""
names = [c.name for c in inst.rig.controls]
meshes = [m["name"] for m in inst.rig.meshes]
json.dump(names, open(os.path.join(out, "_names.json"), "w")); json.dump(meshes, open(os.path.join(out, "_meshes.json"), "w"))
script = os.path.join(out, "_dump.py"); open(script, "w").write(DUMP)
dump = os.path.join(out, "maya_dump.json")
subprocess.run([mayashot.find_mayapy(), script, os.path.abspath(shot), dump, json.dumps(frames),
                os.path.join(out, "_names.json"), os.path.join(out, "_meshes.json"), ns], capture_output=True, timeout=1800)
ref = json.load(open(dump))
worst = 0
for f in frames:
    snap = sc.evaluate(f, use_pending=False)[0]
    r = ref[str(f)]
    ce = max(float(np.abs(snap["ctrl"][k] - np.array(v).reshape(4, 4)).max()) for k, v in r["ctrl"].items() if k in snap["ctrl"])
    me = 0.0; wm = ""
    for mi, m in enumerate(inst.rig.meshes):
        if m["name"] in r["pts"]:
            e = float(np.linalg.norm(snap["mesh"][mi] - np.array(r["pts"][m["name"]]).reshape(-1, 3), axis=1).max())
            if e > me:
                me, wm = e, m["name"]
    worst = max(worst, me)
    print("frame %3d  controls max err %.5f   meshes max err %.4f (%s)" % (f, ce, me, wm))
if res.get("cameras"):
    cams = load_cameras(res["cameras"])
    print("cameras:", [c["name"] for c in cams], "frames", len(cams[0]["samples"]))
print("WORST MESH ERROR %.4f" % worst)
