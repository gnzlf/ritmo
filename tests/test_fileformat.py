"""python tests/test_fileformat.py : scene file versions. A saved scene carries its version and the toolanim that wrote it;
an older file is brought up to date step by step; a file from a newer toolanim opens with a warning."""
import gzip
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ritmo import __version__  # noqa: E402
from ritmo.core import fileformat  # noqa: E402
from ritmo.core.scene import Scene  # noqa: E402

fails = []


def check(name, ok):
    print("%-50s %s" % (name, "OK" if ok else "FAIL"))
    if not ok:
        fails.append(name)


tmp = tempfile.mkdtemp()
p = os.path.join(tmp, "a.toolanim")
sc = Scene()
sc.fps, sc.start, sc.end = 25.0, 5, 50
sc.save(p)
with gzip.open(p, "rt", encoding="utf-8") as f:
    d = json.load(f)
check("saved with its file version", d.get("version") == fileformat.SCENE_VERSION)
check("saved with the toolanim version", d.get("savedBy") == __version__)
sc2 = Scene(); sc2.load(p)
check("opens again, nothing to tell", sc2.load_problems == [] and (sc2.fps, sc2.start, sc2.end) == (25.0, 5, 50))

# a file from a newer toolanim
d2 = dict(d, version=fileformat.SCENE_VERSION + 1, savedBy="99.0.0")
p2 = os.path.join(tmp, "newer.toolanim")
with open(p2, "w", encoding="utf-8") as f:
    json.dump(d2, f)
sc3 = Scene(); sc3.load(p2)
check("newer file: opens with a warning", len(sc3.load_problems) == 1 and "99.0.0" in sc3.load_problems[0])
check("newer file: the rest still read", (sc3.fps, sc3.start, sc3.end) == (25.0, 5, 50))

# an older file brought up by registered steps, in order
seen = []
saved_steps, saved_v = dict(fileformat.STEPS), fileformat.SCENE_VERSION
try:
    fileformat.SCENE_VERSION = saved_v + 2
    fileformat.STEPS[saved_v + 1] = lambda data: seen.append(("a", data["version"]))
    fileformat.STEPS[saved_v + 2] = lambda data: seen.append(("b", data["version"]))
    data = {"version": saved_v}
    notes = fileformat.migrate(data)
    check("older file: every step runs in order", seen == [("a", saved_v), ("b", saved_v + 1)])
    check("older file: ends at the current version", data["version"] == saved_v + 2 and notes == [])
finally:
    fileformat.SCENE_VERSION = saved_v
    fileformat.STEPS.clear(); fileformat.STEPS.update(saved_steps)
check("file without a version counts as 1", fileformat.migrate({}) == [])

print("ALL OK" if not fails else "FAILED %s" % fails)
sys.exit(1 if fails else 0)
