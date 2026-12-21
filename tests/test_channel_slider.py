"""Channel Box virtual slider (Maya): the selected attributes follow the middle mouse in a viewport.
usage: test_channel_slider.py <rig.rrig.json>"""
import math, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ.update(RITMO_NO_UPDATE_CHECK="1", RITMO_DEFAULT_LAYOUT="1", RITMO_LAYOUT_PROFILE="toolanim_test",
                  RITMO_NO_STARTUP_SCRIPTS="1", RITMO_NO_DIALOGS="1", RITMO_DEFAULT_THEME="1")
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyle("Fusion"); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1400, 900); w.show()
w.load_rig(sys.argv[1]); w.frame_all(); app.processEvents()
s, vp, cb = w.scene, w.viewport, w.channelbox
bad = []
NO, SH, CT = QtCore.Qt.NoModifier, QtCore.Qt.ShiftModifier, QtCore.Qt.ControlModifier
MB = QtCore.Qt.MiddleButton


def check(n, ok, info=""):
    print("%-62s %s %s" % (n, "OK" if ok else "FAIL", info), flush=True)
    if not ok:
        bad.append(n)


def drag(dx, mods=NO, widget=None):
    o = widget or vp
    def send(t, x, b, bs):
        p = QtCore.QPointF(x, 200)
        app.sendEvent(o, QtGui.QMouseEvent(t, p, QtCore.QPointF(o.mapToGlobal(p.toPoint())), b, bs, mods))
    E = QtCore.QEvent
    send(E.MouseButtonPress, 300, MB, MB)
    for i in range(1, 11):
        send(E.MouseMove, 300 + dx * i / 10, QtCore.Qt.NoButton, MB)
    send(E.MouseButtonRelease, 300 + dx, MB, QtCore.Qt.NoButton)
    app.processEvents()


def pick(*attrs):
    cb.clearSelection()
    for i, r in enumerate(cb.rows):
        if r[1] and r[1].split(".", 1)[1] in attrs:
            for c in (0, 1):
                cb.item(i, c).setSelected(True)


def val(n, a):
    return s.current_value(0, "%s.%s" % (n, a))


ch = s.rigs[0].rig.channels
need = ["translateX", "translateY", "rotateX", "rotateY", "rotateZ"]
A, B = [n.name for n in s.rigs[0].rig.controls if all("%s.%s" % (n.name, a) in ch and ch["%s.%s" % (n.name, a)].minv is None for a in need)][:2]
w.set_selection([(0, A)]); w.set_tool("rotate")
state = lambda n: [round(val(n, a), 5) for a in need]
for mods, k, nm in ((NO, 1, "middle"), (SH, .1, "Shift + middle"), (CT, 10, "Ctrl + middle")):
    z = state(A); u = len(s.undo_stack)
    pick("translateX"); drag(50, mods)
    d = [round(b - a, 4) for a, b in zip(z, state(A))]
    check("%s: only Translate X" % nm, d == [round(1.0 * k, 4), 0, 0, 0, 0], d)
    check("   one undo step", len(s.undo_stack) == u + 1)
pick("translateX", "rotateY"); z = state(A); drag(50)
d = [round(b - a, 4) for a, b in zip(z, state(A))]
check("two attributes together", d == [1.0, 0, 0, round(math.radians(25), 4), 0], d)
pick("translateY"); w.set_selection([(0, A), (0, B)])
check("attribute stays selected on another control", [c[1] for c in cb.selected_cids()] == [B + ".translateY"])
za, zb = state(A), state(B); drag(50)
check("every selected control changes", [round(b - a, 4) for a, b in zip(za, state(A))] == [0, 1, 0, 0, 0] == [round(b - a, 4) for a, b in zip(zb, state(B))])
z = state(A); drag(50, NO, cb.viewport())
check("same drag over the Channel Box", round(state(A)[1] - z[1], 4) == 1)
w.set_tool("rotate"); z = state(A); drag(50)
check("E: the middle mouse rotates again", state(A)[1] == z[1] and state(A)[2:] != z[2:])
w.create_model("cube") if hasattr(w, "create_model") else None
app.processEvents()
ins = [(i, r[2]) for i, r in enumerate(cb.rows) if r[1] is None and r[2] and r[2][0] == "__input__"]
if ins:
    cb.clearSelection(); i, an = ins[0]; cb.item(i, 0).setSelected(True)
    p0 = s.model(an[1])["params"][an[2]]; drag(50)
    check("INPUTS (%s)" % an[3], s.model(an[1])["params"][an[2]] > p0)
print("ALL OK" if not bad else bad); os._exit(bool(bad))
