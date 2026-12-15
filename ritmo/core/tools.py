"""Animator tools: mirror / flip poses, Euler filter, pose library, autosave helpers."""
import json
import math
import os
import re
import shutil
import time

import numpy as np

# ----------------------------------------------------------------------------- mirroring
_SIDE_PATTERNS = [
    (re.compile(r"_L(?=$|[_.\d])"), "_L", "_R"), (re.compile(r"_R(?=$|[_.\d])"), "_R", "_L"),
    (re.compile(r"^L_"), "L_", "R_"), (re.compile(r"^R_"), "R_", "L_"),
    (re.compile(r"Left"), "Left", "Right"), (re.compile(r"Right"), "Right", "Left"),
    (re.compile(r"_l(?=$|[_.\d])"), "_l", "_r"), (re.compile(r"_r(?=$|[_.\d])"), "_r", "_l"),
]


def mirror_name(name):
    """Name of the opposite-side control (same name for center controls)."""
    for rx, a, b in _SIDE_PATTERNS:
        if rx.search(name):
            return rx.sub(b, name, count=1)
    return name


def _rest_frame(rig, name):
    """Rest world rotation (rows = axes) of a control, or None."""
    n = rig.nodes.get(name)
    if n is None:
        return None
    prog = getattr(rig, "prog", None)
    if prog is not None and getattr(n, "wslot", None) is not None:
        M = prog.V0[n.wslot:n.wslot + 16].reshape(4, 4)[:3, :3]
    else:
        out = n.out if hasattr(n, "out") else {}
        M = out.get("worldMatrix") if isinstance(out, dict) else None
        if M is None:
            return None
        M = np.asarray(M)[:3, :3]
    nr = np.linalg.norm(M, axis=1)
    nr[nr == 0] = 1
    return M / nr[:, None]


_AXES = {"X": 0, "Y": 1, "Z": 2}


def mirror_signs(rig, src, dst, cache=None):
    """Per-axis sign that maps src's local channels onto dst's under a YZ-plane (X) reflection.
    Returns (translate signs[3], rotate signs[3])."""
    key = (src, dst)
    if cache is not None and key in cache:
        return cache[key]
    A = _rest_frame(rig, src); B = _rest_frame(rig, dst)
    if A is None or B is None:
        res = (np.array([-1.0, 1.0, 1.0]), np.array([1.0, -1.0, -1.0]))
    else:
        Am = A * np.array([-1.0, 1.0, 1.0])   # mirror every axis vector across X
        s = np.sign(np.einsum("ij,ij->i", Am, B))
        s[s == 0] = 1.0
        # reflections reverse rotation handedness: a rotation about a mirrored axis flips sign
        res = (s, -s)
    if cache is not None:
        cache[key] = res
    return res


def mirrored_value(rig, src_cid, value, cache=None):
    """(dst_cid, value) for a channel copied to the other side."""
    node, attr = src_cid.split(".", 1)
    dst_node = mirror_name(node)
    dst = "%s.%s" % (dst_node, attr)
    m = re.match(r"(translate|rotate)([XYZ])$", attr)
    if m:
        ts, rs = mirror_signs(rig, node, dst_node, cache)
        i = _AXES[m.group(2)]
        value = value * (ts[i] if m.group(1) == "translate" else rs[i])
    return dst, value


def mirror_pose(scene, ri, controls, mode="mirror"):
    """mode 'mirror': copy the selected side onto the other side; 'flip': swap both sides
    (center controls mirror onto themselves)."""
    inst = scene.rigs[ri]
    rig = inst.rig
    cache = {}
    names = set(controls)
    if mode == "flip":
        names |= {mirror_name(c) for c in controls}
    vals = {}
    for cid in rig.channels:
        node = cid.split(".", 1)[0]
        if node in names:
            vals[cid] = scene.current_value(ri, cid)
    writes = {}
    for cid, v in vals.items():
        node = cid.split(".", 1)[0]
        dst, dv = mirrored_value(rig, cid, v, cache)
        if dst not in rig.channels:
            continue
        if mode == "mirror" and mirror_name(node) == node:
            continue
        if mode == "mirror" and dst.split(".", 1)[0] in controls and mirror_name(node) != node:
            continue  # do not overwrite a control that is itself a source
        writes[dst] = dv
    return writes


# ----------------------------------------------------------------------------- Euler filter
_MID = {0: 1, 1: 2, 2: 0, 3: 2, 4: 0, 5: 1}   # middle axis of each rotate order


def _closest_euler(e, prev, ro):
    best = None; bd = 1e300
    mid = _MID.get(int(ro), 1)
    for alt in (0, 1):
        c = list(e)
        if alt:
            c = [math.pi - c[k] if k == mid else c[k] + math.pi for k in range(3)]
        c = [c[k] - 2 * math.pi * round((c[k] - prev[k]) / (2 * math.pi)) for k in range(3)]
        d = sum((c[k] - prev[k]) ** 2 for k in range(3))
        if d < bd:
            bd, best = d, c
    return best


def euler_filter(scene, ri, controls):
    """Make every rotation key the closest equivalent of the previous one (no 360 / gimbal flips).
    Works on the active layer's curves. Returns the number of keys changed."""
    inst = scene.rigs[ri]
    changed = 0
    for ctrl in controls:
        cids = ["%s.rotate%s" % (ctrl, a) for a in "XYZ"]
        curves = [inst.curves.get(c) for c in cids]
        if not any(c and c.keys for c in curves):
            continue
        times = sorted({k.t for c in curves if c for k in c.keys})
        ro = 0
        n = inst.rig.nodes.get(ctrl)
        if n is not None:
            ro = int(n.values.get("rotateOrder", 0) or 0) if hasattr(n, "values") else 0
        prev = None
        for t in times:
            e = [c.evaluate(t) if c and c.keys else inst.base_value(cid, t) for c, cid in zip(curves, cids)]
            if prev is None:
                prev = e
                continue
            ne = _closest_euler(e, prev, ro)
            for k in range(3):
                c = curves[k]
                if c is None or not c.keys:
                    continue
                key = c.key_at(t)
                if key is not None and abs(key.v - ne[k]) > 1e-9:
                    key.v = ne[k]
                    changed += 1
            prev = ne
        for c in curves:
            if c:
                c.recompute()
    scene.invalidate()
    return changed


# ----------------------------------------------------------------------------- pose library
def library_root():
    root = os.environ.get("RITMO_POSE_LIBRARY") or os.path.join(os.path.expanduser("~"), ".ritmo", "poses")
    os.makedirs(root, exist_ok=True)
    return root


def save_pose(scene, ri, controls, name, folder=None, image=None):
    inst = scene.rigs[ri]
    vals = {}
    for cid in inst.rig.channels:
        if cid.split(".", 1)[0] in controls:
            vals[cid] = scene.current_value(ri, cid)
    folder = folder or library_root()
    os.makedirs(folder, exist_ok=True)
    safe = re.sub(r"[^\w\- ]", "_", name).strip() or "pose"
    path = os.path.join(folder, safe + ".rpose.json")
    data = {"format": "ritmo-pose", "version": 1, "name": name, "rig": inst.rig.name,
            "created": time.strftime("%Y-%m-%d %H:%M:%S"), "values": vals}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    if image is not None:
        image.save(path.replace(".rpose.json", ".png"))
    return path


def list_poses(folder=None):
    folder = folder or library_root()
    res = []
    for fn in sorted(os.listdir(folder)):
        if fn.endswith(".rpose.json"):
            p = os.path.join(folder, fn)
            try:
                with open(p, encoding="utf-8") as f:
                    d = json.load(f)
            except Exception:
                continue
            img = p.replace(".rpose.json", ".png")
            res.append({"path": p, "name": d.get("name", fn), "rig": d.get("rig"), "n": len(d.get("values", {})),
                        "image": img if os.path.exists(img) else None})
    return res


def pose_values(scene, ri, path, amount=1.0, mirror=False, only=None):
    """Target channel values for applying a stored pose (blended with the current pose)."""
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    inst = scene.rigs[ri]
    cache = {}
    out = {}
    for cid, v in d.get("values", {}).items():
        if mirror:
            cid, v = mirrored_value(inst.rig, cid, v, cache)
        if cid not in inst.rig.channels:
            continue
        if only is not None and cid.split(".", 1)[0] not in only:
            continue
        cur = scene.current_value(ri, cid)
        out[cid] = cur + (v - cur) * amount
    return out


# ----------------------------------------------------------------------------- autosave / backup
def backup_file(path, keep=20):
    """Copy an existing scene file into backup/ next to it before it is overwritten."""
    if not path or not os.path.exists(path):
        return None
    folder = os.path.join(os.path.dirname(os.path.abspath(path)), "backup")
    os.makedirs(folder, exist_ok=True)
    base, ext = os.path.splitext(os.path.basename(path))
    dst = os.path.join(folder, "%s_%s%s" % (base, time.strftime("%Y%m%d_%H%M%S"), ext))
    shutil.copy2(path, dst)
    olds = sorted(f for f in os.listdir(folder) if f.startswith(base + "_"))
    for f in olds[:-keep]:
        try:
            os.remove(os.path.join(folder, f))
        except OSError:
            pass
    return dst


def autosave_path(scene_path, slot=0):
    if scene_path:
        folder = os.path.join(os.path.dirname(os.path.abspath(scene_path)), "autosave")
        base = os.path.splitext(os.path.basename(scene_path))[0]
    else:
        folder = os.path.join(os.path.expanduser("~"), ".ritmo", "autosave")
        base = "untitled"
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, "%s_autosave_%d.toolanim" % (base, slot % 3))


# ----------------------------------------------------------------------------- space switch
def _ctrl_world(scene, ri, ctrl, frame, overrides):
    """World matrix of a control at a frame with some channels overridden (exact evaluation)."""
    inst = scene.rigs[ri]
    vals = dict(scene.pending_for(ri)) if frame == scene.frame else {}
    vals.update(overrides)
    inst.apply(frame, vals, True)
    snap = inst.rig.snapshot()
    return snap["ctrl"][ctrl].copy()


def _local_matrix(node, vals, ctrl):
    from . import mathutil as mu
    t = [vals.get("%s.translate%s" % (ctrl, a), 0.0) for a in "XYZ"]
    r = [vals.get("%s.rotate%s" % (ctrl, a), 0.0) for a in "XYZ"]
    s = [vals.get("%s.scale%s" % (ctrl, a), 1.0) for a in "XYZ"]
    ro = int(node.values.get("rotateOrder", 0) or 0)
    ra = np.asarray(node.values.get("rotateAxis", [0, 0, 0]), float)
    jo = np.asarray(node.values.get("jointOrient", [0, 0, 0]), float)
    m = mu.scale_mat(s) @ mu.euler_to_mat(ra, 0) @ mu.euler_to_mat(r, ro) @ mu.euler_to_mat(jo, 0) @ mu.translate_mat(t)
    return m, ro, ra, jo


def local_from_world(scene, ri, ctrl, W_target, frame=None):
    """Channel values {cid: value} (internal units) that put a control at world matrix W_target (4x4 rows,
    Maya convention) at a frame; only the free translate / rotate / scale channels are returned."""
    from . import mathutil as mu
    inst = scene.rigs[ri]
    rig = inst.rig
    node = rig.nodes[ctrl]
    f = scene.frame if frame is None else frame
    trs = [c for c in ("%s.%s%s" % (ctrl, k, a) for k in ("translate", "rotate", "scale") for a in "XYZ")
           if c in rig.channels]
    cur = {c: (scene.current_value(ri, c) if f == scene.frame else inst.channel_value(c, f)) for c in trs}
    W_cur = _ctrl_world(scene, ri, ctrl, f, {})
    L_cur, ro, ra, jo = _local_matrix(node, cur, ctrl)
    P = np.linalg.inv(L_cur) @ W_cur                  # parent space (with offsets) of the control
    L = np.asarray(W_target, float) @ np.linalg.inv(P)
    t = L[3, :3].copy()
    m3 = L[:3, :3]
    sc = np.linalg.norm(m3, axis=1)
    R = m3 / np.where(sc == 0, 1.0, sc)[:, None]
    R = mu.euler_to_mat(ra, 0)[:3, :3].T @ R @ mu.euler_to_mat(jo, 0)[:3, :3].T
    r = _closest_euler(mu.rot3_to_euler(R, ro), [cur.get("%s.rotate%s" % (ctrl, a), 0.0) for a in "XYZ"], ro)
    out = {}
    for i, a in enumerate("XYZ"):
        for kind, v in (("translate", t[i]), ("rotate", r[i]), ("scale", sc[i])):
            c = "%s.%s%s" % (ctrl, kind, a)
            chn = rig.channels.get(c)
            if chn is not None and not (chn.minv is not None and chn.minv == chn.maxv):
                out[c] = float(v)
    return out


def space_switch(scene, ri, ctrl, switch_cid, new_value, frames=None, key=True):
    """Change a space / follow attribute while keeping the control's world transform.
    frames=None: current frame only; otherwise every listed frame (e.g. all keys in range)."""
    from . import mathutil as mu
    inst = scene.rigs[ri]
    rig = inst.rig
    node = rig.nodes[ctrl]
    frames = [scene.frame] if frames is None else sorted(set(frames))
    trs = [c for c in ("%s.%s%s" % (ctrl, k, a) for k in ("translate", "rotate", "scale") for a in "XYZ")
           if c in rig.channels]
    plan = []
    for f in frames:
        cur = {c: (scene.current_value(ri, c) if f == scene.frame else inst.channel_value(c, f)) for c in trs}
        W_old = _ctrl_world(scene, ri, ctrl, f, {})
        W_tmp = _ctrl_world(scene, ri, ctrl, f, {switch_cid: new_value})
        L_cur, ro, ra, jo = _local_matrix(node, cur, ctrl)
        P_new = np.linalg.inv(L_cur) @ W_tmp
        L = W_old @ np.linalg.inv(P_new)
        t = L[3, :3].copy()
        m3 = L[:3, :3]
        sc = np.linalg.norm(m3, axis=1)
        R = m3 / sc[:, None]
        R = mu.euler_to_mat(ra, 0)[:3, :3].T @ R @ mu.euler_to_mat(jo, 0)[:3, :3].T
        r = mu.rot3_to_euler(R, ro)
        prev = [cur.get("%s.rotate%s" % (ctrl, a), 0.0) for a in "XYZ"]
        r = _closest_euler(r, prev, ro)
        out = {switch_cid: new_value}
        for i, a in enumerate("XYZ"):
            for kind, v in (("translate", t[i]), ("rotate", r[i]), ("scale", sc[i])):
                c = "%s.%s%s" % (ctrl, kind, a)
                chn = rig.channels.get(c)
                if chn is not None and not (chn.minv is not None and chn.minv == chn.maxv):
                    if abs(v - cur.get(c, v)) > 1e-9 or kind != "scale":
                        out[c] = float(v)
        plan.append((f, out))
    # apply
    cur_frame = scene.frame
    for f, out in plan:
        if key and (f != cur_frame or any(inst.curves.get(c) for c in out)):
            for c, v in out.items():
                if f == cur_frame:
                    scene.pending[(ri, c)] = v
                else:
                    curve = inst.curves.get(c)
                    from .animation import AnimCurve
                    if curve is None:
                        curve = inst.curves[c] = AnimCurve()
                    curve.set_key(f, inst.to_layer_value(c, f, v))
            if f == cur_frame:
                scene.set_key(ri, list(out))
        else:
            for c, v in out.items():
                scene.set_value(ri, c, v)
    scene.invalidate()
    return plan


# ----------------------------------------------------------------------------- rotate order switch
ORDER_NAMES = ["xyz", "yzx", "zxy", "xzy", "yxz", "zyx"]


def gimbal_risk(values_rad, ro):
    """How close a rotation is to gimbal lock in a given order (|cos(middle angle)|, 0 = locked)."""
    mid = _MID.get(int(ro), 1)
    return abs(math.cos(values_rad[mid]))


def best_rotate_order(scene, ri, ctrl):
    """Order whose middle angle stays farthest from +-90 over the keyed frames (Rumba 'best rotate order')."""
    from . import mathutil as mu
    inst = scene.rigs[ri]
    cids = ["%s.rotate%s" % (ctrl, a) for a in "XYZ"]
    times = sorted({k.t for c in cids for k in (inst.layer_curves[0].get(c).keys if inst.layer_curves[0].get(c) else [])}) \
        or [scene.frame]
    node = inst.rig.nodes[ctrl]
    cur = int(node.values.get("rotateOrder", 0) or 0)
    best, score = cur, -1.0
    for ro in range(6):
        worst = 1.0
        for t in times:
            r = [inst.channel_value(c, t) for c in cids]
            R = mu.euler_to_mat(r, cur)[:3, :3]
            worst = min(worst, gimbal_risk(mu.rot3_to_euler(R, ro), ro))
        if worst > score + 1e-9:
            best, score = ro, worst
    return best


def rotate_order_switch(scene, ri, ctrl, new_ro):
    """Change a control's rotate order keeping its orientation on every key (and keeping Euler continuity)."""
    from . import mathutil as mu
    from .animation import AnimCurve
    inst = scene.rigs[ri]
    rig = inst.rig
    node = rig.nodes[ctrl]
    old = int(node.values.get("rotateOrder", 0) or 0)
    if old == new_ro:
        return 0
    cids = ["%s.rotate%s" % (ctrl, a) for a in "XYZ"]
    base = inst.base_curves if hasattr(inst, "base_curves") else inst.layer_curves[0]
    times = sorted({k.t for c in cids if base.get(c) for k in base[c].keys})
    changed = 0
    if times:
        prev = None
        new_vals = {}
        for t in times:
            r = [inst.channel_value(c, t) for c in cids]
            e = mu.rot3_to_euler(mu.euler_to_mat(r, old)[:3, :3], new_ro)
            e = _closest_euler(e, prev if prev is not None else r, new_ro)
            new_vals[t] = e
            prev = e
        for i, c in enumerate(cids):
            if c not in rig.channels:
                continue
            curve = base.get(c)
            if curve is None:
                curve = base[c] = AnimCurve()
            for t, e in new_vals.items():
                curve.set_key(t, e[i] - inst.layer_offset(c, t))
                changed += 1
    # static (un-keyed) rotation at the current frame
    r = [scene.current_value(ri, c) for c in cids]
    e = _closest_euler(mu.rot3_to_euler(mu.euler_to_mat(r, old)[:3, :3], new_ro), r, new_ro)
    for i, c in enumerate(cids):
        if c in rig.channels and not (base.get(c) and base[c].keys):
            inst.static[c] = e[i] - inst.layer_offset(c, scene.frame)
    if hasattr(rig, "set_rotate_order"):
        rig.set_rotate_order(ctrl, new_ro)
    inst.rotate_orders[ctrl] = int(new_ro)
    scene.pending.clear()
    scene.invalidate()
    return changed
