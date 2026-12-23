"""python tests/test_maya_roundtrip.py [rig.rrig.json] : toolanim -> Maya scene -> toolanim keeps the animation.
Without Maya: the curves of the animation export go through the same conversion Maya's import (_write_keys: every
slope written as given, infinity types) and the shot read (anim_curve_dict: fixed tangents, exact slopes) do, then
are read back; every channel must evaluate the same on frames and sub-frames. Covers auto / spline / linear / step
keys, weighted curves, cycles, a static pose and an additive layer. Prints ALL OK / FAILED."""
import json, os, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from ritmo.core.scene import Scene  # noqa: E402
from ritmo.core.animation import AnimCurve  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


def through_maya(cd):
    """What Maya keeps of a curve written by ritmo_maya._write_keys and read back by anim_curve_dict."""
    keys = []
    for k in cd["keys"]:
        step_o = k[3] == "step" or k[2] == "step"
        nk = [k[0], k[1], "fixed", "step" if step_o else "fixed", k[4], k[5]]
        if cd.get("weighted"):
            nk += [False, k[7] if len(k) > 7 else None, k[8] if len(k) > 8 else None]
        keys.append(nk)
    out = {"keys": keys, "pre": cd.get("pre", "constant"), "post": cd.get("post", "constant")}
    if cd.get("weighted"):
        out["weighted"] = True
    return out


def main():
    rig = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "samples", "hero.rrig.json")
    s = Scene(); s.add_rig(rig); s.start, s.end = 1, 40
    inst = s.rigs[0]
    ch = [c for c in inst.rig.channels if c.endswith((".translateY", ".rotateZ"))][:6]
    import random
    random.seed(3)
    for i, cid in enumerate(ch):
        c = inst.layer_curves[0][cid] = AnimCurve()
        tg = ("auto", "spline", "linear", "clamped", "step", "flat")[i % 6]
        for f in (1, 7, 15, 22, 30):
            c.set_key(f, random.uniform(-2, 2), tg)
        c.recompute()
    inst.layer_curves[0][ch[1]].post = "cycle"
    inst.layer_curves[0][ch[2]].pre = "oscillate"; inst.layer_curves[0][ch[2]].post = "cycleRelative"
    inst.layer_curves[0][ch[3]].set_weighted(True)
    pose = next(c for c in inst.rig.channels if c.endswith(".translateX") and c not in ch)
    inst.static[pose] = inst.rig.rest_values.get(pose, 0.0) + 1.5
    li = s.add_layer("fix")
    lc = AnimCurve(); lc.set_key(10, 0.0); lc.set_key(20, 1.0); lc.recompute()
    inst.layer_curves[li if isinstance(li, int) else len(inst.layer_curves) - 1][ch[0]] = lc
    s.invalidate()
    frames = [f / 4.0 for f in range(-20, 181)]
    allc = ch + [pose]
    before = {cid: [inst.channel_value(cid, f, raw=True) for f in frames] for cid in allc}
    tmp = tempfile.mkdtemp(prefix="rt_")
    p = os.path.join(tmp, "a.ranim.json")
    s.export_animation(p)
    d = json.load(open(p))
    for rd in d["rigs"]:
        rd["curves"] = {k: through_maya(v) for k, v in rd["curves"].items()}
    json.dump(d, open(p, "w"))
    s2 = Scene(); s2.add_rig(rig)
    s2.import_animation(p)
    inst2 = s2.rigs[0]
    for cid in allc:
        after = [inst2.channel_value(cid, f, raw=True) for f in frames]
        err = max(abs(a - b) for a, b in zip(before[cid], after))
        layered = cid == ch[0]
        on_frames = max(abs(a - b) for f, a, b in zip(frames, before[cid], after) if f == int(f) and 1 <= f <= 40)
        if layered:                                # baked per frame: exact on frames inside the range
            check("layered %s on frames" % cid, on_frames < 1e-6, "%.2g" % on_frames)
        else:
            check("same curve %s" % cid, err < 1e-6, "%.2g" % err)
    print("ALL OK" if not fails else "FAILED %s" % fails)


if __name__ == "__main__":
    main()
