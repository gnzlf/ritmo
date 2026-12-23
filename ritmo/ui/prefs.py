"""Preferences that are not colours: one place to read, change and watch them (the Preferences window edits them,
the time slider, the viewport... read them). Saved with QSettings; RITMO_DEFAULT_THEME=1 (tests) ignores saved values."""
import os

from PySide6 import QtCore

DEFAULTS = {
    "time/height": 46,             # px of the time slider
    "time/keyWidth": 4,            # px of a key mark; 0 = the whole frame
    "time/keyTicks": True,         # draw the keys on the time slider
    "time/numbersOnTop": True,     # frame numbers over the keys
    "time/snap": True,             # whole frames; off: sub-frames when scrubbing and moving keys
    "files/autosave": 5,           # minutes, 0 = off
    "dof/blur": 100,               # % of the cinematic depth of field
    "dof/physical": False,         # the exact blur of the camera's lens instead (Maya / Arnold)
    "geo/hideControls": True,      # Animate on Geometry: control curves out of the way
    "geo/highlight": True,         # ...and the part under the mouse lit up
    "viewport/xrayOpacity": 60,    # % of the geometry drawn with X-Ray on (Maya's is about this)
    "viewport/vsync": False,       # wait for the screen's refresh: off answers the mouse a frame or two sooner
    "mcp/enabled": False,          # Windows > Claude (MCP): Claude may run scripting commands in this window
    "mcp/python": False,           # ...and any Python code
}


class _Prefs(QtCore.QObject):
    changed = QtCore.Signal(str)

    def __init__(self):
        super().__init__()
        self._v = {}
        self._default = os.environ.get("RITMO_DEFAULT_THEME") == "1"

    def _st(self):
        return QtCore.QSettings("toolanim", "toolanim")

    def get(self, key):
        if key not in self._v:
            d = DEFAULTS[key]
            v = d if self._default else self._st().value("prefs/" + key, d)
            if isinstance(d, bool):
                v = v if isinstance(v, bool) else str(v).lower() not in ("false", "0", "")
            elif isinstance(d, int):
                try:
                    v = int(v)
                except (TypeError, ValueError):
                    v = d
            self._v[key] = v
        return self._v[key]

    def set(self, key, value):
        if self.get(key) == value:
            return
        self._v[key] = value
        if not self._default:
            self._st().setValue("prefs/" + key, value)
        self.changed.emit(key)

    def reset(self):
        for k, d in DEFAULTS.items():
            self.set(k, d)


P = _Prefs()
get, set_, changed = P.get, P.set, P.changed
