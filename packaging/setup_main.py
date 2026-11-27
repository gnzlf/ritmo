"""RitmoSetup.exe — self-contained per-user installer / updater.

RitmoSetup.exe            interactive install (tk window)
RitmoSetup.exe /S         silent install
RitmoSetup.exe /S /UPDATE /PID=1234   wait for Ritmo (pid) to exit, update in place, relaunch Ritmo
"""
import os
import shutil
import subprocess
import sys
import threading
import time
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ritmo.install_support import default_install_dir, register  # noqa: E402

HERE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
PAYLOAD = os.path.join(HERE, "payload.zip")
VERSION = open(os.path.join(HERE, "version.txt")).read().strip() if os.path.exists(os.path.join(HERE, "version.txt")) else "dev"

args = [a.upper() for a in sys.argv[1:]]
SILENT = "/S" in args
UPDATE = "/UPDATE" in args
NOREG = "/NOREG" in args          # tests: no shortcuts / registry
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
        d = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Ritmo")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "install.log"), "a", encoding="utf-8") as f:
            f.write("%s  %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


def install(log_ui):
    def log(m):
        _log_file(m)
        log_ui(m)
    log("Ritmo %s -> %s (update=%s)" % (VERSION, TARGET, UPDATE))
    if PID:
        log("Waiting for Ritmo to close…")
        wait_pid(PID)
        time.sleep(0.5)
    os.makedirs(TARGET, exist_ok=True)
    stage = TARGET + ".new"
    if os.path.exists(stage):
        shutil.rmtree(stage, ignore_errors=True)
    log("Extracting files…")
    with zipfile.ZipFile(PAYLOAD) as z:
        z.extractall(stage)
    # replace the previous version (retry: antivirus / slow process exit can hold files briefly)
    old = TARGET + ".old"
    for _ in range(20):
        try:
            if os.path.exists(old):
                shutil.rmtree(old, ignore_errors=True)
            if os.path.exists(TARGET) and os.listdir(TARGET):
                os.replace(TARGET, old)
            elif os.path.exists(TARGET):
                os.rmdir(TARGET)
            os.replace(stage, TARGET)
            break
        except OSError:
            time.sleep(0.5)
    else:
        raise RuntimeError("Could not replace %s (is Ritmo still running?)" % TARGET)
    shutil.rmtree(old, ignore_errors=True)
    if not NOREG:
        log("Creating shortcuts…")
        register(TARGET, VERSION, desktop=not UPDATE)
    log("Compiling the animation engine (first time only, 1-2 min)…")
    exe = os.path.join(TARGET, "Ritmo.exe")
    subprocess.run([exe, "--warmup"], creationflags=0x08000000)
    log("Done.")
    return exe


def main_silent():
    exe = install(lambda m: None)
    if UPDATE:
        subprocess.Popen([exe], creationflags=0x00000008, close_fds=True)


def main_gui():
    import tkinter as tk
    from tkinter import ttk, messagebox
    root = tk.Tk()
    root.title("Ritmo %s setup" % VERSION)
    root.geometry("460x170")
    root.resizable(False, False)
    tk.Label(root, text="Ritmo %s" % VERSION, font=("Segoe UI", 14, "bold")).pack(pady=(14, 2))
    tk.Label(root, text="Open source animation for Maya rigs\nInstall folder: %s" % TARGET, font=("Segoe UI", 9)).pack()
    status = tk.Label(root, text="", font=("Segoe UI", 9))
    bar = ttk.Progressbar(root, mode="indeterminate", length=400)
    btn = ttk.Button(root, text="Install")
    state = {"exe": None, "err": None}

    def log(m):
        root.after(0, lambda: status.config(text=m))

    def work():
        try:
            state["exe"] = install(log)
        except Exception as e:
            state["err"] = e
        root.after(0, finished)

    def finished():
        bar.stop()
        if state["err"]:
            messagebox.showerror("Ritmo", "Installation failed:\n%s" % state["err"])
            root.destroy(); return
        if messagebox.askyesno("Ritmo", "Ritmo %s is installed.\nLaunch it now?" % VERSION):
            subprocess.Popen([state["exe"]], creationflags=0x00000008, close_fds=True)
        root.destroy()

    def start():
        btn.pack_forget()
        status.pack(pady=4); bar.pack(pady=4); bar.start(12)
        threading.Thread(target=work, daemon=True).start()

    btn.config(command=start)
    btn.pack(pady=14)
    root.mainloop()


if __name__ == "__main__":
    if SILENT:
        main_silent()
    else:
        main_gui()
