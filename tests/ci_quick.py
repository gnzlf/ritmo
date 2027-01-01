"""Quick checks run by the GitHub build before an installer is made: a release with a broken core is not published.

python tests/ci_quick.py                      (exit code 0 = all passed)
python tests/ci_quick.py --rig <rig.rrig.json>  also the tests that need a production rig (King): layers, tools,
                                                incremental evaluation, editing, constraints, crash log
python tests/ci_quick.py test_camera.py ...     only those

Every module is imported, then the tests that need no Maya, no Blender and no private files run with the
sample rig in samples/. A test that takes too long counts as failed.
"""
import importlib
import os
import pkgutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERO = os.path.join(ROOT, "samples", "hero.rrig.json")
TESTS = [
    ("test_camera.py",),
    ("test_constraints.py",),
    ("test_deformers.py",),
    ("test_polymesh.py",),
    ("test_shadenet.py",),
    ("test_parity.py", HERO, os.path.join(ROOT, "samples", "hero_poses.json")),
    ("test_api.py", HERO),
    ("test_fileformat.py",),
    ("test_cycles_find.py",),
    ("test_blendshape_deltas.py",),
    ("test_follicle_nurbs.py",),
    ("test_pose_table.py",),
    ("test_crowd_c4d.py",),
    ("test_native.py",),
    ("test_fast_ops.py",),
]
RIG = "<rig>"                       # replaced by the --rig file
RIG_TESTS = [
    ("test_layers.py", RIG),
    ("test_tools.py", RIG),
    ("test_partial_eval.py", RIG),
    ("test_channel_slider.py", RIG),
    ("test_constraint_scene.py", RIG),
    ("test_deformer_scene.py", RIG),
    ("test_crashlog.py", RIG),
    ("test_cams.py",),
]
# test_layers / test_tools / test_partial_eval need a rig made by the current exporter (control names of the
# King rig, engine data): they run by hand with such a rig, not here.
TIMEOUT = 600
SKIP_IMPORT = ("ritmo.cycles.worker", "ritmo.io.c4d_loader")   # run inside Blender (bpy) / Cinema 4D (c4d)


def env():
    e = dict(os.environ)
    if e.get("GITHUB_ACTIONS"):              # no screen there; on a PC the tests that draw need a real window
        e.setdefault("QT_QPA_PLATFORM", "offscreen")
    e.update(RITMO_DEFAULT_THEME="1", RITMO_NO_PRISM="1",
             RITMO_NO_UPDATE_CHECK="1", RITMO_NO_STARTUP_SCRIPTS="1", RITMO_NO_DIALOGS="1",
             RITMO_LAYOUT_PROFILE="toolanim_ci", PYTHONWARNINGS="ignore")
    return e


def import_all():
    sys.path.insert(0, ROOT)
    import ritmo
    bad = []
    for m in pkgutil.walk_packages(ritmo.__path__, "ritmo."):
        if m.name in SKIP_IMPORT or m.name.endswith("__main__"):
            continue
        try:
            importlib.import_module(m.name)
        except Exception as e:
            bad.append("%s: %s: %s" % (m.name, type(e).__name__, e))
    return bad


def main():
    fails = []
    t = time.time()
    bad = import_all()
    print("import every module: %s (%.1fs)" % ("OK" if not bad else "FAILED", time.time() - t), flush=True)
    for b in bad:
        print("   ", b)
    fails += bad
    args = sys.argv[1:]
    rig = None
    if "--rig" in args:
        i = args.index("--rig"); rig = args[i + 1]; del args[i:i + 2]
    only = args
    tests = TESTS + ([tuple(rig if a == RIG else a for a in t) for t in RIG_TESTS] if rig else [])
    for test in tests:
        if only and test[0] not in only:
            continue
        t = time.time()
        cmd = [sys.executable, os.path.join(ROOT, "tests", test[0])] + list(test[1:])
        try:
            r = subprocess.run(cmd, cwd=ROOT, env=env(), capture_output=True, text=True, timeout=TIMEOUT)
            ok, out = r.returncode == 0, (r.stdout or "") + (r.stderr or "")
        except subprocess.TimeoutExpired:
            ok, out = False, "timed out after %ds" % TIMEOUT
        print("%-24s %s (%.1fs)" % (test[0], "OK" if ok else "FAILED", time.time() - t), flush=True)
        if not ok:
            fails.append(test[0])
            print("\n".join("    " + l for l in out.strip().splitlines()[-40:]), flush=True)
    print("\nALL OK" if not fails else "\n%d FAILED: %s" % (len(fails), ", ".join(f.split(":")[0] for f in fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
