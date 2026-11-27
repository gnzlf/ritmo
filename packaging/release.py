"""Publish a release from this PC:  .venv\Scripts\python packaging\release.py [--notes "text"]

Builds dist/toolanimSetup-<version>.exe (if missing) and creates GitHub release v<version> with gh.
Bump ritmo/__init__.py __version__ first. (Alternatively push a tag vX.Y.Z and let the GitHub workflow build it.)
"""
import argparse, os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from ritmo import __version__, UPDATE_REPO  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--notes", default="")
ap.add_argument("--repo", default=os.environ.get("RITMO_UPDATE_REPO", UPDATE_REPO))
a = ap.parse_args()
exe = os.path.join(ROOT, "dist", "toolanimSetup-%s.exe" % __version__)
if not os.path.exists(exe):
    subprocess.check_call([sys.executable, os.path.join(ROOT, "packaging", "build.py")])
cmd = ["gh", "release", "create", "v" + __version__, exe, "--repo", a.repo, "--title", "toolanim " + __version__]
cmd += ["--notes", a.notes] if a.notes else ["--generate-notes"]
print(">", " ".join(cmd))
subprocess.check_call(cmd, cwd=ROOT)
