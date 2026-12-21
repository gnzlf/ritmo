"""File > Export Alembic (Studio Exporter)…: the shot's Alembics written by the studio's own Maya exporter.

toolanim rebuilds the Maya shot with its animation (sculpt layer included) in batch Maya and runs the exporter
there as its EXPORT button does, so the Alembics have exactly the exporter's options and attributes and land in
the shot's publish folders as a new version. Nothing of the exporter is part of toolanim: the user points to it
once (it stays where the studio keeps it, so its updates are used).
"""
import os
import threading
import time

from PySide6 import QtCore, QtWidgets

KEY_FILE, KEY_SLACK = "pipeline/exporter", "pipeline/exporterNotify"


def _settings():
    return QtCore.QSettings("toolanim", "toolanim")


def exporter_file():
    """The exporter's .py: RITMO_STUDIO_EXPORTER, else the one chosen before."""
    p = os.environ.get("RITMO_STUDIO_EXPORTER") or _settings().value(KEY_FILE, "") or ""
    return p if p and os.path.isfile(p) else ""


def run_export(app, exporter_py, sets=(), notify=True, export_root=None, progress=None):
    """Export in a thread while the window keeps repainting. Returns the result dict (raises on failure)."""
    from .. import mayashot
    tool_dir, module = os.path.dirname(exporter_py), os.path.splitext(os.path.basename(exporter_py))[0]
    box = {}

    def work():
        try:
            box["res"] = mayashot.studio_export(app.scene, tool_dir, module, sets=sets, slack=notify,
                                                export_root=export_root, comment="Exported from toolanim")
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


class StudioExportDialog(QtWidgets.QDialog):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.setWindowTitle("Export Alembic (Studio Exporter)")
        self.setMinimumWidth(620)
        lay = QtWidgets.QVBoxLayout(self)
        shot = (app.scene.maya_reference or {}).get("scene") or ""
        info = QtWidgets.QLabel(
            "Shot: <b>%s</b><br>Maya rebuilds the shot with this scene's animation and runs the exporter, as its "
            "EXPORT button does. Each export set gets a new version in the shot's Export folder." %
            (os.path.basename(shot) or "—"))
        info.setWordWrap(True)
        lay.addWidget(info)
        form = QtWidgets.QFormLayout()
        row = QtWidgets.QHBoxLayout()
        self.file = QtWidgets.QLineEdit(exporter_file())
        self.file.setPlaceholderText("the exporter's .py file")
        browse = QtWidgets.QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        row.addWidget(self.file, 1); row.addWidget(browse)
        form.addRow("Exporter", row)
        self.all_sets = QtWidgets.QRadioButton("Every export set of the shot")
        self.some = QtWidgets.QRadioButton("Only these sets:")
        self.names = QtWidgets.QLineEdit()
        self.names.setPlaceholderText("set names, separated by commas")
        self.all_sets.setChecked(True)
        self.names.setEnabled(False)
        self.some.toggled.connect(self.names.setEnabled)
        sets = QtWidgets.QVBoxLayout()
        sets.addWidget(self.all_sets)
        r2 = QtWidgets.QHBoxLayout(); r2.addWidget(self.some); r2.addWidget(self.names, 1)
        sets.addLayout(r2)
        form.addRow("Export sets", sets)
        self.notify = QtWidgets.QCheckBox("Send the exporter's notifications (as its Slack option does)")
        self.notify.setChecked(str(_settings().value(KEY_SLACK, "true")).lower() == "true")
        form.addRow("", self.notify)
        lay.addLayout(form)
        bb = QtWidgets.QDialogButtonBox()
        self.go = bb.addButton("Export", QtWidgets.QDialogButtonBox.AcceptRole)
        self.go.setAutoDefault(False)
        bb.addButton(QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(self._export)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _browse(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "The exporter's Python file", self.file.text(), "Python (*.py)")
        if p:
            self.file.setText(p)

    def _export(self):
        py = self.file.text().strip()
        if not os.path.isfile(py):
            QtWidgets.QMessageBox.warning(self, self.windowTitle(), "Choose the exporter's .py file.")
            return
        s = _settings()
        s.setValue(KEY_FILE, py)
        s.setValue(KEY_SLACK, "true" if self.notify.isChecked() else "false")
        sets = [] if self.all_sets.isChecked() else [n.strip() for n in self.names.text().split(",") if n.strip()]
        if self.some.isChecked() and not sets:
            QtWidgets.QMessageBox.warning(self, self.windowTitle(), "Write the names of the export sets.")
            return
        self.accept()
        export_with_progress(self.app, py, sets, self.notify.isChecked())


def export_with_progress(app, py, sets, notify):
    dlg = QtWidgets.QProgressDialog("Exporting Alembics in Maya…", None, 0, 0, app)
    dlg.setWindowTitle("Export Alembic (Studio Exporter)"); dlg.setMinimumWidth(520)
    dlg.setWindowModality(QtCore.Qt.WindowModal); dlg.show()
    try:
        res = run_export(app, py, sets, notify,
                         progress=lambda t: dlg.setLabelText("Maya is rebuilding the shot and exporting… (%ds)" % t))
    except Exception as e:
        dlg.close()
        QtWidgets.QMessageBox.warning(app, "Export Alembic", "The export did not run:\n%s" % e)
        return None
    dlg.close()
    show_result(app, res)
    return res


def result_text(res):
    ok = [r for r in res.get("sets", []) if r.get("ok")]
    bad = [r for r in res.get("sets", []) if not r.get("ok")]
    lines = ["%s  v%04d\n    %s" % (r["set"], r["version"], r["path"]) for r in ok]
    lines += ["%s  FAILED: %s" % (r["set"], (r.get("error") or "").splitlines()[0]) for r in bad]
    warn = (res.get("build") or {}).get("warnings") or []
    if warn:
        lines += ["", "Rebuilding the shot in Maya:"] + ["  " + w for w in warn]
    return ("%d exported, %d failed (frames %g-%g)\n\n" % (len(ok), len(bad), *res.get("frames", (0, 0)))) + "\n".join(lines)


def show_result(app, res):
    bad = any(not r.get("ok") for r in res.get("sets", []))
    m = QtWidgets.QMessageBox(app)
    m.setIcon(QtWidgets.QMessageBox.Warning if bad else QtWidgets.QMessageBox.Information)
    m.setWindowTitle("Export Alembic (Studio Exporter)")
    m.setText("Some export sets failed." if bad else "The Alembics were exported.")
    txt = result_text(res)
    m.setInformativeText(txt[:1500])
    m.setDetailedText(txt)
    m.exec()


def open_dialog(app):
    if not (app.scene.maya_reference or {}).get("scene"):
        if os.environ.get("RITMO_NO_DIALOGS"):
            return None
        QtWidgets.QMessageBox.information(app, "Export Alembic (Studio Exporter)",
                                          "Open the Maya shot first (File > Open): the exporter works on the shot.")
        return None
    d = StudioExportDialog(app)
    d.show()
    return d
