"""Where a referenced / imported set object is at a frame, without a viewport (exports, renders): its own
override, its rigid Alembic motion, the Maya shot placement, the overrides of the groups above it and the set's
keyable group (model rig node). The viewport's set_matrix gives the same."""
import numpy as np


def _ancestors(path):
    out = []
    p = (path or "").rstrip("/")
    while "/" in p:
        p = p.rsplit("/", 1)[0]
        if not p:
            break
        out.append(p)
    return out


def group_matrix(scene, si, snaps):
    """World matrix of set si's keyable group at the frame of snaps (identity when it has none)."""
    st = scene.sets[si]
    nm = st.get("node")
    mr = scene.model_rig() if nm else None
    if mr is None or mr not in scene.rigs:
        return np.identity(4)
    ri = scene.rigs.index(mr)
    W = (snaps[ri] or {}).get("ctrl", {}).get(nm) if ri < len(snaps) else None
    return np.identity(4) if W is None else np.asarray(W, float)


def group_visible(scene, si, frame):
    hit = scene.set_node(si)
    if hit is None:
        return True
    cid = hit[1] + ".visibility"
    rig = scene.rigs[hit[0]]
    return cid not in rig.rig.channels or rig.channel_value(cid, frame) >= 0.5


def object_matrix(scene, si, md, frame, snaps):
    """Row-vector world delta of one loaded mesh of set si at `frame`."""
    from .sets import override_matrix, mesh_pivot
    from ..core.timewarp import scene_time
    st = scene.sets[si]
    ovs = st.get("overrides") or {}
    path = md.get("path", md.get("name"))
    M = np.identity(4)
    ov = ovs.get(path)
    if ov:
        piv = md.get("_pivot")
        if piv is None:
            piv = md["_pivot"] = mesh_pivot(md["points"])
        M = override_matrix(ov, piv)
    anim = md.get("anim")
    if anim is not None:
        ts, D = anim
        t = float(scene_time(scene, frame)) / float(scene.fps or 24.0)
        i = int(np.clip(np.searchsorted(ts, t), 1, len(ts) - 1))
        f = float(np.clip((t - ts[i - 1]) / max(ts[i] - ts[i - 1], 1e-12), 0.0, 1.0))
        M = M @ (np.asarray(D[i - 1]) * (1.0 - f) + np.asarray(D[i]) * f)
    if st.get("matrix") is not None:
        M = M @ np.asarray(st["matrix"], float).reshape(4, 4)
    for p_ in _ancestors(path):
        if ovs.get(p_):
            M = M @ override_matrix(ovs[p_], (0.0, 0.0, 0.0))
    return M @ group_matrix(scene, si, snaps)


def corner_points(scene, md, frame):
    """The mesh's points at `frame` (deforming caches read again), one per face corner, before placement."""
    from . import animcache
    from ..core.timewarp import scene_time
    if animcache.is_animated(md):
        P = animcache.points(md, round(float(scene_time(scene, frame)) / float(scene.fps or 24.0), 6))
        if P is not None:
            return np.asarray(P, float)
    return np.asarray(md["points"], float)


def visible(scene, si, md, frame):
    st = scene.sets[si]
    if not st.get("visible", True) or not group_visible(scene, si, frame):
        return False
    p = md.get("path", md.get("name"))
    for h in st.get("hidden") or ():
        if p == h or p.startswith(h.rstrip("/") + "/"):
            return False
    return True
