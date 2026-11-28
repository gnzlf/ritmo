"""python tests/speed_compare.py shot.ma [copies]
Evaluation speed of a Maya animation shot: Maya (mayapy, DG and Parallel) vs toolanim, same frames.
Both sides evaluate every frame of the shot and pull the deformed points of the rig meshes (no drawing).
copies > 1 adds that many extra copies of each referenced rig with the same animation, on both sides."""
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from ritmo import mayashot  # noqa: E402

MAYA_SIDE = r'''
import maya.standalone; maya.standalone.initialize()
import maya.cmds as cmds, maya.api.OpenMaya as om, sys, time, json
scene, copies = sys.argv[1], int(sys.argv[2])
cmds.file(scene, open=True, force=True, prompt=False, ignoreVersion=True)
start = int(cmds.playbackOptions(q=True, minTime=True)); end = int(cmds.playbackOptions(q=True, maxTime=True))
refs = []
for rn in cmds.ls(type="reference"):
    try:
        if cmds.referenceQuery(rn, isLoaded=True):
            refs.append((cmds.referenceQuery(rn, filename=True, withoutCopyNumber=True), cmds.referenceQuery(rn, namespace=True).lstrip(":")))
    except RuntimeError:
        pass
for path, ns in refs:
    plugs = []
    for crv in cmds.ls(type=("animCurveTL", "animCurveTA", "animCurveTU")):
        d = cmds.listConnections(crv + ".output", s=False, d=True, plugs=True) or []
        if d and d[0].startswith(ns + ":"):
            plugs.append(d[0])
    for k in range(copies - 1):
        nn = "%s_copy%d" % (ns, k)
        cmds.file(path, reference=True, namespace=nn)
        for p in plugs:
            try:
                cmds.copyKey(p); cmds.pasteKey(nn + p[len(ns):], option="replace")
            except Exception:
                pass
meshes = [m for m in cmds.ls(type="mesh", long=True, noIntermediate=True) if ":" in m and cmds.ls(m, visible=True)]
fns = []
for m in meshes:
    sl = om.MSelectionList(); sl.add(m); fns.append(om.MFnMesh(sl.getDagPath(0)))
res = {"meshes": len(meshes), "start": start, "end": end}
for mode in ("off", "parallel"):
    cmds.evaluationManager(mode=mode)
    for f in range(start, min(start + 10, end + 1)):
        cmds.currentTime(f, edit=True, update=True)
        for fn in fns: fn.getPoints()
    t = time.perf_counter()
    for f in range(start, end + 1):
        cmds.currentTime(f, edit=True, update=True)
        for fn in fns: fn.getPoints(om.MSpace.kWorld)
    res[mode] = 1000.0 * (time.perf_counter() - t) / (end - start + 1)
print("RITMO_SPEED " + json.dumps(res))
'''


def maya_speed(shot, copies):
    r = subprocess.run([mayashot.find_mayapy(), "-c", MAYA_SIDE, shot, str(copies)], capture_output=True, text=True,
                       creationflags=0x08000000)
    for line in r.stdout.splitlines():
        if line.startswith("RITMO_SPEED "):
            return json.loads(line[len("RITMO_SPEED "):])
    raise RuntimeError(r.stderr[-1500:])


def toolanim_speed(res, copies):
    from ritmo.core.scene import Scene
    sc = Scene()
    for ns, rig in res["rig_files"]:
        for k in range(copies):
            sc.add_rig(rig, ns if k == 0 else None)
    for ri in range(len(sc.rigs)):
        sc.import_animation(res["anim"], ri=ri)
    start, end = res["start"], res["end"]
    for f in range(start, min(start + 10, end + 1)):
        sc.invalidate(); sc.evaluate(f, use_pending=False)
    t = time.perf_counter()
    for f in range(start, end + 1):
        sc.invalidate(); sc.evaluate(f, use_pending=False)
    return 1000.0 * (time.perf_counter() - t) / (end - start + 1)


if __name__ == "__main__":
    shot = os.path.abspath(sys.argv[1])
    copies = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    res = mayashot.open_maya_scene(shot)
    tl = toolanim_speed(res, copies)
    m = maya_speed(shot, copies)
    print("frames %d-%d, %d copies of each rig" % (res["start"], res["end"], copies))
    for name, ms in (("Maya DG", m["off"]), ("Maya Parallel", m["parallel"]), ("toolanim", tl)):
        print("  %-14s %7.1f ms/frame  %6.1f fps" % (name, ms, 1000.0 / ms))
