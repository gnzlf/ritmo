"""Crowd panel: variants, clips, scatter (area / set-object pivots such as every seat of a stadium), swapping
variants and animations, editing agents in the viewport."""
import math

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from .dragfield import DragInt, DragSpin
from ..core import crowd as cr


class CrowdPanel(QtWidgets.QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        app.crowd_sel = []
        outer = QtWidgets.QVBoxLayout(self); outer.setContentsMargins(2, 2, 2, 2)
        scroll = QtWidgets.QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        outer.addWidget(scroll)
        body = QtWidgets.QWidget(); scroll.setWidget(body)
        lay = QtWidgets.QVBoxLayout(body); lay.setContentsMargins(4, 4, 4, 4)

        # variants
        lay.addWidget(self._title("1. Variants (characters)"))
        self.sources = QtWidgets.QListWidget(); self.sources.setMaximumHeight(90)
        self.sources.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        lay.addWidget(self.sources)
        row = QtWidgets.QHBoxLayout()
        for txt, fn in (("+ Selected characters", self.add_selected_sources), ("+ Rig file…", self.add_source_file),
                        ("−", self.remove_source)):
            b = QtWidgets.QPushButton(txt); b.clicked.connect(fn); row.addWidget(b)
        lay.addLayout(row)

        # clips
        lay.addWidget(self._title("2. Animation clips"))
        self.clips = QtWidgets.QListWidget(); self.clips.setMaximumHeight(90)
        self.clips.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        lay.addWidget(self.clips)
        row = QtWidgets.QHBoxLayout()
        b = QtWidgets.QPushButton("+ Clip from selected character (playback range)"); b.clicked.connect(self.add_clip)
        row.addWidget(b)
        b = QtWidgets.QPushButton("−"); b.clicked.connect(self.remove_clip); row.addWidget(b)
        lay.addLayout(row)

        # scatter
        lay.addWidget(self._title("3. Scatter"))
        f = QtWidgets.QFormLayout()
        self.mode = QtWidgets.QComboBox(); self.mode.addItems(["On set-object pivots (seats, chairs…)", "In an area"])
        f.addRow("Where", self.mode)
        self.pattern = QtWidgets.QLineEdit("*seat*, *chair*, *silla*")
        self.pattern.setToolTip("Set objects whose name matches (comma separated, * wildcards)")
        f.addRow("Objects", self.pattern)
        self.place = QtWidgets.QComboBox(); self.place.addItems(["Pivot", "Bottom", "Top"])
        self.place.setToolTip("Where on each object: its pivot (a seat), the bottom (standing next to it) or the top")
        f.addRow("Place at", self.place)
        self.count = DragInt(); self.count.setRange(1, 20000); self.count.setValue(50)
        f.addRow("Count (area)", self.count)
        self.size_w = DragSpin(); self.size_w.setRange(1, 1e6); self.size_w.setValue(2000)
        self.size_d = DragSpin(); self.size_d.setRange(1, 1e6); self.size_d.setValue(1000)
        hw = QtWidgets.QHBoxLayout(); hw.addWidget(self.size_w); hw.addWidget(self.size_d)
        f.addRow("Area width / depth", hw)
        self.min_d = DragSpin(); self.min_d.setRange(0, 1e5); self.min_d.setValue(60)
        f.addRow("Min distance", self.min_d)
        self.face = QtWidgets.QComboBox(); self.face.addItems(["Face a point", "Random direction", "Object's own direction"])
        f.addRow("Facing", self.face)
        self.fx = DragSpin(); self.fz = DragSpin()
        for w in (self.fx, self.fz):
            w.setRange(-1e6, 1e6)
        hf = QtWidgets.QHBoxLayout(); hf.addWidget(self.fx); hf.addWidget(self.fz)
        f.addRow("Point x / z", hf)
        self.yoff = DragSpin(); self.yoff.setRange(-1e5, 1e5)
        f.addRow("Height offset", self.yoff)
        self.yaw_j = DragSpin(); self.yaw_j.setRange(0, 180); self.yaw_j.setValue(15); self.yaw_j.setSuffix("°")
        f.addRow("Turn variation", self.yaw_j)
        self.pos_j = DragSpin(); self.pos_j.setRange(0, 1e4); self.pos_j.setValue(0)
        f.addRow("Position jitter", self.pos_j)
        self.sc0 = DragSpin(); self.sc1 = DragSpin()
        for w, v in ((self.sc0, 0.95), (self.sc1, 1.05)):
            w.setRange(0.1, 10); w.setSingleStep(0.01); w.setValue(v)
        hs = QtWidgets.QHBoxLayout(); hs.addWidget(self.sc0); hs.addWidget(self.sc1)
        f.addRow("Scale min / max", hs)
        self.off_max = DragInt(); self.off_max.setRange(0, 10000); self.off_max.setValue(40)
        f.addRow("Time offset up to", self.off_max)
        self.seed = DragInt(); self.seed.setRange(1, 2 ** 31 - 1); self.seed.setValue(1)
        f.addRow("Seed", self.seed)
        lay.addLayout(f)
        tip = QtWidgets.QLabel("Variants and clips used: the ones selected in the lists (none selected = all).")
        tip.setWordWrap(True); tip.setStyleSheet("color: #9a9a9a;")
        lay.addWidget(tip)
        b = QtWidgets.QPushButton("Scatter agents"); b.clicked.connect(self.scatter)
        lay.addWidget(b)

        # edit / swap
        lay.addWidget(self._title("4. Edit and swap"))
        self.edit_b = QtWidgets.QPushButton("Edit agents in the viewport (click / box select, drag moves, Ctrl+drag turns)")
        self.edit_b.setCheckable(True)
        self.edit_b.toggled.connect(lambda v: app.set_tool("crowd" if v else "rotate"))
        lay.addWidget(self.edit_b)
        self.sel_label = QtWidgets.QLabel("0 selected"); lay.addWidget(self.sel_label)
        grid = QtWidgets.QGridLayout()
        btns = (("Select all", self.select_all), ("Delete", self.delete_agents),
                ("Random variant", lambda: self.swap(randomize="source")), ("Random clip", lambda: self.swap(randomize="clip")),
                ("Random time offset", lambda: self.swap(randomize="offset")),
                ("Use list variant", lambda: self.swap(use="source")), ("Use list clip", lambda: self.swap(use="clip")),
                ("Show / hide crowd", self.toggle_visible))
        for i, (txt, fn) in enumerate(btns):
            b = QtWidgets.QPushButton(txt); b.clicked.connect(fn); grid.addWidget(b, i // 2, i % 2)
        lay.addLayout(grid)
        self.status = QtWidgets.QLabel(""); self.status.setWordWrap(True); self.status.setStyleSheet("color: #9a9a9a;")
        lay.addWidget(self.status)
        lay.addStretch(1)
        self.refresh()

    def _title(self, t):
        l = QtWidgets.QLabel(t); l.setStyleSheet("color: #e0e0e0; font-weight: bold; padding-top: 6px;")
        return l

    # ------------------------------------------------------------------ lists
    def refresh(self):
        c = cr.data(self.app.scene)
        for lw, items in ((self.sources, [s["name"] for s in c["sources"]]),
                          (self.clips, ["%s  (%d-%d)" % (k["name"], k["start"], k["end"]) for k in c["clips"]])):
            sel = {i.row() for i in lw.selectedIndexes()}
            lw.blockSignals(True); lw.clear(); lw.addItems(items)
            for r in sel:
                if r < lw.count():
                    lw.item(r).setSelected(True)
            lw.blockSignals(False)
        self.refresh_selection()

    def refresh_selection(self):
        c = cr.data(self.app.scene)
        st = self.app.viewport.crowd.stats
        self.sel_label.setText("%d agents · %d selected · %d drawn" % (len(c["agents"]), len(self.app.crowd_sel), st[0]))

    def _picked(self, lw):
        rows = sorted(i.row() for i in lw.selectedIndexes())
        return rows or None

    # ------------------------------------------------------------------ sources / clips
    def add_selected_sources(self):
        s = self.app.scene
        ris = sorted({ri for ri, _n in self.app.selection})
        n = 0
        for ri in ris:
            inst = s.rigs[ri]
            path = getattr(inst.rig, "path", None)
            if not path or getattr(inst.rig, "is_deformer_rig", False) or getattr(inst.rig, "is_constraint_rig", False) or \
                    getattr(inst.rig, "is_light_rig", False) or getattr(inst.rig, "is_cam_rig", False) or getattr(inst.rig, "is_warp_rig", False) or getattr(inst.rig, "is_model_rig", False):
                continue
            s.checkpoint()
            cr.add_source(s, path, inst.namespace.split(":")[-1], getattr(inst, "source", None))
            n += 1
        if not n:
            self.status.setText("Select a control of each character to use as a variant.")
        self.refresh()

    def add_source_file(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Variant rig", "", "toolanim rigs (*.rrig.json)")
        if path:
            self.app.scene.checkpoint()
            cr.add_source(self.app.scene, path)
            self.refresh()

    def remove_source(self):
        c = cr.data(self.app.scene)
        rows = self._picked(self.sources)
        if not rows:
            return
        self.app.scene.checkpoint()
        keep = [i for i in range(len(c["sources"])) if i not in rows]
        remap = {old: new for new, old in enumerate(keep)}
        c["sources"] = [c["sources"][i] for i in keep]
        c["agents"] = [dict(a, source=remap[a["source"]]) for a in c["agents"] if a["source"] in remap]
        self.refresh(); self.app.viewport.update()

    def add_clip(self):
        s = self.app.scene
        ris = sorted({ri for ri, _n in self.app.selection})
        if not ris:
            self.status.setText("Select a control of the character whose animation becomes the clip.")
            return
        s.checkpoint()
        for ri in ris:
            cr.add_clip(s, ri, s.start, s.end)
        self.refresh()

    def remove_clip(self):
        c = cr.data(self.app.scene)
        rows = self._picked(self.clips)
        if not rows:
            return
        self.app.scene.checkpoint()
        keep = [i for i in range(len(c["clips"])) if i not in rows]
        remap = {old: new for new, old in enumerate(keep)}
        c["clips"] = [c["clips"][i] for i in keep]
        c["agents"] = [dict(a, clip=remap[a["clip"]]) for a in c["agents"] if a["clip"] in remap]
        self.refresh(); self.app.viewport.update()

    # ------------------------------------------------------------------ bake
    def ensure_baked(self):
        """Bake every (variant, clip) pair the agents use, with a progress dialog."""
        c = cr.data(self.app.scene)
        pairs = sorted({(a["source"], a["clip"]) for a in c["agents"]})
        todo = [(si, ci) for si, ci in pairs if cr.bake_key(c["sources"][si], c["clips"][ci]) not in cr._BAKES]
        if not todo:
            return True
        dlg = QtWidgets.QProgressDialog("Baking crowd variants…", None, 0, len(todo), self)
        dlg.setWindowModality(QtCore.Qt.WindowModal); dlg.setMinimumDuration(300)
        for k, (si, ci) in enumerate(todo):
            src, clip = c["sources"][si], c["clips"][ci]
            dlg.setLabelText("Baking %s × %s (%d/%d)…" % (src["name"], clip["name"], k + 1, len(todo)))
            QtWidgets.QApplication.processEvents()
            try:
                cr.bake(src, clip, progress=lambda i, n: QtWidgets.QApplication.processEvents())
            except Exception as e:
                self.status.setText("Could not bake %s with %s: %s" % (src["name"], clip["name"], e))
            dlg.setValue(k + 1)
        dlg.close()
        return True

    # ------------------------------------------------------------------ scatter
    def scatter(self):
        s = self.app.scene
        c = cr.data(s)
        if not c["sources"] or not c["clips"]:
            self.status.setText("Add at least one variant and one clip first.")
            return
        vp = self.app.viewport
        yaws = None
        if self.mode.currentIndex() == 0:
            found = cr.set_object_pivots(vp, self.pattern.text(), place=self.place.currentText().lower())
            if not found:
                self.status.setText("No set object matches %r." % self.pattern.text())
                return
            pts = np.asarray([p for _path, p in found])
        else:
            center = np.asarray(vp.persp.target if vp.persp.target is not None else (0, 0, 0), float)
            center[1] = 0.0
            pts = cr.scatter_area(center, (self.size_w.value(), self.size_d.value()), self.count.value(),
                                  self.min_d.value(), seed=self.seed.value())
        pts = pts + np.array([0.0, self.yoff.value(), 0.0])
        if self.face.currentIndex() == 0:
            yaws = cr.face_yaws(pts, (self.fx.value(), pts[:, 1].mean() if len(pts) else 0.0, self.fz.value()))
        elif self.face.currentIndex() == 2:
            yaws = np.zeros(len(pts))
        s.checkpoint()
        maxo = self.off_max.value()
        ids = cr.add_agents(s, pts, yaws=yaws, sources=self._picked(self.sources), clips=self._picked(self.clips),
                            offset_range=(0, maxo), scale_range=(self.sc0.value(), self.sc1.value()),
                            yaw_jitter=math.radians(self.yaw_j.value()), jitter=self.pos_j.value(), seed=self.seed.value())
        self.seed.setValue(self.seed.value() + 1)
        self.ensure_baked()
        self.app.crowd_sel = ids
        self.status.setText("%d agents added." % len(ids))
        vp.update(); self.refresh_selection()

    # ------------------------------------------------------------------ edit
    def _targets(self):
        c = cr.data(self.app.scene)
        return list(self.app.crowd_sel) or [a["id"] for a in c["agents"]]

    def select_all(self):
        self.app.crowd_sel = [a["id"] for a in cr.data(self.app.scene)["agents"]]
        self.app.viewport.update(); self.refresh_selection()

    def delete_agents(self):
        ids = self._targets()
        self.app.scene.checkpoint()
        cr.delete_agents(self.app.scene, ids)
        self.app.crowd_sel = []
        self.app.viewport.update(); self.refresh_selection()

    def swap(self, randomize=None, use=None):
        s = self.app.scene
        ids = self._targets()
        s.checkpoint()
        if use == "source":
            rows = self._picked(self.sources)
            if not rows:
                self.status.setText("Pick the variant in the list."); return
            cr.swap(s, ids, source=rows[0])
        elif use == "clip":
            rows = self._picked(self.clips)
            if not rows:
                self.status.setText("Pick the clip in the list."); return
            cr.swap(s, ids, clip=rows[0])
        else:
            cr.swap(s, ids, randomize=randomize, seed=self.seed.value())
            self.seed.setValue(self.seed.value() + 1)
        self.ensure_baked()
        self.app.viewport.update(); self.refresh_selection()

    def export_c4d(self):
        """Crowd > Export Crowd for Cinema 4D: Alembic caches and the script that builds the Cloner there."""
        import os
        from ..io import crowd_c4d
        s, title = self.app.scene, "Export Crowd for Cinema 4D"
        if not cr.data(s)["agents"]:
            QtWidgets.QMessageBox.information(self.app, title, "The scene has no crowd agents yet.")
            return
        steps, ok = QtWidgets.QInputDialog.getInt(
            self.app, title, "Time offsets per variant and clip (0 = every one, exact).\n"
            "Each one is another animated character in Cinema 4D: fewer play faster.", crowd_c4d.MAX_STEPS, 0, 10000)
        if not ok:
            return
        d = QtWidgets.QFileDialog.getExistingDirectory(
            self.app, "Folder for the crowd (script and caches)", os.path.dirname(s.path or "") or os.path.expanduser("~"))
        if not d:
            return
        name = os.path.splitext(os.path.basename(s.path or ""))[0] or "scene"
        path = os.path.join(d, name + "_crowd_c4d.py")
        if os.path.exists(path) and QtWidgets.QMessageBox.question(
                self.app, title, "Replace the crowd exported here before?\n%s" % path) != QtWidgets.QMessageBox.Yes:
            return
        self.ensure_baked()
        dlg = QtWidgets.QProgressDialog("Writing Alembic caches…", "Cancel", 0, 100, self.app)
        dlg.setWindowTitle(title); dlg.setWindowModality(QtCore.Qt.WindowModal); dlg.setMinimumDuration(0)

        def progress(i, n):
            dlg.setMaximum(n); dlg.setValue(i)
            QtWidgets.QApplication.processEvents()
            return not dlg.wasCanceled()
        try:
            r = crowd_c4d.export(s, path, steps, progress)
        except Exception as e:
            dlg.close()
            if str(e) != "export cancelled":
                QtWidgets.QMessageBox.warning(self.app, title, "The export did not run:\n%s" % e)
            return
        dlg.close()
        QtWidgets.QMessageBox.information(
            self.app, title, "%d agents, %d Alembic files.\n%s\n\nIn Cinema 4D: Extensions > User Scripts > Run Script… "
            "and pick that file (or open it in the Script Manager and press Execute). Keep the abc folder next to it.%s" % (
                r["agents"], r["caches"], r["file"], "" if r["exact"] else
                "\n\nThe time offsets were rounded to %d per variant and clip." % steps))

    def toggle_visible(self):
        c = cr.data(self.app.scene)
        c["visible"] = not c.get("visible", True)
        self.app.viewport.update()
