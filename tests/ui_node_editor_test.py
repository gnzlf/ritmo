"""python tests/ui_node_editor_test.py rig.rrig.json : Node Editor (graph around the selection, inputs / outputs,
depth, double click), Attribute Editor with every attribute and connection of any node, outliner -> node."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw
from ritmo.ui.node_editor import graph_data, node_attributes
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1500, 950); w.show()
fails = []


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


def run():
    try:
        w.load_rig(sys.argv[1]); app.processEvents()
        s = w.scene; inst = s.rigs[0]
        g = graph_data(inst)
        ctrl = max((n.name for n in inst.rig.controls), key=lambda n: len(g["outs"].get(n, [])))
        w.set_selection([(0, ctrl)])
        w.open_node_editor(); app.processEvents()
        ne = w.node_editor
        check("node editor graphs the selection", ne.focus == ctrl and ctrl in ne.items and len(ne.items) > 3,
              "%d nodes" % len(ne.items))
        edges = [x for x in ne.scene_.items() if x.__class__.__name__ == "_Edge"]
        check("connections drawn", len(edges) > 2, "%d" % len(edges))
        ne.mode.setCurrentIndex(1); app.processEvents()
        n_in = len(ne.items)
        ne.mode.setCurrentIndex(2); app.processEvents()
        n_out = len(ne.items)
        check("inputs / outputs modes", n_in >= 1 and n_out >= 1, "in %d out %d" % (n_in, n_out))
        ne.mode.setCurrentIndex(0); ne.depth.setValue(1); app.processEvents()
        d1 = len(ne.items); ne.depth.setValue(3); app.processEvents()
        check("depth expands the graph", len(ne.items) >= d1, "%d -> %d" % (d1, len(ne.items)))
        other = next(n for n in ne.items if n != ctrl and g["nodes"][n] != "control")
        ne.show_node(other); app.processEvents()
        check("double click graphs another node", ne.focus == other)
        check("non-control node shown in the Attribute Editor", w.attr_editor.name.text() == other)
        rows = node_attributes(inst, other)
        check("all attributes listed with live values", len(rows) > 2, "%d attrs" % len(rows))
        con = [r for r in rows if r[2]]
        check("connected plugs show their source", bool(con) or not g["ins"].get(other), str(con[:2]))
        w.set_selection([(0, ctrl)]); app.processEvents()
        w.attr_editor.show(); w.show_attribute_editor(); w.attr_editor.tabs.setCurrentIndex(3); app.processEvents()
        check("controls have an 'all attributes' tab", w.attr_editor.tabs.tabText(3) == "all attributes")
        w.grab().save(os.path.join(os.environ.get("TEMP", "."), "node_editor.png"))
    except Exception:
        import traceback; traceback.print_exc(); fails.append("exception")
    print("ALL OK" if not fails else "FAILED %s" % fails)
    app.exit(0)


QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
