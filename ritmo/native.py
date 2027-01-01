"""The Rust module (native/, installed as `toolanim_native`), or None: everything has a Python version and works
without it, only slower. TOOLANIM_NO_NATIVE=1 turns it off (to compare, or to rule it out when something looks odd)."""
import os

API = 1                          # native/src/lib.rs: a module built for another version of toolanim is not used


def _load():
    if os.environ.get("TOOLANIM_NO_NATIVE"):
        return None, "off (TOOLANIM_NO_NATIVE)"
    try:
        import toolanim_native as m
    except ImportError as e:
        return None, "not installed (%s)" % e
    if getattr(m, "API", None) != API:
        return None, "other version (%s, needs %s)" % (getattr(m, "API", None), API)
    return m, "on"


mod, status = _load()
