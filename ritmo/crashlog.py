"""Error log, crash report and emergency save.

- Every Python error and every `crashlog.warn(...)` goes to <data dir>/logs/toolanim.log (5 files of 2 MB).
- A hard crash (OpenGL driver, numba, Qt) cannot be caught: `faulthandler` writes the stack to crash.log,
  and a marker file left behind tells the next start that toolanim did not close normally.
- An error in the UI does not close toolanim: the scene is saved to an emergency copy and the user is told once.
"""
import faulthandler
import json
import logging
import logging.handlers
import os
import sys
import threading
import time
import traceback

from .app_paths import data_dir

log = logging.getLogger("toolanim")
_state = {"window": None, "told": 0.0, "saved": 0.0, "fault": None}
_seen = {}                  # warn(): how many times each message was written
REPEAT = 3                  # the same problem is written this many times, then counted only
TELL_EVERY = 120.0          # seconds between two error dialogs
SAVE_EVERY = 60.0           # seconds between two emergency saves


def log_dir():
    d = os.environ.get("RITMO_LOG_DIR") or os.path.join(data_dir(), "logs")
    os.makedirs(d, exist_ok=True)
    return d


def log_path():
    return os.path.join(log_dir(), "toolanim.log")


def _marker():
    return os.path.join(log_dir(), "running.json")


def setup():
    """Start logging and crash catching. Safe to call more than once."""
    if log.handlers:
        return
    from . import __version__
    log.setLevel(logging.INFO)
    h = logging.handlers.RotatingFileHandler(log_path(), maxBytes=2_000_000, backupCount=4, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(h)
    log.info("start toolanim %s, python %s, %s", __version__, sys.version.split()[0], sys.platform)
    try:
        _state["fault"] = open(os.path.join(log_dir(), "crash.log"), "a", encoding="utf-8")
        _state["fault"].write("\n--- start %s %s\n" % (__version__, time.strftime("%Y-%m-%d %H:%M:%S")))
        _state["fault"].flush()
        faulthandler.enable(_state["fault"], all_threads=True)
    except OSError:
        pass
    sys.stdout = _Tee(sys.stdout, logging.INFO)
    sys.stderr = _Tee(sys.stderr, logging.WARNING)
    sys.excepthook = _excepthook
    threading.excepthook = lambda a: _excepthook(a.exc_type, a.exc_value, a.exc_traceback, a.thread)


_busy = threading.local()


class _Tee:
    """print() output also goes to the log: the installed app has no console to show it."""
    def __init__(self, stream, level):
        self.stream, self.level, self.buf = stream, level, ""

    def write(self, text):
        if self.stream is not None:
            try:
                self.stream.write(text)
            except Exception:
                pass
        if getattr(_busy, "on", False):         # the log itself reporting a problem: do not loop
            return len(text)
        self.buf += text
        _busy.on = True
        try:
            while "\n" in self.buf:
                line, self.buf = self.buf.split("\n", 1)
                if line.strip():
                    log.log(self.level, "%s", line.rstrip())
        finally:
            _busy.on = False
        return len(text)

    def flush(self):
        if self.stream is not None:
            try:
                self.stream.flush()
            except Exception:
                pass

    def isatty(self):
        return False

    def __getattr__(self, name):
        return getattr(self.stream, name)


def warn(what, exc=True):
    """Write a handled problem to the log (with its stack when called inside `except`).
    A problem met every frame is written only the first few times."""
    key = what.split(":")[0]
    n = _seen[key] = _seen.get(key, 0) + 1
    if n > REPEAT:
        return
    if n == REPEAT:
        what += "  (seen %d times: not written again this session)" % n
    if exc and sys.exc_info()[0] is not None:
        log.warning("%s\n%s", what, traceback.format_exc().rstrip())
    else:
        log.warning("%s", what)


def _excepthook(typ, value, tb, thread=None):
    if issubclass(typ, KeyboardInterrupt):
        return sys.__excepthook__(typ, value, tb)
    text = "".join(traceback.format_exception(typ, value, tb))
    log.error("unhandled error%s\n%s", (" in thread %s" % thread.name) if thread else "", text.rstrip())
    sys.__excepthook__(typ, value, tb)
    if thread is None or thread is threading.main_thread():
        _after_error(text)


# --------------------------------------------------------------------------- the window
def attach(window):
    """The main window: its scene is what the emergency save keeps."""
    _state["window"] = window


def emergency_save():
    """Save the open scene to an emergency copy (not over the user's file). Returns its path or None."""
    w = _state["window"]
    sc = getattr(w, "scene", None)
    if sc is None or not getattr(sc, "rigs", None):
        return None
    from .core import tools
    p = tools.autosave_path(sc.path, 0).replace("_autosave_0", "_emergency")
    try:
        sc.save(p, set_path=False)
        log.info("emergency copy saved: %s", p)
        return p
    except Exception:
        warn("emergency save failed")
        return None


def _after_error(text):
    now = time.time()
    saved = None
    if now - _state["saved"] > SAVE_EVERY:
        _state["saved"] = now
        saved = emergency_save()
    w = _state["window"]
    if w is None or os.environ.get("RITMO_NO_DIALOGS"):
        return
    try:
        w.status.showMessage("An error happened (written to %s)" % log_path(), 8000)
    except Exception:
        pass
    if now - _state["told"] < TELL_EVERY:
        return
    _state["told"] = now
    from PySide6 import QtWidgets
    m = QtWidgets.QMessageBox(w)
    m.setIcon(QtWidgets.QMessageBox.Warning)
    m.setWindowTitle("toolanim error")
    m.setText("Something went wrong. toolanim is still open, but save your work soon.")
    m.setInformativeText(("A copy of your scene was saved to:\n%s\n\n" % saved if saved else "")
                         + "The details are in:\n%s" % log_path())
    m.setDetailedText(text[-6000:])
    m.setModal(False)
    m.show()


# --------------------------------------------------------------------------- unclean exit
def mark_running(scene_path=None):
    """Remember that toolanim is open (and with which scene); `mark_closed` removes it."""
    try:
        with open(_marker(), "w", encoding="utf-8") as f:
            json.dump({"pid": os.getpid(), "scene": scene_path or "", "time": time.time()}, f)
    except OSError:
        pass


def mark_closed():
    try:
        os.remove(_marker())
    except OSError:
        pass
    log.info("closed normally")


def _alive(pid):
    if pid == os.getpid():
        return False
    try:
        if sys.platform == "win32":
            import ctypes
            h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))      # QUERY_LIMITED_INFORMATION
            if not h:
                return False
            code = ctypes.c_ulong()
            ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
            ctypes.windll.kernel32.CloseHandle(h)
            return code.value == 259                                            # STILL_ACTIVE
        os.kill(int(pid), 0)
        return True
    except Exception:
        return False


def last_crash():
    """When the last session did not close normally: {'scene', 'copies': newest first}. Else None."""
    try:
        with open(_marker(), encoding="utf-8") as f:
            info = json.load(f)
    except (OSError, ValueError):
        return None
    if _alive(info.get("pid", 0)):
        return None                      # another toolanim is open right now
    from .core import tools
    scene = info.get("scene") or None
    folder = os.path.dirname(tools.autosave_path(scene, 0))
    base = os.path.splitext(os.path.basename(scene))[0] if scene else "untitled"
    copies = [os.path.join(folder, f) for f in os.listdir(folder)
              if f.startswith(base + "_") and ("_autosave_" in f or "_emergency" in f)] if os.path.isdir(folder) else []
    copies.sort(key=os.path.getmtime, reverse=True)
    log.warning("the last session did not close normally (scene %s)", scene)
    return {"scene": scene, "copies": copies, "time": info.get("time", 0)}


def offer_recovery(window):
    """After an unclean exit: say so, and offer to open the newest saved copy."""
    info = last_crash()
    if info is None or os.environ.get("RITMO_NO_DIALOGS"):
        return info
    from PySide6 import QtWidgets
    m = QtWidgets.QMessageBox(window)
    m.setIcon(QtWidgets.QMessageBox.Warning)
    m.setWindowTitle("toolanim closed unexpectedly")
    m.setText("toolanim did not close normally last time.")
    newest = info["copies"][0] if info["copies"] else None
    txt = ("Scene: %s\n" % info["scene"]) if info["scene"] else ""
    if newest:
        txt += "Newest saved copy: %s (%s)\n" % (os.path.basename(newest),
                                                time.strftime("%H:%M %d/%m", time.localtime(os.path.getmtime(newest))))
    m.setInformativeText(txt + "\nThe details are in:\n%s" % log_dir())
    openb = m.addButton("Open Saved Copy", QtWidgets.QMessageBox.AcceptRole) if newest else None
    m.addButton("Open Log Folder", QtWidgets.QMessageBox.HelpRole)
    m.addButton("Close", QtWidgets.QMessageBox.RejectRole)
    m.exec()
    if openb is not None and m.clickedButton() is openb:
        window.open_scene(newest)
    elif m.buttonRole(m.clickedButton()) == QtWidgets.QMessageBox.HelpRole:
        from PySide6 import QtCore, QtGui
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(log_dir()))
    return info
