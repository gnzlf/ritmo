"""python tests/test_shape_visibility.py rig.rrig.json : controls the rig hides through their curve shape (Advanced
Skeleton's IK hybrid spine controls: shape visibility = average of "IK on", "hybrid vis on" and -0.5) are hidden in
toolanim too. Uses a copy of an Advanced Skeleton rig with the shape connections added (older exports lack them).
Prints ALL OK / FAILED."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from ritmo.core.scene import Scene  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


def main():
    src = sys.argv[1]
    d = json.load(open(src))
    N = {n["name"]: n for n in d["nodes"]}
    pma = "FKIKBlendSpineHybridVisPMA_M"
    shapes = [n for n in N if n.startswith("IKhybridSpine") and N[n]["type"] == "nurbsCurve"]
    if pma not in N or not shapes:
        print("not an Advanced Skeleton rig with a hybrid spine: skipped\nALL OK")
        return
    d["connections"] += [[pma, "output1D", -1, sh, "visibility", -1] for sh in shapes]
    tmp = tempfile.mkdtemp(prefix="shapevis_")
    out = os.path.join(tmp, os.path.basename(src))
    json.dump(d, open(out, "w"))
    geo = d.get("geometry")
    if isinstance(geo, str):
        os.symlink(os.path.join(os.path.dirname(src), geo), os.path.join(tmp, geo))
    s = Scene(); s.add_rig(out)
    names = [n for n, _ in s.rigs[0].rig.ctrl_slots]
    ctrls = sorted({N[x]["parent"] for x in shapes})

    def shown():
        s.invalidate()
        cv = s.snapshot(1)[0]["ctrl_vis"]
        return [bool(cv[names.index(c)]) for c in ctrls]
    s.set_value(0, "FKIKSpine_M.FKIKBlend", 0)
    check("FK: hybrid spine controls hidden", not any(shown()), str(shown()))
    s.set_value(0, "FKIKSpine_M.FKIKBlend", 10)
    check("IK + hybrid vis on: shown", all(shown()), str(shown()))
    print("ALL OK" if not fails else "FAILED %s" % fails)


if __name__ == "__main__":
    main()
