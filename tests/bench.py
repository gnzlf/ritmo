"""Fixed speed / memory measurement, to compare one version with the next.

python tests/bench.py <scene.toolanim | rig.rrig.json> [copies] [frames] [--draw]

copies: a rig is loaded this many times (several characters in a shot).
Measures: load time, evaluation per frame (DG and parallel, nothing cached), playback from the cache,
memory, and with --draw the viewport's drawing per frame (a real window).
Results are printed and added to tests/bench_results.csv (one line per run).
"""
import csv
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
for k, v in dict(RITMO_DEFAULT_THEME="1", RITMO_NO_PRISM="1", RITMO_NO_UPDATE_CHECK="1", RITMO_NO_STARTUP_SCRIPTS="1",
                 RITMO_NO_DIALOGS="1", RITMO_LAYOUT_PROFILE="toolanim_bench", RITMO_AUTOSAVE="0").items():
    os.environ.setdefault(k, v)


def memory_mb():
    try:
        import ctypes
        from ctypes import wintypes

        class PMC(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + \
                       [(n, ctypes.c_size_t) for n in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                                                       "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
                                                       "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]
        c = PMC(); c.cb = ctypes.sizeof(c)
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        fn = getattr(k32, "K32GetProcessMemoryInfo", None) or ctypes.windll.psapi.GetProcessMemoryInfo
        fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
        if not fn(k32.GetCurrentProcess(), ctypes.byref(c), c.cb):
            return 0.0
        return c.WorkingSetSize / 1e6
    except Exception:
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e3


def frames_of(sc, n):
    end = min(sc.end, sc.start + n - 1)
    return list(range(int(sc.start), int(end) + 1))


def per_frame(fn, frames):
    t = time.perf_counter()
    for f in frames:
        fn(f)
    return (time.perf_counter() - t) / max(1, len(frames)) * 1000


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    draw = "--draw" in sys.argv
    src = args[0]
    copies = int(args[1]) if len(args) > 1 else 1
    nframes = int(args[2]) if len(args) > 2 else 48
    res = {"version": __import__("ritmo").__version__, "source": os.path.basename(src), "copies": copies}

    from PySide6 import QtWidgets
    app = QtWidgets.QApplication(sys.argv)
    from ritmo.ui import main_window as mw
    m0 = memory_mb()
    w = mw.MainWindow()
    if draw:
        w.resize(1600, 900); w.show(); app.processEvents()
    t = time.perf_counter()
    if src.endswith(".rrig.json"):
        for i in range(copies):
            w.load_rig(src)
    else:
        w.open_scene(src)
        if copies > 1:
            print("copies only apply to a rig")
    app.processEvents()
    res["load_s"] = round(time.perf_counter() - t, 2)
    sc = w.scene
    w.cache_timer.stop()
    frames = frames_of(sc, nframes)
    res["rigs"] = len(sc.rigs)
    res["frames"] = len(frames)
    show = sc.snapshot
    for mode in ("dg", "parallel"):
        sc.set_evaluation(mode=mode, cached=True)
        show(frames[0])                                     # warm up (numba, first pass)
        sc.invalidate()
        res["eval_%s_ms" % mode] = round(per_frame(show, frames), 2)
    res["cached_ms"] = round(per_frame(show, frames), 3)
    if draw:
        vp = w.viewport
        spent = []
        paint = vp.paintGL

        def timed():
            t0 = time.perf_counter(); paint(); spent.append(time.perf_counter() - t0)
        vp.paintGL = timed
        for f in frames[:3] + frames:
            w.goto(f); vp.update(); app.processEvents()
        spent = spent[-len(frames):]
        vp.paintGL = paint
        res["draw_ms"] = round(sum(spent) / max(1, len(spent)) * 1000, 2) if spent else None
        if res["draw_ms"]:
            res["fps_cached"] = round(1000 / (res["draw_ms"] + res["cached_ms"]), 1)
    res["memory_mb"] = round(memory_mb() - m0, 1)
    for k, v in res.items():
        print("%-14s %s" % (k, v))
    out = os.path.join(ROOT, "tests", "bench_results.csv")
    new = not os.path.exists(out)
    keys = ["time", "version", "source", "copies", "rigs", "frames", "load_s", "eval_dg_ms", "eval_parallel_ms",
            "cached_ms", "draw_ms", "fps_cached", "memory_mb"]
    with open(out, "a", newline="") as f:
        wr = csv.DictWriter(f, keys, extrasaction="ignore")
        if new:
            wr.writeheader()
        wr.writerow(dict(res, time=time.strftime("%Y-%m-%d %H:%M")))
    w.close()


if __name__ == "__main__":
    main()
