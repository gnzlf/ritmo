"""python tests/alembic_export_test.py <shot.ma> <out dir> [namespace part]

Maya's own Alembic export from toolanim (Cache > Alembic Cache) against AbcExport run by Maya on the untouched shot,
same options: Export All, and Export Selection of one mesh and one control of the character whose namespace
contains [namespace part]. The files must be the same (tests/abc_compare.py).
"""
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
for k, v in dict(RITMO_DEFAULT_THEME="1", RITMO_NO_PRISM="1", RITMO_NO_UPDATE_CHECK="1", RITMO_NO_STARTUP_SCRIPTS="1",
                 RITMO_NO_DIALOGS="1", RITMO_LAYOUT_PROFILE="toolanim_test", RITMO_AUTOSAVE="0").items():
    os.environ.setdefault(k, v)

from PySide6 import QtWidgets  # noqa: E402

OPTIONS = {"uvWrite": True, "worldSpace": True, "writeVisibility": True, "writeFaceSets": True, "writeUVSets": True}


def reference(shot, path, roots):
    """AbcExport by Maya on the shot as it is (no toolanim), same options."""
    import tempfile
    from ritmo import mayashot
    spec = {"build": None, "shot": shot, "file": path, "options": OPTIONS, "roots": roots}
    p = os.path.join(tempfile.mkdtemp(), "ref.json")
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(spec, fh)
    return mayashot._run(mayashot.find_mayapy(), ["--abc-export", p], 3600)


def main():
    shot, out = sys.argv[1], sys.argv[2]
    part = sys.argv[3] if len(sys.argv) > 3 else ""
    os.makedirs(out, exist_ok=True)
    app = QtWidgets.QApplication(sys.argv)
    from ritmo.ui import main_window as mw, alembic_export as ae
    import abc_compare
    w = mw.MainWindow()
    w.import_maya_shot(shot)
    inst_i = next(i for i, r in enumerate(w.scene.rigs) if part.lower() in r.namespace.lower() and r.rig.meshes)
    inst = w.scene.rigs[inst_i]
    mi = max(range(len(inst.rig.meshes)), key=lambda m: inst.rig.meshes[m].get("n") or 0)
    ctrl = inst.rig.controls[0].name
    w.selection = [(inst_i, ctrl)]
    w.geo_selection = [(inst_i, mi)]
    roots = ae.selection_roots(w)
    print("selection:", roots, flush=True)
    ok = True
    for name, r in (("all", None), ("selection", roots)):
        t = time.time()
        a = ae.run_export(w, os.path.join(out, "toolanim_%s.abc" % name), OPTIONS, r)
        print("toolanim %s (%.0fs): %s" % (name, time.time() - t, a["job"]), flush=True)
        t = time.time()
        b = reference(shot, os.path.join(out, "maya_%s.abc" % name), r)
        print("maya     %s (%.0fs): %s" % (name, time.time() - t, b["job"]), flush=True)
        same_job = a["job"].replace("toolanim_", "X_") == b["job"].replace("maya_", "X_")
        print("same AbcExport job:", same_job)
        ok &= same_job and abc_compare.compare(a["file"], b["file"])
    print("ALL OK" if ok else "FAILED")
    w.close()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
