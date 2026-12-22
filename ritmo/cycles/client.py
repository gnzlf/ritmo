"""toolanim's side of the Cycles process: finding Blender, starting it, talking to it without blocking the UI."""
import glob
import os
import queue
import re
import secrets
import shutil
import subprocess
import sys
import threading
from multiprocessing.connection import Listener

import numpy as np
from PySide6 import QtCore

MIN_VERSION = (4, 2)


def pack(a, dtype):
    a = np.ascontiguousarray(a, dtype)
    return (a.dtype.str, a.shape, a.tobytes())


def _version(path):
    m = re.search(r"(\d+)\.(\d+)", os.path.basename(os.path.dirname(path)))
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def find_blender():
    """The Blender to use: the one chosen by hand, else the newest installed. None when there is none."""
    own = os.environ.get("RITMO_BLENDER") or QtCore.QSettings("toolanim", "toolanim").value("cycles/blender", "")
    if own and os.path.exists(own):
        return own
    found = []
    for base in {os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramW6432") or ""}:
        if base:
            found += glob.glob(os.path.join(base, "Blender Foundation", "Blender*", "blender.exe"))
    if sys.platform != "win32":             # Linux: distribution packages, Steam/snap/flatpak-free tarballs in ~ or /opt
        found += glob.glob("/opt/blender*/blender") + glob.glob(os.path.expanduser("~/blender*/blender"))
    found = [p for p in found if _version(p) >= MIN_VERSION or _version(p) == (0, 0)]
    return max(found, key=_version) if found else shutil.which("blender")


class Client(QtCore.QObject):
    """One Cycles process. Signals arrive in the UI thread."""
    ready = QtCore.Signal(dict)
    image = QtCore.Signal(dict)
    failed = QtCore.Signal(str, bool)        # text, the process is gone

    def __init__(self, parent=None):
        super().__init__(parent)
        self.proc = None
        self.out = queue.Queue()
        self.stopping = False

    def start(self, blender):
        key = secrets.token_bytes(24)
        self.listener = Listener(("127.0.0.1", 0), authkey=key)      # this computer only, with a one-time key
        env = dict(os.environ, TOOLANIM_CYCLES_PORT=str(self.listener.address[1]), TOOLANIM_CYCLES_KEY=key.hex())
        for k in ("PYTHONHOME", "PYTHONPATH", "QT_PLUGIN_PATH"):
            env.pop(k, None)
        worker = os.path.join(os.path.dirname(os.path.abspath(__file__)), "worker.py")
        self.proc = subprocess.Popen([blender, "-b", "--factory-startup", "-noaudio", "-P", worker], env=env,
                                     stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.log = []
        threading.Thread(target=self._drain, daemon=True).start()
        threading.Thread(target=self._run, daemon=True).start()

    def _drain(self):
        for line in self.proc.stdout:
            self.log.append(line.decode("utf-8", "replace").rstrip())
            del self.log[:-40]
        if not self.stopping:                                        # ended before or after connecting
            self.stopping = True
            self._emit(self.failed, "Cycles stopped.\n" + "\n".join(self.log[-8:]), True)
            try:
                self.listener.close()
            except OSError:
                pass

    def _emit(self, sig, *a):
        try:
            sig.emit(*a)
        except RuntimeError:
            pass                                                     # the window was closed meanwhile

    def _run(self):
        try:
            conn = self.listener.accept()
        except Exception:
            return
        finally:
            try:
                self.listener.close()
            except OSError:
                pass
        threading.Thread(target=self._send, args=(conn,), daemon=True).start()
        while True:
            try:
                m = conn.recv()
            except (EOFError, OSError):
                return
            if m["op"] == "ready":
                self._emit(self.ready, m)
            elif m["op"] == "image":
                self._emit(self.image, m)
            else:
                self._emit(self.failed, m["text"], m["op"] == "fatal")

    def _send(self, conn):
        while True:
            m = self.out.get()
            try:
                conn.send(m)
            except (OSError, ValueError):
                return
            if m["op"] == "quit":
                return

    def send(self, msg):
        self.out.put(msg)

    def stop(self):
        if self.proc is None or self.stopping:
            return
        self.stopping = True
        self.out.put({"op": "quit"})
        p = self.proc

        def wait():
            try:
                p.wait(2.0)
            except subprocess.TimeoutExpired:
                p.kill()                                             # in the middle of a long picture
        threading.Thread(target=wait, daemon=True).start()
