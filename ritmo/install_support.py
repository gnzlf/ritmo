"""Windows per-user install helpers (no admin): shortcuts, uninstall entry, scene file association,
and migration of installs made before the rename (Ritmo -> toolanim)."""
import glob
import os
import shutil
import subprocess
import sys

from . import APP_NAME, EXE_NAME, SCENE_EXT

UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\%s" % APP_NAME
PROG_ID = APP_NAME + ".Scene"
LEGACY_NAME = "Ritmo"


def _programs_dir():
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    return os.path.join(base, "Programs")


def default_install_dir():
    return os.path.join(_programs_dir(), APP_NAME)


def _shell_folder(name):
    ps = "[Environment]::GetFolderPath('%s')" % name
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                         creationflags=0x08000000)
    return out.stdout.strip()


def make_shortcut(lnk, target, workdir, desc=""):
    os.makedirs(os.path.dirname(lnk), exist_ok=True)
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%s');$s.TargetPath='%s';"
          "$s.WorkingDirectory='%s';$s.Description='%s';$s.IconLocation='%s,0';$s.Save()") % (
        lnk.replace("'", "''"), target.replace("'", "''"), workdir.replace("'", "''"), desc, target.replace("'", "''"))
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], creationflags=0x08000000)


def shortcut_paths(name=APP_NAME):
    return [os.path.join(_shell_folder("Programs"), name + ".lnk"), os.path.join(_shell_folder("Desktop"), name + ".lnk")]


def _set(winreg, path, values):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as k:
        for name, val in values:
            if isinstance(val, int):
                winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, val)
            else:
                winreg.SetValueEx(k, name, 0, winreg.REG_SZ, val)


def register(install_dir, version, desktop=True):
    import winreg
    exe = os.path.join(install_dir, EXE_NAME)
    lnks = shortcut_paths()
    make_shortcut(lnks[0], exe, install_dir, APP_NAME + " animation")
    if desktop or os.path.exists(lnks[1]):
        make_shortcut(lnks[1], exe, install_dir, APP_NAME + " animation")
    _set(winreg, UNINSTALL_KEY, [("DisplayName", APP_NAME), ("DisplayVersion", version),
                                 ("Publisher", APP_NAME + " (open source)"), ("InstallLocation", install_dir),
                                 ("DisplayIcon", exe), ("UninstallString", '"%s" --uninstall' % exe),
                                 ("URLInfoAbout", "https://github.com/"), ("NoModify", 1), ("NoRepair", 1)])
    # scene association (per user): new .toolanim scenes and older .ritmo ones
    for ext in (SCENE_EXT, ".ritmo"):
        _set(winreg, r"Software\Classes\%s" % ext, [("", PROG_ID)])
    _set(winreg, r"Software\Classes\%s\shell\open\command" % PROG_ID, [("", '"%s" "%%1"' % exe)])
    _set(winreg, r"Software\Classes\%s\DefaultIcon" % PROG_ID, [("", exe + ",0")])


def _delete_keys(winreg, keys):
    for key in keys:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        except OSError:
            pass


def _prog_id_keys(pid):
    c = r"Software\Classes\%s" % pid
    return [c + r"\shell\open\command", c + r"\shell\open", c + r"\shell", c + r"\DefaultIcon", c]


def unregister():
    import winreg
    for lnk in shortcut_paths():
        try:
            os.remove(lnk)
        except OSError:
            pass
    _delete_keys(winreg, [UNINSTALL_KEY] + _prog_id_keys(PROG_ID) +
                 [r"Software\Classes\%s" % SCENE_EXT, r"Software\Classes\.ritmo"])


def remove_legacy(keep=None):
    """Remove what installs from before the rename left behind (shortcuts, uninstall entry, file association,
    install folder) and older side-by-side folders. Returns True if the old install had a desktop shortcut."""
    had_desktop = False
    try:
        import winreg
        for i, lnk in enumerate(shortcut_paths(LEGACY_NAME)):
            if os.path.exists(lnk):
                had_desktop = had_desktop or i == 1
                try:
                    os.remove(lnk)
                except OSError:
                    pass
        _delete_keys(winreg, [r"Software\Microsoft\Windows\CurrentVersion\Uninstall\%s" % LEGACY_NAME] +
                     _prog_id_keys(LEGACY_NAME + ".Scene"))
    except Exception:
        pass
    keep = os.path.normcase(os.path.abspath(keep)) if keep else None
    cands = [os.path.join(_programs_dir(), LEGACY_NAME + s) for s in ("", ".new", ".old")]
    cands += glob.glob(os.path.join(_programs_dir(), LEGACY_NAME + "-*"))
    cands += glob.glob(os.path.join(_programs_dir(), APP_NAME + "-*"))     # side-by-side installs of locked updates
    for d in cands:
        if os.path.isdir(d) and os.path.normcase(os.path.abspath(d)) != keep:
            shutil.rmtree(d, ignore_errors=True)
    return had_desktop


def uninstall_from_app():
    """`toolanim.exe --uninstall`: remove registration, then delete the install folder after we exit."""
    import ctypes
    install_dir = os.path.dirname(os.path.abspath(sys.executable))
    if ctypes.windll.user32.MessageBoxW(0, "Uninstall %s from\n%s ?\n\nYour scenes and poses are kept." % (APP_NAME, install_dir),
                                        APP_NAME, 0x24) != 6:
        return
    unregister()
    cmd = 'ping 127.0.0.1 -n 3 >nul & rmdir /s /q "%s"' % install_dir
    subprocess.Popen(["cmd", "/c", cmd], creationflags=0x08000000, close_fds=True, cwd=os.path.dirname(install_dir))
