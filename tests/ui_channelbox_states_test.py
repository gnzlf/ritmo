"""python tests/ui_channelbox_states_test.py rig.rrig.json : the Channel Box colours of Maya for what drives a
channel: keyed on / off frame, locked, muted, constrained (light blue) or blended with its keys (light green),
animated on another animation layer (green), keys played through a time warp (light orange, Maya's clip colour)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ.update(RITMO_NO_UPDATE_CHECK="1", RITMO_DEFAULT_LAYOUT="1", RITMO_LAYOUT_PROFILE="toolanim_test",
                  RITMO_NO_STARTUP_SCRIPTS="1", RITMO_DEFAULT_THEME="1")
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw
from ritmo.ui.panels import ChannelBox
from ritmo.core.animation import AnimCurve
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv)
w = mw.MainWindow(); w.resize(1400, 900); w.show()
fails = []


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra), file=sys.__stdout__)
    if not cond:
        fails.append(name)


def pe(n=2):
    for _ in range(n):
        app.processEvents()


def color_of(cid):
    cb = w.channelbox
    cb.refresh(); pe()
    for i, row in enumerate(cb.rows):
        if row[1] == cid:
            c = cb.item(i, 1).background().color()
            return (c.red(), c.green(), c.blue()), cb.item(i, 1).toolTip()
    return None, None


def run():
    try:
        body()
    except Exception:
        import traceback; traceback.print_exc(file=sys.__stdout__); fails.append("exception")
    print("ALL OK" if not fails else "FAILED %s" % fails, file=sys.__stdout__)
    app.exit(0)


def body():
    from ritmo import api as ta
    w.load_rig(sys.argv[1]); pe(5)
    s = w.scene; inst = s.rigs[0]; ns = inst.namespace
    ctrls = [c.name for c in inst.rig.controls if all("%s.%s" % (c.name, a) in inst.rig.channels
                                                       for a in ("translateX", "rotateX", "rotateY"))]
    a, b = ctrls[0], ctrls[1]
    C = ChannelBox.STATE_COLORS
    w.set_selection([(0, a)]); pe()
    # constrained (no keys): light blue; keyed + constrained: blended light green
    ta.create_constraint("orient", "%s:%s" % (ns, b), "%s:%s" % (ns, a)); pe()
    w.set_selection([(0, a)]); pe()
    col, tip = color_of(a + ".rotateX")
    check("constrained channel: light blue", col == C["constraint"][0], "%s %s" % (col, tip))
    inst.layer_curves[0][a + ".rotateY"] = AnimCurve(); inst.layer_curves[0][a + ".rotateY"].set_key(1, 0.3)
    s.invalidate()
    check("constrained + keyed: blended (light green)", color_of(a + ".rotateY")[0] == C["blend"][0])
    # animation layer: keys on another layer than the active one
    w.set_selection([(0, b)]); pe()
    ta.add_layer("L1")
    inst.layer_curves[1][b + ".translateX"] = AnimCurve(); inst.layer_curves[1][b + ".translateX"].set_key(1, 2.0)
    s.set_active_layer(0); s.invalidate()
    check("keys on another animation layer: green", color_of(b + ".translateX")[0] == C["layer"][0],
          str(color_of(b + ".translateX")))
    # keyed on / off frame still red / pink
    inst.layer_curves[0][b + ".rotateX"] = AnimCurve(); inst.layer_curves[0][b + ".rotateX"].set_key(1, 0.1)
    s.frame = 1; s.invalidate()
    from ritmo.ui.theme import KEYED_ON, KEYED
    check("keyed on this frame: red", color_of(b + ".rotateX")[0] == tuple(KEYED_ON))
    s.frame = 5; s.invalidate()
    check("keyed, not on this frame: pink", color_of(b + ".rotateX")[0] == tuple(KEYED))
    # time warp on the whole character: its keyed channels light orange
    from ritmo.core import timewarp
    timewarp.add(s, [{"ns": ns, "cids": None}]); timewarp.bind(s); s.invalidate()
    check("keys through a time warp: light orange", color_of(b + ".rotateX")[0] == C["warp"][0],
          str(color_of(b + ".rotateX")))
    # muted wins
    inst.muted[b + ".rotateX"] = 0.1
    check("muted: brown", color_of(b + ".rotateX")[0] == C["muted"][0])


QtCore.QTimer.singleShot(300, run)
app.exec()
