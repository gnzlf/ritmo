"""Where the time of a drag goes: a control is rotated / moved with the manipulator, as with the mouse, and every
step is split into its parts.

python tests/bench_drag.py <scene.toolanim | rig.rrig.json> [control ...] [--steps 40] [--profile] [--ops]
                                  [--out file.json]

Without controls, a few are taken: the root, and the first ones that look like arms, hands, legs and spine.
Needs a real window (it opens one for some seconds). Nothing is saved.
  start   pressing the mouse until the drag is ready
  step    one mouse move until its picture is finished (what the hand feels), median and the slowest
  edit    the step's own work: new values, channel box      engine  the rig's evaluation
  points  points and normals of the meshes                  draw    the rest of the viewport's paint
"""
import cProfile
import json
import os
import pstats
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
for k, v in dict(RITMO_DEFAULT_THEME="1", RITMO_NO_PRISM="1", RITMO_NO_UPDATE_CHECK="1", RITMO_NO_STARTUP_SCRIPTS="1",
                 RITMO_NO_DIALOGS="1", RITMO_LAYOUT_PROFILE="toolanim_bench", RITMO_AUTOSAVE="0").items():
    os.environ.setdefault(k, v)
GUESS = (r"^(main|root|global|cog|RootX)", r"(fk)?shoulder|(fk)?arm|upperarm", r"elbow|forearm", r"ik.*(hand|arm|wrist)",
         r"ik.*(leg|foot|ankle)", r"spine|chest", r"wrist|hand", r"head|neck")


def option(name, default=None):
    if name in sys.argv:
        i = sys.argv.index(name); v = sys.argv[i + 1]; del sys.argv[i:i + 2]
        return v
    return default


def ops(prog, reps=15):
    """Time of a whole evaluation by kind of operation: each one runs alone, `reps` times."""
    import numpy as np
    from ritmo.engine import vm
    P, V, G, D, I = prog.P, prog.V, prog.G, prog.D, prog.I
    at, pc = [], 0
    while pc < len(P):
        at.append(pc); pc += 2 + int(P[pc + 1])
    at.append(len(P))
    T = np.zeros((reps, len(at) - 1))
    clock = time.perf_counter
    for r in range(reps):
        for k in range(len(at) - 1):
            t = clock(); vm.run(P, V, G, D, I, at[k], at[k + 1]); T[r, k] = clock() - t
    t = clock()
    for r in range(reps):
        vm.run(P, V, G, D, I, 0, 0)
    call = (clock() - t) / reps
    m = np.maximum(np.median(T, 0) - call, 0) * 1000
    t = clock()
    for r in range(reps):
        prog._run_full(False)
    print("whole evaluation %.1f ms; %d operations, %.1f ms adding them up" % ((clock() - t) / reps * 1000, len(m), m.sum()))
    kind = P[np.asarray(at[:-1])]
    for op in sorted(set(kind.tolist()), key=lambda o: -m[kind == o].sum())[:16]:
        s = kind == op
        print("  %-16s %7.2f ms  %5d times  slowest %.2f ms" % (vm.OPS[op], m[s].sum(), s.sum(), m[s].max()))
    seg = sum(m[(np.asarray(at[:-1]) >= a) & (np.asarray(at[:-1]) < b)].sum() for a, b in prog.segments)
    print("  (inside dependency cycles: %.2f ms in %d groups)" % (seg, len(prog.segments)))


def main():
    import numpy as np
    steps = int(option("--steps", 40)); out = option("--out")
    prof = "--profile" in sys.argv
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    from PySide6 import QtCore, QtWidgets
    from ritmo import native
    from ritmo.ui import main_window as mw
    if hasattr(mw, "set_gl_format"):            # as the application opens it
        mw.set_gl_format()
    else:                                       # a version from before that function: the same format
        from PySide6 import QtGui
        f = QtGui.QSurfaceFormat()
        f.setVersion(3, 3); f.setProfile(QtGui.QSurfaceFormat.CompatibilityProfile); f.setSamples(8); f.setSwapInterval(0)
        QtGui.QSurfaceFormat.setDefaultFormat(f)
    app = QtWidgets.QApplication(sys.argv)
    from OpenGL import GL as gl                 # after the viewport, which turns its error checks off
    w = mw.MainWindow()
    w.resize(1600, 900); w.show(); app.processEvents()
    (w.load_rig if args[0].endswith(".rrig.json") else w.open_scene)(args[0])
    t = time.perf_counter()
    while time.perf_counter() - t < 3:                       # the background loads and caches settle
        app.processEvents()
    w.cache_timer.stop()
    sc, vp = w.scene, w.viewport
    names = {n.name: ri for ri, r in reversed(list(enumerate(sc.rigs))) for n in r.rig.controls}
    picks = args[1:]
    if not picks:
        for g in GUESS:
            picks += [n for n in names if re.search(g, n.split(":")[-1], re.I) and n not in picks][:1]
    if "--ops" in sys.argv:
        for r in sc.rigs:
            if r.engine:
                ops(r.rig.prog)
    spent = {}

    def timed(obj, name, key):
        f = getattr(obj, name)

        def g(*a, **k):
            t0 = time.perf_counter()
            try:
                return f(*a, **k)
            finally:
                spent[key] = spent.get(key, 0.0) + (time.perf_counter() - t0) * 1000
        setattr(obj, name, g)
    for r in sc.rigs:
        if r.engine:
            timed(r.rig.prog, "run", "engine"); timed(r.rig, "snapshot", "points")
    timed(sc, "snapshot", "snapshot")
    res = {"native": native.status, "rig": os.path.basename(args[0]), "gl": None, "controls": {}}
    vp.makeCurrent(); res["gl"] = gl.glGetString(gl.GL_RENDERER).decode()
    print(res["rig"], "|", res["gl"], "| rust", res["native"])
    print("%-28s %-6s %7s %7s %7s | %6s %6s %6s %6s %5s" % ("control", "tool", "start", "step", "worst", "edit", "engine",
                                                           "points", "draw", "prog%"))
    for name in picks:
        ri = names[name]
        for tool in ("rotate", "translate"):
            w.selection = [(ri, name)]
            vp.tool = tool
            w.channelbox.refresh()
            vp.update(); app.processEvents()
            ch = w.channel_map(ri, name)
            if not any(k.startswith("r" if tool == "rotate" else "t") for k in ch):
                continue
            pos = QtCore.QPointF(700, 400)
            t0 = time.perf_counter()
            vp._begin_drag(0, pos)
            start = (time.perf_counter() - t0) * 1000
            rows = []
            pr = cProfile.Profile() if prof else None
            for i in range(steps):
                spent.clear()
                p = QtCore.QPointF(700 + 3 * i, 400 + 2 * i)
                if pr:
                    pr.enable()
                t0 = time.perf_counter()
                vp._update_drag(p)
                t1 = time.perf_counter()
                app.processEvents()                        # the paint the step asked for
                vp.makeCurrent(); gl.glFinish()
                t2 = time.perf_counter()
                if pr:
                    pr.disable()
                rows.append(((t2 - t0) * 1000, (t1 - t0) * 1000, spent.get("engine", 0), spent.get("points", 0),
                             (t2 - t1) * 1000 - spent.get("snapshot", 0)))
            prog = getattr(sc.rigs[ri].rig, "prog", None)
            share = None
            if prog is not None and getattr(prog, "partial", False):
                pl = prog._plan([name])
                share = 100 if pl is None else round(100 * sum(r[1] - r[0] for r in pl) / max(1, len(prog.P)))
            vp._end_drag()
            sc.undo(); app.processEvents()
            a = np.asarray(rows[2:])
            m = np.median(a, 0)
            d = dict(start=start, step=m[0], worst=a[:, 0].max(), edit=m[1], engine=m[2], points=m[3], draw=m[4], share=share)
            res["controls"]["%s %s" % (name, tool)] = d
            print("%-28s %-6s %7.1f %7.1f %7.1f | %6.1f %6.1f %6.1f %6.1f %5s" % (
                name[-28:], tool[:6], start, m[0], a[:, 0].max(), m[1], m[2], m[3], m[4], share), flush=True)
            if pr:
                pstats.Stats(pr).sort_stats("tottime").print_stats(22)
    if out:
        with open(out, "w") as f:
            json.dump(res, f, indent=1)
    w.close()


if __name__ == "__main__":
    main()
