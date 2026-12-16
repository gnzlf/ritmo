"""Reference Editor (Maya: File > Reference Editor): the rigs and sets this scene references, as Maya lists them.

A flat list with the loaded checkbox, the blue reference icon, the reference node (namespace + "RN"), the
namespace and the file (red when it is missing); File / Edit menus, a toolbar and a right-click menu with Maya's
commands: Create, Load / Unload, Reload, Replace, Duplicate, Remove, Select File Contents, show the folder. The
bottom shows the selected reference's details. Unloading a character makes the scene lighter (it is not
evaluated, its animation is kept). The scene file stores only the references and the edits made in toolanim."""
import os

from PySide6 import QtCore, QtGui, QtWidgets


def _ref_icon(loaded=True):
    """Maya's reference marker: a blue diamond with an R (grey when unloaded)."""
    pm = QtGui.QPixmap(16, 16)
    pm.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    p.setPen(QtCore.Qt.NoPen)
    p.setBrush(QtGui.QColor(70, 140, 230) if loaded else QtGui.QColor(110, 110, 110))
    p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(8, 1), QtCore.QPointF(15, 8), QtCore.QPointF(8, 15), QtCore.QPointF(1, 8)]))
    p.setPen(QtGui.QColor(240, 240, 240))
    f = p.font(); f.setPixelSize(9); f.setBold(True); p.setFont(f)
    p.drawText(QtCore.QRectF(0, 0, 16, 16), QtCore.Qt.AlignCenter, "R")
    p.end()
    return QtGui.QIcon(pm)


COLS = ["", "Reference Node", "Namespace", "Unresolved Name"]


class ReferenceEditor(QtWidgets.QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self._icons = {True: _ref_icon(True), False: _ref_icon(False)}
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(2, 0, 2, 2)
        lay.setSpacing(2)
        # Maya: File / Edit menus
        mb = QtWidgets.QMenuBar(); mb.setNativeMenuBar(False)
        f = mb.addMenu("File")
        self._acts = {}
        for key, txt, fn in (("create", "Create Reference…", self.create_reference), (None, None, None),
                             ("load", "Load Reference", lambda: self._set_loaded(True)),
                             ("unload", "Unload Reference", lambda: self._set_loaded(False)),
                             ("reload", "Reload Reference", self.reload),
                             (None, None, None),
                             ("lock", "Lock Reference", lambda: self.set_locked(True)),
                             ("unlock", "Unlock Reference", lambda: self.set_locked(False)),
                             ("edits", "List Edits…", self.list_edits),
                             (None, None, None),
                             ("replace", "Replace Reference…", self.replace),
                             ("duplicate", "Duplicate Reference", self.duplicate),
                             ("remove", "Remove Reference", self.remove),
                             (None, None, None),
                             ("select", "Select File Contents", self.select_contents),
                             ("folder", "Show in Folder", self.reveal)):
            if key is None:
                f.addSeparator()
            else:
                self._acts[key] = f.addAction(txt, fn)
        e = mb.addMenu("Edit")
        e.addAction("Select All", lambda: self.tree.selectAll())
        e.addAction("Clear Selection", lambda: self.tree.clearSelection())
        e.addSeparator()
        e.addAction("Refresh", self.rebuild)
        lay.addWidget(mb)
        # toolbar (Maya's icon row)
        tb = QtWidgets.QHBoxLayout(); tb.setSpacing(1)
        for txt, tip, fn in (("＋", "Create Reference", self.create_reference),
                             ("⟳", "Reload Reference", self.reload),
                             ("◉", "Load Reference", lambda: self._set_loaded(True)),
                             ("○", "Unload Reference", lambda: self._set_loaded(False)),
                             ("⇄", "Replace Reference", self.replace),
                             ("⧉", "Duplicate Reference", self.duplicate),
                             ("✕", "Remove Reference", self.remove),
                             ("⌕", "Select File Contents", self.select_contents),
                             ("📁", "Show in Folder", self.reveal)):
            b = QtWidgets.QToolButton(); b.setText(txt); b.setToolTip(tip); b.setAutoRaise(True)
            b.setFixedSize(26, 24); b.clicked.connect(fn); tb.addWidget(b)
        tb.addStretch(1)
        self.filter = QtWidgets.QLineEdit(); self.filter.setPlaceholderText("Filter…"); self.filter.setClearButtonEnabled(True)
        self.filter.setMaximumWidth(160); self.filter.textChanged.connect(self._apply_filter)
        tb.addWidget(self.filter)
        lay.addLayout(tb)
        # the list
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setHeaderLabels(COLS)
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.tree.header().setStretchLastSection(True)
        self.tree.setStyleSheet("QTreeWidget { background: #2b2b2b; alternate-background-color: #313131; }")
        self.tree.itemChanged.connect(self._changed)
        self.tree.itemSelectionChanged.connect(self._details)
        self.tree.itemDoubleClicked.connect(lambda *_: self.select_contents())
        self.tree.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        lay.addWidget(self.tree, 1)
        # details of the selected reference (Maya: the bottom panel)
        box = QtWidgets.QGroupBox("Reference File")
        g = QtWidgets.QFormLayout(box); g.setContentsMargins(6, 4, 6, 4); g.setSpacing(3)
        self.d_node = QtWidgets.QLineEdit(); self.d_ns = QtWidgets.QLineEdit(); self.d_file = QtWidgets.QLineEdit()
        self.d_cache = QtWidgets.QLineEdit()
        for w_ in (self.d_node, self.d_ns, self.d_file, self.d_cache):
            w_.setReadOnly(True)
        fr = QtWidgets.QHBoxLayout(); fr.addWidget(self.d_file, 1)
        bb = QtWidgets.QToolButton(); bb.setText("…"); bb.setToolTip("Replace with another file"); bb.clicked.connect(self.replace)
        fr.addWidget(bb)
        g.addRow("Reference Node:", self.d_node)
        g.addRow("Namespace:", self.d_ns)
        g.addRow("File:", fr)
        g.addRow("toolanim cache:", self.d_cache)
        lay.addWidget(box)
        self.info = QtWidgets.QLabel(""); self.info.setWordWrap(True); self.info.setStyleSheet("color: #9a9a9a;")
        lay.addWidget(self.info)
        self.rebuild()

    # ------------------------------------------------------------------ list
    def rebuild(self):
        s = self.app.scene
        keep = {tuple(d) for d in self._selected()}
        self.tree.blockSignals(True)
        self.tree.clear()
        for ri, inst in enumerate(s.rigs):
            src = inst.source or getattr(inst, "path", "")
            it = self._row(("rig", ri), inst.loaded, inst.namespace, src, "rig")
            if src and not os.path.exists(src):
                it.setForeground(3, QtGui.QColor(230, 90, 90))
                it.setToolTip(3, "File not found: %s" % src)
        for si, st in enumerate(s.sets):
            src = st.get("source") or st.get("path", "")
            it = self._row(("set", si), st.get("visible", True), st.get("namespace") or st.get("name", "set"), src, "set")
            if src and not os.path.exists(src):
                it.setForeground(3, QtGui.QColor(230, 90, 90))
        for c in range(3):
            self.tree.resizeColumnToContents(c)
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            if tuple(it.data(0, QtCore.Qt.UserRole)) in keep:
                it.setSelected(True)
        self.tree.blockSignals(False)
        self._apply_filter(self.filter.text())
        n_un = sum(1 for r in s.rigs if not r.loaded)
        ref = getattr(s, "maya_reference", None)
        shot = os.path.basename((ref or {}).get("scene", "")) if ref else ""
        self.info.setText("%s%d rigs (%d unloaded), %d sets. The scene file keeps only the references and your edits."
                          % ("Maya shot: %s  ·  " % shot if shot else "", len(s.rigs), n_un, len(s.sets)))
        self._details()

    def _row(self, key, loaded, ns, path, kind):
        node = (ns.replace(":", "_") or os.path.splitext(os.path.basename(path))[0]) + "RN"
        it = QtWidgets.QTreeWidgetItem(["", node, ns, path])
        it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
        it.setCheckState(0, QtCore.Qt.Checked if loaded else QtCore.Qt.Unchecked)
        it.setToolTip(0, "Loaded" if loaded else "Unloaded")
        it.setIcon(1, self._icons[bool(loaded)])
        it.setToolTip(1, "%s reference: %s" % ("Rig" if kind == "rig" else "Set / prop", path))
        if not loaded:
            for c in (1, 2, 3):
                it.setForeground(c, QtGui.QColor(125, 125, 125))
        if key[0] == "rig" and getattr(self.app.scene.rigs[key[1]], "ref_locked", False):
            it.setText(1, node + "  🔒")
            it.setToolTip(1, "Locked reference: no edits on its attributes (Unlock Reference)")
        it.setData(0, QtCore.Qt.UserRole, key)
        self.tree.addTopLevelItem(it)
        return it

    def _apply_filter(self, text):
        t = (text or "").lower()
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            it.setHidden(bool(t) and not any(t in it.text(c).lower() for c in (1, 2, 3)))

    def _details(self):
        sel = self._selected()
        s = self.app.scene
        if not sel:
            for w_ in (self.d_node, self.d_ns, self.d_file, self.d_cache):
                w_.setText("")
            return
        kind, i = sel[0]
        it = next((self.tree.topLevelItem(k) for k in range(self.tree.topLevelItemCount())
                   if tuple(self.tree.topLevelItem(k).data(0, QtCore.Qt.UserRole)) == (kind, i)), None)
        self.d_node.setText(it.text(1) if it else "")
        self.d_ns.setText(it.text(2) if it else "")
        self.d_file.setText(it.text(3) if it else "")
        if kind == "rig":
            self.d_cache.setText(getattr(s.rigs[i], "path", "") or "")
        else:
            self.d_cache.setText(s.sets[i].get("path", "") if s.sets[i].get("source") else "")

    def select(self, *keys):
        """Select references by ("rig", i) / ("set", i)."""
        self.tree.clearSelection()
        for k in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(k)
            if tuple(it.data(0, QtCore.Qt.UserRole)) in keys:
                it.setSelected(True)

    def _selected(self, kind=None):
        out = []
        for it in self.tree.selectedItems():
            d = it.data(0, QtCore.Qt.UserRole)
            if d and (kind is None or d[0] == kind):
                out.append(tuple(d))
        return out

    def _menu(self, pos):
        m = QtWidgets.QMenu(self)
        for key in ("load", "unload", "reload", None, "lock", "unlock", "edits", None, "replace", "duplicate", "remove", None, "select", "folder", None, "create"):
            if key is None:
                m.addSeparator()
            else:
                m.addAction(self._acts[key])
        m.exec(self.tree.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------------ commands
    def _changed(self, it, col):
        d = it.data(0, QtCore.Qt.UserRole)
        if col != 0 or not d:
            return
        on = it.checkState(0) == QtCore.Qt.Checked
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

    def set_locked(self, on):
        """Maya: Lock / Unlock Reference. A locked reference takes no attribute edits (values, keys, lock,
        break connections...); it is sent to Maya too (file -lockReference)."""
        s = self.app.scene
        sel = [i for kind, i in self._selected() if kind == "rig"]
        if not sel:
            return
        s.checkpoint()
        for i in sel:
            s.rigs[i].ref_locked = bool(on)
        if hasattr(self.app, "channelbox"):
            self.app.channelbox.rows = []
            self.app.channelbox.refresh()
        self._after()

    def list_edits(self):
        """Maya: List Edits: the reference edits made in toolanim on the selected rigs."""
        s = self.app.scene
        lines = []
        names = {"lock": "lock", "unlock": "unlock", "hide": "hide", "nonkeyable": "make nonkeyable",
                 "keyable": "make keyable", "break": "break connection"}
        for kind, i in self._selected("rig") or [("rig", k) for k in range(len(s.rigs))]:
            inst = s.rigs[i]
            for k, cids in sorted(inst.attr_edits.items()):
                for cid in cids:
                    lines.append("%s:%s  %s" % (inst.namespace, cid, names.get(k, k)))
            for cid in sorted(inst.muted):
                lines.append("%s:%s  mute" % (inst.namespace, cid))
        QtWidgets.QMessageBox.information(self, "Reference edits", "\n".join(lines) or "No reference edits.")

    def _after(self):
        self.app.outliner.rebuild()
        for v in getattr(self.app, "all_viewports", None) or [self.app.viewport]:
            v._vis_key = None; v._vis_base_key = None
            v.update()
        self.rebuild()

    def create_reference(self):
        """Maya: Create Reference — a Maya rig (.ma / .mb, read with mayapy once), a toolanim rig or a set / prop."""
        from ..io.sets import SET_FILTER
        filt = "Maya rig (*.ma *.mb);;toolanim rig (*.rrig.json);;" + SET_FILTER
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Create Reference", "", filt)
        if not p:
            return
        self.create_reference_from(p)

    def create_reference_from(self, p):
        base = os.path.basename(p)
        if p.lower().endswith((".ma", ".mb")):
            ns = os.path.splitext(base)[0].split("_master")[0]
            self.app.prism_import_rig(p, ns)
        elif p.lower().endswith(".rrig.json"):
            self.app.load_rig(p)
        else:
            self.app.reference_set(p)
            self.app.outliner.rebuild()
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
        sel = self._selected()
        if len(sel) != 1:
            self.app.status.showMessage("Select one reference to replace", 2500)
            return
        kind, i = sel[0]
        s = self.app.scene
        if kind == "set":
            from ..io.sets import SET_FILTER
            cur = s.sets[i].get("source") or s.sets[i].get("path", "")
            p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Replace Reference", os.path.dirname(cur), SET_FILTER)
            if p and hasattr(self.app, "replace_set"):
                self.app.replace_set(i, p)
                self._after()
            return
        inst = s.rigs[i]
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Replace Reference", os.path.dirname(inst.source or ""),
                                                     "Maya rig (*.ma *.mb);;toolanim rig (*.rrig.json)")
        if not p:
            return
        if p.endswith(".rrig.json"):
            s.checkpoint()
            s.reload_rig(i, p, inst.source)
            self.app.viewport.rebuild(); self.app._after_load_light(); self.rebuild()
            return
        self.reload(replace_with=p)

    def duplicate(self):
        """Maya: Duplicate Reference — the same file again in a new namespace (no animation)."""
        s = self.app.scene
        made = 0
        for kind, i in self._selected():
            if kind == "rig":
                inst = s.rigs[i]
                new = s.add_rig(inst.path, inst.namespace)
                new.source = inst.source
                made += 1
            elif kind == "set":
                st = s.sets[i]
                self.app.reference_set(st.get("source") or st["path"])
                made += 1
        if made:
            self.app._after_load_light()
            self.app.viewport.rebuild()
            self.rebuild()

    def remove(self, confirm=True):
        """Maya: Remove Reference — the rig (with its animation) or the set leaves the scene."""
        sel = self._selected()
        if not sel:
            return
        s = self.app.scene
        names = [s.rigs[i].namespace if k == "rig" else s.sets[i].get("name", "set") for k, i in sel]
        if confirm and QtWidgets.QMessageBox.question(
                self, "Remove Reference", "Remove %s from the scene?\nIts animation and edits in toolanim are removed too; "
                "this cannot be undone." % ", ".join(names)) != QtWidgets.QMessageBox.Yes:
            return
        for kind, i in sorted(sel, key=lambda x: -x[1]):
            if kind == "rig":
                del s.rigs[i]
            else:
                del s.sets[i]
        s.pending.clear()
        s.undo_stack.clear(); s.redo_stack.clear()       # the undo history held the removed rigs
        s.invalidate()
        self.app.selection = []
        self.app._after_load_light()
        self.app.viewport.rebuild()
        self.rebuild()
        self.app.status.showMessage("Removed %s" % ", ".join(names), 4000)

    def select_contents(self):
        """Maya: Select File Contents — every control of the selected rigs."""
        s = self.app.scene
        ctrls = []
        for kind, i in self._selected("rig"):
            ctrls += [(i, n.name) for n in s.rigs[i].rig.controls]
        if ctrls:
            self.app.set_selection(ctrls)

    def reveal(self):
        sel = self._selected()
        if not sel:
            return
        kind, i = sel[0]
        s = self.app.scene
        if kind == "rig":
            p = s.rigs[i].source or s.rigs[i].path
        else:
            p = s.sets[i].get("source") or s.sets[i].get("path")
        if p and os.path.exists(p):
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(os.path.dirname(p)))
