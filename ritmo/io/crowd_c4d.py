"""Crowds for Cinema 4D: a folder with one looping Alembic file per variant x clip and a Python script (c4d_loader.py
with the crowd's data in it) that builds them there as a MoGraph Cloner, one clone per agent.

Alembic alone would arrive as separate animated meshes and Cinema 4D's documentation does not say how it reads USD
point instancers, so the instancing is made with its own tools and stays editable.

A clone cannot show its own frame of a shared Alembic object (render instances show the source's current state), so
the Cloner gets one child per time offset in use; all of them read the same file. `max_steps` limits how many."""
import json
import os

import numpy as np

from ..core import crowd as cr
from ..core import materials as mt
from .alembic_write import Archive, _unpack

PROBE_FRAMES = 20
MAX_STEPS = 12


def time_steps(uses, nf, limit):
    """uses: [(offset, speed)] of the agents of a pair -> (steps [(offset, speed)], index of each use). At most
    `limit` steps (0 = no limit): the offsets are then rounded to evenly spaced ones and the speeds to their mean."""
    keys = [(int(o) % nf, round(float(s), 4)) for o, s in uses]
    if limit and len(set(keys)) > limit:
        n = min(limit, nf)
        sp = round(float(np.mean([s for _o, s in keys])), 4)
        keys = [(int(round((int(round(o * n / nf)) % n) * nf / n)), sp) for o, _s in keys]
    steps = sorted(set(keys))
    return steps, [steps.index(k) for k in keys]


def _parts(rig, m, name):
    """A mesh split by material: [(name, material dict, counts, faces, uv, vertices used)]."""
    from ..ui.render_feed import rig_topo
    topo = rig_topo(rig, m["mi"])
    counts, faces, uv, mat = (_unpack(topo.get(k)) for k in ("counts", "verts", "uv", "mat"))
    mats = (m.get("shading") or {}).get("materials") or []
    whole = {"name": name, "color": m.get("color")}
    if mat is None or not mats:
        mat = np.zeros(len(counts), int)
        mats = mats[:1] or [whole]
    out = []
    corner = np.repeat(mat, counts)
    ids = np.unique(mat)
    for i in ids:
        f = faces[corner == i]
        used, inv = np.unique(f, return_inverse=True)
        out.append((name if len(ids) == 1 else "%s_%d" % (name, i), mats[i] if 0 <= i < len(mats) else whole,
                    counts[mat == i], inv.reshape(-1), None if uv is None else uv[corner == i], used))
    return out


def _clean(s):
    return "".join(ch if ch.isalnum() or ch in "_-" else "_" for ch in str(s)) or "x"


def _unique(name, used):
    k, n = 1, name
    while n.lower() in used:
        k += 1
        n = "%s_%d" % (name, k)
    used.add(n.lower())
    return n


def _write_probe(path):
    """A triangle whose first point is at (frame + 10, 0, 1): the script measures with it how Cinema 4D reads
    Alembic (axes, scale, direction of the time offset, length of a loop)."""
    ar = Archive(path, fps=25, start=0)
    x = ar.xform("probe")
    m = ar.mesh("probeShape", x, [3], [0, 1, 2], None, False)
    for f in range(PROBE_FRAMES + 1):
        v = float(f % PROBE_FRAMES + 10)
        x.sample()
        ar.end_sample(*m.sample([[v, 0, 1], [v, 1, 1], [v + 1, 0, 1]]))
    ar.close()


def export(scene, path, max_steps=MAX_STEPS, progress=None):
    """Write the crowd in the folder of `path` (the .py script; the caches go to "abc" next to it). progress(i, n)
    -> False cancels. Returns {"file", "agents", "characters", "caches", "exact"}."""
    c = getattr(scene, "crowd", None) or {}
    if not c.get("agents"):
        raise ValueError("the scene has no crowd agents")
    folder = os.path.dirname(os.path.abspath(path))
    abc = os.path.join(folder, "abc")
    os.makedirs(abc, exist_ok=True)
    name = os.path.splitext(os.path.basename(path))[0]
    by = {}
    for a in c["agents"]:
        by.setdefault((a["source"], a["clip"]), []).append(a)
    total = sum(c["clips"][ci]["end"] - c["clips"][ci]["start"] + 1 for _si, ci in by)
    done, exact = 0, True
    materials, mat_index, pairs, agents = [], {}, [], []
    files, labels = set(), set()

    def material(md, base_dir):
        from ..ui.textures import resolve_path, udim_pattern
        md = mt.resolve(scene, md, None, [base_dir]) or md
        tex = md.get("texture")
        tex = udim_pattern(resolve_path(tex, [base_dir])) if tex else None
        d = {"name": str(md.get("name") or "material"), "alpha": round(float(md.get("alpha", 1.0)), 4),
             "color": [round(float(v), 5) for v in (md.get("color") or (.7, .7, .7))[:3]]}
        if tex:
            d["texture"] = os.path.abspath(tex) if os.path.exists(tex.replace("<UDIM>", "1001")) else tex
        key = json.dumps(d, sort_keys=True)
        if key not in mat_index:
            mat_index[key] = len(materials)
            materials.append(d)
        return mat_index[key]

    for (si, ci), members in sorted(by.items()):
        src, clip = c["sources"][si], c["clips"][ci]
        b = cr.bake(src, clip)
        rig = cr._rig(src["rig"])
        label = _unique("%s | %s" % (src["name"], clip["name"]), labels)
        fname = _unique(_clean("%s__%s_%s" % (name, src["name"], clip["name"])), files) + ".abc"
        steps, index = time_steps([(a.get("offset", 0), a.get("speed", 1.0)) for a in members], b["nf"], max_steps)
        exact &= all(steps[k] == (int(a.get("offset", 0)) % b["nf"], round(float(a.get("speed", 1.0)), 4))
                     for a, k in zip(members, index))
        ar = Archive(os.path.join(abc, fname), fps=scene.fps, start=0, app="toolanim",
                     description="Crowd: %s" % label)
        objs, meshes, used = [], {}, set()
        try:
            for m in b["meshes"]:
                if not len(m["tris"]):
                    continue
                for part, md, counts, faces, uv, verts in _parts(rig, m, _clean(m["name"])):
                    part = _unique(part, used)
                    x = ar.xform(part)
                    objs.append((x, ar.mesh(part + "Shape", x, counts, faces, uv, False), m["P"], verts))
                    meshes[part] = material(md, m.get("base_dir", ""))
            # one more sample, equal to the first: the loop is then as long as toolanim's
            for f in range(b["nf"] + 1):
                if progress is not None and progress(min(done + f, total), total) is False:
                    raise RuntimeError("export cancelled")
                lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
                for x, m, P, verts in objs:
                    x.sample()
                    p, q = m.sample(P[f % b["nf"]][verts])
                    lo, hi = np.minimum(lo, p), np.maximum(hi, q)
                ar.end_sample(lo, hi)
        except Exception:
            ar.og.f.close()
            raise
        ar.close()
        done += b["nf"]
        for a, k in zip(members, index):
            agents.append({"id": a["id"], "pair": len(pairs), "step": k, "M": [round(float(v), 6) for v in a["M"]]})
        pairs.append({"name": label, "file": fname, "frames": b["nf"], "meshes": meshes,
                      "steps": [{"name": "+%d" % o + ("" if s == 1.0 else " x%g" % s), "offset": o, "speed": s}
                                for o, s in steps]})
    _write_probe(os.path.join(abc, "probe.abc"))
    data = {"name": name, "folder": folder, "fps": float(scene.fps), "range": [int(scene.start), int(scene.end)],
            "probe_frames": PROBE_FRAMES, "materials": materials, "pairs": pairs,
            "agents": sorted(agents, key=lambda a: a["id"])}
    with open(os.path.join(os.path.dirname(__file__), "c4d_loader.py"), encoding="utf-8") as f:
        code = f.read()
    mark = 'DATA = json.loads("{}")'
    if mark not in code:
        raise RuntimeError("c4d_loader.py has no place for the crowd data")
    with open(path, "w", encoding="utf-8") as f:
        f.write(code.replace(mark, "DATA = json.loads(%r)" % json.dumps(data), 1))
    return {"file": path, "agents": len(agents), "characters": sum(len(p["steps"]) for p in pairs),
            "caches": len(pairs), "exact": bool(exact)}
