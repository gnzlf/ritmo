"""python tests/test_crashlog.py rig.rrig.json : error log, emergency copy after an error in the UI, a hard exit noticed
at the next start (with its newest saved copy), print() captured, repeated warnings written only a few times."""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
tmp = tempfile.mkdtemp()
os.environ["RITMO_LOG_DIR"] = os.path.join(tmp, "logs")
os.environ.setdefault("RITMO_NO_DIALOGS", "1")

CHILD = r'''
import os, sys
sys.path.insert(0, %r)
from PySide6 import QtCore, QtWidgets
from ritmo import crashlog
crashlog.setup()
from ritmo.ui import main_window as mw
app = QtWidgets.QApplication(sys.argv)
w = mw.MainWindow()
crashlog.attach(w)
crashlog.mark_running(None)
w.load_rig(%r)
w.scene.save(%r)
crashlog.mark_running(w.scene.path)
print("hello from print")
for i in range(10):
    try:
        raise ValueError("boom %%d" %% i)
    except ValueError:
        crashlog.warn("repeated problem: %%d" %% i)
def bad():
    raise RuntimeError("error inside a Qt slot")
QtCore.QTimer.singleShot(0, bad)
QtCore.QTimer.singleShot(300, lambda: os._exit(3))      # a hard exit: no normal close
app.exec()
'''


def check(name, ok):
    print("%-48s %s" % (name, "OK" if ok else "FAILED"))
    return ok


def main():
    rig = sys.argv[1]
    scene = os.path.join(tmp, "shot.toolanim")
    r = subprocess.run([sys.executable, "-c", CHILD % (ROOT, rig, scene)], env=dict(os.environ), capture_output=True,
                       text=True, timeout=300)
    from ritmo import crashlog
    text = open(crashlog.log_path(), encoding="utf-8").read()
    oks = [check("hard exit code", r.returncode == 3),
           check("error in a slot written with its stack", "error inside a Qt slot" in text and "Traceback" in text),
           check("print() captured", "hello from print" in text),
           check("repeated warning written 3 times only", text.count("repeated problem") == 3),
           check("crash.log written", os.path.exists(os.path.join(crashlog.log_dir(), "crash.log")))]
    em = os.path.join(tmp, "autosave", "shot_emergency.toolanim")
    oks.append(check("emergency copy saved", os.path.exists(em) and os.path.getsize(em) > 0))
    info = crashlog.last_crash()
    oks.append(check("next start notices the hard exit", info is not None and info["scene"] == scene))
    oks.append(check("newest saved copy offered", bool(info) and info["copies"][:1] == [em]))
    crashlog.mark_closed()
    oks.append(check("normal close leaves nothing to recover", crashlog.last_crash() is None))
    print("ALL OK" if all(oks) else "FAILED")
    if not all(oks):
        print(r.stdout[-3000:], r.stderr[-3000:])
    return 0 if all(oks) else 1


if __name__ == "__main__":
    sys.exit(main())
