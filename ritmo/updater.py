"""Auto-update from GitHub Releases.

The app asks https://api.github.com/repos/<repo>/releases/latest (no token needed for a public repo).
If the release tag (vX.Y.Z) is newer than ritmo.__version__ and it has a toolanimSetup-*.exe asset, the user
is offered the update; the installer is downloaded to %LOCALAPPDATA%/toolanim/updates and run with /S /UPDATE,
which waits for the app to close, replaces the files (with a progress window) and relaunches it.
"""
import json
import os
import re
import subprocess
import sys
import threading
import urllib.request

from . import __version__, UPDATE_REPO
from .app_paths import data_dir, frozen

API = "https://api.github.com/repos/%s/releases/latest"
UA = "toolanim-updater"
ASSET_PREFIXES = ("toolanimsetup", "ritmosetup")   # ritmosetup: releases from before the rename


def repo():
    return os.environ.get("RITMO_UPDATE_REPO", UPDATE_REPO)


def parse_version(v):
    nums = re.findall(r"\d+", v or "")
    return tuple(int(x) for x in nums[:3]) + (0,) * (3 - len(nums[:3]))


def latest_release(timeout=6.0):
    """Returns {version, url, name, notes, size} of the newest installer asset, or None."""
    req = urllib.request.Request(API % repo(), headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.load(r)
    for a in d.get("assets", []):
        if a.get("name", "").lower().startswith(ASSET_PREFIXES) and a["name"].lower().endswith(".exe"):
            return {"version": d.get("tag_name", ""), "url": a["browser_download_url"], "name": a["name"],
                    "notes": d.get("body") or "", "size": a.get("size", 0)}
    return None


def is_newer(remote, local=__version__):
    return parse_version(remote) > parse_version(local)


def check_async(callback):
    """callback(info or None, error or None) is called from a worker thread."""
    def work():
        try:
            info = latest_release()
            callback(info if info and is_newer(info["version"]) else None, None)
        except Exception as e:     # offline, rate limit, no releases yet...
            callback(None, e)
    threading.Thread(target=work, daemon=True).start()


def download(info, progress=None):
    folder = os.path.join(data_dir(), "updates")
    os.makedirs(folder, exist_ok=True)
    dst = os.path.join(folder, info["name"])
    req = urllib.request.Request(info["url"], headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r, open(dst + ".part", "wb") as f:
        total = int(r.headers.get("Content-Length") or info.get("size") or 0)
        done = 0
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    os.replace(dst + ".part", dst)
    return dst


def run_installer(path):
    """Start the installer detached (silent update) — the caller then quits the app."""
    flags = 0x00000008 | 0x00000200   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    args = [path, "/S", "/UPDATE", "/PID=%d" % os.getpid()]
    try:   # also leave our job object, so closing the app (or whatever launched it) cannot kill the installer
        subprocess.Popen(args, creationflags=flags | 0x01000000, close_fds=True)
    except OSError:
        subprocess.Popen(args, creationflags=flags, close_fds=True)


def can_self_update():
    return frozen() and sys.platform == "win32"
