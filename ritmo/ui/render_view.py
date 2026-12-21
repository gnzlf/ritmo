"""Render View: Cycles inside toolanim (Windows > Rendering Editors > Render View).

Live: the picture follows the viewport's camera, the frame and the controls; a quick pass arrives first and gets
cleaner while nothing changes. Clay shows the shape (smoothed like Maya's 3 key), Objects gives every mesh its own
colour (what goes through what), Textured uses the materials' colour and textures. Render Sequence makes the video.
"""
import os
import time

from PySide6 import QtCore, QtGui, QtWidgets

from ..cycles import client as cy
from .render_feed import Feed, resolution

QUALITY = [("Draft", [4, 16]), ("Good", [4, 16, 64]), ("High", [4, 32, 256])]
MODES = [("Clay", "clay"), ("Objects", "objects"), ("Textured", "textured")]
SIZES = [25, 50, 75, 100]


class Picture(QtWidgets.QWidget):
    """The rendered image: wheel zooms, middle drag pans, F fits."""

    def __init__(self):
        super().__init__()
        self.img = None
        self.text = ""
        self.zoom, self.pan, self.last = 0.0, QtCore.QPointF(0, 0), None       # zoom 0: fit
        self.setMinimumSize(320, 200)
        self.setFocusPolicy(QtCore.Qt.StrongFocus)

    def show_image(self, img):
        self.img = img
        self.update()

    def rect_(self):
        w, h = self.img.width(), self.img.height()
        k = self.zoom or 1.0
        fit = min(self.width() / w, self.height() / h)
        c = QtCore.QPointF(self.width() / 2, self.height() / 2) + self.pan
        return QtCore.QRectF(c.x() - w * fit * k / 2, c.y() - h * fit * k / 2, w * fit * k, h * fit * k)

    def paintEvent(self, e):
        p = QtGui.QPainter(self)
        p.fillRect(self.rect(), QtGui.QColor(30, 30, 30))
        if self.img is not None:
            p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform, (self.zoom or 1) < 4)
            p.drawImage(self.rect_(), self.img)
        if self.text:
            p.setPen(QtGui.QColor(210, 210, 210))
            p.drawText(self.rect().adjusted(20, 20, -20, -20), QtCore.Qt.AlignCenter | QtCore.Qt.TextWordWrap, self.text)

    def wheelEvent(self, e):
        old = self.zoom or 1.0
        new = max(1.0, min(32.0, old * (1.2 if e.angleDelta().y() > 0 else 1 / 1.2)))
        c = e.position() - QtCore.QPointF(self.width() / 2, self.height() / 2)
        self.pan = c - (c - self.pan) * (new / old) if new > 1.001 else QtCore.QPointF(0, 0)
        self.zoom = new
        self.update()

    def mousePressEvent(self, e):
        self.last = e.position()

    def mouseMoveEvent(self, e):
        if self.last is not None and (self.zoom or 1) > 1:
            self.pan += e.position() - self.last
            self.update()
        self.last = e.position()

    def keyPressEvent(self, e):
        if e.key() == QtCore.Qt.Key_F:
            self.zoom, self.pan = 0.0, QtCore.QPointF(0, 0)
            self.update()
        else:
            super().keyPressEvent(e)


class RenderView(QtWidgets.QDialog):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.setWindowTitle("Render View (Cycles)")
        self.setWindowFlag(QtCore.Qt.Window, True)
        self.resize(1060, 680)
        self.client, self.is_ready, self.device = None, False, ""
        self.feed = Feed(app)
        self.tag = 0
        self.waiting = False                  # the first picture of the last message has not arrived
        self.state = None
        self.seq = None
        self._build()
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self._tick)
        app.destroyed.connect(self._quit)
        QtWidgets.QApplication.instance().aboutToQuit.connect(self._quit)

    def _build(self):
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)
        bar = QtWidgets.QHBoxLayout()
        st = QtCore.QSettings("toolanim", "toolanim")

        def combo(tip, items, key, default):
            c = QtWidgets.QComboBox()
            c.setToolTip(tip)
            for t, d in items:
                c.addItem(t, d)
            c.setCurrentIndex(max(0, min(c.count() - 1, int(st.value("cycles/" + key, default)))))
            c.currentIndexChanged.connect(lambda i: st.setValue("cycles/" + key, i))
            bar.addWidget(c)
            return c
        self.live = QtWidgets.QPushButton("Live")
        self.live.setCheckable(True)
        self.live.setChecked(True)
        self.live.setToolTip("Follow the viewport: camera, frame, controls")
        bar.addWidget(self.live)
        b = QtWidgets.QPushButton("Render")
        b.setToolTip("Render this frame once more")
        b.clicked.connect(self.render_now)
        bar.addWidget(b)
        self.mode = combo("Clay: the shape. Objects: a colour per mesh, to see what goes through what. Textured: the "
                          "materials' colour and textures", MODES, "mode", 0)
        self.smooth = combo("Smooth the characters (Maya: 3 key)", [("No Smooth", 0), ("Smooth 1", 1), ("Smooth 2", 2)], "smooth", 1)
        self.quality = combo("Samples: it starts quick and gets cleaner up to this", QUALITY, "quality", 1)
        self.size = combo("Size, of the shot's render resolution", [("%d%%" % x, x) for x in SIZES], "size", 1)
        self.flip = QtWidgets.QCheckBox("Flipped Faces")
        self.flip.setToolTip("Faces seen from behind in red (Clay and Objects). The inside of open meshes is red too")
        bar.addWidget(self.flip)
        self.dof = QtWidgets.QCheckBox("Depth of Field")
        self.dof.setToolTip("The camera's own, when it is on in its attributes")
        bar.addWidget(self.dof)
        bar.addStretch(1)
        self.sv = b = QtWidgets.QPushButton("Save Image…")
        b.clicked.connect(self.save_image)
        bar.addWidget(b)
        self.seq_b = QtWidgets.QPushButton("Sequence…")
        self.seq_b.setToolTip("Render the shot to a video")
        self.seq_b.clicked.connect(self.sequence_dialog)
        bar.addWidget(self.seq_b)
        for b in self.findChildren(QtWidgets.QPushButton):
            b.setAutoDefault(False)                      # Enter does not press them
            b.setMinimumWidth(b.fontMetrics().horizontalAdvance(b.text()) + 28)
        lay.addLayout(bar)
        self.pic = Picture()
        lay.addWidget(self.pic, 1)
        self.status = QtWidgets.QLabel("")
        self.status.setStyleSheet("color:#aaa")
        lay.addWidget(self.status)

    # ---------------------------------------------------------------- process
    def showEvent(self, e):
        super().showEvent(e)
        if self.client is None:
            QtCore.QTimer.singleShot(0, self.start)
        self.timer.start()

    def closeEvent(self, e):
        self.stop_sequence()
        self.timer.stop()
        self._quit()                                     # the graphics card's memory is free again
        super().closeEvent(e)

    def reject(self):                                    # Esc does not close it
        self.stop_sequence()

    def _quit(self, *_):
        c, self.client = self.client, None
        self.is_ready = self.waiting = False
        if c is not None:
            c.stop()

    def start(self):
        exe = cy.find_blender()
        if not exe:
            self.pic.text = "Cycles comes with Blender, and it was not found on this computer."
            self.pic.update()
            self._ask_blender()
            return
        self.feed.reset()
        self.state = None
        self.pic.text = "Starting Cycles…"
        self.pic.update()
        c = self.client = cy.Client(self)
        c.ready.connect(self._ready)
        c.image.connect(self._image)
        c.failed.connect(self._failed)
        try:
            c.start(exe)
        except OSError as e:
            self.client = None
            self.pic.text = "Cycles could not start: %s" % e

    def _ask_blender(self):
        if os.environ.get("RITMO_NO_DIALOGS"):
            return
        m = QtWidgets.QMessageBox(self)
        m.setWindowTitle("Render View")
        m.setText("The render uses Cycles, which comes with Blender (free, version %d.%d or later)." % cy.MIN_VERSION)
        m.setInformativeText("Install Blender, or choose its blender.exe if it is already on this computer.")
        get = m.addButton("Blender's Website", QtWidgets.QMessageBox.ActionRole)
        pick = m.addButton("Choose blender.exe…", QtWidgets.QMessageBox.ActionRole)
        m.addButton(QtWidgets.QMessageBox.Cancel)
        m.exec()
        if m.clickedButton() is get:
            QtGui.QDesktopServices.openUrl(QtCore.QUrl("https://www.blender.org/download/"))
        elif m.clickedButton() is pick:
            p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "blender.exe", os.environ.get("ProgramFiles", ""), "Blender (blender.exe)")
            if p:
                QtCore.QSettings("toolanim", "toolanim").setValue("cycles/blender", p)
                self.start()

    def _ready(self, m):
        if self.sender() is not self.client:
            return
        self.is_ready = True
        self.device = "%s, Blender %s" % (m["device"], m["version"])
        self.status.setText(self.device)

    def _failed(self, text, gone):
        if self.sender() is not self.client:
            return
        print("Cycles:", text)
        self.waiting = False
        self.stop_sequence()
        if gone:
            self.client, self.is_ready = None, False
            self.pic.img = None
            self.pic.text = text[-900:] + "\n\nPress Render to start it again."
            self.pic.update()
        else:
            self.status.setText("Render error: " + text.strip().splitlines()[-1])

    # ---------------------------------------------------------------- live
    def options(self, **kw):
        w, h = resolution(self.app.scene, self.size.currentData())
        return dict({"width": w, "height": h, "smooth": self.smooth.currentData(), "mode": self.mode.currentData(),
                     "flipped": self.flip.isChecked(), "dof": self.dof.isChecked(), "key": 3.2, "sky": .5}, **kw)

    def _snaps(self):
        vp, s = self.app.viewport, self.app.scene
        snaps = getattr(vp, "snaps", None)
        if snaps is not None and len(snaps) == len(s.rigs) and s.rigs:
            return snaps                                  # what the viewport drew last: nothing is evaluated twice
        return s.snapshot(s.frame) if s.rigs else []

    def _send(self, snaps, opts, passes, path=None):
        vp = self.app.viewport
        cam = vp.cam
        native = getattr(cam, "native", False)
        if native:
            cam.sync(snaps)
        try:
            msg = self.feed.message(vp, snaps, opts)
        finally:
            if native:
                cam.sync(None)
        return msg, dict(tag=0, passes=passes, path=path)

    def _tick(self):
        if not self.is_ready or self.waiting or self.seq is not None or not self.live.isChecked() or self.isMinimized() \
                or getattr(self.app, "_loading", False):
            return
        self._update(False)

    def render_now(self):
        if self.client is None:
            self.start()
            return
        if self.is_ready and self.seq is None:
            self._update(True)

    def _update(self, force):
        opts = self.options()
        msg, job = self._send(self._snaps(), opts, list(self.quality.currentData()))
        state = (msg["camera"], msg["look"], job["passes"])
        if not force and state == self.state and not msg["meshes"] and not msg["remove"]:
            return
        self.state = state
        self.tag += 1
        job["tag"] = self.tag
        msg["job"] = job
        self.waiting, self.sent_at = True, time.perf_counter()
        self.client.send(msg)

    def _image(self, m):
        if self.sender() is not self.client or m["tag"] != self.tag:
            return
        first, self.waiting = self.waiting, False
        if self.seq is not None:
            self._seq_next(m)
            return
        img = QtGui.QImage.fromData(m["data"])
        self.pic.text = ""
        self.pic.show_image(img)
        if first:
            self.delay = time.perf_counter() - self.sent_at
        self.status.setText("Frame %g   |   %d × %d, %d samples in %.2f s%s   |   change to picture %.2f s   |   %s" % (
            self.app.scene.frame, img.width(), img.height(), m["samples"], m["time"], "" if m["last"] else " (improving…)",
            getattr(self, "delay", 0), self.device))

    def save_image(self):
        if self.pic.img is None:
            return
        p, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save Image", "render.png", "PNG (*.png);;JPEG (*.jpg)")
        if p:
            self.pic.img.save(p)

    # ---------------------------------------------------------------- the whole shot
    def sequence_dialog(self):
        if self.seq is not None:
            self.stop_sequence()
            return
        if not self.is_ready:
            self.render_now()
            return
        s = self.app.scene
        from .dragfield import DragInt
        d = QtWidgets.QDialog(self)
        d.setWindowTitle("Render Sequence")
        fl = QtWidgets.QFormLayout(d)
        st = QtCore.QSettings("toolanim", "toolanim")
        base = os.path.dirname(s.path) if s.path else os.path.expanduser("~")
        folder = QtWidgets.QLineEdit(os.path.join(base, "render"))
        br = QtWidgets.QPushButton("Browse…")
        br.clicked.connect(lambda: folder.setText(QtWidgets.QFileDialog.getExistingDirectory(d, "Folder", folder.text()) or folder.text()))
        row = QtWidgets.QHBoxLayout()
        row.addWidget(folder, 1)
        row.addWidget(br)
        fl.addRow("Folder", row)
        a, b = DragInt(), DragInt()
        for x, v in ((a, s.start), (b, s.end)):
            x.setRange(-100000, 100000)
            x.setValue(int(v))
        row = QtWidgets.QHBoxLayout()
        row.addWidget(a)
        row.addWidget(b)
        fl.addRow("Time range", row)
        n = DragInt()
        n.setRange(1, 4096)
        n.setValue(int(st.value("cycles/seqSamples", 32)))
        fl.addRow("Samples", n)
        keep = QtWidgets.QCheckBox("Keep the images (PNG) too")
        fl.addRow(keep)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.button(QtWidgets.QDialogButtonBox.Ok).setText("Render")
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        fl.addRow(bb)
        if d.exec() == QtWidgets.QDialog.Accepted and folder.text().strip():
            st.setValue("cycles/seqSamples", n.value())
            self.render_sequence(folder.text().strip(), min(a.value(), b.value()), max(a.value(), b.value()), n.value(), keep.isChecked())

    def render_sequence(self, folder, a, b, samples=32, keep=False):
        folder = os.path.normpath(folder)
        os.makedirs(folder, exist_ok=True)
        s = self.app.scene
        self.seq = {"folder": folder, "a": a, "b": b, "f": a, "samples": samples, "keep": keep, "frame": s.frame,
                    "pending": dict(s.pending), "files": [], "t": time.perf_counter(), "opts": self.options()}
        self.seq_b.setText("Stop")
        self._seq_render()

    def _seq_render(self):
        q, s = self.seq, self.app.scene
        self.app.goto(q["f"])
        path = os.path.join(q["folder"], "render.%04d.png" % q["f"])
        msg, job = self._send(s.snapshot(q["f"]) if s.rigs else [], q["opts"], [q["samples"]], path)
        self.tag += 1
        msg["job"] = dict(job, tag=self.tag)
        self.waiting = True
        self.client.send(msg)

    def _seq_next(self, m):
        q = self.seq
        q["files"].append(m["path"])
        self.pic.text = ""
        self.pic.show_image(QtGui.QImage(m["path"]))
        done, total = len(q["files"]), q["b"] - q["a"] + 1
        dt = time.perf_counter() - q["t"]
        self.status.setText("Rendering %d of %d   |   %.2f s per frame   |   about %d s left" % (done, total, dt / done, (total - done) * dt / done))
        if q["f"] >= q["b"]:
            self._seq_finish(True)
            return
        q["f"] += 1
        QtCore.QTimer.singleShot(0, lambda: self.seq is q and self._seq_render())

    def stop_sequence(self):
        if self.seq is not None:
            self._seq_finish(False)

    def _seq_finish(self, complete):
        from . import extras
        q, self.seq = self.seq, None
        self.seq_b.setText("Sequence…")
        self.waiting, self.state = False, None
        s = self.app.scene
        self.app.goto(q["frame"])
        for (ri, cid), v in q["pending"].items():         # a pose that was not keyed yet
            s.set_value(ri, cid, v, autokey=False)
        self.app.pose_changed(False)
        mp4 = extras.encode_mp4(self.app, q["folder"], "render", q["a"], "png") if complete else None
        if mp4 and not q["keep"]:
            for p in q["files"]:
                try:
                    os.remove(p)
                except OSError:
                    pass
        self.result = mp4
        self.status.setText("Render: %s" % mp4 if mp4 else "Images in %s%s" % (q["folder"], "" if complete else " (stopped)"))


def open_render_view(app):
    w = getattr(app, "_render_view", None)
    if w is None:
        w = app._render_view = RenderView(app)
    w.show()
    w.raise_()
    w.activateWindow()
    return w
