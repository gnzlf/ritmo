"""Collaboration panel: several animators on one master scene (ritmo.core.collab)."""
import os
import time

from PySide6 import QtCore, QtGui, QtWidgets

from ..core.collab import Collab, default_user


class CollabPanel(QtWidgets.QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.collab = None
        self._stamp = None
        lay = QtWidgets.QVBoxLayout(self); lay.setContentsMargins(6, 6, 6, 6)
        f = QtWidgets.QFormLayout()
        self.user = QtWidgets.QLineEdit(default_user())
        f.addRow("Animator", self.user)
        lay.addLayout(f)
        self.master = QtWidgets.QLabel("—")
        self.master.setStyleSheet("color: #e8c070;")
        lay.addWidget(self.master)
        self.info = QtWidgets.QLabel(""); self.info.setWordWrap(True)
        self.info.setMinimumHeight(34); self.info.setAlignment(QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
        lay.addWidget(self.info)
        row = QtWidgets.QHBoxLayout()
        self.join_b = QtWidgets.QPushButton("Join (this scene is the master)")
        self.join_b.setToolTip("Save the scene on the shared drive first: that file becomes the master")
        self.join_b.clicked.connect(self.join)
        row.addWidget(self.join_b)
        lay.addLayout(row)
        g = QtWidgets.QGridLayout()
        self.pub_b = QtWidgets.QPushButton("Publish my changes")
        self.pub_b.clicked.connect(self.publish)
        self.upd_b = QtWidgets.QPushButton("Update (get the others' work)")
        self.upd_b.clicked.connect(self.update_scene)
        self.merge_b = QtWidgets.QPushButton("Merge into master")
        self.merge_b.setToolTip("Owner of the master: everyone's published work saved into the master file (new version)")
        self.merge_b.clicked.connect(self.merge)
        self.own_b = QtWidgets.QPushButton("Make me the owner")
        self.own_b.clicked.connect(self.make_owner)
        for i, b in enumerate((self.pub_b, self.upd_b, self.merge_b, self.own_b)):
            g.addWidget(b, i // 2, i % 2)
        lay.addLayout(g)
        lay.addWidget(QtWidgets.QLabel("Animators"))
        self.people = QtWidgets.QTreeWidget(); self.people.setHeaderLabels(["Animator", "Published", "Channels", ""])
        self.people.setRootIsDecorated(False); self.people.setMaximumHeight(120)
        lay.addWidget(self.people)
        lay.addWidget(QtWidgets.QLabel("Characters (claim the ones you animate: the others cannot edit them)"))
        self.chars = QtWidgets.QTreeWidget(); self.chars.setHeaderLabels(["Character", "Claimed by"])
        self.chars.setRootIsDecorated(False)
        lay.addWidget(self.chars, 1)
        row = QtWidgets.QHBoxLayout()
        for txt, fn in (("Claim", self.claim), ("Release", self.release)):
            b = QtWidgets.QPushButton(txt); b.clicked.connect(fn); row.addWidget(b)
        lay.addLayout(row)
        self.timer = QtCore.QTimer(self); self.timer.timeout.connect(self.poll); self.timer.start(3000)
        self.refresh()

    # ------------------------------------------------------------------ state
    def _need(self):
        if self.collab is None:
            self.app.status.showMessage("Join first (Collaboration panel)", 4000)
            return False
        return True

    def join(self):
        s = self.app.scene
        if not s.path:
            if not self.app.save_scene(ask=True) or not s.path:
                return
        self.collab = Collab(s, s.path, self.user.text().strip() or default_user())
        self.collab.join()
        self.apply_locks()
        self.app.pose_changed(True)
        self.refresh()
        self.app.status.showMessage("Joined %s as %s (master v%d)" % (os.path.basename(s.path), self.collab.user,
                                                                       self.collab.version), 5000)

    def publish(self):
        if not self._need():
            return
        n = self.collab.publish()
        self.refresh()
        self.app.status.showMessage("Published %d channel(s)" % n, 4000)

    def update_scene(self):
        if not self._need():
            return
        rep = self.collab.update()
        if rep["conflicts"]:
            self._conflicts(rep["conflicts"])
        if rep["added"]:
            self.app.viewport.rebuild(); self.app.outliner.rebuild()
        self.apply_locks()
        self.app._chan_cache = {}
        self.app.pose_changed(True)
        self.refresh()
        self.app.status.showMessage("Update: %d channel(s) from the others%s%s" % (
            rep["applied"], ", master updated" if rep["master"] else "",
            (", %d conflict(s)" % len(rep["conflicts"])) if rep["conflicts"] else ""), 6000)

    def _conflicts(self, conflicts):
        d = QtWidgets.QDialog(self); d.setWindowTitle("Conflicts")
        v = QtWidgets.QVBoxLayout(d)
        v.addWidget(QtWidgets.QLabel("These channels were changed by you and by another animator:"))
        lst = QtWidgets.QListWidget()
        for who, ns, key, _p in conflicts:
            cid = key[2]
            lst.addItem("%s:%s   (%s)" % (ns, cid, who))
        v.addWidget(lst)
        bb = QtWidgets.QDialogButtonBox()
        theirs = bb.addButton("Take theirs", QtWidgets.QDialogButtonBox.AcceptRole)
        bb.addButton("Keep mine", QtWidgets.QDialogButtonBox.RejectRole)
        bb.accepted.connect(d.accept); bb.rejected.connect(d.reject)
        v.addWidget(bb)
        if d.exec() == QtWidgets.QDialog.Accepted:
            self.collab.resolve(conflicts, take_theirs=True)

    def merge(self):
        if not self._need():
            return
        try:
            rep = self.collab.merge_into_master()
        except PermissionError as e:
            QtWidgets.QMessageBox.information(self, "Merge into master", str(e))
            return
        if rep["conflicts"]:
            self._conflicts(rep["conflicts"])
            self.app.scene.save(self.collab.master)
        self.app.pose_changed(True)
        self.refresh()
        self.app.status.showMessage("Master saved: version %d (%s)" % (self.collab.version, ", ".join(rep["merged_users"]) or "no deltas"), 6000)

    def make_owner(self):
        if self._need():
            self.collab.set_owner()
            self.refresh()

    def _selected_ns(self):
        it = self.chars.currentItem()
        if it is not None:
            return it.text(0)
        sel = self.app.selection
        return self.app.scene.rigs[sel[-1][0]].namespace if sel else None

    def claim(self):
        ns = self._selected_ns()
        if ns and self._need():
            try:
                self.collab.claim(ns)
            except PermissionError as e:
                self.app.status.showMessage(str(e), 4000)
            self.refresh()

    def release(self):
        ns = self._selected_ns()
        if ns and self._need():
            self.collab.release(ns)
            self.apply_locks(); self.refresh()

    def apply_locks(self):
        """Characters claimed by another animator: visible, not selectable (like a Reference display layer)."""
        locked = self.collab.locked_namespaces() if self.collab else set()
        for r in self.app.scene.rigs:
            r.collab_locked = r.namespace in locked
        self.app.scene.apply_display_layers(getattr(self.app, "playing", False))
        self.app.viewport.update()

    # ------------------------------------------------------------------ view
    def poll(self):
        if self.collab is None or not self.isVisible() and not hasattr(self.app, "status"):
            return
        try:
            st = self.collab.changed_files_stamp()
        except OSError:
            return
        if st != self._stamp:
            self._stamp = st
            self.apply_locks()
            self.refresh()
            new, moved = self.collab.pending()
            if new or moved:
                self.app.status.showMessage("Collaboration: %s%s - press Update" % (
                    ", ".join("%s published" % u for u in new), (", " if new and moved else "") + ("master updated" if moved else "")), 8000)

    def refresh(self):
        c = self.collab
        for b in (self.pub_b, self.upd_b, self.merge_b, self.own_b):
            b.setEnabled(c is not None)
        if c is None:
            self.master.setText("Master: " + (self.app.scene.path or "save the scene on the shared drive, then Join"))
            self.info.setText("not joined")
            self.people.clear(); self.chars.clear()
            return
        info = c.master_info()
        fm = self.master.fontMetrics()
        self.master.setText("Master: " + fm.elidedText(c.master, QtCore.Qt.ElideMiddle, max(120, self.width() - 70)))
        self.master.setToolTip(c.master)
        new, moved = c.pending()
        mine = c.my_changes()
        n_mine = sum(len(v) for d in mine.values() for v in d["curves"].values()) + sum(len(d["static"]) for d in mine.values())
        self.info.setText("version %d (owner: %s) · you: %s · %d unpublished channel(s)%s" % (
            c.version, info.get("owner"), c.user, n_mine,
            " · updates waiting" if (new or moved) else ""))
        self.upd_b.setText("Update (%d new)" % (len(new) + (1 if moved else 0)) if (new or moved) else "Update (get the others' work)")
        self.merge_b.setEnabled(c.is_owner())
        self.people.clear()
        for u, d in sorted(c.deltas().items()):
            n = sum(len(v) for r in d.get("rigs", {}).values() for v in r.get("curves", {}).values())
            it = QtWidgets.QTreeWidgetItem([u + (" (you)" if u == c.user else ""), time.strftime("%H:%M:%S", time.localtime(d.get("time", 0))),
                                            str(n), "new" if u in new else ""])
            self.people.addTopLevelItem(it)
        self.chars.clear()
        claims = c.claims()
        for r in self.app.scene.rigs:
            if any(getattr(r.rig, k, False) for k in ("is_deformer_rig", "is_constraint_rig", "is_light_rig", "is_cam_rig", "is_warp_rig", "is_model_rig")):
                continue
            self.chars.addTopLevelItem(QtWidgets.QTreeWidgetItem([r.namespace, claims.get(r.namespace, "")]))
