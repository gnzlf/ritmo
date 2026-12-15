"""maya.cmds compatibility: Maya scripts (AnimKey) work on the toolanim scene.
usage: python tests/ui_maya_compat_test.py rig.rrig.json"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw

fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv)
w = mw.MainWindow(); w.resize(1500, 900); w.show()
fails = []


def check(name, ok, info=""):
    print(("OK   " if ok else "FAIL ") + name, info)
    if not ok:
        fails.append(name)


def run():
    try:
        body()
    except Exception:
        import traceback; traceback.print_exc(); fails.append("exception")
    print("ALL OK" if not fails else "FAILED: %s" % fails)
    app.exit(1 if fails else 0)


def body():
    from ritmo import mayacompat
    w.load_rig(sys.argv[1]); QtWidgets.QApplication.processEvents()
    mayacompat.install(w)
    import maya.cmds as cmds
    import maya.OpenMaya as om
    import maya.OpenMayaAnim as oma
    inst = w.scene.rigs[0]
    ctrl = next(c.name for c in inst.rig.controls if "%s.translateX" % c.name in inst.rig.channels)
    node = "%s:%s" % (inst.namespace, ctrl)
    check("objExists node", cmds.objExists(node))
    check("objExists plug", cmds.objExists(node + ".tx"))
    check("ls wildcard", node in cmds.ls("*" + ctrl[-2:] if len(ctrl) > 2 else "*"))
    cmds.select(node)
    check("select / ls -sl", cmds.ls(sl=True) == [node], cmds.ls(sl=True))
    check("listAttr -k", "translateX" in (cmds.listAttr(node, keyable=True) or []))
    # keys
    cmds.undoInfo(openChunk=True)
    cmds.setKeyframe(node, attribute="translateX", time=1, value=0.0)
    cmds.setKeyframe(node + ".translateX", time=11, value=10.0)
    cmds.setKeyframe(node + ".translateX", time=6, value=2.0)
    cmds.undoInfo(closeChunk=True)
    check("keyframe -q -tc", cmds.keyframe(node + ".tx", q=True, tc=True) == [1.0, 6.0, 11.0])
    check("keyframe -q -vc", cmds.keyframe(node + ".tx", q=True, vc=True) == [0.0, 2.0, 10.0])
    crv = cmds.keyframe(node, q=True, name=True)
    check("animCurve name", crv == ["%s_translateX" % node], crv)
    check("listConnections animCurve", cmds.listConnections(node + ".tx", type="animCurve") == crv)
    check("nodeType animCurve", cmds.nodeType(crv[0]) == "animCurveTL")
    check("getAttr -time", abs(cmds.getAttr(node + ".tx", time=11) - 10.0) < 1e-6)
    cmds.currentTime(6, edit=True)
    check("currentTime", cmds.currentTime(q=True) == 6.0)
    check("getAttr now", abs(cmds.getAttr(node + ".tx") - 2.0) < 1e-6)
    cmds.keyframe(node + ".tx", edit=True, time=(6, 6), valueChange=4.0)
    check("keyframe -e -vc", abs(cmds.getAttr(node + ".tx") - 4.0) < 1e-6)
    cmds.keyTangent(node + ".tx", edit=True, itt="linear", ott="linear")
    check("keyTangent", cmds.keyTangent(node + ".tx", q=True, ott=True) == ["linear"] * 3)
    # undo of the chunk / of an edit
    w.undo()
    check("undo", cmds.keyTangent(node + ".tx", q=True, ott=True) != ["linear"] * 3)
    # OpenMaya MFnAnimCurve
    sel = om.MSelectionList(); sel.add(crv[0])
    fn = oma.MFnAnimCurve(sel.getDependNode(0))
    check("MFnAnimCurve.numKeys", fn.numKeys() == 3)
    check("MFnAnimCurve.find", fn.find(om.MTime(6.0, om.MTime.uiUnit())) == 1)
    # world space: xform -ws round trip, MTransformationMatrix
    cmds.currentTime(3, edit=True)
    m0 = cmds.xform(node, q=True, ws=True, m=True)
    tm = om.MTransformationMatrix(om.MMatrix(m0))
    check("MTransformationMatrix round trip", tm.asMatrix().isEquivalent(om.MMatrix(m0), 1e-6))
    cmds.xform(node, ws=True, t=(1.5, 2.0, -0.5))
    p1 = cmds.xform(node, q=True, ws=True, t=True)
    check("xform -ws -t edit", all(abs(a - b) < 1e-5 for a, b in zip(p1, (1.5, 2.0, -0.5))), p1)
    cmds.xform(node, ws=True, m=m0)
    m1 = cmds.xform(node, q=True, ws=True, m=True)
    check("xform -ws -m edit", all(abs(a - b) < 1e-5 for a, b in zip(m0, m1)))
    w.undo(); w.undo()
    # AnimKey tweener at 50%: frame 6 goes half way between 0 (f1) and 10 (f11)
    try:
        from AnimKey.sliders import tweener
    except ImportError:
        print("AnimKey not installed: tweener part skipped")
        return
    cmds.select(node)
    cmds.currentTime(6, edit=True)
    data = tweener.prepare_tween_data()
    if os.environ.get("MC_DEBUG"):
        from AnimKey.sliders.slider_utils import get_processing_context
        ctx = get_processing_context()
        print("ctx", ctx)
        print("records", tweener._curve_first_records([node], None, ctx, None))
        print("tween cache", data, tweener.get_slider_objects(None) if hasattr(tweener, "get_slider_objects") else "")
    tweener.execute(50)
    tweener.reset() if hasattr(tweener, "reset") else None
    v = cmds.getAttr(node + ".tx", time=6)
    check("AnimKey tweener 50%", abs(v - 5.0) < 1e-4, v)
    # Graph Editor key selection, time slider range, buffer curves
    w.toggle_dock("Graph Editor", True); QtWidgets.QApplication.processEvents()
    cmds.setKeyframe(node + ".translateX", time=6, value=4.0)
    n = cmds.selectKey(node + ".tx", time=(6, 6))
    check("selectKey", n == 1 and len(w.graph.canvas.sel_keys) == 1)
    check("keyframe -q -sl -n", cmds.keyframe(q=True, selected=True, name=True) == crv)
    check("keyframe -q -sl -tc", cmds.keyframe(crv[0], q=True, selected=True, tc=True) == [6.0])
    cmds.selectKey(clear=True)
    check("selectKey -clear", not w.graph.canvas.sel_keys)
    w.timeline.range = (3, 8)
    check("timeControl -rangeArray", cmds.timeControl("timeControl1", q=True, rangeArray=True) == [3.0, 9.0])
    w.timeline.range = None
    cmds.bufferCurve(crv[0], animation="keys", overwrite=True)
    check("bufferCurve -exists", cmds.bufferCurve(crv[0], q=True, exists=True))
    cmds.keyframe(crv[0], edit=True, time=(6, 6), valueChange=9.0)
    cmds.bufferCurve(crv[0], swap=True)
    check("bufferCurve -swap", cmds.keyframe(crv[0], q=True, time=(6, 6), vc=True) == [4.0])
    cmds.bufferCurve(crv[0], swap=True)
    from AnimKey.sliders import blend_to_buffer
    cmds.select(node); cmds.currentTime(6, edit=True)
    blend_to_buffer.prepare_blend_data(); blend_to_buffer.execute(100)
    try:
        blend_to_buffer.reset()
    except Exception:
        pass
    v = cmds.keyframe(crv[0], q=True, time=(6, 6), vc=True)
    check("AnimKey blend to buffer", v and abs(v[0] - 4.0) < 1e-4, v)
    # every AnimKey slider: prepare + execute must run (and change the key when it is meant to)
    import importlib
    base = cmds.keyframe(node + ".tx", q=True, vc=True)
    report = []
    for mod in ("blend_to_default", "blend_to_neighbors", "blend_to_key", "blend_to_frame", "blend_to_ease",
                "blend_to_infinity", "blend_to_buffer", "blend_to_undo", "push_pull", "curve_smooth",
                "curve_flat", "curve_linear", "curve_scale", "curve_noise", "curve_wave", "curve_ease_in_out",
                "mirror_blend", "tweener_world_space", "blend_to_neighbors_world_space",
                "blend_to_frame_world_space", "blend_to_infinity_world_space"):
        cmds.setKeyframe(node + ".translateX", time=6, value=4.0)
        cmds.select(node); cmds.currentTime(6, edit=True)
        before = cmds.keyframe(node + ".tx", q=True, vc=True)
        try:
            m = importlib.import_module("AnimKey.sliders." + mod)
            prep = next(getattr(m, n) for n in dir(m) if n.startswith("prepare_") and callable(getattr(m, n)))
            prep()
            m.execute(80)
            try:
                m.reset()
            except Exception:
                pass
            after = cmds.keyframe(node + ".tx", q=True, vc=True)
            report.append((mod, "changed" if after != before else "no change"))
        except Exception as e:
            report.append((mod, "ERROR %s: %s" % (type(e).__name__, str(e)[:90])))
    for r in report:
        print("  slider %-32s %s" % r)
    check("sliders run", not [r for r in report if r[1].startswith("ERROR")])
    check("core sliders change keys", sum(r[1] == "changed" for r in report) >= 15)
    print("unsupported:", mayacompat.unsupported())


QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
