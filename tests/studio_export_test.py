"""python tests/studio_export_test.py <shot.ma> <exporter folder> <module> <out dir> [--sculpt [namespace part]]

Opens a Maya shot in toolanim like File > Open, then exports its Alembics with the studio's exporter through
batch Maya (ritmo.mayashot.studio_export), into <out dir> (never the shot's publish folders, no notifications).
--sculpt: first adds a sculpt correction (one key: it holds on every frame) on the largest mesh of the character
whose namespace contains [namespace part] (default: the first one),
so the export must carry it. Prints the result as JSON (RESULT ...).
"""
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
for k, v in dict(RITMO_DEFAULT_THEME="1", RITMO_NO_PRISM="1", RITMO_NO_UPDATE_CHECK="1", RITMO_NO_STARTUP_SCRIPTS="1",
                 RITMO_NO_DIALOGS="1", RITMO_LAYOUT_PROFILE="toolanim_test", RITMO_AUTOSAVE="0").items():
    os.environ.setdefault(k, v)

import numpy as np  # noqa: E402
from PySide6 import QtWidgets  # noqa: E402


def main():
    shot, tool_dir, module, out = sys.argv[1:5]
    sculpt = "--sculpt" in sys.argv
    app = QtWidgets.QApplication(sys.argv)
    from ritmo.ui import main_window as mw
    from ritmo import mayashot
    w = mw.MainWindow()
    t = time.time()
    w.import_maya_shot(shot)
    print("opened in toolanim: %d rigs (%.0fs)" % (len(w.scene.rigs), time.time() - t), flush=True)
    sc = w.scene
    info = {}
    if sculpt:
        i = sys.argv.index("--sculpt")
        part = sys.argv[i + 1] if len(sys.argv) > i + 1 and not sys.argv[i + 1].startswith("--") else ""
        inst = next(r for r in sc.rigs if r.rig.meshes and not getattr(r.rig, "is_model_rig", False)
                    and part.lower() in r.namespace.lower())
        mi = int(np.argmax([m.get("n") or 0 for m in inst.rig.meshes]))
        nv = int(inst.rig.meshes[mi]["n"])
        d = np.zeros((nv, 3))
        idx = np.arange(0, nv, 7)[:400]
        d[idx, 2] = 0.5                                   # half a unit along the surface normal
        f0 = int(sc.start + (sc.end - sc.start) // 2)
        inst.sculpt = {mi: {f0: d}}
        inst.sculpt_on, inst.sculpt_weight = True, 1.0
        info.update(namespace=inst.namespace, mesh=inst.rig.meshes[mi].get("name"), frame=f0, vertices=len(idx))
        print("sculpt on %s:%s, %d vertices, frame %d" % (inst.namespace, info["mesh"], len(idx), f0), flush=True)
    t = time.time()
    res = mayashot.studio_export(sc, tool_dir, module, sets=(), slack=False, export_root=out,
                                 comment="toolanim test")
    print("exported (%.0fs)" % (time.time() - t), flush=True)
    res["test"] = info
    print("RESULT " + json.dumps(res), flush=True)
    w.close()


if __name__ == "__main__":
    main()
