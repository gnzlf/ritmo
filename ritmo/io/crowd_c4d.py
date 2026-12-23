"""Crowds for Cinema 4D: a folder with one Alembic file per rig (its clips one after the other) and a Python script
(c4d_loader.py with the crowd's data in it) that builds the crowd there with a MoGraph Cloner.

Each rig arrives once, so its materials are made once; the script places the clones where toolanim has the agents,
each in its own clip and moment. See c4d_loader.py for how."""
import json
import os

import numpy as np

from ..core import crowd as cr
from ..core import materials as mt
from .alembic_write import Archive, _unpack

PROBE_FRAMES = 20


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
    Alembic (axes, scale, time offsets of clones)."""
    ar = Archive(path, fps=25, start=0)
    x = ar.xform("probe")
    m = ar.mesh("probeShape", x, [3], [0, 1, 2], None, False)
    for f in range(PROBE_FRAMES + 1):
        v = float(f % PROBE_FRAMES + 10)
        x.sample()
        ar.end_sample(*m.sample([[v, 0, 1], [v, 1, 1], [v + 1, 0, 1]]))
    ar.close()


def export(scene, path, progress=None):
    """Write the crowd in the folder of `path` (the .py script; the caches go to "abc" next to it). progress(i, n)
    -> False cancels. Returns {"file", "agents", "rigs"}."""
    c = getattr(scene, "crowd", None) or {}
    if not c.get("agents"):
        raise ValueError("the scene has no crowd agents")
    folder = os.path.dirname(os.path.abspath(path))
    abc = os.path.join(folder, "abc")
    os.makedirs(abc, exist_ok=True)
    name = os.path.splitext(os.path.basename(path))[0]
    by = {}                                          # the clips each variant uses
    for a in c["agents"]:
        by.setdefault(a["source"], set()).add(a["clip"])
    length = lambda ci: c["clips"][ci]["end"] - c["clips"][ci]["start"] + 1
    total = sum(length(ci) for cis in by.values() for ci in cis)
    done = 0
    materials, mat_index, rigs = [], {}, []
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

    order = sorted(by)
    for si in order:
        src = c["sources"][si]
        rig = cr._rig(src["rig"])
        fname = _unique(_clean("%s__%s" % (name, src["name"])), files) + ".abc"
        ar = Archive(os.path.join(abc, fname), fps=scene.fps, start=0, app="toolanim",
                     description="Crowd: %s" % src["name"])
        objs, meshes, clips, at = [], {}, {}, 0
        try:
            for ci in sorted(by[si]):
                b = cr.bake(src, c["clips"][ci])
                shown = [m for m in b["meshes"] if len(m["tris"])]
                if not clips:
                    used = set()
                    for i, m in enumerate(shown):
                        for part, md, counts, faces, uv, verts in _parts(rig, m, _clean(m["name"])):
                            part = _unique(part, used)
                            x = ar.xform(part)
                            objs.append((x, ar.mesh(part + "Shape", x, counts, faces, uv, False), i, verts))
                            meshes[part] = material(md, m.get("base_dir", ""))
                clips[ci] = [at, b["nf"]]
                for f in range(b["nf"]):
                    if progress is not None and progress(done + f, total) is False:
                        raise RuntimeError("export cancelled")
                    lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
                    for x, m, i, verts in objs:
                        x.sample()
                        p, q = m.sample(shown[i]["P"][f][verts])
                        lo, hi = np.minimum(lo, p), np.maximum(hi, q)
                    ar.end_sample(lo, hi)
                at += b["nf"]
                done += b["nf"]
        except Exception:
            ar.og.f.close()
            raise
        ar.close()
        rigs.append({"name": _unique(src["name"], labels), "file": fname, "frames": at, "clips": clips,
                     "meshes": meshes})
    agents = [{"id": a["id"], "rig": order.index(a["source"]), "clip": a["clip"], "offset": int(a.get("offset", 0)),
               "speed": round(float(a.get("speed", 1.0)), 4), "M": [round(float(v), 6) for v in a["M"]]}
              for a in sorted(c["agents"], key=lambda a: a["id"])]
    _write_probe(os.path.join(abc, "probe.abc"))
    data = {"name": name, "folder": folder, "fps": float(scene.fps), "range": [int(scene.start), int(scene.end)],
            "probe_frames": PROBE_FRAMES, "materials": materials, "rigs": rigs,
            "clips": [k["name"] for k in c["clips"]], "agents": agents}
    with open(os.path.join(os.path.dirname(__file__), "c4d_loader.py"), encoding="utf-8") as f:
        code = f.read()
    mark = 'DATA = json.loads("{}")'
    if mark not in code:
        raise RuntimeError("c4d_loader.py has no place for the crowd data")
    with open(path, "w", encoding="utf-8") as f:
        f.write(code.replace(mark, "DATA = json.loads(%r)" % json.dumps(data), 1))
    return {"file": path, "agents": len(agents), "rigs": len(rigs)}
