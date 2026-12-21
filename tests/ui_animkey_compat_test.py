"""python tests/ui_animkey_compat_test.py rig.rrig.json : what AnimKey needs from the maya.cmds layer.
filterCurve (Euler filter), hide / showHidden, move / rotate / scale, textScrollList, iconTextCheckBox, and
AnimKey's Animation Offset inside toolanim. With a rig made by the current exporter (engine data) also
parent / orient / scale / pole vector constraints, createNode, joint, ikHandle, container and rename. Moving an
offset control (a viewport drag, with and without autokey, translate and rotate) shifts all its keys in the range,
which needs Maya's attribute-changed / animCurve-edited callbacks and node UUIDs on the maya.cmds layer.
Skipped when AnimKey is not installed for Maya."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"; os.environ["RITMO_DEFAULT_LAYOUT"] = "1"
os.environ["RITMO_DEFAULT_THEME"] = "1"
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv)
w = mw.MainWindow(); w.resize(1400, 900); w.show()
fails = []


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


def pe(n=5):
    for _ in range(n):
        QtWidgets.QApplication.processEvents()


def run():
    try:
        body()
    except Exception:
        import traceback
        traceback.print_exc()
        fails.append("exception")
    print("ALL OK" if not fails else "FAILED %s" % fails)
    app.exit(0)


def close(a, b):
    return all(abs(x - y) < 1e-6 for x, y in zip(a, b)) and len(a) == len(b)


def body():
    from ritmo import mayacompat
    from ritmo.ui import animkey_host as ak
    w.load_rig(sys.argv[1]); pe()
    mayacompat.install(w)
    import maya.cmds as cmds
    import maya.api.OpenMaya as om
    inst = w.scene.rigs[0]
    ctrl = next(c.name for c in inst.rig.controls if "%s.rotateY" % c.name in inst.rig.channels
                and "%s.translateX" % c.name in inst.rig.channels)
    node = "%s:%s" % (inst.namespace, ctrl)

    # node UUIDs: the same for every name form, as in Maya
    u = cmds.ls(node, uuid=True)
    long_u = cmds.ls(cmds.ls(node, long=True)[0], uuid=True)
    sel = om.MSelectionList(); sel.add(node)
    check("ls -uuid: one UUID for short and long names", len(u) == 1 and u == long_u and u[0] != node, str(u))
    check("MFnDependencyNode.uuid matches ls -uuid", str(om.MFnDependencyNode(sel.getDependNode(0)).uuid()) == u[0])

    # attribute-changed and animCurve-edited callbacks follow the scene's edits
    got = []
    cb1 = om.MNodeMessage.addAttributeChangedCallback(sel.getDependNode(0), lambda m, p, o, d=None: got.append(
        ("attr", m & om.MNodeMessage.kAttributeSet, p.name())))
    import maya.api.OpenMayaAnim as oma
    cb2 = oma.MAnimMessage.addAnimCurveEditedCallback(lambda objs, d=None: got.append(
        ("curve", [om.MFnDependencyNode(o).name() for o in objs])))
    cmds.setKeyframe(node + ".translateX", time=1, value=0.0)      # autokey only keys keyed channels
    w.scene.set_value(0, ctrl + ".translateX", 1.0, autokey=True)
    check("attributeChanged on a value set", ("attr", om.MNodeMessage.kAttributeSet, node + ".translateX") in got,
          str(got))
    check("animCurveEdited on an autokey", any(g[0] == "curve" and node + "_translateX" in g[1] for g in got))
    om.MMessage.removeCallback(cb1); om.MMessage.removeCallback(cb2)
    got.clear()
    w.scene.set_value(0, ctrl + ".translateX", 2.0, autokey=True)
    check("removed callbacks stay quiet", not got, str(got))
    cmds.cutKey(node + ".translateX", clear=True)
    check("no 'unsupported' callback left", "MNodeMessage.addAttributeChangedCallback" not in mayacompat.unsupported())

    # filterCurve: an Euler flip and whole turns are removed, key values otherwise kept
    for a in ("rotateX", "rotateY", "rotateZ"):
        cmds.cutKey(node + "." + a, clear=True)
    for t, (x, y, z) in ((1, (10, 20, 30)), (2, (190, 160, 210)), (3, (370, 20, 30))):
        for a, v in zip(("rotateX", "rotateY", "rotateZ"), (x, y, z)):
            cmds.setKeyframe(node + "." + a, time=t, value=v)
    cmds.filterCurve(node + ".rx", node + ".ry", node + ".rz")
    got = [cmds.keyframe(node + "." + a, q=True, vc=True) for a in ("rotateX", "rotateY", "rotateZ")]
    check("filterCurve: flip and whole turn removed", all(close(g, [v, v, v]) for g, v in zip(got, (10, 20, 30))),
          str([[round(x, 3) for x in g] for g in got]))
    for a in ("rotateX", "rotateY", "rotateZ"):
        cmds.cutKey(node + "." + a, clear=True)

    # hide / showHidden
    vis = node + ".visibility"
    if cmds.objExists(vis):
        cmds.hide(node)
        h = cmds.getAttr(vis)
        cmds.showHidden(node)
        check("hide / showHidden", not h and cmds.getAttr(vis), "%s %s" % (h, cmds.getAttr(vis)))

    # move / rotate / scale
    p0 = cmds.getAttr(node + ".translate")[0]
    cmds.move(1, 2, 3, node, relative=True)
    p1 = cmds.getAttr(node + ".translate")[0]
    check("move -relative", close([b - a for a, b in zip(p0, p1)], [1, 2, 3]), str(p1))
    cmds.setAttr(node + ".rotate", 0, 0, 0)
    cmds.rotate(0, 0, 30, node, relative=True, objectSpace=True)
    cmds.rotate(0, 0, 15, node, relative=True, objectSpace=True)
    check("rotate -relative", close(cmds.getAttr(node + ".rotate")[0], [0, 0, 45]), str(cmds.getAttr(node + ".rotate")))
    cmds.setAttr(node + ".rotate", 0, 0, 0); cmds.setAttr(node + ".translate", *p0)
    if cmds.objExists(node + ".scaleX"):
        s0 = cmds.getAttr(node + ".scale")[0]
        cmds.scale(2, 2, 2, node, relative=True)
        check("scale -relative", close(cmds.getAttr(node + ".scale")[0], [2 * x for x in s0]), str(cmds.getAttr(node + ".scale")))
        cmds.setAttr(node + ".scale", *s0)

    # textScrollList, as AnimKey's object list uses it
    picked = []
    win = cmds.window(title="list test")
    cmds.columnLayout(adjustableColumn=True)
    tsl = cmds.textScrollList(numberOfRows=10, allowMultiSelection=True)
    cmds.textScrollList(tsl, edit=True, append=["b", "a", "c"])
    cmds.textScrollList(tsl, edit=True, selectCommand=lambda *a: picked.append(1))
    cmds.textScrollList(tsl, edit=True, selectItem=["a", "c"])
    check("textScrollList: items and selection", cmds.textScrollList(tsl, q=True, allItems=True) == ["b", "a", "c"]
          and cmds.textScrollList(tsl, q=True, selectItem=True) == ["a", "c"]
          and cmds.textScrollList(tsl, q=True, selectIndexedItem=True) == [2, 3] and picked)
    cmds.textScrollList(tsl, edit=True, removeAll=True)
    check("textScrollList: removeAll", cmds.textScrollList(tsl, q=True, numberOfItems=True) == 0)
    itb = cmds.iconTextCheckBox(label="iso", value=False, onCommand=lambda *a: picked.append("on"))
    cmds.iconTextCheckBox(itb, edit=True, value=True)
    check("iconTextCheckBox", cmds.iconTextCheckBox(itb, q=True, value=True) is True)
    cmds.deleteUI(win)
    # animation layer editor, playblast, Blue Pencil archive
    check("treeView: layer editor selection without layers", cmds.treeView("AnimLayerTabanimLayerEditor", q=True, selectItem=True) is None)
    import tempfile, zipfile, json, glob
    tmp = tempfile.mkdtemp(prefix="ak_test_")
    pat = cmds.playblast(filename=os.path.join(tmp, "raw"), format="image", compression="png", startTime=1, endTime=2,
                         width=320, height=180, showOrnaments=False, viewer=False, forceOverwrite=True, framePadding=4)
    got = sorted(os.path.basename(x) for x in glob.glob(os.path.join(tmp, "raw.*.png")))
    check("playblast: one image per frame", got == ["raw.0001.png", "raw.0002.png"] and pat.endswith("raw.####.png"), str(got))
    from PySide6 import QtGui as _G
    check("playblast: requested size", _G.QImage(os.path.join(tmp, "raw.0001.png")).size().toTuple() == (320, 180))
    zp = os.path.join(tmp, "bp.zip")
    sk = {"version": 2, "canvas_width": 1920, "canvas_height": 1080, "frames": {"3": [
        {"color": [255, 0, 0, 255], "base_size": 6, "tool": "pen", "opacity": 1.0, "layer": 0,
         "points": [{"nx": 0.25, "ny": 0.5, "pressure": 1.0}, {"nx": 0.75, "ny": 0.5, "pressure": 0.5}]}]}}
    with zipfile.ZipFile(zp, "w") as zf:
        zf.writestr("bp/sketchboard.json", json.dumps(sk))
    n = cmds.bluePencilFrame(importArchive=zp)
    from ritmo.ui import grease
    lays = [l for l in grease.data(w.scene)["layers"] if l["name"].startswith("bp ")]
    st = lays[0]["frames"][3][0] if lays and 3 in lays[0]["frames"] else {}
    check("bluePencilFrame -importArchive: strokes in Grease Pencil", n == 1 and st.get("color") == [1.0, 0.0, 0.0]
          and len(st.get("pts", [])) == 2 and st["pts"][0][0] < st["pts"][1][0], str(st)[:120])
    check("no unsupported command so far", not mayacompat.unsupported(), str(mayacompat.unsupported()))

    if getattr(inst.rig, "prog", None) is not None:
        graph_part(cmds, inst, node)
    else:
        print("rig without engine data: constraints / IK part skipped")

    if not ak.installed():
        print("AnimKey not installed for Maya: the offset part is skipped")
        return
    from AnimKey.buttons import animation_offset as ao
    for autokey, attr, step in ((True, "translateX", 1.0), (False, "translateX", 1.0),
                                (True, "rotateY", 0.1), (False, "rotateY", 0.1)):
        plug, cid = node + "." + attr, ctrl + "." + attr
        cmds.cutKey(plug, clear=True)
        for t, v in ((1, 0.0), (10, 5.0), (20, 0.0)):
            cmds.setKeyframe(plug, time=t, value=v)
        cmds.currentTime(10); cmds.select(node); pe()
        w.autokey = autokey
        before = cmds.getAttr(plug)
        ao.execute(); pe()
        base = w.scene.current_value(0, cid)
        for k in range(1, 4):                       # a viewport drag, three steps
            w.scene.set_value(0, cid, base + k * step, autokey=w.autokey); w.pose_changed(False); pe()
        w.pose_changed(True); pe(10)
        d = cmds.getAttr(plug) - before
        vals = cmds.keyframe(plug, q=True, vc=True)
        check("offset %s autokey=%s: all keys move" % (attr, autokey), abs(d) > 1e-6
              and close(vals, [d, 5.0 + d, d]), "%s (moved %.4f)" % (vals, d))
        cmds.currentTime(15); pe(10)
        ao.execute(); pe(10)
        check("offset %s autokey=%s: kept after time change and off" % (attr, autokey),
              close(cmds.keyframe(plug, q=True, vc=True), [d, 5.0 + d, d]))
        cmds.cutKey(plug, clear=True)


def graph_part(cmds, inst, node):
    import numpy as np

    def wp(n):
        return np.asarray(cmds.xform(n, q=True, ws=True, t=True), float)
    cands = [c.name for c in inst.rig.controls if all("%s.%s" % (c.name, a) in inst.rig.channels
                                                       for a in ("translateX", "rotateX", "scaleX"))]
    ctrl = "%s:%s" % (inst.namespace, cands[len(cands) // 2])
    loc = cmds.spaceLocator(n="ak_test_loc")[0]
    c1 = cmds.parentConstraint(ctrl, loc, maintainOffset=False)[0]
    pe(5)
    check("parentConstraint: locator on the control", np.allclose(wp(loc), wp(ctrl), atol=1e-3), "%s %s" % (wp(loc), wp(ctrl)))
    check("parentConstraint -q -targetList", cmds.parentConstraint(c1, q=True, targetList=True) == [ctrl.rpartition(":")[2]])
    cmds.delete(c1)
    cmds.xform(loc, ws=True, t=list(wp(ctrl) + [5, 0, 0]))
    before = wp(ctrl)
    c2 = cmds.parentConstraint(loc, ctrl, maintainOffset=True)[0]
    pe(5)
    check("parentConstraint -mo keeps the control", np.allclose(wp(ctrl), before, atol=1e-3))
    tx0 = cmds.getAttr(ctrl + ".tx")
    cmds.xform(loc, ws=True, t=list(wp(ctrl) + [7, 0, 0]))
    pe(5)
    check("constrained control follows", np.allclose(wp(ctrl), before + [2, 0, 0], atol=1e-3), str(wp(ctrl) - before))
    check("getAttr gives the constrained value", abs(cmds.getAttr(ctrl + ".tx") - tx0) > 1e-4)
    cmds.delete(c2)
    o = cmds.orientConstraint(loc, ctrl)[0]
    cmds.setAttr(loc + ".ry", 90)
    pe(5)
    m = np.asarray(cmds.xform(ctrl, q=True, ws=True, m=True)).reshape(4, 4)[:3, :3]
    m = m / np.linalg.norm(m, axis=1)[:, None]
    check("orientConstraint", np.allclose(m, [[0, 0, -1], [0, 1, 0], [1, 0, 0]], atol=1e-3), str(np.round(m, 3)))
    cmds.delete(o)
    sc = cmds.scaleConstraint(loc, ctrl)[0]
    cmds.setAttr(loc + ".sx", 2)
    pe(5)
    check("scaleConstraint", abs(cmds.getAttr(ctrl + ".sx") - 2.0) < 1e-6, str(cmds.getAttr(ctrl + ".sx")))
    cmds.delete(sc)

    # a joint chain with an RP IK, its pole vector on a locator
    a = wp(ctrl)
    cmds.select(clear=True)
    j1 = cmds.joint(position=list(a), name="ak_top_JNT")
    j2 = cmds.joint(position=list(a + [0, -10, 2]), name="ak_mid_JNT")
    j3 = cmds.joint(position=list(a + [0, -20, 0]), name="ak_end_JNT")
    cmds.joint(j1, edit=True, orientJoint="xyz", secondaryAxisOrient="yup", children=True, zeroScaleOrient=True)
    check("joint: a chain under the joint made before", cmds.listRelatives(j1, children=True, type="joint") == [j2]
          and cmds.listRelatives(j2, children=True) == [j3])
    check("joint -orientJoint keeps the positions", np.allclose(wp(j3), a + [0, -20, 0], atol=1e-3), str(wp(j3) - a))
    h, e = cmds.ikHandle(startJoint=j1, endEffector=j3, solver="ikRPsolver", name="ak_IK#")
    pole = cmds.spaceLocator(n="ak_pole")[0]
    cmds.xform(pole, ws=True, t=list(a + [0, -10, 20]))
    cmds.poleVectorConstraint(pole, h)
    cmds.parentConstraint(ctrl, j1, mo=True); cmds.parentConstraint(ctrl, pole, mo=True)
    pe(5)
    check("ikHandle: the chain keeps its pose", np.allclose(wp(j2), a + [0, -10, 2], atol=0.05), str(wp(j2) - a))
    cmds.xform(h, ws=True, t=list(a + [0, -15, 3]))
    pe(5)
    check("ikHandle: the end joint reaches the handle", np.allclose(wp(j3), a + [0, -15, 3], atol=1e-2), str(wp(j3) - a))
    # container / rename / createNode
    c = cmds.container(type="dagContainer", name="ak_box")
    n = cmds.rename(cmds.createNode("transform", name="ak_tmp"), "ak_handle")
    cmds.container(c, edit=True, addNode=n)
    check("createNode / rename / container", n == "ak_handle" and cmds.objExists(n) and not cmds.objExists("ak_tmp")
          and cmds.container(c, q=True, nodeList=True) == [n])


QtCore.QTimer.singleShot(300, run)
app.exec()
