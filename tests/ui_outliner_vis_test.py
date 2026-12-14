"""python tests/ui_outliner_vis_test.py rig.rrig.json : Maya outliner and channel box details.

Every outliner node has its eye (groups, meshes, controls, shapes, the objects of a referenced set) and hides
everything under it, even meshes whose visibility comes keyed from a Maya shot; expand arrows; Display > Shapes;
the eyes are saved with the scene. Channel box: with a rig exported with Maya's channel box rows, locked and
driven attributes (constraint, blendParent...) are listed with Maya's colours and are not editable."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"; os.environ["RITMO_DEFAULT_LAYOUT"] = "1"; os.environ["RITMO_NO_PRISM"] = "1"
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw
from ritmo.ui.panels import VIS_ROLE, OBJ_ROLE, SHAPE_ROLE, DIM_ROLE
fmt = QtGui.QSurfaceFormat(); fmt.setVersion(3, 3); fmt.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile)
QtGui.QSurfaceFormat.setDefaultFormat(fmt)
app = QtWidgets.QApplication(sys.argv); app.setStyleSheet(mw.STYLE)
w = mw.MainWindow(); w.resize(1500, 950); w.show()
fails = []


def check(name, cond, extra=""):
    print("%-60s %s %s" % (name, "OK" if cond else "FAIL", extra))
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


def items(tree):
    out = []

    def walk(it):
        out.append(it)
        for i in range(it.childCount()):
            walk(it.child(i))
    for i in range(tree.topLevelItemCount()):
        walk(tree.topLevelItem(i))
    return out


def write_usda(path):
    with open(path, "w") as fh:
        fh.write('#usda 1.0\n(defaultPrim = "set"\n upAxis = "Y")\ndef Xform "set" {\n def Xform "props" {\n'
                 '  def Mesh "box" {\n   int[] faceVertexCounts = [4]\n   int[] faceVertexIndices = [0, 1, 2, 3]\n'
                 '   point3f[] points = [(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0)]\n  }\n }\n'
                 ' def Mesh "floor" {\n  int[] faceVertexCounts = [4]\n  int[] faceVertexIndices = [0, 1, 2, 3]\n'
                 '  point3f[] points = [(-100, 0, -100), (100, 0, -100), (100, 0, 100), (-100, 0, 100)]\n }\n}\n')


def body():
    w.load_rig(sys.argv[1]); app.processEvents()
    s = w.scene; vp = w.viewport; ol = w.outliner
    inst = s.rigs[0]
    vp.repaint(); app.processEvents()
    tree = ol.tree
    check("outliner draws Maya arrows", type(tree).__name__ == "_OutlinerTree")
    its = items(tree)
    rig_nodes = [it for it in its if (it.data(0, OBJ_ROLE) or ("",))[0] == "node"]
    groups = [it for it in rig_nodes if it.childCount() and it.data(0, QtCore.Qt.UserRole) is None]
    check("every rig node has an eye (groups too)", rig_nodes and all(it.data(0, VIS_ROLE) is not None for it in rig_nodes),
          "%d nodes, %d groups" % (len(rig_nodes), len(groups)))
    # a group with meshes under it
    rig_meshes = [k for k, g in enumerate(vp.mesh_gpu) if not g.get("static") and g["ri"] == 0]
    target = None
    for g in groups:
        ctrls, meshes = s._rig_subtree(inst, g.data(0, OBJ_ROLE)[2])
        if meshes and len(meshes) < len(inst.rig.meshes):
            target = (g, meshes)
            break
    check("a group with some of the meshes", target is not None)
    g, meshes = target
    # visibility keyed from a Maya shot must not beat the eye
    inst.mesh_vis = {"start": s.start, "tracks": {inst.rig.meshes[mi]["name"]: [1] * 200 for mi in meshes}}
    vp._vis_key = None; vp._vis_base_key = None
    ol._toggle_visibility(g)
    vis = vp._mesh_visibility()
    under = [k for k in rig_meshes if vp.mesh_gpu[k]["mi"] in meshes]
    other = [k for k in rig_meshes if vp.mesh_gpu[k]["mi"] not in meshes]
    check("group eye hides the meshes under it (keyed visibility too)", under and not any(vis[k] for k in under))
    check("other meshes stay visible", any(vis[k] for k in other))
    check("the hidden group and its children are greyed", g.data(0, DIM_ROLE) and all(g.child(i).data(0, DIM_ROLE) for i in range(g.childCount())))
    ol._toggle_visibility(g)
    vis = vp._mesh_visibility()
    check("eye on again shows them", all(vis[k] for k in under))
    # a single control
    ctrl_it = next(it for it in rig_nodes if it.data(0, QtCore.Qt.UserRole) and it.data(0, QtCore.Qt.UserRole)[0] != "mesh"
                   and vp.control_visible(0, it.data(0, OBJ_ROLE)[2]))
    cname = ctrl_it.data(0, OBJ_ROLE)[2]
    ol._toggle_visibility(ctrl_it)
    check("control eye hides the control", not vp.control_visible(0, cname))
    # a mesh: hide it, save, load
    mesh_it = next(it for it in rig_nodes if (it.data(0, QtCore.Qt.UserRole) or ("",))[0] == "mesh")
    ol._toggle_visibility(mesh_it)
    mi = mesh_it.data(0, QtCore.Qt.UserRole)[2]
    vis = vp._mesh_visibility()
    check("mesh eye hides that mesh", not any(vis[k] for k in rig_meshes if vp.mesh_gpu[k]["mi"] == mi))
    # Shapes
    ol.show_shapes.setChecked(True); app.processEvents()
    shapes = [it for it in items(tree) if it.data(0, SHAPE_ROLE)]
    check("Display > Shapes lists the shape nodes", len(shapes) >= len(inst.rig.meshes), "%d shapes" % len(shapes))
    ol.show_shapes.setChecked(False)
    # a referenced set: its objects with eyes
    usd = os.path.join(tempfile.mkdtemp(), "street.usda")
    write_usda(usd)
    w.reference_set(usd); app.processEvents(); vp.repaint(); app.processEvents()
    ol.rebuild()
    si = len(s.sets) - 1
    set_items = [it for it in items(tree) if (it.data(0, OBJ_ROLE) or ("",))[0] == "setnode" and it.data(0, OBJ_ROLE)[1] == si]
    check("set objects listed with eyes", len(set_items) >= 3, str([it.data(0, OBJ_ROLE)[2] for it in set_items]))
    props = next(it for it in set_items if it.data(0, OBJ_ROLE)[2].endswith("/props"))
    ol._toggle_visibility(props)
    vis = vp._mesh_visibility()
    sg = [(k, g_["path"]) for k, g_ in enumerate(vp.mesh_gpu) if g_.get("static") and g_["set"] == si]
    check("set group eye hides its objects only", sg and all((not vis[k]) == ("/props" in p) for k, p in sg), str([(p, vis[k]) for k, p in sg]))
    # save / load
    path = os.path.join(tempfile.mkdtemp(), "vis.toolanim")
    s.save(path)
    from ritmo.core.scene import Scene
    s2 = Scene(); s2.load(path)
    check("eyes saved with the scene", s2.rigs[0].hidden_nodes == inst.hidden_nodes and s2.sets[si].get("hidden") == s.sets[si].get("hidden"),
          str(sorted(s2.rigs[0].hidden_nodes)))
    # channel box
    cb = w.channel_box if hasattr(w, "channel_box") else w.channelbox
    rows_all = cb._node_rows(inst, cname)
    w.set_selection([(0, cname)]); cb.refresh()
    if rows_all is None:
        print("   (rig exported before channel box rows: only the free channels are listed)")
        check("channel box lists the control's channels", cb.rowCount() > 0)
    else:
        n_fixed = sum(1 for r in cb.rows if r[1] is None)
        check("channel box lists every Maya channel box attribute", cb.rowCount() == len(rows_all), "%d rows, %d locked/driven" % (cb.rowCount(), n_fixed))
    # a rig with locked / driven rows (second argument)
    if len(sys.argv) > 2:
        w.load_rig(sys.argv[2]); app.processEvents()
        ri = len(s.rigs) - 1
        inst2 = s.rigs[ri]
        found = {}
        for n in inst2.rig.controls:
            for r in cb._node_rows(inst2, n.name) or ():
                st = "locked" if r[3] else r[2]
                if st != "free":
                    found.setdefault(st, (n.name, r[0]))
        check("Maya rig has locked / driven channel box rows", bool(found), str(found))
        for st, (node, attr) in found.items():
            w.set_selection([(ri, node)]); cb.refresh()
            row = next(i for i, r in enumerate(cb.rows) if r[1] is None and r[2][0] == attr)
            bg = cb.item(row, 1).background().color().getRgb()[:3]
            check("%s row shown in Maya's colour" % st, bg == cb.STATE_COLORS[st][0], "%s.%s %s" % (node, attr, bg))
            before = cb.item(row, 1).text()
            cb.item(row, 1).setText("123")
            cb.refresh()
            check("%s row is not editable" % st, cb.item(row, 1).text() == before and not (cb.item(row, 1).flags() & QtCore.Qt.ItemIsEditable))
    w.grab().save(os.path.join(os.environ.get("TEMP", "."), "outliner_vis.png"))


QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
