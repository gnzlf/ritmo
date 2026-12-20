"""Animation layers and pose library panels."""
import os

from PySide6 import QtCore, QtGui, QtWidgets

from .dragfield import DragSpin
from ..core import tools


class LayerPanel(QtWidgets.QWidget):
    """Additive animation layers: Base + layers with weight / mute / solo. The active layer receives keys."""

    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.table = QtWidgets.QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Layer", "Weight", "M", "S"])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        for c in (1, 2, 3):
            self.table.horizontalHeader().setSectionResizeMode(c, QtWidgets.QHeaderView.ResizeToContents)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.table.itemSelectionChanged.connect(self._activate)
        self.table.itemChanged.connect(self._renamed)
        lay.addWidget(self.table, 1)
        row = QtWidgets.QHBoxLayout()
        for txt, tip, fn in (("+", "New additive layer", self.add),
                             ("−", "Delete layer", self.delete),
                             ("▲", "Move up", lambda: self.move(1)),
                             ("▼", "Move down", lambda: self.move(-1)),
                             ("Merge", "Flatten the active layer into Base (keys at union of key times)",
                              lambda: self.merge("union")),
                             ("Bake", "Flatten the active layer into Base with a key on every frame",
                              lambda: self.merge("bake"))):
            b = QtWidgets.QPushButton(txt)
            b.setToolTip(tip)
            b.setFocusPolicy(QtCore.Qt.NoFocus)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        self._building = False
        self.rebuild()

    def rebuild(self):
        s = self.app.scene
        self._building = True
        self.table.setRowCount(len(s.layers) + 1)
        rows = [{"name": "Base", "weight": 1.0}] + list(s.layers)
        # top of the list = top of the stack
        for r, li in enumerate(reversed(range(len(rows)))):
            m = rows[li]
            it = QtWidgets.QTableWidgetItem(m["name"])
            it.setData(QtCore.Qt.UserRole, li)
            if li == 0:
                it.setFlags(it.flags() & ~QtCore.Qt.ItemIsEditable)
            self.table.setItem(r, 0, it)
            if li == 0:
                for c in (1, 2, 3):
                    self.table.setCellWidget(r, c, None)
                    self.table.setItem(r, c, QtWidgets.QTableWidgetItem(""))
                continue
            w = DragSpin()
            w.setRange(0.0, 1.0); w.setSingleStep(0.05); w.setValue(m.get("weight", 1.0))
            w.valueChanged.connect(lambda v, li=li: self._set(li, "weight", v))
            self.table.setCellWidget(r, 1, w)
            for c, key in ((2, "mute"), (3, "solo")):
                cb = QtWidgets.QCheckBox()
                cb.setChecked(bool(m.get(key)))
                cb.toggled.connect(lambda v, li=li, key=key: self._set(li, key, v))
                self.table.setCellWidget(r, c, cb)
        self.table.selectRow(len(rows) - 1 - s.active_layer)
        self._building = False

    def _row_layer(self):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return 0
        return self.table.item(rows[0].row(), 0).data(QtCore.Qt.UserRole)

    def _activate(self):
        if self._building:
            return
        li = self._row_layer()
        self.app.scene.set_active_layer(li)
        self.app.status.showMessage("Active layer: %s" % ("Base" if li == 0 else self.app.scene.layers[li - 1]["name"]), 2000)
        self.app.refresh_panels()

    def _renamed(self, item):
        if self._building or item.column() != 0:
            return
        li = item.data(QtCore.Qt.UserRole)
        if li and li > 0:
            self.app.scene.layers[li - 1]["name"] = item.text()

    def _set(self, li, key, v):
        if self._building:
            return
        self.app.scene.layers[li - 1][key] = v
        self.app.scene.invalidate()
        self.app.pose_changed(False)

    def add(self):
        self.app.scene.add_layer()
        self.rebuild(); self.app.refresh_panels()

    def delete(self):
        li = self.app.scene.active_layer
        if li > 0:
            self.app.scene.delete_layer(li)
            self.rebuild(); self.app.refresh_panels()

    def move(self, d):
        li = self.app.scene.active_layer
        self.app.scene.move_layer(li, d)
        self.rebuild(); self.app.refresh_panels()

    def merge(self, mode):
        li = self.app.scene.active_layer
        if li > 0:
            self.app.scene.merge_layer(li, mode)
            self.rebuild(); self.app.refresh_panels()


class PoseLibrary(QtWidgets.QWidget):
    """Pose library: save the selected controls' pose with a viewport thumbnail, apply / blend / mirror."""

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.folder = tools.library_root()
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        top = QtWidgets.QHBoxLayout()
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText("Search poses…")
        self.search.textChanged.connect(self.refresh)
        top.addWidget(self.search, 1)
        b = QtWidgets.QPushButton("📁"); b.setToolTip("Library folder"); b.clicked.connect(self.pick_folder)
        b.setFixedWidth(30); top.addWidget(b)
        lay.addLayout(top)
        self.list = QtWidgets.QListWidget()
        self.list.setViewMode(QtWidgets.QListView.IconMode)
        self.list.setIconSize(QtCore.QSize(96, 96))
        self.list.setResizeMode(QtWidgets.QListView.Adjust)
        self.list.setMovement(QtWidgets.QListView.Static)
        self.list.setSpacing(4)
        self.list.itemDoubleClicked.connect(lambda it: self.apply(1.0))
        self.list.setToolTip("Double-click: apply · middle-drag right over a pose: blend towards it (release applies)")
        self.list.viewport().installEventFilter(self)
        self._mdrag = None
        lay.addWidget(self.list, 1)
        row = QtWidgets.QHBoxLayout()
        self.mirror = QtWidgets.QCheckBox("Mirror")
        self.sel_only = QtWidgets.QCheckBox("Selected only")
        self.sel_only.setToolTip("Apply only to the selected controls")
        row.addWidget(self.mirror); row.addWidget(self.sel_only)
        lay.addLayout(row)
        self.blend = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.blend.setRange(0, 100); self.blend.setValue(100)
        self.blend.setToolTip("Blend amount (drag to preview, release to apply)")
        self.blend.sliderMoved.connect(lambda v: self.apply(v / 100.0, preview=True))
        self.blend.sliderReleased.connect(lambda: self.apply(self.blend.value() / 100.0))
        lay.addWidget(self.blend)
        row = QtWidgets.QHBoxLayout()
        for txt, fn in (("Save pose", self.save), ("Apply", lambda: self.apply(self.blend.value() / 100.0)),
                        ("Delete", self.delete)):
            b = QtWidgets.QPushButton(txt); b.clicked.connect(fn); b.setFocusPolicy(QtCore.Qt.NoFocus)
            row.addWidget(b)
        lay.addLayout(row)
        self._preview_base = None
        self.refresh()

    def pick_folder(self):
        d = QtWidgets.QFileDialog.getExistingDirectory(self, "Pose library folder", self.folder)
        if d:
            self.folder = d
            self.refresh()

    def refresh(self):
        self.list.clear()
        q = self.search.text().lower().strip() if hasattr(self, "search") else ""
        for p in tools.list_poses(self.folder):
            if q and q not in p["name"].lower():
                continue
            it = QtWidgets.QListWidgetItem(p["name"])
            it.setData(QtCore.Qt.UserRole, p["path"])
            it.setToolTip("%s\n%d channels, rig %s" % (p["name"], p["n"], p["rig"]))
            if p["image"]:
                it.setIcon(QtGui.QIcon(p["image"]))
            self.list.addItem(it)

    def _target_rig(self):
        sel = self.app.selection
        if sel:
            return sel[0][0]
        return 0 if self.app.scene.rigs else None

    def save(self):
        ri = self._target_rig()
        if ri is None:
            return
        ctrls = [n for r, n in self.app.selection if r == ri] or [n.name for n in self.app.scene.rigs[ri].rig.controls]
        name, ok = QtWidgets.QInputDialog.getText(self, "Save pose", "Pose name:")
        if not ok or not name:
            return
        img = self.app.viewport.grabFramebuffer().scaled(160, 160, QtCore.Qt.KeepAspectRatioByExpanding,
                                                         QtCore.Qt.SmoothTransformation)
        tools.save_pose(self.app.scene, ri, ctrls, name, self.folder, img)
        self.refresh()
        self.app.status.showMessage("Pose '%s' saved (%d controls)" % (name, len(ctrls)), 3000)

    def eventFilter(self, obj, e):
        """Rumba: middle-drag over a pose blends the selection towards it (0..100% over 200 px)."""
        t = e.type()
        if t == QtCore.QEvent.MouseButtonPress and e.button() == QtCore.Qt.MiddleButton:
            it = self.list.itemAt(e.position().toPoint())
            if it is not None:
                self.list.setCurrentItem(it)
                self._mdrag = e.position().x()
                self._preview_base = None
                return True
        elif t == QtCore.QEvent.MouseMove and self._mdrag is not None:
            amt = max(0.0, min(1.0, (e.position().x() - self._mdrag) / 200.0))
            self.blend.setValue(int(round(amt * 100)))
            self.apply(amt, preview=True)
            self.app.status.showMessage("Blend to pose: %d%%" % round(amt * 100), 1000)
            return True
        elif t == QtCore.QEvent.MouseButtonRelease and e.button() == QtCore.Qt.MiddleButton and self._mdrag is not None:
            amt = max(0.0, min(1.0, (e.position().x() - self._mdrag) / 200.0))
            self._mdrag = None
            self.apply(amt)
            return True
        return super().eventFilter(obj, e)

    def apply(self, amount, preview=False):
        it = self.list.currentItem()
        ri = self._target_rig()
        if it is None or ri is None:
            return
        s = self.app.scene
        only = {n for r, n in self.app.selection if r == ri} if self.sel_only.isChecked() else None
        if preview:
            # blend from the pose captured when the drag started
            if self._preview_base is None:
                self._preview_base = {cid: s.current_value(ri, cid) for cid in s.rigs[ri].rig.channels}
            for cid, v in self._preview_base.items():
                s.pending[(ri, cid)] = v
            vals = tools.pose_values(s, ri, it.data(QtCore.Qt.UserRole), amount, self.mirror.isChecked(), only)
            for cid, v in vals.items():
                s.pending[(ri, cid)] = v
            self.app.pose_changed(False)
            return
        if self._preview_base is not None:
            for cid, v in self._preview_base.items():
                s.pending[(ri, cid)] = v
            self._preview_base = None
        s.checkpoint()
        vals = tools.pose_values(s, ri, it.data(QtCore.Qt.UserRole), amount, self.mirror.isChecked(), only)
        for cid, v in vals.items():
            s.set_value(ri, cid, v, autokey=self.app.autokey)
        self.app.pose_changed(True)

    def delete(self):
        it = self.list.currentItem()
        if it is None:
            return
        p = it.data(QtCore.Qt.UserRole)
        if QtWidgets.QMessageBox.question(self, "Delete pose", "Delete '%s'?" % it.text()) != QtWidgets.QMessageBox.Yes:
            return
        for f in (p, p.replace(".rpose.json", ".png")):
            if os.path.exists(f):
                os.remove(f)
        self.refresh()
