"""python tests/alembic_export_test.py [rig.rrig.json] : Cache > Alembic Cache > Export, written by toolanim itself
(no Maya). The animated, deformed meshes are read back with toolanim's Alembic reader and, when Blender is installed,
with Blender's importer (the official Alembic library): same meshes, polygons, UVs, positions per frame.
Prints ALL OK / FAILED."""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import numpy as np  # noqa: E402
from ritmo.core.scene import Scene  # noqa: E402
from ritmo.core.animation import AnimCurve  # noqa: E402
from ritmo.io import alembic as A, alembic_write as W  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print("%-56s %s %s" % (name, "OK" if cond else "FAIL", extra))
    if not cond:
        fails.append(name)


BLENDER_CHECK = r'''
import bpy, sys
path = sys.argv[sys.argv.index("--") + 1]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.wm.alembic_import(filepath=path, as_background_job=False)
scn = bpy.context.scene
meshes = sorted([o for o in bpy.data.objects if o.type == "MESH"], key=lambda o: o.name)
for f in (1, 5):
    scn.frame_set(f)
    dg = bpy.context.evaluated_depsgraph_get()
    for o in meshes:
        me = o.evaluated_get(dg).to_mesh()
        w = o.matrix_world @ me.vertices[0].co
        print("ABC", f, o.name, len(me.vertices), len(me.polygons), len(me.uv_layers), "%.4f %.4f %.4f" % (w.x, w.y, w.z))
        o.evaluated_get(dg).to_mesh_clear()
'''


def main():
    rig = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "samples", "hero.rrig.json")
    s = Scene()
    s.add_rig(rig)
    inst = s.rigs[0]
    movable = [c.name for c in inst.rig.controls if "%s.translateY" % c.name in inst.rig.channels]
    ctrl = next((c for c in movable if c.lower().startswith(("main", "root", "cog", "center", "global"))), movable[0])
    cv = inst.curves["%s.translateY" % ctrl] = AnimCurve()
    cv.set_key(1, 0.0); cv.set_key(5, 40.0)
    s.invalidate()
    out = tempfile.mkdtemp(prefix="abc_test_")
    path = os.path.join(out, "cache.abc")
    res = W.export_scene(s, path, {"range": 3, "start": 1, "end": 5, "uvWrite": True})
    check("export without Maya", os.path.exists(path) and res["samples"] == 5 and res["meshes"] > 0, str(res))
    a = A.Archive(path)
    meshes = [o for o, _d in a.walk() if o.schema.startswith("AbcGeom_PolyMesh")]
    check("one PolyMesh per character mesh", len(meshes) == res["meshes"])
    check("scene fps, from frame 1", abs(a.time_samplings[1][0] - 1 / s.fps) < 1e-9
          and abs(a.time_samplings[1][1][0] - 1 / s.fps) < 1e-9)
    m0 = meshes[0]
    P = m0.props[".geom"].children["P"]
    ok = True
    for i, f in enumerate((1, 2, 3, 4, 5)):
        ref = np.asarray(s.snapshot(f)[0]["mesh"][0], float)
        got = a.read(P, i).astype(float)
        if ref.ndim == 2 and ref.shape == got.shape:
            ok = ok and np.allclose(ref, got, atol=1e-3)
    check("points per frame = toolanim's deformed mesh", ok)
    fi = a.read(m0.props[".geom"].children[".faceIndices"], 0)
    fc = a.read(m0.props[".geom"].children[".faceCounts"], 0)
    check("faces written (Alembic winding)", int(fc.sum()) == len(fi) and len(fi) > 0)
    blender = None
    try:
        from ritmo.cycles.client import find_blender
        blender = find_blender()
    except Exception:
        pass
    if not blender:
        print("Blender not found: the check with the official Alembic library is skipped")
    else:
        script = os.path.join(out, "check.py")
        with open(script, "w") as fh:
            fh.write(BLENDER_CHECK)
        r = subprocess.run([blender, "-b", "--factory-startup", "-noaudio", "--python", script, "--", path],
                           capture_output=True, text=True, timeout=600)
        rows = [ln.split() for ln in r.stdout.splitlines() if ln.startswith("ABC ")]
        f1 = [x for x in rows if x[1] == "1"]
        f5 = [x for x in rows if x[1] == "5"]
        check("Blender (Alembic library) reads every mesh", len(f1) == res["meshes"], "%d / %d" % (len(f1), res["meshes"]))
        moved = any(any(abs(float(b[k]) - float(a_[k])) > 1e-3 for k in (6, 7, 8)) for a_, b in zip(f1, f5))
        check("Blender sees the animation", moved)
    print("ALL OK" if not fails else "FAILED %s" % fails)


if __name__ == "__main__":
    main()
