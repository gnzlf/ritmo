"""python tests/test_skin_paint.py out_dir : Paint Skin Weights (tests/maya_skin_rig.py makes the rig).
Maya's normalization, painting through the API, undo / redo, save / load, and Export to Maya Scene (the weights
and the deformed mesh are checked in Maya)."""
import json, math, os, subprocess, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ritmo import api
from ritmo.core.scene import Scene
from ritmo.core import skinpaint as sp
from ritmo import mayashot

out = sys.argv[1]
fails = []


def check(name, ok, info=""):
    print("%-48s %s %s" % (name, "OK" if ok else "FAIL", info))
    if not ok:
        fails.append(name)


# Maya's normalization of one weight change
ref = json.load(open(os.path.join(out, "maya_norm.json")))
row = {j: w for j, w in enumerate(ref["before"]) if w > 0}
new = sp.paint({25: row}, 1, "replace", 0.3, {25: 1.0})[25]
got = [new.get(j, 0.0) for j in range(3)]
check("normalization like skinPercent", np.abs(np.array(got) - ref["after"]).max() < 1e-6, "%s vs %s" % (np.round(got, 4), np.round(ref["after"], 4)))
# locked influence keeps its weight; the only unlocked influence cannot lose weight
r = sp.paint({0: {0: 0.5, 1: 0.3, 2: 0.2}}, 1, "replace", 0.6, {0: 1.0}, locked={0})[0]
check("locked influence unchanged", abs(r[0] - 0.5) < 1e-12 and abs(sum(r.values()) - 1) < 1e-12, str(r))
check("sole unlocked influence keeps weight", sp.paint({0: {1: 1.0}}, 1, "replace", 0.0, {0: 1.0}) == {})

scene = Scene()
api._STATE["scene"] = scene
inst = scene.add_rig(os.path.join(out, "skin_rig.rrig.json"), "char")
inst.source = os.path.join(out, "skin_rig.ma")
info = api.skin_info("char", "body")
check("skin_info", info["skinCluster"] == "skinCluster1" and info["influences"] == ["j0", "j1", "j2"], str(info))
pose = {"tip_ctrl.rotateX": 50.0, "ctrl.rotateY": 20.0}


def posed_points():
    for k, v in pose.items():
        ch = inst.rig.channels[k]
        inst.static[k] = math.radians(v) if ch.kind == "angle" else v
    scene.invalidate()
    return np.asarray(scene.snapshot(0)[0]["mesh"][0], float).copy()


p0 = posed_points()
verts = list(range(30, 52))
before = api.get_skin_weights("char", "body", verts)
api.paint_skin_weights("char", "body", "j2", verts, value=1.0, mode="replace", strength=0.7)
after = api.get_skin_weights("char", "body", verts)
sums = [sum(r.values()) for r in after.values()]
check("painted rows add up to 1", max(abs(s - 1) for s in sums) < 1e-9)
check("j2 grew on painted vertices", all(after[v].get("j2", 0) >= before[v].get("j2", 0) - 1e-12 for v in verts))
p1 = posed_points()
check("deformation follows the weights", np.abs(p1 - p0).max() > 1e-3, "moved %.3f" % np.abs(p1 - p0).max())
api.paint_skin_weights("char", "body", "j0", [40, 41, 42], mode="smooth", strength=1.0)
p2 = posed_points()
scene.undo()
check("undo smooth", api.get_skin_weights("char", "body", verts) == after)
scene.undo()
check("undo paint", api.get_skin_weights("char", "body", verts) == before and np.abs(posed_points() - p0).max() < 1e-9)
scene.redo(); scene.redo()
check("redo", np.abs(posed_points() - p2).max() < 1e-9)

path = os.path.join(out, "scene.ritmo")
scene.save(path)
s2 = Scene()
s2.load(path)
api._STATE["scene"] = s2
inst2 = s2.rigs[0]
e1, e2 = inst.skin_edits.get(("skinCluster1", 0), {}), inst2.skin_edits.get(("skinCluster1", 0), {})
diff = max((abs(e1[v].get(j, 0) - e2.get(v, {}).get(j, 0)) for v in e1 for j in range(3)), default=1.0)
check("saved and loaded", set(e1) == set(e2) and diff < 1e-6, "%d vertices, diff %.1e" % (len(e2), diff))

# Export to Maya Scene: the weights go to the referenced skinCluster
mayapy = mayashot.find_mayapy()
if mayapy:
    api._STATE["scene"] = scene
    painted = sorted(inst.skin_edits[("skinCluster1", 0)])
    rows = {str(v): {n: w for n, w in api.get_skin_weights("char", "body", [v])[v].items()} for v in painted}
    json.dump({"namespace": "char", "rows": rows, "pose": pose, "points": p2.tolist()},
              open(os.path.join(out, "engine_ref.json"), "w"))
    res = mayashot.build_maya_scene(scene, os.path.join(out, "built.ma"), mayapy=mayapy)
    check("Export to Maya Scene", res.get("skinVertices") == len(painted), "%s vertices" % res.get("skinVertices"))
    o = subprocess.run([mayapy, os.path.join(os.path.dirname(__file__), "maya_skin_rig.py"), out, "--check"],
                       capture_output=True, text=True)
    line = next((l for l in o.stdout.splitlines() if l.startswith("CHECK")), "")
    if not line:
        print(o.stdout[-1500:], o.stderr[-1500:])
    vals = [float(x) for x in line.split()[2::2]] if line else [1, 1]
    check("Maya weights == toolanim", vals[0] < 1e-6, line)
    check("Maya deformation == toolanim", vals[1] < 1e-3, line)
print("ALL OK" if not fails else "FAILED %s" % fails)
