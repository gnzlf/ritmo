"""python tests/ui_grease_test.py rig.rrig.json outdir : grease pencil drawing, hold, onion, erase, undo, save."""
import os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw, grease
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1500, 950); w.show()
OUT = sys.argv[2]
fails = []
def check(name, cond, extra=""):
    print("%-52s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)
def ev(t, x, y, btn=QtCore.Qt.LeftButton, mods=QtCore.Qt.NoModifier):
    p = QtCore.QPointF(x, y)
    buttons = btn if t != QtCore.QEvent.MouseButtonRelease else QtCore.Qt.NoButton
    return QtGui.QMouseEvent(t, p, p, btn, buttons, mods)
def stroke(vp, pts, btn=QtCore.Qt.LeftButton, mods=QtCore.Qt.NoModifier):
    vp.mousePressEvent(ev(QtCore.QEvent.MouseButtonPress, *pts[0], btn, mods))
    for p in pts[1:]:
        vp.mouseMoveEvent(ev(QtCore.QEvent.MouseMove, *p, btn, mods))
    vp.mouseReleaseEvent(ev(QtCore.QEvent.MouseButtonRelease, *pts[-1], btn, mods))
def run():
    from ritmo import api as ta
    w.load_rig(sys.argv[1]); app.processEvents()
    vp = w.viewport
    ta.grease_tool(True)
    check("pencil tool on", vp.tool == "pencil" and w.grease_panel.tool_b.isChecked())
    check("new strokes are 3D by default (Blender)", ta.grease_placement() == ("origin", "view"))
    ta.grease_placement("view")                      # 2D notes on the camera's film for the checks below
    ta.set_frame(5)
    stroke(vp, [(300 + i * 10, 300 + (i % 3) * 8) for i in range(20)])
    check("stroke drawn on frame 5", ta.grease_frames() == [5])
    lay = grease.layer(w.scene)
    pts = lay["frames"][5][0]["pts"]
    back = grease.to_panel(vp, [pts[0]])[0]
    check("stroke stored on the film plane (round trip)", abs(back[0] - 300) < 0.6 and abs(back[1] - 300) < 0.6, str(back))
    ta.set_frame(9)
    check("drawing holds on later frames", grease.held_key(lay, 9) == 5)
    stroke(vp, [(500, 200), (650, 260)], mods=QtCore.Qt.ShiftModifier)
    check("Shift: straight line (2 points) on a new frame", len(lay["frames"][9][0]["pts"]) == 2)
    prev, nxt = grease.neighbour_keys(lay, 7, 1, 1)
    check("onion skin neighbours", prev == [] and nxt == [9] and grease.neighbour_keys(lay, 9, 1, 1)[0] == [5])
    ta.set_frame(7); vp.repaint(); app.processEvents(); vp.grabFramebuffer().save(os.path.join(OUT, "grease.png"))
    ta.set_frame(9)
    stroke(vp, [(560, 220), (590, 235)], btn=QtCore.Qt.RightButton)
    check("right drag erases the stroke under the cursor", lay["frames"][9] == [])
    w.undo()
    check("undo brings the erased stroke back", len(grease.layer(w.scene)["frames"][9]) == 1)
    p = os.path.join(OUT, "grease.toolanim"); w.scene.save(p)
    from ritmo.core.scene import Scene
    s2 = Scene(); s2.load(p)
    lay2 = grease.layer(s2)
    check("drawings saved with the scene", grease.held_key(lay2, 7) == 5 and len(lay2["frames"][9]) == 1)
    ta.clear_grease(5)
    check("clear_grease(frame)", ta.grease_frames() == [9])
    # pen tablet: real pressure from QTabletEvent (light -> heavy), brush width follows it, taper at the ends
    dev = QtGui.QPointingDevice("test pen", 77, QtGui.QInputDevice.DeviceType.Stylus, QtGui.QPointingDevice.PointerType.Pen,
                                QtGui.QInputDevice.Capability.Position | QtGui.QInputDevice.Capability.Pressure, 1, 3)
    def tab(t, x, y, pr, buttons=QtCore.Qt.LeftButton):
        e = QtGui.QTabletEvent(t, dev, QtCore.QPointF(x, y), QtCore.QPointF(x, y), pr, 0, 0, 0, 0, 0,
                               QtCore.Qt.NoModifier, QtCore.Qt.LeftButton, buttons)
        vp.tabletEvent(e)
        return e.isAccepted()
    ta.set_frame(12)
    g = grease.data(w.scene); g["brush"] = "pen"; g["stabilizer"] = 0.0; g["taper"] = 0.0
    acc = tab(QtCore.QEvent.TabletPress, 200, 400, 0.1)
    for i in range(1, 30):
        tab(QtCore.QEvent.TabletMove, 200 + i * 12, 400, 0.1 + 0.9 * i / 29)
    tab(QtCore.QEvent.TabletRelease, 200 + 29 * 12, 400, 1.0, QtCore.Qt.NoButton)
    st = grease.layer(w.scene)["frames"][12][0]
    wd, pr, _ = grease.stroke_widths(st)
    check("tablet events reach the pencil", acc)
    check("pen pressure stored per point", abs(pr[0] - 0.1) < 1e-3 and abs(pr[-1] - 1.0) < 1e-3, "%.2f..%.2f" % (pr[0], pr[-1]))
    check("width follows the pressure", wd[-1] > 3 * wd[0], "%.2f -> %.2f px" % (wd[0], wd[-1]))
    # StreamLine smooths a shaky hand; taper thins both ends
    g["stabilizer"] = 0.8; g["taper"] = 0.6; g["brush"] = "pen"
    ta.set_frame(14)
    shaky = [(200 + i * 8, 500 + (7 if i % 2 else -7)) for i in range(40)]
    stroke(vp, shaky)
    st2 = grease.layer(w.scene)["frames"][14][0]
    yy = grease.to_panel(vp, st2["pts"])[:, 1]
    check("StreamLine smooths the jitter", float(np.std(yy[5:-5])) < 4.0, "std %.2f px (input 7)" % float(np.std(yy[5:-5])))
    wd2, _, _ = grease.stroke_widths(st2)
    check("taper thins the ends", wd2[0] < 0.5 * wd2[len(wd2) // 2] and wd2[-1] < 0.5 * wd2[len(wd2) // 2])
    vp.repaint(); app.processEvents(); vp.grabFramebuffer().save(os.path.join(OUT, "grease_pressure.png"))
    # 3D strokes (Blender Grease Pencil object): in the world, seen from every view, thinner farther away
    ta.grease_placement("origin", "top"); g["taper"] = 0.0
    ta.set_frame(20)
    W, H = vp.width(), vp.height()
    stroke(vp, [(W * 0.3 + i * W * 0.02, H * 0.8) for i in range(20)])
    s3 = grease.layer(w.scene)["frames"][20][0]
    P = np.asarray(s3["pts"])
    check("3D stroke in world space on the Top plane", grease.is3d(s3) and P.shape[1] == 3 and float(np.abs(P[:, 1]).max()) < 1e-6)
    pp, ok = grease.panel_pts(vp, s3)
    check("3D stroke projects back under the pen", ok.all() and float(np.abs(pp[0] - [W * 0.3, H * 0.8]).max()) < 0.6)
    tris = grease.ribbon(vp, s3)
    check("3D stroke drawn as a ribbon in GL", len(tris) > 0 and len(tris) % 3 == 0)
    k0 = grease.ppu(vp, P[:1])[0]
    vp.persp.dist *= 2.0
    k1 = grease.ppu(vp, P[:1])[0]
    check("thinner farther away", k1 < 0.75 * k0, "%.2f -> %.2f px/unit" % (k0, k1))
    vp.persp.dist /= 2.0
    vp.persp.yaw += 0.8
    pp2, _ = grease.panel_pts(vp, s3)
    check("seen from another angle (world points kept)", np.allclose(np.asarray(s3["pts"]), P) and float(np.abs(pp2 - pp).max()) > 5)
    vp.repaint(); app.processEvents(); vp.grabFramebuffer().save(os.path.join(OUT, "grease_3d.png"))
    ex = grease.export_data(w.scene)
    e3 = [e for L in ex["layers"] for e in L["frames"]["20"]][0]
    check("3D strokes exported in world units", e3.get("space") == "3d" and len(e3["pts"][0]) == 3 and e3["width"] > 0)
    ta.grease_tool(False)
    print("ALL OK" if not fails else "FAILED %s" % fails)
    app.exit(0)
QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
