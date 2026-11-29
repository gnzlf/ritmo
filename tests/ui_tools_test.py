"""python tests/ui_tools_test.py rig.rrig.json out_dir : layers / mirror / pose library / autosave through the UI."""
import math, os, sys, tempfile
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RITMO_POSE_LIBRARY"] = tempfile.mkdtemp()
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw

rig_path, out = sys.argv[1], sys.argv[2]
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv)
app.setStyle("Fusion"); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1700, 1000); w.show()
w.load_rig(rig_path)
s = w.scene
errors = []


def check(name, cond):
    print("%-48s %s" % (name, "OK" if cond else "FAIL"))
    if not cond:
        errors.append(name)


def run():
    cid = "FKShoulder_L.rotateZ"
    # base animation
    for f, v in ((1, 0.0), (20, 0.6)):
        s.set_frame(f); s.set_value(0, cid, v); s.set_key(0, [cid])
    # layer through the panel
    w.layers_panel.add()
    check("layer created and active", len(s.layers) == 1 and s.active_layer == 1)
    s.set_frame(20)
    w.set_selection([(0, "FKShoulder_L")])
    s.set_value(0, cid, 0.9, autokey=True)
    check("layer offset keyed", abs(s.rigs[0].curves[cid].evaluate(20) - 0.3) < 1e-9)
    check("total value", abs(s.rigs[0].channel_value(cid, 20) - 0.9) < 1e-9)
    w.layers_panel.rebuild()
    rows = w.layers_panel.scroll.widget().findChildren(QtWidgets.QFrame, "lyrRow")
    check("panel rows (layer + BaseAnimation)", len(rows) == 2)
    # click BaseAnimation (bottom row, like Maya) and back to the layer
    w.layers_panel._activate(0)
    check("base active from panel", s.active_layer == 0)
    w.layers_panel._activate(1)
    # mirror
    w.mirror_selected("mirror")
    check("mirror wrote R", abs(s.current_value(0, "FKShoulder_R.rotateZ")) > 1e-6)
    # undo/redo keeps layers
    w.undo(); w.redo()
    check("undo/redo layers", len(s.layers) == 1)
    # euler filter
    w.euler_filter_selected()
    # pose library (no dialog: call tools directly + apply through the panel)
    from ritmo.core import tools
    tools.save_pose(s, 0, ["FKShoulder_L"], "test", w.poselib.folder,
                    w.viewport.grabFramebuffer().scaled(96, 96))
    w.poselib.refresh()
    check("pose listed", w.poselib.list.count() == 1)
    w.poselib.list.setCurrentRow(0)
    s.set_frame(10)
    w.poselib.apply(1.0)
    # autosave
    w.autosave()
    # merge layer
    w.layers_panel.merge("union")
    check("merged", len(s.layers) == 0 and abs(s.rigs[0].channel_value(cid, 20) - 0.9) < 1e-6)
    # picker
    w.picker.rebuild()
    check("picker body buttons", len(w.picker.buttons) > 50)
    w.picker.pick([(0, "FKShoulder_L")], QtCore.Qt.NoModifier)
    check("picker selects", w.selection == [(0, "FKShoulder_L")])
    w.picker.select_mirror()
    check("picker mirror selection", w.selection == [(0, "FKShoulder_R")])
    w.picker.page.setCurrentIndex(1)
    check("picker face buttons", len(w.picker.buttons) > 20)
    w.picker.parentWidget().raise_()
    # gimbal manipulator: dragging the Y ring changes only rotateY
    w.set_selection([(0, "FKShoulder_L")])
    for k, v in (("rotateX", 0.5), ("rotateZ", 0.7)):
        s.set_value(0, "FKShoulder_L." + k, v)
    w.viewport.tool = "rotate"; w.viewport.space = "gimbal"
    w.viewport.snaps = s.evaluate()
    before = {k: s.current_value(0, "FKShoulder_L." + k) for k in ("rotateX", "rotateY", "rotateZ")}
    w.viewport._begin_drag(1, QtCore.QPointF(w.viewport.width() * 0.5 + 60, w.viewport.height() * 0.5))
    w.viewport._update_drag(QtCore.QPointF(w.viewport.width() * 0.5 + 40, w.viewport.height() * 0.5 + 50))
    after = {k: s.current_value(0, "FKShoulder_L." + k) for k in ("rotateX", "rotateY", "rotateZ")}
    w.viewport._end_drag()
    check("gimbal drag only changes rotateY", abs(after["rotateX"] - before["rotateX"]) < 1e-12 and
          abs(after["rotateZ"] - before["rotateZ"]) < 1e-12 and abs(after["rotateY"] - before["rotateY"]) > 1e-4)
    ax = w.viewport.gimbal_axes(0, "FKShoulder_L")
    check("gimbal axes not orthogonal when rotated", abs(float(np.dot(ax[0], ax[2]))) > 1e-3)
    w.viewport.space = "world"
    # graph editor: drag a tangent handle
    from PySide6.QtTest import QTest
    cid2 = "FKElbow_L.rotateY"
    for f, v in ((1, 0.0), (10, 0.8), (20, 0.0)):
        s.set_frame(f); s.set_value(0, cid2, v); s.set_key(0, [cid2])
    w.set_selection([(0, "FKElbow_L")])
    cv = w.graph.canvas
    cv.resize(800, 300); cv.frame_all()
    curve = s.rigs[0].curves[cid2]
    ki = [i for i, k in enumerate(curve.keys) if abs(k.t - 10) < 1e-6][0]
    cv.sel_keys = {(0, cid2, ki)}
    hx, hy = cv.handle_pos(s.rigs[0].rig.channels[cid2], curve.keys[ki], "o")
    QTest.mousePress(cv, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, QtCore.QPoint(int(hx), int(hy)))
    QTest.mouseMove(cv, QtCore.QPoint(int(hx) + 5, int(hy) - 40))
    QTest.mouseRelease(cv, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, QtCore.QPoint(int(hx) + 5, int(hy) - 40))
    k = curve.keys[ki]
    check("tangent handle drag sets slope", abs(k.oslope) > 1e-3 and k.otype == "fixed")
    check("unified tangents move together", abs(k.islope - k.oslope) < 1e-12)
    cv.set_broken(True)
    check("break tangents flag", k.broken)
    # selection sets
    w.set_selection([(0, "FKShoulder_L"), (0, "FKElbow_L")])
    s.selection_sets.append({"name": "arm", "items": [list(x) for x in w.selection]})
    w.selsets.rebuild(); w.set_selection([])
    w.selsets._select(w.selsets.list.item(0))
    check("selection set selects", set(w.selection) == {(0, "FKShoulder_L"), (0, "FKElbow_L")})
    # script console
    w.open_console(); w._console.execute("x = len(app.selection)\nprint('n', x)")
    check("script console runs", "n 2" in w._console.out.toPlainText())
    w._console.close()
    # audio
    import wave as _w, struct as _st
    wav = os.path.join(out, "test_tone.wav")
    with _w.open(wav, "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(22050)
        f.writeframes(b"".join(_st.pack("<h", int(8000 * math.sin(i * 0.05) * (i % 22050) / 22050)) for i in range(22050 * 2)))
    w.import_audio(wav)
    check("audio loaded", s.audio is not None and len(s.audio["_peaks"]) > 100)
    # playblast (3 frames)
    from ritmo.ui import extras as _ex
    pb = os.path.join(out, "pb_test")
    folder, mp4 = _ex.playblast(w, pb, 1, 3, 320, 180)
    check("playblast frames", len([f for f in os.listdir(pb) if f.endswith(".png")]) == 3)
    # shortcuts manager
    dlg = _ex.ShortcutsManager(w)
    check("shortcuts manager lists actions", dlg.table.rowCount() > 40)
    dlg.close()
    w.goto(20)
    QtCore.QTimer.singleShot(300, finish)


def finish():
    w.grab().save(os.path.join(out, "ritmo_tools.png"))
    print("ALL OK" if not errors else "FAILURES: %s" % errors)
    app.exit(0 if not errors else 1)


QtCore.QTimer.singleShot(200, run)
sys.exit(app.exec())
