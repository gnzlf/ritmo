"""python tests/test_fast_unlock.py rig.rrig.json : unlocking an attribute locked in the referenced rig (Channel Box >
Unlock Selected, with Maya's "Allow locking and unlocking edits on referenced attributes" on) is instant when its
value is a plain slot of the compiled rig: the result is the same as compiling the rig with the edit, the new
channel moves the rig (also with incremental evaluation), and locking it back removes it. Needs a rig made by the
current exporter (engine data); skipped otherwise."""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import numpy as np
from ritmo.core.scene import Scene

fails = []


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


s = Scene(); s.add_rig(sys.argv[1]); inst = s.rigs[0]
prog = getattr(inst.rig, "prog", None)
if prog is None:
    print("rig without engine data: skipped\nALL OK"); sys.exit(0)
c = prog.compiler
cands = [("%s.%s" % (n["name"], r[0])) for n in c.data["nodes"] if n.get("isControl")
         for r in n.get("channelBox") or [] if r[3] and r[2] == "free" and (n["name"], r[7]) in c.vslots]
if not cands:
    print("no locked plain attribute: skipped\nALL OK"); sys.exit(0)
prog.prepare_partial()


def snap():
    sn = s.snapshot(1)[0]
    return [np.asarray(m).copy() for m in sn["mesh"]], {k: np.asarray(v).copy() for k, v in sn["ctrl"].items()}


def diff(A, B):
    return max([float(np.abs(a - b).max()) for a, b in zip(A[0], B[0])] +
               [float(np.abs(A[1][k] - B[1][k]).max()) for k in A[1]])


moved = None
for cid in cands:                          # one whose value moves something
    base = snap()
    t = time.time()
    ok = s.fast_unlock(0, cid, True)
    dt = time.time() - t
    v0 = float(inst.rig.channels[cid].get())
    inst.static[cid] = v0 + 3.0; s.invalidate()
    after = snap()
    if ok and diff(base, after) > 1e-4:
        moved = (cid, v0, dt, after)
        break
    s.fast_unlock(0, cid, False)
check("an unlocked attribute becomes a channel that moves the rig, without compiling", moved is not None,
      "%s in %.3fs" % (moved[0], moved[2]) if moved else "")
if moved:
    cid, v0, dt, after = moved
    check("instant (no compile)", dt < 0.2, "%.3fs" % dt)
    inst.set_edit("unlock", [cid])
    s.reload_rig(0, edits=inst.engine_edits())
    inst = s.rigs[0]; inst.static[cid] = v0 + 3.0; s.invalidate()
    check("same result as compiling the rig with the edit", diff(after, snap()) < 1e-6)
    inst.set_edit("unlock", [cid], False)
    check("locked back: no longer a channel", s.fast_unlock(0, cid, False) and cid not in inst.rig.channels)
print("ALL OK" if not fails else "FAILED %s" % fails)
