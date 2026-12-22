"""python tests/test_cycles_find.py : looking for Blender (Render View / Cycles) works on every system, with or
without Blender installed (it used to fail on Linux before finding it). Prints ALL OK / FAILED."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from ritmo.cycles import client as cy

fails = []
try:
    exe = cy.find_blender()
    print("find_blender:", exe)
    if exe is not None and not os.path.exists(exe):
        fails.append("find_blender gave a path that does not exist: %s" % exe)
except Exception as e:
    import traceback
    traceback.print_exc()
    fails.append("find_blender raised %s" % type(e).__name__)
print("ALL OK" if not fails else "FAILED %s" % fails)
