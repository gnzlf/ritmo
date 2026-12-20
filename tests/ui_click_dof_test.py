"""Clicks (no stray windows, deselecting, materials of what is clicked), scene range when opening, depth of field.
usage: ui_click_dof_test.py <rig.rrig.json> [out dir]"""
import json, os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ.update(RITMO_NO_UPDATE_CHECK="1", RITMO_DEFAULT_LAYOUT="1", RITMO_LAYOUT_PROFILE="toolanim_test",
                  RITMO_NO_STARTUP_SCRIPTS="1", RITMO_NO_DIALOGS="1", RITMO_DEFAULT_THEME="1")
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtTest import QTest
from ritmo.ui import main_window as mw
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
fmt.setSamples(8); fmt.setDepthBufferSize(24)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyle("Fusion"); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1500, 900); w.show()
out = sys.argv[2] if len(sys.argv) > 2 else tempfile.mkdtemp()
bad, stray = [], []


def check(n, ok, info=""):
    print("%-64s %s %s" % (n, "OK" if ok else "FAIL", info), flush=True)
    if not ok:
        bad.append(n)


class Watch(QtCore.QObject):
    def eventFilter(self, o, e):
        if e.type() == QtCore.QEvent.Show and isinstance(o, QtWidgets.QWidget) and o.isWindow() and o is not w \
                and not isinstance(o, (QtWidgets.QDialog, QtWidgets.QMenu)):
            stray.append(type(o).__name__)
        return False


def arr(name=None):
    w.viewport.repaint(); app.processEvents()
    q = w.viewport.grabFramebuffer()
    if name:
        q.save(os.path.join(out, name))
    q = q.convertToFormat(QtGui.QImage.Format_RGBA8888)
    return np.array(q.constBits()).reshape(q.height(), q.width(), 4)[:, :, :3].astype(int)


def click(p):
    QTest.mouseClick(w.viewport, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, p); app.processEvents()


def go():
    w.load_rig(sys.argv[1]); w.frame_all(); app.processEvents()
    watch = Watch(); app.installEventFilter(watch)
    for d in w.findChildren(QtWidgets.QDockWidget):
        if "Attribute" in d.windowTitle():
            d.show(); d.raise_()
    app.processEvents()
    vp = w.viewport; vp.repaint()
    check("attribute editor visible", w.attr_editor.isVisible())
    px = np.asarray(vp._geo_map()[0])[:, :, :3].any(2); ys, xs = np.nonzero(px); i = len(xs) // 2; dp = vp.devicePixelRatioF()
    body = QtCore.QPoint(int(xs[i] / dp), int(ys[i] / dp)); empty = QtCore.QPoint(25, vp.height() - 70)
    from ritmo.ui import hypershade as hy
    vp.sel_mask["geometry"] = True              # a spot of skin without a curve right on it
    for k in range(0, len(xs), max(1, len(xs) // 60)):
        q = QtCore.QPoint(int(xs[k] / dp), int(ys[k] / dp))
        if vp.pick_curve(QtCore.QPointF(q)) is None and vp.pick_geometry(QtCore.QPointF(q)):
            body = q
            break
    hs = w.open_hypershade()
    for geo in (False, True):
        w.set_geo_anim(geo)
        for mask in (False, True):
            vp.sel_mask["geometry"] = mask
            for tool in ("rotate", "translate"):
                w.set_tool(tool); click(body)
                mats = [n for n, _m in hy.selected_shaders(w)]
                tag = "geo=%d mask=%d %s" % (geo, mask, tool)
                check("materials of what was clicked: " + tag, bool(mats), mats[:3])
                check("hypershade shows it: " + tag, hs.current_name() in mats, hs.current_name())
                if mask and not geo:
                    check("attribute editor shows it: " + tag, len(w.attr_editor.findChildren(hy.MaterialAttrs)) > 0)
                click(empty)
                check("clicking outside deselects: " + tag, not w.selection and vp.gizmo_frame() is None)
    w.set_geo_anim(False); vp.sel_mask["geometry"] = True
    click(body); w.grab().save(os.path.join(out, "ae_geo.png")); hs.grab().save(os.path.join(out, "hypershade.png"))
    ed = w.attr_editor.findChildren(hy.MaterialAttrs)[0]; nm = hy.selected_shaders(w)[0][0]
    a0 = arr(); m_typ = "baseColor" if hy.selected_shaders(w)[0][1].get("pbr") else "color"
    ed._set(nm, m_typ, [0.0, 1.0, 0.0]); ed._set(nm, m_typ + "Tex", "")
    check("editing the colour there changes the viewport", (np.abs(arr() - a0).max(2) > 40).sum() > 50)
    w.scene.undo(); w.scene.undo(); w.scene.undo()
    vp.sel_mask["geometry"] = False; hs.hide(); click(empty)
    # every tab of the attribute editor
    for t in range(4):
        w.attr_editor.tabs.setCurrentIndex(t)
        w.set_selection([(0, w.scene.rigs[0].rig.controls[t].name)]); app.processEvents()
    check("no stray window on any click", not stray, stray[:5])
    w.set_selection([])
    # range: a scene that starts later than the previous one ends
    s = w.scene; s.start, s.end, s.frame, s.anim_range = 1001, 1088, 1010, (990, 1100)
    p = os.path.join(tempfile.mkdtemp(), "r.toolanim"); s.save(p); w.set_ranges(1, 120)
    w.open_scene(p); s = w.scene
    check("range of the opened scene", (s.start, s.end, w.start_spin.value(), w.end_spin.value(), w.anim_start.value(),
          w.anim_end.value(), s.frame) == (1001, 1088, 1001, 1088, 990, 1100, 1010), (s.start, s.end, s.frame, s.anim_range))
    # depth of field
    w.frame_all(); vp = w.viewport; w.viewport.show_curves = False
    sharp = arr("dof_off.png")
    vp.set_camera_display("show_dof", True)
    auto = arr("dof_on.png")
    check("depth of field on", vp._dof_on() and getattr(vp, "_dof", None) is not None)
    P = w.viewport.persp; ov = P.overrides()
    px = np.asarray(vp._geo_map()[0])[:, :, :3].any(2); ys, xs = np.nonzero(px)
    i = len(xs) // 2; from ritmo.ui import dof
    check("focus on a click", dof.focus_at(vp, QtCore.QPointF(xs[i] / dp, ys[i] / dp)), ov.get("focusDistance"))
    near = P.dist; ov["focusDistance"] = near * 3; fg = arr("dof_foreground.png")
    ov["focusDistance"] = near * 0.35; bg = arr("dof_background.png")
    lap = lambda a: float(np.abs(np.diff(a[px.any(1)].astype(float), axis=1)).mean())
    check("out of focus = softer", lap(fg) < lap(sharp) * 0.7 and lap(bg) < lap(sharp) * 0.7, [round(lap(x), 2) for x in (sharp, auto, fg, bg)])
    edge = np.abs(fg - sharp).max(2) > 12
    grown = edge & ~px
    check("the foreground blurs past its silhouette", grown.sum() > 200, int(grown.sum()))
    from OpenGL import GL as gl
    vp.makeCurrent()
    ms = []
    for on in (False, True):
        vp.show_dof = on; vp.paintGL(); gl.glFinish(); t0 = time.perf_counter()
        for _ in range(20):
            vp.paintGL(); gl.glFinish()
        ms.append((time.perf_counter() - t0) * 50)
    print("ms per frame without / with depth of field: %.1f / %.1f at %s" % (ms[0], ms[1], vp._dof["size"]))
    check("GL errors", gl.glGetError() == 0)
    print("FAILED: %s" % bad if bad else "ALL OK", flush=True); os._exit(1 if bad else 0)


def safe():
    try:
        go()
    except Exception:
        import traceback; traceback.print_exc(); sys.stderr.flush(); os._exit(2)


QtCore.QTimer.singleShot(800, safe); app.exec()
