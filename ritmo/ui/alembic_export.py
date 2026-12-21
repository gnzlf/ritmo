"""Cache > Alembic Cache > Export All / Export Selection to Alembic (Maya's own export).

The options window has the sections and factory settings of Maya's "Alembic Export Options"; batch Maya rebuilds the
scene and runs AbcExport with the same job Maya's dialog builds (maya_plugin/ritmo_pipeline.py), so the file is the
one Maya writes. The options are kept between sessions, like Maya's option variables.
"""
import json
import os
import threading
import time

from PySide6 import QtCore, QtWidgets

KEY = "alembic/exportOptions"
# Maya's factory settings (performAlembicExport.mel); the same table as ritmo_pipeline.DEFAULTS
DEFAULTS = {
    "range": 2, "start": 1.0, "end": 24.0, "step": 1.0,
    "frameRelativeSample": False, "lowSample": -0.2, "highSample": 0.2,
    "preRoll": False, "preRollStart": 0.0, "preRollStep": 1.0,
    "attr": "", "attrPrefix": "",
    "verbose": False, "noNormals": False, "renderableOnly": False, "stripNamespaces": False,
    "uvWrite": False, "writeColorSets": False, "writeFaceSets": False, "wholeFrameGeo": False,
    "worldSpace": False, "writeVisibility": False, "eulerFilter": False, "writeCreases": False,
    "writeUVSets": False, "dataFormat": "ogawa",
}
CHECKS = [("verbose", "Verbose"), ("noNormals", "No normals"), ("renderableOnly", "Renderable only"),
          ("stripNamespaces", "Strip namespaces"), ("uvWrite", "UV write"), ("writeColorSets", "Write color sets"),
          ("writeFaceSets", "Write face sets"), ("wholeFrameGeo", "Whole frame geo"), ("worldSpace", "World space"),
          ("writeVisibility", "Write visibility"), ("eulerFilter", "Filter Euler rotations"),
          ("writeCreases", "Write creases"), ("writeUVSets", "Write UV sets")]


def load_options():
    try:
        saved = json.loads(QtCore.QSettings("toolanim", "toolanim").value(KEY, "") or "{}")
    except ValueError:
        saved = {}
    return dict(DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS})


def save_options(o):
    QtCore.QSettings("toolanim", "toolanim").setValue(KEY, json.dumps(o))


def selection_roots(app):
    """toolanim's selection as Export Selection roots: controls and meshes, [[namespace, name, kind]]."""
    sc = app.scene
    roots = []
    for x in app.selection:
        if len(x) == 2 and isinstance(x[0], int) and x[0] < len(sc.rigs):
            roots.append([sc.rigs[x[0]].namespace, x[1], "control"])
    for ri, mi in getattr(app, "geo_selection", None) or []:
        if ri < len(sc.rigs) and mi < len(sc.rigs[ri].rig.meshes):
            roots.append([sc.rigs[ri].namespace, sc.rigs[ri].rig.meshes[mi].get("name"), "mesh"])
    return roots


class OptionsDialog(QtWidgets.QDialog):
    """Alembic Export Options (Maya's sections). Export asks for the file, like Maya."""
    def __init__(self, app, selection):
        super().__init__(app)
        self.app, self.selection = app, selection
        self.setWindowTitle("Alembic Export Options" + (" (Selection)" if selection else " (All)"))
        self.setMinimumWidth(480)
        o = load_options()
        lay = QtWidgets.QVBoxLayout(self)
        g = QtWidgets.QGroupBox("General Options")
        f = QtWidgets.QFormLayout(g)
        self.rng = QtWidgets.QComboBox()
        self.rng.addItems(["Render settings", "Time slider", "Start/End"])
        self.rng.setCurrentIndex(int(o["range"]) - 1)
        f.addRow("Cache time range", self.rng)
        self.start, self.end = QtWidgets.QDoubleSpinBox(), QtWidgets.QDoubleSpinBox()
        for w, v in ((self.start, o["start"]), (self.end, o["end"])):
            w.setRange(-1e6, 1e6); w.setDecimals(3); w.setValue(float(v))
        se = QtWidgets.QHBoxLayout(); se.addWidget(self.start); se.addWidget(self.end)
        f.addRow("Start/End", se)
        self.rng.currentIndexChanged.connect(lambda i: (self.start.setEnabled(i == 2), self.end.setEnabled(i == 2)))
        self.start.setEnabled(o["range"] == 3); self.end.setEnabled(o["range"] == 3)
        self.step = QtWidgets.QDoubleSpinBox(); self.step.setRange(0.001, 1000); self.step.setDecimals(3)
        self.step.setValue(float(o["step"]))
        f.addRow("Evaluate every", self.step)
        self.frs = QtWidgets.QCheckBox("Frame relative sample")
        self.frs.setChecked(bool(o["frameRelativeSample"]))
        self.low, self.high = QtWidgets.QDoubleSpinBox(), QtWidgets.QDoubleSpinBox()
        for w, v in ((self.low, o["lowSample"]), (self.high, o["highSample"])):
            w.setRange(-1, 1); w.setDecimals(3); w.setSingleStep(0.05); w.setValue(float(v))
        fr = QtWidgets.QHBoxLayout(); fr.addWidget(self.frs); fr.addWidget(self.low); fr.addWidget(self.high)
        f.addRow("", fr)
        self.pre = QtWidgets.QCheckBox("Pre roll")
        self.pre.setChecked(bool(o["preRoll"]))
        self.pre_start, self.pre_step = QtWidgets.QDoubleSpinBox(), QtWidgets.QDoubleSpinBox()
        self.pre_start.setRange(-1e6, 1e6); self.pre_start.setValue(float(o["preRollStart"]))
        self.pre_step.setRange(0.001, 1000); self.pre_step.setValue(float(o["preRollStep"]))
        pr = QtWidgets.QHBoxLayout(); pr.addWidget(self.pre); pr.addWidget(QtWidgets.QLabel("start"))
        pr.addWidget(self.pre_start); pr.addWidget(QtWidgets.QLabel("step")); pr.addWidget(self.pre_step)
        f.addRow("", pr)
        self.attr = QtWidgets.QLineEdit(o["attr"]); self.attr.setPlaceholderText("attribute names, separated by spaces")
        self.prefix = QtWidgets.QLineEdit(o["attrPrefix"]); self.prefix.setPlaceholderText("prefixes, separated by spaces")
        f.addRow("Attribute", self.attr)
        f.addRow("Attribute prefix", self.prefix)
        lay.addWidget(g)
        a = QtWidgets.QGroupBox("Advanced Options")
        grid = QtWidgets.QGridLayout(a)
        self.checks = {}
        for i, (k, label) in enumerate(CHECKS):
            c = QtWidgets.QCheckBox(label); c.setChecked(bool(o[k]))
            self.checks[k] = c
            grid.addWidget(c, i // 2, i % 2)
        self.fmt = QtWidgets.QComboBox(); self.fmt.addItems(["Ogawa", "HDF5"])
        self.fmt.setCurrentIndex(1 if o["dataFormat"] == "hdf" else 0)
        df = QtWidgets.QHBoxLayout(); df.addWidget(QtWidgets.QLabel("Data format")); df.addWidget(self.fmt); df.addStretch(1)
        grid.addLayout(df, (len(CHECKS) + 1) // 2, 0, 1, 2)
        lay.addWidget(a)
        bb = QtWidgets.QDialogButtonBox()
        exp = bb.addButton("Export", QtWidgets.QDialogButtonBox.AcceptRole)
        save = bb.addButton("Apply", QtWidgets.QDialogButtonBox.ApplyRole)
        reset = bb.addButton("Reset Settings", QtWidgets.QDialogButtonBox.ResetRole)
        bb.addButton("Close", QtWidgets.QDialogButtonBox.RejectRole)
        for b in (exp, save, reset):
            b.setAutoDefault(False)
        exp.clicked.connect(self._export)
        save.clicked.connect(lambda: save_options(self.options()))
        reset.clicked.connect(self._reset)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def options(self):
        o = {"range": self.rng.currentIndex() + 1, "start": self.start.value(), "end": self.end.value(),
             "step": self.step.value(), "frameRelativeSample": self.frs.isChecked(), "lowSample": self.low.value(),
             "highSample": self.high.value(), "preRoll": self.pre.isChecked(), "preRollStart": self.pre_start.value(),
             "preRollStep": self.pre_step.value(), "attr": self.attr.text().strip(),
             "attrPrefix": self.prefix.text().strip(), "dataFormat": "hdf" if self.fmt.currentIndex() == 1 else "ogawa"}
        o.update({k: c.isChecked() for k, c in self.checks.items()})
        return o

    def _reset(self):
        save_options(dict(DEFAULTS))
        app, sel = self.app, self.selection
        self.close()
        open_options(app, sel)

    def _export(self):
        o = self.options()
        save_options(o)
        roots = selection_roots(self.app) if self.selection else None
        if self.selection and not roots:
            QtWidgets.QMessageBox.warning(self, self.windowTitle(), "Select the controls or meshes to export.")
            return
        sc = self.app.scene
        base = os.path.dirname(sc.path or (sc.maya_reference or {}).get("scene") or "") or os.path.expanduser("~")
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export Alembic", os.path.join(base, "cache.abc"),
                                                        "Alembic (*.abc)")
        if not path:
            return
        if not path.lower().endswith(".abc"):
            path += ".abc"
        self.accept()
        export_with_progress(self.app, path, o, roots)


def run_export(app, path, options, roots=None, progress=None):
    """Run the export in a thread while the window repaints; returns the result dict (raises on failure)."""
    from .. import mayashot
    box = {}

    def work():
        try:
            box["res"] = mayashot.alembic_export(app.scene, path, options, roots)
        except Exception as e:
            box["err"] = e
    th = threading.Thread(target=work, daemon=True)
    th.start()
    t0 = time.time()
    while th.is_alive():
        if progress:
            progress(time.time() - t0)
        QtWidgets.QApplication.processEvents()
        th.join(0.1)
    if "err" in box:
        raise box["err"]
    return box["res"]


def export_with_progress(app, path, options, roots):
    dlg = QtWidgets.QProgressDialog("Exporting Alembic in Maya…", None, 0, 0, app)
    dlg.setWindowTitle("Export Alembic"); dlg.setMinimumWidth(520)
    dlg.setWindowModality(QtCore.Qt.WindowModal); dlg.show()
    try:
        res = run_export(app, path, options, roots,
                         progress=lambda t: dlg.setLabelText("Maya is rebuilding the scene and exporting… (%ds)" % t))
    except Exception as e:
        dlg.close()
        QtWidgets.QMessageBox.warning(app, "Export Alembic", "The export did not run:\n%s" % e)
        return None
    dlg.close()
    msg = "Exported frames %g-%g:\n%s" % (res["frames"][0], res["frames"][1], res["file"])
    if res.get("missing"):
        msg += "\n\nNot found in Maya: %s" % ", ".join(res["missing"][:10])
    m = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Information, "Export Alembic", msg, parent=app)
    m.setDetailedText("AbcExport -j \"%s\"" % res["job"] + ("\n\n" + "\n".join(res.get("warnings") or [])))
    m.exec()
    return res


def open_options(app, selection):
    d = OptionsDialog(app, selection)
    d.show()
    return d
