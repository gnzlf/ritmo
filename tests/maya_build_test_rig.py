"""Run with mayapy: builds a test rig, exports it to Ritmo and records reference poses.

mayapy tests/maya_build_test_rig.py <out_dir>
"""
import json
import os
import random
import sys

import maya.standalone
maya.standalone.initialize(name="python")
import maya.cmds as cmds

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "maya_plugin"))
import ritmo_maya  # noqa

out_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "out")
os.makedirs(out_dir, exist_ok=True)
cmds.file(new=True, force=True)


def ctrl(name, r=1.0, color=17, parent=None, pos=(0, 0, 0), normal=(0, 1, 0)):
    c = cmds.circle(name=name, radius=r, normal=normal, constructionHistory=False)[0]
    grp = cmds.group(empty=True, name=name + "_grp")
    cmds.parent(c, grp)
    cmds.xform(grp, worldSpace=True, translation=pos)
    shp = cmds.listRelatives(c, shapes=True)[0]
    cmds.setAttr(shp + ".overrideEnabled", 1)
    cmds.setAttr(shp + ".overrideColor", color)
    if parent:
        cmds.parent(grp, parent)
    return c, grp


rig = cmds.group(empty=True, name="hero_rig")
skel = cmds.group(empty=True, name="skeleton", parent=rig)
ctrls = cmds.group(empty=True, name="controls", parent=rig)

main, main_grp = ctrl("main_ctrl", 6, 22, ctrls)
cog, cog_grp = ctrl("cog_ctrl", 3, 17, main, (0, 10, 0))
cmds.setAttr(cog + ".rotateOrder", 2)

# --- skeleton
cmds.select(clear=True)
root = cmds.joint(name="root_jnt", position=(0, 10, 0))
sp1 = cmds.joint(name="spine1_jnt", position=(0, 12, 0.3))
sp2 = cmds.joint(name="spine2_jnt", position=(0, 14, 0.2))
neck = cmds.joint(name="neck_jnt", position=(0, 16, 0))
cmds.joint(root, edit=True, orientJoint="xyz", secondaryAxisOrient="zup", children=True, zeroScaleOrient=True)
cmds.select(sp2)
sh = cmds.joint(name="L_shoulder_jnt", position=(1.5, 15.5, 0))
el = cmds.joint(name="L_elbow_jnt", position=(4, 15.5, -0.5))
wr = cmds.joint(name="L_wrist_jnt", position=(6.5, 15.5, 0))
cmds.joint(sh, edit=True, orientJoint="xyz", secondaryAxisOrient="yup", children=True, zeroScaleOrient=True)
cmds.select(root)
hip = cmds.joint(name="L_hip_jnt", position=(1, 9.5, 0))
knee = cmds.joint(name="L_knee_jnt", position=(1, 5, 0.6))
ankle = cmds.joint(name="L_ankle_jnt", position=(1, 1, 0))
cmds.joint(hip, edit=True, orientJoint="xyz", secondaryAxisOrient="xup", children=True, zeroScaleOrient=True)
cmds.parent(root, skel)

# --- cog drives root
cmds.parentConstraint(cog, root, maintainOffset=True)

# --- FK spine with orient constraints
sp1c, sp1g = ctrl("spine1_ctrl", 2.2, 18, cog, (0, 12, 0.3))
sp2c, sp2g = ctrl("spine2_ctrl", 2.2, 18, sp1c, (0, 14, 0.2))
cmds.orientConstraint(sp1c, sp1, maintainOffset=True)
cmds.orientConstraint(sp2c, sp2, maintainOffset=True)
cmds.setAttr(sp2c + ".rotateOrder", 4)

# --- FK arm (parent constraints, joint orient involved)
shc, shg = ctrl("L_shoulder_ctrl", 1, 6, sp2c, (1.5, 15.5, 0), (1, 0, 0))
cmds.delete(cmds.orientConstraint(sh, shg))
elc, elg = ctrl("L_elbow_ctrl", 1, 6, shc, (4, 15.5, -0.5), (1, 0, 0))
cmds.delete(cmds.orientConstraint(el, elg))
wrc, wrg = ctrl("L_wrist_ctrl", 1, 6, elc, (6.5, 15.5, 0), (1, 0, 0))
cmds.delete(cmds.orientConstraint(wr, wrg))
cmds.parentConstraint(shc, sh, maintainOffset=True)
cmds.orientConstraint(elc, el, maintainOffset=True)
cmds.orientConstraint(wrc, wr, maintainOffset=True)

# --- IK leg with pole vector, space switch foot (main vs cog) via reverse node
foot, foot_grp = ctrl("L_foot_ctrl", 1.2, 13, ctrls, (1, 1, 0))
cmds.addAttr(foot, longName="space", attributeType="double", min=0, max=1, defaultValue=0, keyable=True)
cmds.addAttr(foot, longName="kneeTwist", attributeType="double", defaultValue=0, keyable=True)
pole, pole_grp = ctrl("L_knee_pole_ctrl", 0.5, 13, main, (1, 5, 6))
ikh = cmds.ikHandle(name="L_leg_ikh", startJoint=hip, endEffector=ankle, solver="ikRPsolver")[0]
cmds.parent(ikh, foot)
cmds.poleVectorConstraint(pole, ikh)
pc = cmds.parentConstraint(main, cog, foot_grp, maintainOffset=True)[0]
w0, w1 = cmds.parentConstraint(pc, q=True, weightAliasList=True)
rev = cmds.createNode("reverse", name="foot_space_rev")
cmds.connectAttr(foot + ".space", rev + ".inputX")
cmds.connectAttr(rev + ".outputX", pc + "." + w0)
cmds.connectAttr(foot + ".space", pc + "." + w1)
md = cmds.createNode("multiplyDivide", name="knee_twist_md")
cmds.setAttr(md + ".input2X", 2.0)
cmds.connectAttr(foot + ".kneeTwist", md + ".input1X")
cmds.connectAttr(md + ".outputX", ikh + ".twist")

# --- head with aim constraint + driven key
head, head_grp = ctrl("head_ctrl", 1.5, 17, sp2c, (0, 16, 0))
look, look_grp = ctrl("look_ctrl", 0.6, 9, main, (0, 16, 10), (0, 0, 1))
cmds.aimConstraint(look, neck, maintainOffset=True, aimVector=(1, 0, 0), upVector=(0, 1, 0),
                   worldUpType="objectrotation", worldUpObject=head, worldUpVector=(0, 1, 0))
cmds.addAttr(head, longName="squash", attributeType="double", min=-1, max=1, defaultValue=0, keyable=True)
cmds.setDrivenKeyframe(neck + ".scaleY", currentDriver=head + ".squash", driverValue=0, value=1)
cmds.setDrivenKeyframe(neck + ".scaleY", currentDriver=head + ".squash", driverValue=1, value=0.5)
cmds.setDrivenKeyframe(neck + ".scaleY", currentDriver=head + ".squash", driverValue=-1, value=1.6)

# --- skinned geometry
body = cmds.polyCylinder(name="body_geo", radius=1.2, height=16, subdivisionsX=16, subdivisionsY=24, axis=(0, 1, 0))[0]
cmds.xform(body, translation=(0, 8, 0))
legs = cmds.polyCylinder(name="leg_geo", radius=0.6, height=9, subdivisionsX=12, subdivisionsY=16)[0]
cmds.xform(legs, translation=(1, 5, 0))
arm = cmds.polyCylinder(name="arm_geo", radius=0.4, height=5.5, subdivisionsX=12, subdivisionsY=16, axis=(1, 0, 0))[0]
cmds.xform(arm, translation=(4, 15.5, 0))
geo_grp = cmds.group(body, legs, arm, name="geo", parent=rig)
cmds.skinCluster([root, sp1, sp2, neck], body, toSelectedBones=True, maximumInfluences=4)
cmds.skinCluster([hip, knee, ankle], legs, toSelectedBones=True, maximumInfluences=4)
cmds.skinCluster([sh, el, wr], arm, toSelectedBones=True, maximumInfluences=4)

# some existing animation on a control
cmds.setKeyframe(cog, attribute="translateY", time=1, value=0)
cmds.setKeyframe(cog, attribute="translateY", time=12, value=-0.8)
cmds.setKeyframe(cog, attribute="translateY", time=24, value=0)

scene = os.path.join(out_dir, "hero_test.ma")
cmds.file(rename=scene)
cmds.file(save=True, type="mayaAscii", force=True)
rig_path = os.path.join(out_dir, "hero.rrig.json")
data = ritmo_maya.export_rig([cmds.ls(rig, long=True)[0]], rig_path)

# --- reference poses
random.seed(7)
ctrl_attrs = {}
for n in data["nodes"]:
    if n.get("isControl"):
        ctrl_attrs[n["name"]] = [a for a, m in n["attrs"].items() if not m.get("driven")]
joints = cmds.ls(type="joint")
poses = []
cmds.cutKey(cog, clear=True)
for i in range(12):
    vals = {}
    for c, attrs in ctrl_attrs.items():
        for a in attrs:
            if not cmds.getAttr(c + "." + a, settable=True):
                continue
            if a.startswith("rotate"):
                v = random.uniform(-40, 40)
            elif a.startswith("translate"):
                v = random.uniform(-2, 2)
            elif a.startswith("scale"):
                v = 1.0
            elif a == "space":
                v = random.choice([0.0, 1.0, random.random()])
            elif a == "squash":
                v = random.uniform(-1, 1)
            elif a == "visibility":
                continue
            else:
                v = random.uniform(-30, 30)
            cmds.setAttr(c + "." + a, v)
            vals["%s.%s" % (c, a)] = v
    ref = {}
    for j in joints:
        ref[cmds.ls(j)[0]] = cmds.xform(j, q=True, worldSpace=True, matrix=True)
    for c in ctrl_attrs:
        ref[c] = cmds.xform(c, q=True, worldSpace=True, matrix=True)
    vtx = cmds.pointPosition(body + ".vtx[300]", world=True)
    poses.append({"values": vals, "worlds": ref, "vtx300": list(vtx)})

with open(os.path.join(out_dir, "hero_poses.json"), "w") as f:
    json.dump(poses, f)
print("DONE", rig_path)
