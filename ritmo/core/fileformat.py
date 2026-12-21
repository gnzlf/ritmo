"""Versions of the .toolanim scene file, and how an older file is brought up to date when it is opened.

When the file format changes:
1. raise SCENE_VERSION by one;
2. add a function `_to_<new version>(data)` that changes an older file's data in place, and register it in STEPS;
3. add a scene saved by the old version to tests/data and check it opens (tests/test_fileformat.py).

A file is never changed on disk by opening it: only the data read from it.
"""
from .. import crashlog

SCENE_VERSION = 1                  # what this toolanim writes

# version reached -> function that brings a file of the version before it up to it
STEPS = {}


def migrate(data):
    """Bring the data of an opened scene up to SCENE_VERSION. Returns a list of messages for the user
    (empty when nothing worth telling happened)."""
    notes = []
    v = int(data.get("version", 1) or 1)
    if v > SCENE_VERSION:
        by = data.get("savedBy") or "a newer version"
        notes.append("This scene was saved by toolanim %s (file version %d; this toolanim reads up to %d). "
                     "Things added since may be missing: update toolanim before saving over it." % (by, v, SCENE_VERSION))
        crashlog.warn("scene file version %d is newer than %d" % (v, SCENE_VERSION), exc=False)
        return notes
    while v < SCENE_VERSION:
        step = STEPS.get(v + 1)
        if step is not None:
            step(data)
        v += 1
        data["version"] = v
    return notes


def stamp(data):
    """What every saved scene carries: its file version and the toolanim that wrote it."""
    from .. import __version__
    data["version"] = SCENE_VERSION
    data["savedBy"] = __version__
    return data
