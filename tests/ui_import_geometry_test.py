"""python tests/ui_import_geometry_test.py tower.abc cloth.abc : Maya-like Import and moving referenced / imported
Alembic. File > Import turns still meshes into editable models (Channel Box translate / rotate / scale /
visibility, saved in the scene) and keeps deforming ones linked to their file as an imported group that moves
without Set Dressing; a referenced or imported set shows its transform in the Channel Box and the values move /
hide it; F frames it. Prints ALL OK / FAILED."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ.update(RITMO_NO_UPDATE_CHECK="1", RITMO_DEFAULT_LAYOUT="1", RITMO_LAYOUT_PROFILE="toolanim_test",
                  RITMO_NO_STARTUP_SCRIPTS="1", RITMO_DEFAULT_THEME="1")
from PySide6 import QtCore, QtWidgets
from PySide6.QtTest import QTest
from ritmo.ui import main_window as mw
app = QtWidgets.QApplication(sys.argv)
w = mw.MainWindow(); w.resize(1400, 900); w.show()
fails = []


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra), file=sys.__stdout__)
    if not cond:
        fails.append(name)


def pe(n=3):
    for _ in range(n):
        app.processEvents()


def run():
    try:
        body()
    except Exception:
        import traceback; traceback.print_exc(file=sys.__stdout__); fails.append("exception")
    print("ALL OK" if not fails else "FAILED %s" % fails, file=sys.__stdout__)
    app.exit(0)


def body():
    import numpy as np
    s = w.scene
    tower, cloth = sys.argv[1], sys.argv[2]
    vp = w.viewport
    # reference: the whole set moves and hides from the Channel Box
    w.reference_set(cloth); pe(5)
    si = len(s.sets) - 1
    w.select_set(si, ""); pe()
    cb = w.channelbox
    labels = [cb.item(i, 0).text() for i in range(cb.rowCount())]
    check("Channel Box shows the set's transform", labels[:3] == ["Translate X", "Translate Y", "Translate Z"]
          and labels[-1] == "Visibility", str(labels))
    g = next(x for x in vp.mesh_gpu if x.get("static") and x["set"] == si)
    hit = s.set_node(si)
    check("selecting the set selects its keyable group", w.selection == [hit], str(w.selection))
    cb.item(0, 1).setText("12.5"); pe()
    w.viewport.update(); pe(); vp.snaps = s.snapshot(s.frame)
    M = vp.set_matrix(g)
    check("Translate X moves the whole set", abs(M[3, 0] - 12.5) < 1e-6, str(M[3]))
    cb.item(4, 1).setText("90"); pe(); vp.snaps = s.snapshot(s.frame)
    R = vp.set_matrix(g)
    check("Rotate Y turns it", abs(abs(R[0, 2]) - 1.0) < 1e-6, str(R[0]))
    vi = next(i for i in range(cb.rowCount()) if cb.item(i, 0).text() == "Visibility")
    cb.item(vi, 1).setText("off"); pe()
    k = vp.mesh_gpu.index(g)
    check("Visibility off hides it", not vp._mesh_visibility()[k])
    cb.item(vi, 1).setText("on"); pe()
    # keys on the group: the set moves over time
    ri, nm = hit
    cid = nm + ".translateX"
    w.goto(1); s.set_value(ri, cid, 0.0); s.set_key(ri, [cid], 1)
    w.goto(10); s.set_value(ri, cid, 30.0); s.set_key(ri, [cid], 10)
    s.pending.clear(); s.invalidate()
    w.goto(1); pe(); vp.snaps = s.snapshot(1); x1 = vp.set_matrix(g)[3, 0]
    w.goto(10); pe(); vp.snaps = s.snapshot(10); x10 = vp.set_matrix(g)[3, 0]
    check("keys on the set's group animate it", abs(x1) < 1e-6 and abs(x10 - 30.0) < 1e-6, "%s %s" % (x1, x10))
    # Alembic export carries it, animated
    from ritmo.io import alembic_write as AW, alembic as AL
    out = os.path.join(os.path.dirname(cloth), "sets_export.abc")
    s.start, s.end = 1, 10
    res = AW.export_scene(s, out, {"range": 2})
    a = AL.Archive(out)
    ms = [o for o, _d in a.walk() if o.schema.startswith("AbcGeom_PolyMesh") and o.name.startswith(s.sets[si]["name"].replace("-", "_")[:6])]
    ok = False
    if ms:
        P = ms[0].props[".geom"].children["P"]
        p0, p9 = a.read(P, 0).astype(float), a.read(P, 9).astype(float)
        ok = abs((p9[:, 0].mean() - p0[:, 0].mean()) - 30.0) < 3.0      # moved by the keyed group (cloth moves a bit)
    check("Alembic export includes the set, moved by its keys", bool(ms) and ok, "%d set meshes" % len(ms))
    ob = os.path.join(os.path.dirname(cloth), "sets_export.obj")
    from ritmo import api as ta
    ta.export_obj(ob, frame=10)
    check("OBJ export includes the set", any(ln.startswith("o " + s.sets[si]["name"]) for ln in open(ob)))
    w.goto(1)
    try:
        vp.frame_selection(); ok = True
    except Exception as e:
        ok = False
    check("F frames the selected set", ok)
    # import: still meshes -> models, animated -> imported group
    n0 = len(s.models)
    res = w.import_geometry_dialog(tower); pe(5)
    check("still meshes became editable models", len(res["models"]) == 31 and len(s.models) == n0 + 31, str(res)[:200])
    m0 = s.model(res["models"][0])
    check("models have polygons and UVs", m0 and m0["mesh"]["faces"] and max(len(f) for f in m0["mesh"]["faces"]) >= 3
          and bool(m0["mesh"].get("uvs")))
    st = s.sets[res["set"]]
    check("animated meshes stay linked, as an imported group", res["animated"] == 6 and st.get("imported")
          and sum(1 for x in vp.mesh_gpu if x.get("static") and x["set"] == res["set"]) == 6)
    mr = s.model_rig(); ri = s.rigs.index(mr)
    w.set_selection([(ri, res["models"][0])]); pe()
    labels = [cb.item(i, 0).text() for i in range(cb.rowCount())]
    check("an imported model has its channels", "Translate X" in labels and "Visibility" in labels, str(labels[:6]))
    w.select_set(res["set"], ""); pe(); vp.snaps = s.snapshot(s.frame)
    gf = vp.gizmo_frame()
    check("an imported group gets a manipulator without Set Dressing", not vp.set_dressing and gf is not None,
          "%s tool=%s sel=%s" % (gf, vp.tool, w.selection))
    p = os.path.join(os.path.dirname(cloth), "import_test.toolanim")
    s.save(p)
    from ritmo.core.scene import Scene
    s2 = Scene(); s2.load(p)
    check("imported models are saved in the scene file", sum(1 for m in s2.models if m.get("imported_from")) == 31
          and any(st_.get("node") for st_ in s2.sets) and s2.model_rig() is not None
          and any(c.endswith(".translateX") and cv.keys for c, cv in s2.model_rig().layer_curves[0].items()))


QtCore.QTimer.singleShot(500, run)
app.exec()
