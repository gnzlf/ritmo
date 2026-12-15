"""mayapy tests/maya_nonlinear_rig.py out_dir : a rig whose control drives Maya's six nonLinear deformers (and moves
their handles), exported to toolanim with reference poses -> tests/test_nonlinear_rig.py compares the engine."""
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
rig = cmds.group(empty=True, name="nl_rig")
geo = cmds.group(empty=True, name="geo", parent=rig)
ctrl = cmds.circle(name="ctrl", radius=8, normal=(0, 1, 0), constructionHistory=False)[0]
cmds.parent(ctrl, rig)
ATTRS = {"bend": ("curvature",), "twist": ("startAngle", "endAngle"), "squash": ("factor", "expand", "maxExpandPos"),
         "flare": ("startFlareX", "endFlareZ", "curve"), "sine": ("amplitude", "offset", "dropoff"),
         "wave": ("amplitude", "offset", "dropoffPosition")}
meshes = []
for i, (typ, attrs) in enumerate(ATTRS.items()):
    if typ == "wave":
        m = cmds.polyPlane(name="m_" + typ, w=4, h=4, sx=30, sy=30)[0]
    else:
        m = cmds.polyCylinder(name="m_" + typ, h=6, r=0.8, sy=30, sx=12)[0]
    cmds.parent(m, geo)
    cmds.xform(m, t=(i * 3.0 - 7.5, 3, 0), ro=(0, 15 * i, 4))
    dn, h = cmds.nonLinear(m, type=typ, name=typ + "_def")
    cmds.parent(h, ctrl)
    cmds.xform(h, ro=(6, -10, 5), r=True)
    if typ == "sine":
        cmds.setAttr(dn + ".wavelength", 1.3)
    if typ == "wave":
        cmds.setAttr(dn + ".wavelength", 0.8); cmds.setAttr(dn + ".dropoff", 0.4)
    for a in attrs:
        an = "%s_%s" % (typ, a)
        cmds.addAttr(ctrl, ln=an, at="double", k=True, dv=cmds.getAttr(dn + "." + a))
        cmds.connectAttr(ctrl + "." + an, dn + "." + a)
    meshes.append(m)
cmds.addAttr(ctrl, ln="bendEnvelope", at="double", k=True, dv=1, min=0, max=1)
cmds.connectAttr(ctrl + ".bendEnvelope", "bend_def.envelope")
path = os.path.join(out, "nl_rig.rrig.json")
ritmo_export.export_rig([cmds.ls(rig, long=True)[0]], path)
POSES = [{},
         {"bend_curvature": 70, "twist_startAngle": -40, "twist_endAngle": 90, "squash_factor": 0.6,
          "squash_expand": 1.5, "squash_maxExpandPos": 0.35, "flare_startFlareX": 1.8, "flare_endFlareZ": 0.6,
          "flare_curve": 0.5, "sine_amplitude": 0.4, "sine_offset": 0.25, "sine_dropoff": 0.4,
          "wave_amplitude": 0.25, "wave_offset": 0.1, "wave_dropoffPosition": 0.3},
         {"bend_curvature": -45, "squash_factor": -0.5, "sine_amplitude": 0.3, "sine_dropoff": -0.5,
          "bendEnvelope": 0.5, "translateX": 1.5, "rotateY": 20, "rotateZ": -12}]
ref = []
for pose in POSES:
    for a in [x for x in cmds.listAttr(ctrl, k=True) or []]:
        dv = cmds.attributeQuery(a, node=ctrl, listDefault=True)
        if dv:
            try:
                cmds.setAttr(ctrl + "." + a, dv[0])
            except Exception:
                pass
    for a, v in pose.items():
        cmds.setAttr(ctrl + "." + a, v)
    ref.append({"values": pose, "meshes": {m: cmds.xform(m + ".vtx[*]", q=True, ws=True, t=True) for m in meshes}})
json.dump(ref, open(os.path.join(out, "nl_poses.json"), "w"))
print("DONE", path)
