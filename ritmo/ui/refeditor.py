"""Reference Editor (Maya: File > Reference Editor): the Maya shot, rigs and sets this scene references.
Unload a character to make the scene lighter (it is not evaluated, its animation is kept), reload it when its
Maya file changed, or replace it by another file / version. The scene file stores only the references and the
edits made in toolanim."""
import os
import subprocess

from PySide6 import QtCore, QtGui, QtWidgets


class ReferenceEditor(QtWidgets.QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setHeaderLabels(["Reference", "Loaded", "File"])
        self.tree.setRootIsDecorated(True)
        self.tree.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.tree.header().setStretchLastSection(True)
        self.tree.itemChanged.connect(self._changed)
        lay.addWidget(self.tree, 1)
        row = QtWidgets.QHBoxLayout()
        for txt, tip, fn in (("Load", "Load the selected references", lambda: self._set_loaded(True)),
                             ("Unload", "Unload: hidden and not evaluated, animation kept", lambda: self._set_loaded(False)),
                             ("Reload", "Read the selected rigs again from their Maya files", self.reload),
                             ("Replace…", "Use another Maya file (e.g. a new version) for the selected rig", self.replace),
                             ("Folder", "Open the folder of the referenced file", self.reveal)):
            b = QtWidgets.QPushButton(txt); b.setToolTip(tip); b.clicked.connect(fn); row.addWidget(b)
        lay.addLayout(row)
        self.info = QtWidgets.QLabel(""); self.info.setWordWrap(True); self.info.setStyleSheet("color: #9a9a9a;")
        lay.addWidget(self.info)
        self.rebuild()

    def rebuild(self):
        s = self.app.scene
        self.tree.blockSignals(True)
        self.tree.clear()
        ref = getattr(s, "maya_reference", None)
        top = QtWidgets.QTreeWidgetItem(["Maya shot", "", (ref or {}).get("scene", "(no Maya shot referenced)")])
        top.setData(0, QtCore.Qt.UserRole, ("shot", None))
        self.tree.addTopLevelItem(top)
        rigs = QtWidgets.QTreeWidgetItem(["Characters / props (rigs)", "", ""])
        self.tree.addTopLevelItem(rigs)
        for ri, inst in enumerate(s.rigs):
            it = QtWidgets.QTreeWidgetItem([inst.namespace, "", inst.source or getattr(inst, "path", "")])
            it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
            it.setCheckState(1, QtCore.Qt.Checked if inst.loaded else QtCore.Qt.Unchecked)
            it.setData(0, QtCore.Qt.UserRole, ("rig", ri))
            if inst.source and not os.path.exists(inst.source):
                it.setForeground(2, QtGui.QColor(230, 90, 90))
            rigs.addChild(it)
        sets = QtWidgets.QTreeWidgetItem(["Sets / props", "", ""])
        self.tree.addTopLevelItem(sets)
        for si, st in enumerate(s.sets):
            it = QtWidgets.QTreeWidgetItem([st.get("name", "set"), "", st.get("source") or st.get("path", "")])
            it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
            it.setCheckState(1, QtCore.Qt.Checked if st.get("visible", True) else QtCore.Qt.Unchecked)
            it.setData(0, QtCore.Qt.UserRole, ("set", si))
            sets.addChild(it)
        self.tree.expandAll()
        for c in range(3):
            self.tree.resizeColumnToContents(c)
        self.tree.blockSignals(False)
        n_un = sum(1 for r in s.rigs if not r.loaded)
        self.info.setText("%d rigs (%d unloaded), %d sets. The scene file keeps only the references and your edits."
                          % (len(s.rigs), n_un, len(s.sets)))

    def _selected(self, kind=None):
        out = []
        for it in self.tree.selectedItems():
            d = it.data(0, QtCore.Qt.UserRole)
            if d and (kind is None or d[0] == kind):
                out.append(d)
        return out

    def _changed(self, it, col):
        d = it.data(0, QtCore.Qt.UserRole)
        if col != 1 or not d:
            return
        on = it.checkState(1) == QtCore.Qt.Checked
        if d[0] == "rig":
            self.app.scene.set_rig_loaded(d[1], on)
        elif d[0] == "set":
            self.app.scene.sets[d[1]]["visible"] = on
        self._after()

    def _set_loaded(self, on):
        for kind, i in self._selected():
            if kind == "rig":
                self.app.scene.set_rig_loaded(i, on)
            elif kind == "set":
                self.app.scene.sets[i]["visible"] = on
        self._after()

    def _after(self):
        self.app.outliner.rebuild()
        self.app.viewport.update()
        self.rebuild()

    def reload(self, replace_with=None):
        sel = self._selected("rig")
        if not sel:
            self.app.status.showMessage("Select rigs in the Reference Editor", 2500)
            return
        from .. import mayashot
        for _k, ri in sel:
            inst = self.app.scene.rigs[ri]
            src = replace_with or inst.source
            path = inst.path
            if src and os.path.exists(src):
                self.app.status.showMessage("Reading %s (only when it changed)…" % os.path.basename(src))
                QtWidgets.QApplication.processEvents()
                try:
                    path, _cached = mayashot.export_rig_cached(src)
                except Exception as e:
                    QtWidgets.QMessageBox.warning(self, "Reload reference", "Could not read %s:\n%s" % (src, e))
                    continue
            self.app.scene.checkpoint()
            self.app.scene.reload_rig(ri, path, src)
        self.app._chan_cache = {}
        self.app.viewport.rebuild()
        self.app._after_load_light()
        self.rebuild()
        self.app.status.showMessage("Reloaded %d reference(s)" % len(sel), 3000)

    def replace(self):
        sel = self._selected("rig")
        if len(sel) != 1:
            self.app.status.showMessage("Select one rig to replace", 2500)
            return
        inst = self.app.scene.rigs[sel[0][1]]
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Replace reference", os.path.dirname(inst.source or ""),
                                                     "Maya rig (*.ma *.mb);;toolanim rig (*.rrig.json)")
        if not p:
            return
        if p.endswith(".rrig.json"):
            self.app.scene.checkpoint()
            self.app.scene.reload_rig(sel[0][1], p, inst.source)
            self.app.viewport.rebuild(); self.app._after_load_light(); self.rebuild()
            return
        self.reload(replace_with=p)

    def reveal(self):
        sel = self._selected()
        if not sel:
            return
        kind, i = sel[0]
        s = self.app.scene
        if kind == "rig":
            p = s.rigs[i].source or s.rigs[i].path
        elif kind == "set":
            p = s.sets[i].get("source") or s.sets[i].get("path")
        else:
            p = (s.maya_reference or {}).get("scene")
        if p and os.path.exists(p):
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(os.path.dirname(p)))
