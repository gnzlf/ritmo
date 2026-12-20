"""python tests/test_graph_attrs.py rig.rrig.json : maya.cmds sculpt-polish commands on a rig mesh (duplicate, addAttr,
clusters on some vertices fed by the attribute, keys, save / load, delete, undo)."""
import os, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np
from PySide6 import QtWidgets
app = QtWidgets.QApplication([])
from ritmo import api, mayacompat
from ritmo.core.scene import Scene
fails = []


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


sc = api._scene()
sc.add_rig(sys.argv[1], "hero")
mayacompat.install(None)
import maya.cmds as cmds
from ritmo.mayacompat.graphwrap import mesh_name
mi = max(range(len(sc.rigs[0].rig.meshes)), key=lambda i: sc.rigs[0].rig.meshes[i]["n"])
geo = mesh_name(0, mi)
P = lambda f=1, s=sc: app.processEvents() or np.array(s.snapshot(f)[0]["mesh"][mi], float)
p0 = P()
ctl = sc.rigs[0].rig.controls[0].name
cmds.setKeyframe("hero:" + ctl, at="rotateY", t=1, v=0)
other = len(cmds.ls(type="animCurve"))
dup = cmds.duplicate(geo, n="copy_scu")[0]
check("duplicate: an editable copy at the pose", np.abs(np.array(sc.model(dup)["mesh"]["points"]) - p0).max() < 1e-4)
cmds.delete(dup)
check("delete the copy", not cmds.objExists(dup))
cmds.addAttr(geo, ln="fr1_scu", nn="Sculpt", at="float", min=0, max=1, dv=1, k=True)
cmds.select([geo + ".vtx[3]", geo + ".vtx[4]"], r=True)
cl, h = cmds.cluster(n="scu_CLUS")
cmds.setAttr(h + ".tx", 1)
cmds.setAttr(cl + ".wl[0].w[3]", 0.5)
cmds.connectAttr(geo + ".fr1_scu", cl + ".envelope", f=True)
d = P() - p0
check("cluster moves only its vertices", abs(d[3, 0] - 0.5) < 1e-3 and abs(d[4, 0] - 1) < 1e-3
      and (np.abs(d).max(1) > 1e-3).sum() == 2)
check("only the weights that were set are listed", cmds.getAttr(cl + ".wl[0].w", mi=True) == [3])
for f, v in ((1, 0), (11, 1)):
    cmds.setKeyframe(geo, at="fr1_scu", t=f, v=v, itt="linear", ott="linear")
check("the attribute animates the envelope", abs((P(6) - p0)[4, 0] - 0.5) < 1e-3 and np.abs(P(1) - p0).max() < 1e-3)
path = os.path.join(tempfile.mkdtemp(), "a.toolanim")
sc.save(path)
s2 = Scene()
s2.load(path)
check("saved and loaded", np.abs(P(6, s2) - P(6)).max() < 1e-6)
short = geo.rpartition(":")[2]
check("curves by pattern: only that attribute's", len(cmds.ls("*fr1_scu*", type="animCurve")) == 1, short)
cmds.deleteAttr(geo + ".fr1_scu")
check("attribute deleted", not cmds.objExists(geo + ".fr1_scu") and len(cmds.ls(type="animCurve")) == other)
cmds.undo()
check("undo brings it back with its keys", cmds.objExists(geo + ".fr1_scu") and abs((P(6) - p0)[4, 0] - 0.5) < 1e-3)
print("ALL OK" if not fails else "FAILED %s" % fails)
