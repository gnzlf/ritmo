"""Rumba-like extra tools: selection sets, script console, shortcuts manager, playblast, audio track."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import traceback
import wave

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets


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
        self.ns = {"app": app, "scene": app.scene, "tools": tools, "np": np}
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
        lay.addLayout(row)
        QtGui.QShortcut(QtGui.QKeySequence("Ctrl+Return"), self, activated=self.run)

    def execute(self, code, label="<script>"):
        self.ns["scene"] = self.app.scene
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
        self.rows = [(m, a) for m, a in all_actions(self.win) if not q or q in a.text().lower() or q in m.lower()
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
def playblast(win, folder, start, end, width=1280, height=720, fmt="png", progress=None):
    """Render the viewport frame by frame to <folder>/playblast.####.png; encodes an MP4 (with the scene audio)
    when ffmpeg is on the PATH. Returns (folder, mp4 or None)."""
    os.makedirs(folder, exist_ok=True)
    vp = win.viewport
    s = win.scene
    keep = s.frame
    old_overlay = getattr(vp, "hide_overlay", False)
    vp.hide_overlay = True
    for i, f in enumerate(range(start, end + 1)):
        s.set_frame(f)
        img = vp.grabFramebuffer()
        if width and height:
            img = img.scaled(width, height, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)
        img.save(os.path.join(folder, "playblast.%04d.%s" % (f, fmt)))
        if progress and not progress(i, end - start + 1):
            break
    vp.hide_overlay = old_overlay
    s.set_frame(keep)
    vp.update()
    mp4 = None
    ff = shutil.which("ffmpeg")
    if ff:
        mp4 = os.path.join(folder, "playblast.mp4")
        cmd = [ff, "-y", "-framerate", str(s.fps), "-start_number", str(start), "-i",
               os.path.join(folder, "playblast.%04d." + fmt)]
        audio = getattr(s, "audio", None)
        if audio and os.path.exists(audio.get("path", "")):
            off = (start - audio.get("offset", 1)) / s.fps
            cmd += ["-ss", "%.3f" % max(off, 0), "-i", audio["path"], "-shortest"]
        cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", mp4]
        try:
            subprocess.run(cmd, capture_output=True, creationflags=0x08000000, timeout=600)
        except Exception as e:
            print("ffmpeg failed:", e)
            mp4 = None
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
