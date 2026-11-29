"""python tests/ui_panes_test.py rig.rrig.json : Maya panel layouts (1-4 panes), orthographic top / front / side,
active pane, editors in a pane, maximize / restore, every pane repaints with the scene."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"; os.environ["RITMO_DEFAULT_LAYOUT"] = "1"
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1600, 1000); w.show()
fails = []


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


def settle():
    for _ in range(6):
        app.processEvents()


def run():
    try:
        body()
    except Exception:
        import traceback
        traceback.print_exc()
        fails.append("exception")
    print("ALL OK" if not fails else "FAILED %s" % fails)
    app.exit(0)


def body():
    w.load_rig(sys.argv[1]); settle()
    host = w.panes
    main_vp = w.viewport
    w.set_selection([(0, w.scene.rigs[0].rig.controls[0].name)])
    host.set_layout("four"); settle()
    vis = [s for s, p in host.panels.items() if p.isVisible()]
    check("four panes visible", sorted(vis) == [0, 1, 2, 3], str(vis))
    names = {s: host.panels[s].vp.cam.name for s in vis}
    check("Maya four view: persp, top, front, side", names == {0: "persp", 1: "top", 2: "front", 3: "side"}, str(names))
    tops = [s for s in vis if host.panels[s].toolbox.isVisible()]
    check("one tool box (first pane)", tops == [1], str(tops))
    # orthographic: parallel projection (w row constant), no tumbling
    top = host.panels[1].vp
    P = top.cam.proj(1.5)
    check("top view is orthographic", abs(P[3, 3] - 1.0) < 1e-9 and np.allclose(P[:3, 3], 0), str(P[:, 3]))
    yaw = top.cam.yaw
    ev = lambda t, x, y, b, m: QtGui.QMouseEvent(t, QtCore.QPointF(x, y), QtCore.QPointF(x, y), b, b, m)
    top.mousePressEvent(ev(QtCore.QEvent.MouseButtonPress, 100, 100, QtCore.Qt.LeftButton, QtCore.Qt.AltModifier))
    top.mouseMoveEvent(ev(QtCore.QEvent.MouseMove, 160, 130, QtCore.Qt.LeftButton, QtCore.Qt.AltModifier))
    check("orthographic views do not tumble", top.cam.yaw == yaw and top.cam.name == "top")
    # the clicked pane becomes the active one (menus / tools act on it)
    QtWidgets.QApplication.sendEvent(top, ev(QtCore.QEvent.MouseButtonPress, 50, 50, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier))
    check("clicking a pane makes it active", w.viewport is top and host.active == 1)
    w.set_tool("translate")
    check("tool shared by every pane", all(p.vp.tool == "translate" for p in host.panels.values()))
    # every pane draws the character
    for s in vis:
        v = host.panels[s].vp
        v.frame_selection() if s else None
    settle()
    drawn = {}
    for s in vis:
        v = host.panels[s].vp
        v.makeCurrent(); v.paintGL()
        img = v.grabFramebuffer().convertToFormat(QtGui.QImage.Format_RGB888)
        a = np.frombuffer(img.constBits(), np.uint8, img.sizeInBytes()).reshape(img.height(), img.bytesPerLine())[:, :img.width() * 3]
        drawn[s] = float(a.std())
    check("every pane renders the scene", all(v > 5 for v in drawn.values()), str({k: round(v, 1) for k, v in drawn.items()}))
    # an editor in a pane
    host.set_content(3, "Graph Editor"); settle()
    check("Graph Editor moved into a pane", w.graph.isVisible() and w.graph.window() is w and host.content.get(3) == "Graph Editor")
    host.set_content(3, "side"); settle()
    from ritmo.ui import mayalayout
    check("back to a view: the editor returns to its dock", mayalayout.docks(w)["Graph Editor"].widget() is w.graph)
    # maximize / restore
    host.set_active(0)
    host.toggle_maximize(); settle()
    check("maximize shows the active pane alone", host.panels[0].isVisible() and not host.panels[1].isVisible())
    host.toggle_maximize(); settle()
    check("restore brings the layout back", all(host.panels[s].isVisible() for s in (0, 1, 2, 3)))
    for name in ("side", "stacked", "three_top", "three_left", "persp_graph", "single"):
        host.set_layout(name); settle()
    check("every layout builds; back to single", host.panels[0].isVisible() and not host.panels[1].isVisible()
          and w.viewport is main_vp)
    w.grab().save(os.path.join(os.environ.get("TEMP", "."), "panes.png"))
    host.set_layout("four"); settle()
    w.grab().save(os.path.join(os.environ.get("TEMP", "."), "panes4.png"))
    host.set_layout("single")


QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
