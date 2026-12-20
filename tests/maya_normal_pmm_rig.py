"""mayapy tests/maya_normal_pmm_rig.py out_dir : a rig with normalConstraint and pointMatrixMult nodes, exported, plus
what Maya gives for several poses (reference for tests/test_normal_pmm.py)."""
import json, os, random, sys
import maya.standalone
maya.standalone.initialize(name="python")
import maya.cmds as cmds
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "maya_plugin"))
import ritmo_export  # noqa
out = sys.argv[1]
os.makedirs(out, exist_ok=True)
cmds.file(new=True, force=True)
rig = cmds.group(empty=True, name="np_rig")
ctrl = cmds.circle(name="ctrl", ch=False)[0]
cmds.parent(ctrl, rig)
geo = cmds.polySphere(name="ball", r=2, sx=12, sy=9, ch=False)[0]
box = cmds.polyCube(name="box", w=3, h=3, d=3, sx=2, sy=2, sz=2, ch=False)[0]
cmds.setAttr(geo + ".translateY", 1); cmds.setAttr(geo + ".scaleX", 1.4)
cmds.setAttr(box + ".translateX", 8)
cmds.parent(geo, box, ctrl)
cl = cmds.cluster(geo + ".vtx[20:60]", name="bend")[1]
cmds.parent(cl, rig)
grp = cmds.group(empty=True, name="holder"); cmds.setAttr(grp + ".rotate", 10, 20, 30); cmds.parent(grp, rig)
res = []
for i, (kw, tg) in enumerate([(dict(aim=(1, 0, 0), u=(0, 1, 0), wut="vector", wu=(0, 1, 0)), [geo]),
                              (dict(aim=(0, 1, 0), u=(1, 0, 0), wut="vector", wu=(0, 0, 1)), [box]),
                              (dict(aim=(0, 0, 1), u=(0, 1, 0), wut="object", wuo=ctrl), [geo]),
                              (dict(aim=(0, 1, 0), u=(0, 0, 1), wut="none"), [geo]),
                              (dict(aim=(1, 0, 0), u=(0, 1, 0), wut="scene"), [geo, box])]):
    c = cmds.circle(name="n%d_ctrl" % i, ch=False)[0]
    cmds.parent(c, grp, relative=True)
    cmds.setAttr(c + ".translate", 3 * random.Random(i).uniform(-1, 1), 4, 2 + i)
    k = cmds.group(empty=True, name="n%d" % i); cmds.parent(k, c, relative=True)
    nc = cmds.normalConstraint(tg + [k], weight=1, **kw)[0]
    res.append(k)
pms = []
for i in range(2):
    p = cmds.createNode("pointMatrixMult", name="pmm%d" % i)
    cmds.connectAttr(ctrl + ".translate", p + ".inPoint"); cmds.connectAttr(grp + ".worldMatrix[0]", p + ".inMatrix")
    cmds.setAttr(p + ".vectorMultiply", i)
    k = cmds.group(empty=True, name="p%d" % i); cmds.parent(k, rig); cmds.connectAttr(p + ".output", k + ".translate")
    pms.append(k)
cc = cmds.ls(cl)[0]
for k in res + pms:                       # something to look at under each one
    c = cmds.polyCube(name=k + "_geo", ch=False)[0]; cmds.parent(c, k, relative=True)
cmds.file(rename=os.path.join(out, "np_rig.ma")); cmds.file(save=True, type="mayaAscii", force=True)
ritmo_export.export_rig([cmds.ls(rig, long=True)[0]], os.path.join(out, "np_rig.rrig.json"))
rnd = random.Random(4)
poses = []
for _ in range(8):
    p = {"ctrl." + a: rnd.uniform(-2, 2) if a[0] == "t" else rnd.uniform(-50, 50) for a in ("translateX", "translateY", "translateZ", "rotateX", "rotateY", "rotateZ")}
    for i in range(5):
        for a in "XYZ":
            p["n%d_ctrl.translate%s" % (i, a)] = rnd.uniform(-6, 9)
    for k, v in p.items():
        cmds.setAttr(k, v)
    poses.append({"pose": p, "points": {k + "_geoShape": cmds.xform(k + "_geo.vtx[*]", q=True, ws=True, t=True) for k in res + pms}})
json.dump(poses, open(os.path.join(out, "ref.json"), "w"))
print("DONE")
