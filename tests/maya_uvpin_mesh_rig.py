"""mayapy tests/maya_uvpin_mesh_rig.py out_dir : uvPin rivets on a skinned polygon mesh (several axis setups).
tests/test_uvpin_rig.py out_dir mesh compares the engine's pinned controls with Maya's."""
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
rig = cmds.group(empty=True, name="pin_rig")
ctrl = cmds.circle(name="ctrl", radius=3, normal=(0, 1, 0), constructionHistory=False)[0]
ctrl2 = cmds.circle(name="tip_ctrl", radius=2, normal=(0, 1, 0), constructionHistory=False)[0]
cmds.parent(ctrl, rig); cmds.parent(ctrl2, ctrl); cmds.xform(ctrl2, t=(0, 6, 0))
geo = cmds.polyCylinder(name="body", r=1.5, h=6, sx=10, sy=8, ch=False)[0]
cmds.xform(geo, t=(0, 3, 0)); cmds.makeIdentity(geo, apply=True, t=True)
random.seed(5)
for i in range(cmds.polyEvaluate(geo, v=True)):
    cmds.move(random.uniform(-.08, .08), random.uniform(-.08, .08), random.uniform(-.08, .08), "%s.vtx[%d]" % (geo, i), r=True)
cmds.parent(geo, rig)
cmds.select(clear=True)
j0 = cmds.joint(name="j0", p=(0, 0, 0)); j1 = cmds.joint(name="j1", p=(0, 3, 0)); j2 = cmds.joint(name="j2", p=(0, 6, 0))
cmds.parent(j0, ctrl); cmds.orientConstraint(ctrl2, j1, mo=True)
cmds.skinCluster(j0, j1, j2, geo, tsb=True, mi=3)
shp = cmds.listRelatives(geo, s=True, ni=True)[0]
coords = [(0.13, 0.42), (0.55, 0.61), (0.82, 0.37), (0.3, 0.55), (0.5, 0.5)]
for k, (na, ta) in enumerate(((1, 0), (0, 2), (5, 3), (2, 4))):
    pin = cmds.createNode("uvPin", name="body_pin%d" % k)
    cmds.connectAttr(shp + ".worldMesh[0]", pin + ".deformedGeometry")
    cmds.setAttr(pin + ".normalAxis", na); cmds.setAttr(pin + ".tangentAxis", ta)
    for i, (u, v) in enumerate(coords):
        cmds.setAttr(pin + ".coordinate[%d].coordinateU" % i, u); cmds.setAttr(pin + ".coordinate[%d].coordinateV" % i, v)
        c = cmds.circle(name="body_riv%d_%d" % (k, i), radius=0.3, constructionHistory=False)[0]
        cmds.parent(c, rig)
        cmds.connectAttr(pin + ".outputMatrix[%d]" % i, c + ".offsetParentMatrix")
path = os.path.join(out, "pin_rig.rrig.json")
ritmo_export.export_rig([cmds.ls(rig, long=True)[0]], path)
rivets = cmds.ls("*_riv*", type="transform")
POSES = [{}, {"ctrl.translateX": 2, "ctrl.rotateY": 25, "tip_ctrl.rotateX": 40},
         {"tip_ctrl.rotateZ": 60, "ctrl.rotateX": -15, "tip_ctrl.rotateY": 30}]
ref = []
for pose in POSES:
    for c in (ctrl, ctrl2):
        for a in ("translateX", "translateY", "translateZ", "rotateX", "rotateY", "rotateZ"):
            cmds.setAttr(c + "." + a, 6 if (c == ctrl2 and a == "translateY") else 0)
    for k, v in pose.items():
        cmds.setAttr(k, v)
    ref.append({"values": pose, "worlds": {r: cmds.xform(r, q=True, ws=True, m=True) for r in rivets}})
json.dump(ref, open(os.path.join(out, "pin_poses.json"), "w"))
print("DONE", path, len(rivets))
