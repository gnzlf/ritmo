"""python tests/ui_deformers_test.py rig.rrig.json outdir : Deform menu (nonLinear / cluster / delta mush) in the UI:
create on the geometry selection, handle drawn + pickable, Channel Box edits the parameters, delete, undo."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1500, 950); w.show()
OUT = sys.argv[2]
fails = []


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


def body():
    w.load_rig(sys.argv[1]); app.processEvents()
    s = w.scene; vp = w.viewport
    mi = max(range(len(s.rigs[0].rig.meshes)), key=lambda i: s.rigs[0].rig.meshes[i]["n"])
    base = np.asarray(s.snapshot(s.frame)[0]["mesh"][mi], float).copy()
    menu = [a for a in w.menuBar().actions() if a.text().replace("&", "") == "Deform"]
    check("Deform menu exists", bool(menu))
    texts = []
    def walk(m):
        for a in m.actions():
            texts.append(a.text().replace("&", ""))
            if a.menu():
                walk(a.menu())
    walk(menu[0].menu())
    check("menu has Bend / Cluster / Delta Mush", all(t in texts for t in ("Bend", "Cluster", "Delta Mush")), str(texts[:12]))
    w.select_geometry([(0, mi)])
    w.create_deformer("bend"); app.processEvents()
    dr = s.deformer_rig(); di = s.rigs.index(dr)
    check("bend created and its handle selected", w.selection == [(di, "bend1")])
    check("outliner lists the deformers", any(w.outliner.tree.topLevelItem(i).text(0).startswith("deformers")
                                              for i in range(w.outliner.tree.topLevelItemCount())))
    cb = w.channelbox; cb.refresh()
    rows = {an: i for i, (_ri, _cid, an) in enumerate(cb.rows)}
    check("channel box shows curvature", "curvature" in rows, str(list(rows)[:14]))
    cb.item(rows["curvature"], 1).setText("45"); app.processEvents()
    got = np.asarray(s.snapshot(s.frame)[0]["mesh"][mi], float)
    check("channel box curvature bends the mesh", np.abs(got - base).max() > 1e-2, "%.3f" % np.abs(got - base).max())
    vp.repaint(); app.processEvents()
    snap = s.snapshot(s.frame)
    W = snap[di]["ctrl"]["bend1"]
    sp, _ok = vp.project(W[3, :3])
    hit = vp.pick_curve(QtCore.QPointF(float(sp[0, 0]), float(sp[0, 1])))
    check("handle is pickable in the viewport", hit is not None and hit[1] == "bend1", str(hit))
    w.grab().save(os.path.join(OUT, "deformers.png"))
    w.select_geometry([(0, mi)]); w.create_deformer("cluster"); app.processEvents()
    check("cluster created", [d["name"] for d in s.deformers] == ["bend1", "cluster1"])
    w.delete_selected_deformers(); app.processEvents()
    check("delete removes the cluster", [d["name"] for d in s.deformers] == ["bend1"])
    w.undo(); app.processEvents()
    check("undo brings it back", [d["name"] for d in s.deformers] == ["bend1", "cluster1"])
    w.select_deformer_handles()
    check("select deformer handles", len(w.selection) == 2)


QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
