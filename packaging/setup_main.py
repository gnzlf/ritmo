"""toolanimSetup.exe — self-contained per-user installer / updater.

toolanimSetup.exe                       interactive install (window)
toolanimSetup.exe /S                    silent install
toolanimSetup.exe /S /UPDATE /PID=1234  update: wait for the app (pid) to exit, install, relaunch it.
                                        Updates always show a small progress window (and errors);
                                        add /QUIET to hide it (tests).
/NOREG  tests: no shortcuts / registry      /D=folder  install folder

Installs older than the rename (Ritmo) are migrated: their folder, shortcuts and uninstall entry are removed.
"""
import os
import shutil
import subprocess
import sys
import threading
import time
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ritmo import APP_NAME, EXE_NAME  # noqa: E402
from ritmo.install_support import default_install_dir, register, remove_legacy  # noqa: E402

HERE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
PAYLOAD = os.path.join(HERE, "payload.zip")
VERSION = open(os.path.join(HERE, "version.txt")).read().strip() if os.path.exists(os.path.join(HERE, "version.txt")) else "dev"

args = [a.upper() for a in sys.argv[1:]]
SILENT = "/S" in args
UPDATE = "/UPDATE" in args
QUIET = "/QUIET" in args
NOREG = "/NOREG" in args
PID = next((int(a.split("=", 1)[1]) for a in args if a.startswith("/PID=")), None)
TARGET = next((a.split("=", 1)[1] for a in sys.argv[1:] if a.upper().startswith("/D=")), None) or default_install_dir()


def wait_pid(pid, timeout=60):
    import ctypes
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x00100000, False, pid)    # SYNCHRONIZE
    if h:
        k.WaitForSingleObject(h, int(timeout * 1000))
        k.CloseHandle(h)


def _log_file(msg):
    try:
        d = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), APP_NAME)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "install.log"), "a", encoding="utf-8") as f:
            f.write("%s  %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


def _swap(stage, target, log):
    """Move stage -> target. Returns the folder actually used (a versioned sibling if target stays locked)."""
    old = target + ".old"
    for i in range(60):            # ~30 s: antivirus / slow exit / an Explorer window can hold the folder
        try:
            if os.path.exists(old):
                shutil.rmtree(old, ignore_errors=True)
            if os.path.exists(target) and os.listdir(target):
                os.replace(target, old)
            elif os.path.exists(target):
                os.rmdir(target)
            os.replace(stage, target)
            shutil.rmtree(old, ignore_errors=True)
            return target
        except OSError as e:
            if i == 0:
                log("Waiting for %s to be free (%s)…" % (target, e.strerror))
            time.sleep(0.5)
    # still locked: install next to it instead of failing; shortcuts are pointed at the new folder
    alt = "%s-%s" % (target, VERSION)
    shutil.rmtree(alt, ignore_errors=True)
    os.replace(stage, alt)
    log("%s is in use: installed to %s" % (target, alt))
    return alt


def install(log_ui):
    def log(m):
        _log_file(m)
        log_ui(m)
    log("%s %s -> %s (update=%s)" % (APP_NAME, VERSION, TARGET, UPDATE))
    if PID:
        log("Waiting for the running app to close…")
        wait_pid(PID)
        time.sleep(0.5)
    os.makedirs(os.path.dirname(TARGET), exist_ok=True)
    stage = TARGET + ".new"
    if os.path.exists(stage):
        shutil.rmtree(stage, ignore_errors=True)
    log("Extracting files…")
    with zipfile.ZipFile(PAYLOAD) as z:
        z.extractall(stage)
    folder = _swap(stage, TARGET, log)
    if not NOREG:
        log("Creating shortcuts…")
        legacy_desktop = remove_legacy(keep=folder)
        register(folder, VERSION, desktop=(not UPDATE) or legacy_desktop)
    log("Compiling the animation engine (first time only, 1-2 min)…")
    exe = os.path.join(folder, EXE_NAME)
    subprocess.run([exe, "--warmup"], creationflags=0x08000000)
    log("Done.")
    return exe


def main_silent():
    exe = install(lambda m: None)
    if UPDATE:
        subprocess.Popen([exe], creationflags=0x00000008, close_fds=True)


def main_gui(auto=False):
    import tkinter as tk
    from tkinter import ttk, messagebox
    root = tk.Tk()
    root.title("%s %s %s" % (APP_NAME, VERSION, "update" if auto else "setup"))
    root.geometry("520x180")
    root.resizable(False, False)
    root.attributes("-topmost", True)
    tk.Label(root, text="%s %s" % (APP_NAME, VERSION), font=("Segoe UI", 14, "bold")).pack(pady=(14, 2))
    tk.Label(root, text=("Updating… %s will reopen when it finishes.\n" % APP_NAME if auto else
                         "Open source animation for Maya rigs\n") + "Install folder: %s" % TARGET,
             font=("Segoe UI", 9)).pack()
    status = tk.Label(root, text="", font=("Segoe UI", 9))
    bar = ttk.Progressbar(root, mode="indeterminate", length=440)
    btn = ttk.Button(root, text="Install")
    state = {"exe": None, "err": None}

    def log(m):
        root.after(0, lambda: status.config(text=m))

    def work():
        try:
            state["exe"] = install(log)
        except Exception as e:
            _log_file("ERROR %r" % e)
            state["err"] = e
        root.after(0, finished)

    def finished():
        bar.stop()
        if state["err"]:
            messagebox.showerror(APP_NAME, "Installation failed:\n%s\n\nClose %s (and any window open in its folder) "
                                           "and run the installer again:\n%s" % (state["err"], APP_NAME, sys.executable))
            root.destroy(); return
        if auto:
            subprocess.Popen([state["exe"]], creationflags=0x00000008, close_fds=True)
        elif messagebox.askyesno(APP_NAME, "%s %s is installed.\nLaunch it now?" % (APP_NAME, VERSION)):
            subprocess.Popen([state["exe"]], creationflags=0x00000008, close_fds=True)
        root.destroy()

    def start():
        btn.pack_forget()
        status.pack(pady=4); bar.pack(pady=4); bar.start(12)
        threading.Thread(target=work, daemon=True).start()

    if auto:
        start()
    else:
        btn.config(command=start)
        btn.pack(pady=14)
    root.mainloop()


if __name__ == "__main__":
    if UPDATE and not QUIET:
        main_gui(auto=True)
    elif SILENT:
        main_silent()
    else:
        main_gui()
