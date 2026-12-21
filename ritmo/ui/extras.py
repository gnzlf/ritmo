"""Rumba-like extra tools: selection sets, script console, shortcuts manager, playblast, audio track."""
import contextlib
import io
import json
import os
import sys
import shutil
import subprocess
import traceback
import wave

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from .dragfield import DragInt, DragSpin


def user_dir():
    d = os.path.join(os.path.expanduser("~"), ".ritmo")
    os.makedirs(d, exist_ok=True)
    return d


# ============================================================================ selection sets
class SelectionSets(QtWidgets.QWidget):
    """Named groups of controls stored in the scene (scene.selection_sets)."""

    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.list = QtWidgets.QListWidget()
        self.list.itemClicked.connect(self._select)
        self.list.itemDoubleClicked.connect(self._rename)
        lay.addWidget(self.list, 1)
        row = QtWidgets.QHBoxLayout()
        for txt, tip, fn in (("+ From selection", "New set from the selected controls", self.add),
                             ("Add", "Add selected controls to the set", self.add_to),
                             ("Delete", "Delete the set", self.delete)):
            b = QtWidgets.QPushButton(txt); b.setToolTip(tip); b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        self.rebuild()

    def sets(self):
        s = self.app.scene
        if not hasattr(s, "selection_sets"):
            s.selection_sets = []
        return s.selection_sets

    def rebuild(self):
        self.list.clear()
        for st in self.sets():
            it = QtWidgets.QListWidgetItem("%s  (%d)" % (st["name"], len(st["items"])))
            self.list.addItem(it)

    def _select(self, item):
        st = self.sets()[self.list.row(item)]
        mods = QtWidgets.QApplication.keyboardModifiers()
        valid = {(ri, n.name) for ri, inst in enumerate(self.app.scene.rigs) for n in inst.rig.controls}
        self.app.select([tuple(x) for x in st["items"] if tuple(x) in valid], mods)

    def _rename(self, item):
        st = self.sets()[self.list.row(item)]
        name, ok = QtWidgets.QInputDialog.getText(self, "Rename set", "Name:", text=st["name"])
        if ok and name:
            st["name"] = name
            self.rebuild()

    def add(self):
        if not self.app.selection:
            return
        name, ok = QtWidgets.QInputDialog.getText(self, "Selection set", "Name:", text="Set%d" % (len(self.sets()) + 1))
        if ok and name:
            self.sets().append({"name": name, "items": [list(x) for x in self.app.selection]})
            self.rebuild()

    def add_to(self):
        r = self.list.currentRow()
        if r < 0:
            return
        st = self.sets()[r]
        for x in self.app.selection:
            if list(x) not in st["items"]:
                st["items"].append(list(x))
        self.rebuild()

    def delete(self):
        r = self.list.currentRow()
        if r >= 0:
            del self.sets()[r]
            self.rebuild()


# ============================================================================ script console
class ScriptConsole(QtWidgets.QDialog):
    """Python console (Rumba: Windows -> Script). Ctrl+Enter runs; `app`, `scene`, `tools`, `np` are defined."""

    def __init__(self, app):
        super().__init__(app)
        self.setWindowTitle("Script")
        self.resize(760, 520)
        self.app = app
        from ..core import tools
        from .. import api as _api
        self.ns = {"app": app, "scene": app.scene, "tools": tools, "np": np, "ta": _api, "toolanim": _api}
        lay = QtWidgets.QVBoxLayout(self)
        sp = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        self.out = QtWidgets.QPlainTextEdit(); self.out.setReadOnly(True)
        self.out.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        self.inp = QtWidgets.QPlainTextEdit()
        self.inp.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        self.inp.setPlaceholderText("# Ctrl+Enter to run\nfor ri, name in app.selection:\n    print(name)")
        sp.addWidget(self.out); sp.addWidget(self.inp)
        lay.addWidget(sp, 1)
        row = QtWidgets.QHBoxLayout()
        b = QtWidgets.QPushButton("Run (Ctrl+Enter)"); b.clicked.connect(self.run); row.addWidget(b)
        b = QtWidgets.QPushButton("Run file…"); b.clicked.connect(self.run_file); row.addWidget(b)
        b = QtWidgets.QPushButton("Clear"); b.clicked.connect(self.out.clear); row.addWidget(b)
        ex = QtWidgets.QPushButton("Examples ▾")
        exm = QtWidgets.QMenu(ex)
        exm.aboutToShow.connect(lambda m=exm: self._fill_examples(m))
        ex.setMenu(exm); row.addWidget(ex)
        b = QtWidgets.QPushButton("Commands"); b.setToolTip("ta.help(): every scripting command by category")
        b.clicked.connect(lambda: self.execute("ta.help()", "<help>")); row.addWidget(b)
        lay.addLayout(row)
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+Return"), self, activated=self.run)

    def execute(self, code, label="<script>"):
        self.ns["scene"] = self.app.scene
        import sys as _sys
        from .. import api as _api
        _sys.modules.setdefault("toolanim", _api)      # `import toolanim as ta` in scripts
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                try:
                    res = eval(compile(code, label, "eval"), self.ns)
                    if res is not None:
                        print(repr(res))
                except SyntaxError:
                    exec(compile(code, label, "exec"), self.ns)
        except Exception:
            buf.write(traceback.format_exc())
        self.out.appendPlainText(buf.getvalue().rstrip() or "ok")
        self.app.scene.invalidate()
        self.app.refresh_panels()

    def run(self):
        code = self.inp.textCursor().selectedText().replace(" ", "\n") or self.inp.toPlainText()
        self.out.appendPlainText(">>> " + code.strip().replace("\n", "\n... "))
        self.execute(code)

    def _fill_examples(self, menu):
        from .. import api
        menu.clear()
        d = api.examples_dir()
        for fn in sorted(os.listdir(d)) if d else []:
            if fn.endswith(".py"):
                menu.addAction(fn, lambda p=os.path.join(d, fn): self.inp.setPlainText(open(p, encoding="utf-8").read()))
        menu.addSeparator()
        menu.addAction("Open startup scripts folder", lambda: QtGui.QDesktopServices.openUrl(
            QtCore.QUrl.fromLocalFile(api.startup_dir())))

    def run_file(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Run script", "", "Python (*.py)")
        if p:
            with open(p, encoding="utf-8") as f:
                self.execute(f.read(), p)


# ============================================================================ shortcuts manager
SHORTCUTS_FILE = os.path.join(user_dir(), "shortcuts.json")


def all_actions(win):
    acts = []
    for menu in win.menuBar().findChildren(QtWidgets.QMenu):
        for a in menu.actions():
            if a.text() and not a.isSeparator() and a.menu() is None:
                acts.append((menu.title().replace("&", ""), a))
    return acts


def apply_saved_shortcuts(win):
    if not os.path.exists(SHORTCUTS_FILE):
        return
    try:
        saved = json.load(open(SHORTCUTS_FILE, encoding="utf-8"))
    except Exception:
        return
    for menu, a in all_actions(win):
        k = "%s/%s" % (menu, a.text())
        if k in saved:
            a.setShortcut(QtGui.QKeySequence(saved[k]))


class ShortcutsManager(QtWidgets.QDialog):
    """Windows > Shortcuts Manager (Rumba): filter, double-click to rebind, restore defaults."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Shortcuts Manager")
        self.resize(620, 560)
        lay = QtWidgets.QVBoxLayout(self)
        self.filter = QtWidgets.QLineEdit(); self.filter.setPlaceholderText("Filter…")
        self.filter.textChanged.connect(self.fill)
        lay.addWidget(self.filter)
        self.table = QtWidgets.QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Menu", "Action", "Shortcut"])
        self.table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.cellDoubleClicked.connect(self.edit)
        lay.addWidget(self.table, 1)
        row = QtWidgets.QHBoxLayout()
        b = QtWidgets.QPushButton("Restore defaults"); b.clicked.connect(self.restore); row.addWidget(b)
        row.addStretch(1)
        b = QtWidgets.QPushButton("Close"); b.clicked.connect(self.accept); row.addWidget(b)
        lay.addLayout(row)
        self.defaults = getattr(win, "_default_shortcuts", None)
        if self.defaults is None:
            win._default_shortcuts = self.defaults = {"%s/%s" % (m, a.text()): a.shortcut().toString() for m, a in all_actions(win)}
        self.fill()

    def fill(self):
        q = self.filter.text().lower()
        flat = "".join(ch for ch in q if ch.isalnum())

        def hit(*texts):          # "panzoom" finds "2D Pan/Zoom": spaces and signs do not count
            return any(q in t.lower() or (flat and flat in "".join(ch for ch in t.lower() if ch.isalnum()))
                       for t in texts)
        self.rows = [(m, a) for m, a in all_actions(self.win) if not q or hit(a.text(), m)
                     or q in a.shortcut().toString().lower()]
        self.table.setRowCount(len(self.rows))
        for r, (m, a) in enumerate(self.rows):
            for c, txt in enumerate((m, a.text(), a.shortcut().toString())):
                self.table.setItem(r, c, QtWidgets.QTableWidgetItem(txt))

    def edit(self, r, c):
        m, a = self.rows[r]
        dlg = QtWidgets.QDialog(self); dlg.setWindowTitle("Shortcut: " + a.text())
        lay = QtWidgets.QVBoxLayout(dlg)
        ed = QtWidgets.QKeySequenceEdit(a.shortcut()); lay.addWidget(ed)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept); bb.rejected.connect(dlg.reject); lay.addWidget(bb)
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        seq = ed.keySequence()
        clash = [x.text() for mm, x in all_actions(self.win) if x is not a and not seq.isEmpty() and x.shortcut() == seq]
        if clash and QtWidgets.QMessageBox.question(self, "Shortcut in use",
                                                    "%s is used by: %s\nReplace?" % (seq.toString(), ", ".join(clash))) \
                != QtWidgets.QMessageBox.Yes:
            return
        for mm, x in all_actions(self.win):
            if x is not a and not seq.isEmpty() and x.shortcut() == seq:
                x.setShortcut(QtGui.QKeySequence())
        a.setShortcut(seq)
        self.save()
        self.fill()

    def save(self):
        data = {"%s/%s" % (m, a.text()): a.shortcut().toString() for m, a in all_actions(self.win)
                if a.shortcut().toString() != self.defaults.get("%s/%s" % (m, a.text()), "")}
        with open(SHORTCUTS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)

    def restore(self):
        for m, a in all_actions(self.win):
            a.setShortcut(QtGui.QKeySequence(self.defaults.get("%s/%s" % (m, a.text()), "")))
        if os.path.exists(SHORTCUTS_FILE):
            os.remove(SHORTCUTS_FILE)
        self.fill()


# ============================================================================ playblast
def ffmpeg_exe():
    """ffmpeg on the PATH, else the one bundled with imageio-ffmpeg (installed with toolanim)."""
    ff = shutil.which("ffmpeg")
    if ff:
        return ff
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def encode_mp4(win, folder, name, start, fmt):
    """<folder>/<name>.####.<fmt> to <name>.mp4 with the scene audio. Returns its path, or None."""
    ff = ffmpeg_exe()
    if not ff:
        return None
    s = win.scene
    mp4 = os.path.join(folder, name + ".mp4")
    cmd = [ff, "-y", "-framerate", str(s.fps), "-start_number", str(start), "-i", os.path.join(folder, name + ".%04d." + fmt)]
    audio = getattr(s, "audio", None)
    if audio and os.path.exists(audio.get("path", "")):
        off = (start - audio.get("offset", 1)) / s.fps
        cmd += ["-ss", "%.3f" % max(off, 0), "-i", audio["path"], "-shortest"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", mp4]
    try:
        subprocess.run(cmd, capture_output=True, creationflags=0x08000000 if sys.platform == "win32" else 0, timeout=600)
    except Exception as e:
        print("ffmpeg failed:", e)
        return None
    return mp4 if os.path.exists(mp4) else None


def draw_hud(img, win, frame, end):
    """Maya playblast HUD: scene and camera top, focal length and frame bottom."""
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.TextAntialiasing)
    W, H = img.width(), img.height()
    f = p.font(); f.setPixelSize(max(12, H // 40)); f.setBold(True); p.setFont(f)
    vp = win.viewport
    cam = getattr(vp, "scene_cam", None) or getattr(vp, "cam", None)
    cname = getattr(cam, "name", "persp") or "persp"
    try:
        focal = "%.1f mm" % float(cam.params()["focalLength"])
    except Exception:
        focal = ""
    scene = os.path.splitext(os.path.basename(win.scene.path))[0] if getattr(win.scene, "path", None) else "untitled"
    m = max(8, H // 60)
    fm = p.fontMetrics()

    def text(x, y, s, right=False):
        if right:
            x -= fm.horizontalAdvance(s)
        p.setPen(QtGui.QColor(0, 0, 0, 200)); p.drawText(x + 1, y + 1, s)
        p.setPen(QtGui.QColor(230, 230, 230)); p.drawText(x, y, s)
    text(m, m + fm.ascent(), scene)
    text(W - m, m + fm.ascent(), cname, right=True)
    text(m, H - m, focal)
    text(W - m, H - m, "%d / %d" % (frame, end), right=True)
    p.end()
    return img


def playblast(win, folder, start, end, width=1280, height=720, fmt="png", progress=None, hud=True, keep_frames=True):
    """Render the viewport frame by frame to <folder>/playblast.####.png (with Maya's HUD) and encode an MP4 with
    the scene audio (ffmpeg from the PATH or the bundled one). Returns (folder, mp4 or None)."""
    os.makedirs(folder, exist_ok=True)
    vp = win.viewport
    s = win.scene
    keep = s.frame
    old_overlay = getattr(vp, "hide_overlay", False)
    vp.hide_overlay = True
    written = []
    for i, f in enumerate(range(start, end + 1)):
        s.set_frame(f)
        img = vp.grabFramebuffer()
        if width and height:
            img = img.scaled(width, height, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)
        if hud:
            img = draw_hud(img.convertToFormat(QtGui.QImage.Format_RGB32), win, f, end)
        out = os.path.join(folder, "playblast.%04d.%s" % (f, fmt))
        img.save(out)
        written.append(out)
        if progress and not progress(i, end - start + 1):
            break
    vp.hide_overlay = old_overlay
    s.set_frame(keep)
    vp.update()
    mp4 = encode_mp4(win, folder, "playblast", start, fmt)
    if mp4:
        if mp4 and not keep_frames:              # MP4 only: the frames were just the encoder's input
            for x in written:
                try:
                    os.remove(x)
                except OSError:
                    pass
    return folder, mp4


# ============================================================================ audio
def load_wave_peaks(path, buckets_per_second=200):
    """Peak envelope of a WAV file for the timeline (mono, 0..1) and its duration in seconds."""
    with wave.open(path, "rb") as w:
        n = w.getnframes(); ch = w.getnchannels(); sw = w.getsampwidth(); rate = w.getframerate()
        raw = w.readframes(n)
    dt = {1: np.uint8, 2: np.int16, 4: np.int32}.get(sw, np.int16)
    a = np.frombuffer(raw, dt).astype(np.float32)
    if sw == 1:
        a = a - 128
    a = a.reshape(-1, ch).mean(1) if ch > 1 else a
    a /= max(float(np.abs(a).max()), 1e-9)
    step = max(1, rate // buckets_per_second)
    m = len(a) // step
    peaks = np.abs(a[:m * step]).reshape(m, step).max(1) if m else np.zeros(1)
    return peaks, n / float(rate), buckets_per_second


class AudioPlayer:
    """Plays the scene audio in sync with toolanim's playback (QtMultimedia when available)."""

    def __init__(self):
        self.player = None
        self.ok = False
        try:
            from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
            self.player = QMediaPlayer()
            self.out = QAudioOutput()
            self.player.setAudioOutput(self.out)
            self.ok = True
        except Exception as e:
            print("audio playback unavailable:", e)

    def set_source(self, path):
        if self.ok:
            self.player.setSource(QtCore.QUrl.fromLocalFile(path))

    def play_from(self, seconds):
        if self.ok:
            self.player.setPosition(int(max(seconds, 0) * 1000))
            self.player.play()

    def stop(self):
        if self.ok:
            self.player.pause()


class DisplayLayers(QtWidgets.QTreeWidget):
    """Maya display layer editor: the shot's display layers with a V (visible) toggle.
    Hidden layers hide their members (and children) in the sets / props of the shot."""
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setHeaderLabels(["V", "Layer"])
        self.setRootIsDecorated(False)
        self.setColumnWidth(0, 28)
        self.itemChanged.connect(self._changed)
        self._updating = False

    def _layers(self):
        out = {}
        for st in self.app.scene.sets:
            for name, lay in (st.get("layers") or {}).items():
                out.setdefault(name, lay.get("visible", True))
        return out

    def rebuild(self):
        self._updating = True
        self.clear()
        for name, vis in sorted(self._layers().items()):
            it = QtWidgets.QTreeWidgetItem(["", name])
            it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
            it.setCheckState(0, QtCore.Qt.Checked if vis else QtCore.Qt.Unchecked)
            self.addTopLevelItem(it)
        self._updating = False

    def _changed(self, it, col):
        if self._updating or col != 0:
            return
        on = it.checkState(0) == QtCore.Qt.Checked
        for st in self.app.scene.sets:
            lay = (st.get("layers") or {}).get(it.text(1))
            if lay is not None:
                lay["visible"] = on
        self.app.viewport.update()


class SculptPanel(QtWidgets.QWidget):
    """Rumba sculpt layer: brushes on the deformed character, keyed per frame.
    LMB paints, Ctrl+LMB inverts push / inflate, D removes the sculpt key at the current frame."""
    BRUSHES = [("push", "Push / Pull"), ("inflate", "Inflate"), ("smooth", "Smooth"), ("grab", "Grab"), ("erase", "Erase")]

    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QtWidgets.QVBoxLayout(self); lay.setContentsMargins(6, 6, 6, 6)
        b = QtWidgets.QPushButton("Sculpt tool"); b.setCheckable(True)
        b.setToolTip("Paint corrective shapes on the character (keyed on the current frame)")
        b.toggled.connect(lambda on: app.set_tool("sculpt" if on else "rotate"))
        self.tool_btn = b
        lay.addWidget(b)
        grid = QtWidgets.QGridLayout()
        self.group = QtWidgets.QButtonGroup(self)
        for i, (key, label) in enumerate(self.BRUSHES):
            rb = QtWidgets.QRadioButton(label); rb.setChecked(key == "push")
            rb.toggled.connect(lambda on, k=key: on and self._set("type", k))
            self.group.addButton(rb); grid.addWidget(rb, i // 2, i % 2)
        lay.addLayout(grid)
        form = QtWidgets.QFormLayout()
        self.radius = QtWidgets.QSlider(QtCore.Qt.Horizontal); self.radius.setRange(5, 400); self.radius.setValue(60)
        self.radius.valueChanged.connect(lambda v: self._set("radius", float(v)))
        self.strength = QtWidgets.QSlider(QtCore.Qt.Horizontal); self.strength.setRange(1, 100); self.strength.setValue(35)
        self.strength.valueChanged.connect(lambda v: self._set("strength", v / 100.0))
        form.addRow("Radius (px)  [ ]", self.radius)
        form.addRow("Strength", self.strength)
        self.on = QtWidgets.QCheckBox("Sculpt layer on"); self.on.setChecked(True)
        self.on.toggled.connect(self._layer_on)
        self.weight = QtWidgets.QSlider(QtCore.Qt.Horizontal); self.weight.setRange(0, 100); self.weight.setValue(100)
        self.weight.valueChanged.connect(self._layer_weight)
        form.addRow(self.on)
        form.addRow("Layer weight", self.weight)
        lay.addLayout(form)
        self.keys = QtWidgets.QLabel("Sculpt keys: -"); self.keys.setWordWrap(True)
        lay.addWidget(self.keys)
        row = QtWidgets.QHBoxLayout()
        for txt, fn in (("Delete key here (D)", app.delete_sculpt_key), ("Clear sculpt", app.clear_sculpt)):
            bb = QtWidgets.QPushButton(txt); bb.clicked.connect(fn); row.addWidget(bb)
        lay.addLayout(row)
        lay.addStretch(1)

    def _set(self, k, v):
        self.app.viewport.brush[k] = v
        self.app.viewport.update()

    def _layer_on(self, on):
        for inst in self.app.scene.rigs:
            inst.sculpt_on = on
        self.app.scene.invalidate(); self.app.pose_changed(True)

    def _layer_weight(self, v):
        for inst in self.app.scene.rigs:
            inst.sculpt_weight = v / 100.0
        self.app.scene.invalidate(); self.app.pose_changed(False)

    def refresh(self):
        fs = sorted({f for inst in self.app.scene.rigs for keys in inst.sculpt.values() for f in keys})
        self.keys.setText("Sculpt keys: " + (", ".join(str(f) for f in fs) if fs else "none"))
        self.tool_btn.blockSignals(True)
        self.tool_btn.setChecked(self.app.viewport.tool == "sculpt")
        self.tool_btn.blockSignals(False)


class DynamicsPanel(QtWidgets.QWidget):
    """Rumba dynamics layer (chains): select an FK chain (tail, hair, ears...) and simulate overlap.
    The result goes to a new 'Dynamics' animation layer (weight / mute / delete it in Layers)."""
    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QtWidgets.QVBoxLayout(self); lay.setContentsMargins(6, 6, 6, 6)
        info = QtWidgets.QLabel("Select the controls of a chain (root to tip) and simulate. "
                                "The overlap is baked on a new animation layer.")
        info.setWordWrap(True); lay.addWidget(info)
        form = QtWidgets.QFormLayout()

        def spin(v, lo, hi, step, tip):
            s = DragSpin(); s.setRange(lo, hi); s.setSingleStep(step); s.setValue(v); s.setToolTip(tip)
            return s
        self.stiff = spin(0.25, 0.0, 1.0, 0.05, "How strongly the chain returns to the animated pose")
        self.damp = spin(0.15, 0.0, 1.0, 0.05, "Energy lost every step (higher = less wobble)")
        self.grav = spin(0.0, 0.0, 100.0, 0.5, "Gravity (scene units per frame²)")
        self.sub = DragInt(); self.sub.setRange(1, 32); self.sub.setValue(4)
        form.addRow("Stiffness", self.stiff); form.addRow("Damping", self.damp)
        form.addRow("Gravity", self.grav); form.addRow("Substeps", self.sub)
        lay.addLayout(form)
        b = QtWidgets.QPushButton("Simulate selected chain"); b.clicked.connect(self.simulate)
        lay.addWidget(b)
        lay.addStretch(1)

    def simulate(self):
        from ..core import dynamics
        app = self.app
        if not app.selection:
            app.status.showMessage("Select the controls of a chain first", 3000)
            return
        ri = app.selection[0][0]
        names = [n for r, n in app.selection if r == ri]
        if len(names) < 2:
            app.status.showMessage("A chain needs at least two controls", 3000)
            return
        s = app.scene
        s.checkpoint()
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            res = dynamics.simulate(s, ri, names, s.start, s.end, self.stiff.value(), self.damp.value(),
                                    self.grav.value(), self.sub.value(), chan_map=lambda n: app.channel_map(ri, n))
            li = dynamics.bake_to_layer(s, ri, res, lambda n: app.channel_map(ri, n))
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        app.layers_panel.rebuild()
        app.pose_changed(True)
        app.status.showMessage("Dynamics baked on layer %d (%d frames, %d controls)" % (li, len(res), len(names)), 5000)
