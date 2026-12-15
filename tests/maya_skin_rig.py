"""mayapy tests/maya_skin_rig.py out_dir : a skinned cylinder rig saved as skin_rig.ma + exported rig, plus how
Maya's skinPercent normalizes one weight change (reference for tests/test_skin_paint.py).
mayapy tests/maya_skin_rig.py out_dir --check : open built.ma (toolanim's Export to Maya Scene) and compare its
weights and deformed mesh with toolanim (engine_ref.json)."""
import json, os, random, sys
import maya.standalone
maya.standalone.initialize(name="python")
import maya.cmds as cmds
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "maya_plugin"))
out = sys.argv[1]
os.makedirs(out, exist_ok=True)

if "--check" in sys.argv:
    ref = json.load(open(os.path.join(out, "engine_ref.json")))
    cmds.file(os.path.join(out, "built.ma"), open=True, force=True)
    ns = ref["namespace"]
    skin = cmds.ls(ns + ":skinCluster1")[0]
    infl = [x.split("|")[-1].split(":")[-1] for x in cmds.skinCluster(skin, q=True, influence=True)]
    worst = 0.0
    for v, row in ref["rows"].items():
        got = cmds.skinPercent(skin, "%s:body.vtx[%s]" % (ns, v), q=True, value=True)
        for k, n in enumerate(infl):
            worst = max(worst, abs(got[k] - row.get(n, 0.0)))
    for k, v in ref["pose"].items():
        cmds.setAttr(ns + ":" + k, v)
    pts = cmds.xform(ns + ":body.vtx[*]", q=True, ws=True, t=True)
    pe = max(abs(pts[3 * i + k] - p[k]) for i, p in enumerate(ref["points"]) for k in range(3))
    print("CHECK weights %.2e points %.2e" % (worst, pe))
    sys.exit(0)

import ritmo_export  # noqa
cmds.file(new=True, force=True)
rig = cmds.group(empty=True, name="skin_rig")
ctrl = cmds.circle(name="ctrl", radius=3, normal=(0, 1, 0), constructionHistory=False)[0]
ctrl2 = cmds.circle(name="tip_ctrl", radius=2, normal=(0, 1, 0), constructionHistory=False)[0]
cmds.parent(ctrl, rig); cmds.parent(ctrl2, ctrl); cmds.xform(ctrl2, t=(0, 6, 0))
geo = cmds.polyCylinder(name="body", r=1.5, h=6, sx=10, sy=8, ch=False)[0]
cmds.xform(geo, t=(0, 3, 0)); cmds.makeIdentity(geo, apply=True, t=True)
cmds.parent(geo, rig)
cmds.select(clear=True)
j0 = cmds.joint(name="j0", p=(0, 0, 0)); j1 = cmds.joint(name="j1", p=(0, 3, 0)); j2 = cmds.joint(name="j2", p=(0, 6, 0))
cmds.parent(j0, ctrl); cmds.orientConstraint(ctrl2, j1, mo=True)
skin = cmds.skinCluster(j0, j1, j2, geo, tsb=True, mi=3, name="skinCluster1")[0]
path = os.path.join(out, "skin_rig.ma")
cmds.file(rename=path); cmds.file(save=True, type="mayaAscii", force=True)
ritmo_export.export_rig([cmds.ls(rig, long=True)[0]], os.path.join(out, "skin_rig.rrig.json"))
# Maya's normalization of one change (skinPercent with normalize on, like the paint tool's interactive mode)
before = cmds.skinPercent(skin, geo + ".vtx[25]", q=True, value=True)
cmds.skinPercent(skin, geo + ".vtx[25]", transformValue=[(j1, 0.3)], normalize=True)
after = cmds.skinPercent(skin, geo + ".vtx[25]", q=True, value=True)
json.dump({"vertex": 25, "influences": ["j0", "j1", "j2"], "before": before, "after": after},
          open(os.path.join(out, "maya_norm.json"), "w"))
print("DONE", path)
