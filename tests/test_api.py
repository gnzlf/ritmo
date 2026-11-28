"""python tests/test_api.py rig.rrig.json : the scripting API without the window."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import toolanim as ta
from ritmo.core.scene import Scene

fails = []
def check(name, cond, extra=""):
    print("%-52s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)

ta.attach(Scene())
ns = ta.load_rig(sys.argv[1])
check("load_rig returns the namespace", ns in ta.rigs(), ns)
ctrls = ta.controls()
check("controls listed as ns:Control", ctrls and all(c.startswith(ns + ":") for c in ctrls), "%d controls" % len(ctrls))
c = next(x for x in ctrls if "rotateX" in ta.attributes(x))
check("wildcard filter", all("_L" in x for x in ta.controls(pattern="*_L")))
ta.select(c)
check("select / selected", ta.selected() == [c])
ta.set_frame(10)
ta.set_key(c + ".rx", value=30)
check("set_key with value (degrees)", abs(ta.get_attr(c + ".rotateX") - 30) < 1e-6, "%.4f" % ta.get_attr(c + ".rotateX"))
ta.set_key(c + ".rx", frame=20, value=-10, tangent="linear")
check("keyframes", [(round(t), round(v, 4)) for t, v, i, o in ta.keyframes(c + ".rx")] == [(10, 30.0), (20, -10.0)])
check("get_attr at a frame (interpolated)", abs(ta.get_attr(c + ".rx", frame=15) - 15) < 1e-6, "%.3f" % ta.get_attr(c + ".rx", frame=15))
check("key_times of the selection", ta.key_times() == [10, 20])
ta.shift_keys(c + ".rx", 5)
check("shift_keys", ta.key_times(c) == [15, 25])
ta.undo()
check("undo restores", ta.key_times(c) == [10, 20])
with ta.undo_chunk():
    ta.set_key(c + ".rx", frame=30, value=5)
    ta.set_key(c + ".rx", frame=40, value=6)
ta.undo()
check("undo_chunk is one step", ta.key_times(c) == [10, 20])
ta.set_frame(1)
check("next_key", ta.next_key() == 10 and ta.current_frame() == 10)
lay = ta.add_layer("fix")
check("add_layer / active_layer", ta.active_layer() == "fix" and "fix" in ta.layers())
ta.set_key(c + ".rx", frame=10, value=40)
check("key on a layer adds on top", abs(ta.get_attr(c + ".rx", frame=10) - 40) < 1e-6)
ta.set_layer_weight("fix", 0.0)
check("layer weight 0 -> base value", abs(ta.get_attr(c + ".rx", frame=10) - 30) < 1e-6, "%.3f" % ta.get_attr(c + ".rx", frame=10))
ta.set_active_layer("Base")
p = ta.world_position(c, 10)
check("world_position", len(p) == 3)
try:
    ta.get_attr(ns + ":NoSuchControl.rx"); check("bad name raises ToolanimError", False)
except ta.ToolanimError as e:
    check("bad name raises ToolanimError", True, str(e)[:60])
pose = ta.get_pose(c)
check("get_pose", any(k.endswith(".rotateX") for k in pose))
ta.bake(c + ".ry", 1, 5)
check("bake", ta.key_times(c + ".ry") == [1, 2, 3, 4, 5])
check("help / commands", len(ta.commands()) > 60 and "set_key" in ta.commands("Keys"), "%d commands" % len(ta.commands()))
tmp = os.path.join(tempfile.mkdtemp(), "api.toolanim")
ta.save_scene(tmp)
check("save_scene", os.path.exists(tmp))
md = ta.reference_markdown()
check("reference markdown lists every command", all(("ta.%s(" % n) in md for n in ta.commands()))
# the example scripts run as they are (headless: the shelf example needs the window)
import glob, runpy, sys as _sys
_sys.modules["toolanim"] = ta
ex_dir = os.path.join(os.path.dirname(__file__), "..", "examples", "scripts")
ta.select(c)
for f in sorted(glob.glob(os.path.join(ex_dir, "*.py"))):
    if "shelf" in f:
        continue
    try:
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()):
            runpy.run_path(f, run_name="__main__")
        check("example " + os.path.basename(f), True)
    except Exception as e:
        check("example " + os.path.basename(f), False, repr(e)[:80])
print("ALL OK" if not fails else "FAILED: %s" % fails)
