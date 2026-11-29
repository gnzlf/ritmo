"""python tests/ui_outliner_layers_test.py rig.rrig.json outdir : rig-hidden controls, joints, outliner eye /
references, geometry selection, Maya display layers and animation layer lock."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["RITMO_NO_UPDATE_CHECK"] = "1"; os.environ["RITMO_LAYOUT_PROFILE"] = "toolanim_test"
os.environ["RITMO_NO_STARTUP_SCRIPTS"] = "1"
import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets
from ritmo.ui import main_window as mw
from ritmo.ui.panels import VIS_ROLE, OBJ_ROLE, REF_ROLE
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
    inst = s.rigs[0]
    inst.source = sys.argv[1]
    vp.repaint(); app.processEvents()
    snap = s.snapshot(s.frame)[0]
    cv = snap.get("ctrl_vis")
    check("controls hidden by the rig are known", cv is not None and (~cv).sum() > 0, "%d hidden" % int((~cv).sum()) if cv is not None else "")
    hidden = [n for n, v in zip(snap["ctrl_names"], cv) if not v]
    check("a rig-hidden control is not selectable", hidden and not vp.control_visible(0, hidden[0]))
    vis_curves = vp._curve_visibility(s.snapshot(s.frame))
    check("rig-hidden controls are not drawn", (~vis_curves).sum() > 0)
    check("joints reach the viewport", len(snap.get("joints") or {}) > 0, "%d" % len(snap.get("joints") or {}))
    vp.show_joints = True; vp.repaint(); app.processEvents()
    # outliner: reference marker + eye
    w.outliner.rebuild(); app.processEvents()
    top = w.outliner.tree.topLevelItem(0)
    check("outliner marks the referenced rig", top.data(0, REF_ROLE) == "ref")
    check("outliner rows have a visibility eye", top.data(0, VIS_ROLE) is True)
    w.outliner._toggle_visibility(top)
    check("eye hides the character", not inst.visible)
    w.outliner._toggle_visibility(top)
    # geometry selection
    w.select_geometry([(0, 0)])
    check("geometry selected", w.geo_selection == [(0, 0)])
    w.attr_editor.show(); w.show_attribute_editor(); app.processEvents()
    check("attribute editor shows the mesh", w.attr_editor.name.text() == inst.rig.meshes[0].get("name"))
    vp.repaint(); app.processEvents()
    # display layers: from selection, V off hides, R = not selectable
    ctrl = next(n.name for n in inst.rig.controls if vp.control_visible(0, n.name))
    w.set_selection([(0, ctrl)])
    w.layer_editor.from_selection()
    check("display layer created from the selection", len(s.display_layers) == 1 and s.display_layers[0]["members"][0][2] == ctrl)
    s.display_layers[0]["visible"] = False; w.layer_editor._apply()
    check("layer V off hides its control", not vp.control_visible(0, ctrl))
    s.display_layers[0]["visible"] = True; s.display_layers[0]["display"] = 2; w.layer_editor._apply()
    check("layer R: visible but not selectable", vp.control_visible(0, ctrl) and (0, ctrl) in s.layer_locked_ctrls)
    w.undo(); app.processEvents()
    # layers of the Maya shot: "<ns>:GEO_LAYER" with member "Geometry" hides every mesh under it,
    # "<ns>:CTRLs_LAYER" with the top group hides the controls; T/R locks
    ns = inst.namespace
    data = inst.rig.prog.data
    top = next(e[0] for e in data["outliner"] if not e[1])
    s.shot_layers = {ns + ":GEO_LAYER": {"visible": False, "members": ["Geometry"]},
                     ns + ":CTRLs_LAYER": {"visible": True, "members": [top]}}
    w.layer_editor.rebuild(); w.layer_editor._apply(); app.processEvents()
    vis = vp._mesh_visibility()
    rig_meshes = [k for k, g in enumerate(vp.mesh_gpu) if not g.get("static") and g["ri"] == 0]
    check("shot GEO_LAYER off hides the character's meshes", rig_meshes and not any(vis[k] for k in rig_meshes),
          "%d of %d visible" % (sum(vis[k] for k in rig_meshes), len(rig_meshes)))
    check("shot layers listed in the layer editor", len(w.layer_editor._shot_layers()) == 2)
    s.shot_layers[ns + ":GEO_LAYER"]["visible"] = True
    s.shot_layers[ns + ":CTRLs_LAYER"]["visible"] = False
    w.layer_editor._apply(); app.processEvents()
    vis = vp._mesh_visibility()
    check("GEO_LAYER on keeps them visible (closest layer wins, like Maya)", all(vis[k] for k in rig_meshes if inst.rig.meshes[vp.mesh_gpu[k]["mi"]].get("visible", True) is not False))
    check("shot CTRLs_LAYER off hides every control", not any(vp.control_visible(0, n.name) for n in inst.rig.controls))
    s.shot_layers[ns + ":CTRLs_LAYER"].update(visible=True, display=2)
    w.layer_editor._apply()
    check("shot layer R: controls visible, not selectable", vp.control_visible(0, ctrl) and (0, ctrl) in s.layer_locked_ctrls)
    ex = s.export_display_layers()
    check("layer states exported for Maya", ex["shot"][ns + ":CTRLs_LAYER"]["display"] == 2)
    s.shot_layers = {}; w.layer_editor.rebuild(); w.layer_editor._apply()
    # animation layers: lock
    w.layers_panel.add(); app.processEvents()
    s.layers[0]["lock"] = True
    cid = w.channels_of(0, ctrl)[0]
    n0 = len(s.rigs[0].layer_curves[1])
    s.set_key(0, [cid])
    check("locked animation layer takes no keys", len(s.rigs[0].layer_curves[1]) == n0)
    rows = w.layers_panel.scroll.widget().findChildren(QtWidgets.QFrame, "lyrRow")
    check("anim layer editor: layer + BaseAnimation rows", len(rows) == 2)
    w.grab().save(os.path.join(OUT, "outliner_layers.png"))


QtCore.QTimer.singleShot(300, run)
sys.exit(app.exec())
