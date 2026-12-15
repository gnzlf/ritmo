"""mayapy tests/maya_uvpin_rig.py out_dir : a ribbon (NURBS surface skinned to two joints under a control) with
uvPin rivets (several axis setups, normalized and raw parameters) driving controls through offsetParentMatrix.
tests/test_uvpin_rig.py compares the engine's pinned controls with Maya's."""
import json, os, sys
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
cmds.parent(ctrl, rig); cmds.parent(ctrl2, ctrl); cmds.xform(ctrl2, t=(0, 0, 8))
for deg, spans, name in ((1, 8, "ribbonA"), (3, 5, "ribbonB")):
    srf = cmds.nurbsPlane(name=name, w=8, lr=0.15, u=spans, v=1, d=deg, ax=(0, 1, 0), ch=False)[0]
    cmds.xform(srf, ro=(0, 90, 0), t=(0, 0, 4)); cmds.parent(srf, rig)
    cmds.select(clear=True)
    j0 = cmds.joint(name=name + "_j0", p=(0, 0, 0)); j1 = cmds.joint(name=name + "_j1", p=(0, 0, 8))
    cmds.parent(j0, ctrl); cmds.parentConstraint(ctrl2, j1, mo=True)
    cmds.skinCluster(j0, j1, srf, tsb=True)
    shp = cmds.listRelatives(srf, s=True, ni=True)[0]
    for k, (na, ta, norm) in enumerate(((1, 0, 1), (0, 2, 1), (5, 3, 1), (2, 4, 0))):
        pin = cmds.createNode("uvPin", name="%s_pin%d" % (name, k))
        cmds.connectAttr(shp + ".worldSpace[0]", pin + ".deformedGeometry")
        cmds.setAttr(pin + ".normalAxis", na); cmds.setAttr(pin + ".tangentAxis", ta); cmds.setAttr(pin + ".normalizedIsoParms", norm)
        for i, (u, v) in enumerate(((0.15 + 0.2 * k, 0.5), (0.6, 0.2 + 0.15 * k))):
            if not norm:
                ru = cmds.getAttr(shp + ".minMaxRangeU")[0]; rv = cmds.getAttr(shp + ".minMaxRangeV")[0]
                u = ru[0] + u * (ru[1] - ru[0]); v = rv[0] + v * (rv[1] - rv[0])
            cmds.setAttr(pin + ".coordinate[%d].coordinateU" % i, u); cmds.setAttr(pin + ".coordinate[%d].coordinateV" % i, v)
            c = cmds.circle(name="%s_riv%d_%d" % (name, k, i), radius=0.3, constructionHistory=False)[0]
            cmds.parent(c, rig)
            cmds.connectAttr(pin + ".outputMatrix[%d]" % i, c + ".offsetParentMatrix")
path = os.path.join(out, "pin_rig.rrig.json")
ritmo_export.export_rig([cmds.ls(rig, long=True)[0]], path)
rivets = cmds.ls("*_riv*", type="transform")
POSES = [{}, {"ctrl.translateX": 2, "ctrl.rotateY": 25, "tip_ctrl.translateY": 3, "tip_ctrl.rotateX": 40},
         {"tip_ctrl.translateX": -2.5, "tip_ctrl.rotateZ": 60, "ctrl.rotateX": -15}]
ref = []
for pose in POSES:
    for c in (ctrl, ctrl2):
        for a in ("translateX", "translateY", "translateZ", "rotateX", "rotateY", "rotateZ"):
            cmds.setAttr(c + "." + a, 8 if (c == ctrl2 and a == "translateZ") else 0)
    for k, v in pose.items():
        cmds.setAttr(k, v)
    ref.append({"values": pose, "worlds": {r: cmds.xform(r, q=True, ws=True, m=True) for r in rivets}})
json.dump(ref, open(os.path.join(out, "pin_poses.json"), "w"))
print("DONE", path, len(rivets))
