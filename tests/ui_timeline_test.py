"""python tests/ui_timeline_test.py rig.rrig.json outdir : Maya time slider (range select, move / scale keys,
cut / copy / paste / delete, MMB pose carry, channel box filter, undo) driven with the mouse."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtTest import QTest
from ritmo.ui import main_window as mw
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1500, 950); w.show()
OUT = sys.argv[2]
fails = []
L, M = QtCore.Qt.LeftButton, QtCore.Qt.MiddleButton
NO, SH = QtCore.Qt.NoModifier, QtCore.Qt.ShiftModifier


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


def run():
    try:
        body()
    except Exception:
        import traceback
        traceback.print_exc()
        fails.append("exception")
    print("ALL OK" if not fails else "FAILED %s" % fails)
    app.exit(0)


def pt(tl, x):
    return QtCore.QPoint(int(round(x)), tl.height() // 2)


def drag(tl, x0, x1, button=L, mods=NO):
    QTest.mousePress(tl, button, mods, pt(tl, x0))
    for i in range(1, 7):
        ev = QtGui.QMouseEvent(QtCore.QEvent.MouseMove, QtCore.QPointF(pt(tl, x0 + (x1 - x0) * i / 6)),
                               QtCore.QPointF(tl.mapToGlobal(pt(tl, x0 + (x1 - x0) * i / 6))), QtCore.Qt.NoButton,
                               button, mods)
        QtWidgets.QApplication.sendEvent(tl, ev)
    QTest.mouseRelease(tl, button, mods, pt(tl, x1))
    app.processEvents()


def body():
    w.load_rig(sys.argv[1]); app.processEvents()
    s = w.scene; tl = w.timeline
    s.start, s.end = 1, 60; w.start_spin.setValue(1); w.end_spin.setValue(60)
    ctrl = next(n.name for n in s.rigs[0].rig.controls if w.viewport.control_visible(0, n.name)
                and any(c.endswith("rotateX") for c in w.channels_of(0, n.name)))
    w.set_selection([(0, ctrl)])
    cid = next(c for c in w.channels_of(0, ctrl) if c.endswith("rotateX"))
    for f, v in ((1, 0.0), (10, 0.5), (20, -0.3)):
        w.goto(f); s.set_value(0, cid, v); s.set_key(0, w.channels_of(0, ctrl))
    w.goto(1); app.processEvents()
    check("keys of the selection on the slider", tl.key_times() == [1, 10, 20], str(tl.key_times()))
    # shift + drag: range
    drag(tl, tl._x(8.5), tl._x(12.5), mods=SH)
    check("shift-drag selects a range", tl.range == (8, 12), str(tl.range))
    # drag the middle of the range: keys move by whole frames
    xm = (tl._x(8) + tl._x(13)) / 2
    drag(tl, xm, xm + 5 * tl._frame_px())
    check("dragging the range moves its keys", tl.key_times() == [1, 15, 20] and tl.range == (13, 17), "%s %s" % (tl.key_times(), tl.range))
    c = s.rigs[0].curves[cid]
    check("moved key keeps its value", abs(c.key_at(15).v - 0.5) < 1e-6)
    # scale: right end of (1, 20) dragged so the range doubles
    tl.range = (1, 20)
    xr = tl._x(21)
    drag(tl, xr, xr + 20 * tl._frame_px())
    check("dragging a range end scales the keys", tl.key_times() == [1, 30, 40], str(tl.key_times()))
    w.undo(); app.processEvents()
    check("undo restores the keys", tl.key_times() == [1, 15, 20], str(tl.key_times()))
    # copy / paste / delete
    tl.range = (15, 20); n = tl.copy_keys()
    check("copy keys of the range", n > 0 and len(tl.clipboard[(0, cid)]) == 2)
    tl.range = None; w.goto(40); tl.paste_keys()
    check("paste at the current frame", tl.key_times() == [1, 15, 20, 40, 45], str(tl.key_times()))
    tl.range = (40, 45); tl.delete_keys()
    check("delete the range keys", tl.key_times() == [1, 15, 20], str(tl.key_times()))
    tl.range = (20, 20); tl.cut_keys()
    check("cut", tl.key_times() == [1, 15])
    # channel box filter: only the selected channels' keys
    cb = w.channelbox; cb.refresh()
    row = [i for i, r in enumerate(cb.rows) if r[1] == cid][0]
    other = [i for i, r in enumerate(cb.rows) if r[1] != cid][0]
    w.goto(30); s.set_value(0, cb.rows[other][1], 0.2); s.set_key(0, [cb.rows[other][1]])
    cb.clearSelection(); cb.selectRow(row); app.processEvents()
    check("channel box selection filters the slider", tl.key_times() == [1, 15], str(tl.key_times()))
    cb.clearSelection()
    # MMB: carry the pose to another frame
    tl.range = None
    w.goto(1); v1 = s.current_value(0, cid)
    drag(tl, tl._x(1.5), tl._x(50.5), button=M)
    check("MMB drag changes the frame", int(s.frame) == 50, str(s.frame))
    check("MMB keeps the pose (pending, S keys it)", abs(s.current_value(0, cid) - v1) < 1e-6 and (0, cid) in s.pending,
          "%.3f vs %.3f" % (s.current_value(0, cid), v1))
    # double click: whole range
    QTest.mouseDClick(tl, L, NO, pt(tl, tl._x(30.5)))
    check("double click selects the whole range", tl.range == (1, 60), str(tl.range))
    tl.range = (15, 15); tl.set_tangents("linear")
    check("tangents from the slider", s.rigs[0].curves[cid].key_at(15).otype == "linear")
    # Maya layout: the current frame block starts at the frame's tick
    w.goto(20); app.processEvents()
    check("frame f maps to the start of its cell", tl._rf(tl._x(20) + 1) == 20 and tl._rf(tl._x(20) - 1) == 19)
    # every pixel of a drawn key's cell picks that frame, at any slider width (no key drawn off its cell)
    bad = []
    s0, e0 = s.start, s.end
    for width, (a, b) in ((1373, (1, 60)), (911, (1, 120)), (600, (1, 37)), (1500, (101, 248))):
        tl.resize(width, tl.height()); s.start, s.end = a, b
        for f in range(a, b + 1):
            x0, x1 = tl._cell(f)
            if any(tl._rf(px + 0.5) != f for px in range(x0, x1)):
                bad.append((width, f))
    s.start, s.end = s0, e0
    w.resize(1499, 950); w.resize(1500, 950)
    app.processEvents()
    check("each frame's cell (keys, ticks, clicks) is exact", not bad, str(bad[:5]))
    w.grab().save(os.path.join(OUT, "timeline.png"))


QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
