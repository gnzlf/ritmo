"""mayapy tests/maya_constraint_probe.py out.json : ritmo_maya.import_constraints in Maya (ground truth for
toolanim's constraint solve). Animated target and animated parent of the constrained control."""
import json, os, sys
import maya.standalone
maya.standalone.initialize(name="python")
import maya.cmds as cmds
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "maya_plugin"))
import ritmo_maya

res = []
for typ in ("parent", "point", "orient", "scale"):
    for order in (0, 4):
        cmds.file(new=True, force=True)
        for ns in ("hero", "prop"):
            cmds.namespace(add=ns)
        arm = cmds.group(empty=True, name="hero:arm"); hand = cmds.group(empty=True, name="hero:hand", parent=arm)
        cmds.xform(hand, t=(3, 1, 0.5), ro=(10, 20, 30), s=(1.2, 1.2, 1.2))
        for f, v in ((1, 0), (10, 70)):
            cmds.setKeyframe(arm, attribute="rotateZ", t=f, v=v)
        for f, v in ((1, 0), (10, 4)):
            cmds.setKeyframe(arm, attribute="translateY", t=f, v=v)
        grp = cmds.group(empty=True, name="prop:grp"); root = cmds.group(empty=True, name="prop:root", parent=grp)
        cmds.setAttr(root + ".rotateOrder", order)
        cmds.xform(grp, ro=(0, 35, 0), t=(1, 0, -2))
        for f, v in ((1, 0), (10, 25)):
            cmds.setKeyframe(grp, attribute="rotateX", t=f, v=v)
        for a, v in (("translateX", 5), ("translateY", 2), ("rotateY", 40), ("rotateX", -15)):
            cmds.setKeyframe(root, attribute=a, t=1, v=v)
        keyed = {}
        for f in (1, 10):
            cmds.currentTime(f)
            keyed[f] = {"t": cmds.getAttr(root + ".t")[0], "r": cmds.getAttr(root + ".r")[0], "s": cmds.getAttr(root + ".s")[0],
                        "parent": cmds.xform(grp, q=True, ws=True, m=True), "hand": cmds.xform(hand, q=True, ws=True, m=True)}
        d = [{"name": "c1", "type": typ, "driven": ["prop", "root"], "targets": [["hero", "hand"]], "frame": 1, "mo": True,
              "curves": {}, "static": {"w0": 1.0, "blend": 1.0}}]
        ritmo_maya.import_constraints(d)
        out = {}
        for f in (1, 10):
            cmds.currentTime(f)
            out[f] = cmds.xform(root, q=True, ws=True, m=True)
        res.append({"type": typ, "order": order, "keyed": keyed, "maya": out})
json.dump(res, open(sys.argv[1], "w"))
print("DONE", len(res))
