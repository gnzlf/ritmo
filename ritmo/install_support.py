"""Windows per-user install helpers (no admin): shortcuts, uninstall entry, .ritmo association."""
import os
import subprocess
import sys

APP_NAME = "Ritmo"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Ritmo"


def default_install_dir():
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    return os.path.join(base, "Programs", "Ritmo")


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


def shortcut_paths():
    return [os.path.join(_shell_folder("Programs"), "Ritmo.lnk"), os.path.join(_shell_folder("Desktop"), "Ritmo.lnk")]


def register(install_dir, version, desktop=True):
    import winreg
    exe = os.path.join(install_dir, "Ritmo.exe")
    lnks = shortcut_paths()
    make_shortcut(lnks[0], exe, install_dir, "Ritmo animation")
    if desktop:
        make_shortcut(lnks[1], exe, install_dir, "Ritmo animation")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
        for name, val in (("DisplayName", "Ritmo"), ("DisplayVersion", version), ("Publisher", "Ritmo (open source)"),
                          ("InstallLocation", install_dir), ("DisplayIcon", exe),
                          ("UninstallString", '"%s" --uninstall' % exe), ("URLInfoAbout", "https://github.com/")):
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, val)
        winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)
    # .ritmo scene association (per user)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\.ritmo") as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "Ritmo.Scene")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\Ritmo.Scene\shell\open\command") as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, '"%s" "%%1"' % exe)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\Ritmo.Scene\DefaultIcon") as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, exe + ",0")


def unregister():
    import winreg
    for lnk in shortcut_paths():
        try:
            os.remove(lnk)
        except OSError:
            pass
    for key in (UNINSTALL_KEY, r"Software\Classes\Ritmo.Scene\shell\open\command", r"Software\Classes\Ritmo.Scene\shell\open",
                r"Software\Classes\Ritmo.Scene\shell", r"Software\Classes\Ritmo.Scene\DefaultIcon", r"Software\Classes\Ritmo.Scene",
                r"Software\Classes\.ritmo"):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        except OSError:
            pass


def uninstall_from_app():
    """`Ritmo.exe --uninstall`: remove registration, then delete the install folder after we exit."""
    import ctypes
    install_dir = os.path.dirname(os.path.abspath(sys.executable))
    if ctypes.windll.user32.MessageBoxW(0, "Uninstall Ritmo from\n%s ?\n\nYour scenes and poses are kept." % install_dir,
                                        "Ritmo", 0x24) != 6:
        return
    unregister()
    cmd = 'ping 127.0.0.1 -n 3 >nul & rmdir /s /q "%s"' % install_dir
    subprocess.Popen(["cmd", "/c", cmd], creationflags=0x08000000, close_fds=True, cwd=os.path.dirname(install_dir))
