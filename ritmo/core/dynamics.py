"""Dynamics layer (Rumba style, chains): overlap / follow-through for FK chains (tails, hair, ears...).

Each control of the chain drives a segment towards the next one. The segment tips are particles that
keep their length, are pulled back towards the animated pose (stiffness), lose energy (damping) and
fall with gravity. The result is baked as rotation keys on a new additive animation layer.
"""
import math

import numpy as np

from . import mathutil as mu


def _rot_between(a, b):
    """Row-vector rotation D with a @ D ~ b (unit vectors)."""
    a = a / max(np.linalg.norm(a), 1e-12)
    b = b / max(np.linalg.norm(b), 1e-12)
    ax = np.cross(a, b)
    s = np.linalg.norm(ax)
    c = float(np.clip(np.dot(a, b), -1.0, 1.0))
    if s < 1e-9:
        return np.identity(3)
    return mu.axis_angle_mat(ax / s, math.atan2(s, c))[:3, :3]


def chain_order(rig, names):
    """Sort the selected controls root -> tip (ancestors first)."""
    def depth(n):
        d, p = 0, rig.nodes[n].parent
        while p is not None:
            d += 1
            p = p.parent
        return d
    return sorted(names, key=depth)


def simulate(scene, ri, names, start, end, stiffness=0.25, damping=0.15, gravity=0.0, substeps=4, chan_map=None):
    """Returns {frame: {control: (rx, ry, rz) absolute local euler}} for every control but the tip."""
    inst = scene.rigs[ri]
    rig = inst.rig
    names = chain_order(rig, names)
    if len(names) < 2:
        return {}
    # animated pose of the chain on every frame
    anim = {}
    for f in range(start, end + 1):
        inst.apply(f, None, True)
        snap = rig.snapshot()
        pos = [snap["ctrl"][n][3, :3].copy() for n in names]
        # tip extension: continue the last segment so the tip control turns as well
        pos.append(pos[-1] + (pos[-1] - pos[-2]))
        world = {n: snap["ctrl"][n].copy() for n in names}
        parents = {}
        for n in names:
            node = rig.nodes[n]
            par = node.parent.out.get("worldMatrix", np.identity(4)) if node.parent is not None else np.identity(4)
            opm = mu.as_mat(node.values.get("offsetParentMatrix"))
            parents[n] = mu.normalize_rows((opm @ par)[:3, :3].copy())
        anim[f] = (np.array(pos), world, parents)
    k = len(names) + 1
    lengths = np.linalg.norm(np.diff(anim[start][0], axis=0), axis=1)
    p = anim[start][0].copy()
    prev = p.copy()
    g = np.array([0.0, -gravity, 0.0])
    out = {}
    for f in range(start, end + 1):
        target = anim[f][0]
        for sub in range(substeps):
            a = (sub + 1) / float(substeps)
            tgt = anim[f - 1][0] * (1 - a) + target * a if f > start else target
            vel = (p - prev) * (1.0 - damping)
            prev = p.copy()
            p = p + vel + g / (substeps * substeps)
            p += (tgt - p) * (stiffness / substeps)
            p[0] = tgt[0]                                   # the root follows the animation
            for i in range(1, k):                            # keep segment lengths
                d = p[i] - p[i - 1]
                L = np.linalg.norm(d)
                if L > 1e-12:
                    p[i] = p[i - 1] + d / L * lengths[i - 1]
        _, world, parents = anim[f]
        res = {}
        acc = np.identity(3)               # world delta already applied to the parent control
        for i, n in enumerate(names):
            D = _rot_between(target[i + 1] - target[i], p[i + 1] - p[i])
            node = rig.nodes[n]
            chans = chan_map(n) if chan_map else {}
            r0 = np.array([inst.channel_value(chans[c], f) if c in chans else 0.0 for c in ("rx", "ry", "rz")])
            ro = int(node.values.get("rotateOrder", 0) or 0)
            R = mu.euler_to_mat(r0, ro)[:3, :3]
            JO = mu.euler_to_mat(np.asarray(node.values.get("jointOrient", [0, 0, 0]), float))[:3, :3] \
                if node.type == "joint" else np.identity(3)
            A = parents[n]
            # new world = old world @ D ; the parent already turned by acc: express it locally
            Rn = R @ JO @ A @ D @ acc.T @ A.T @ JO.T
            e = np.array(mu.rot3_to_euler(Rn, ro))
            e = r0 + (e - r0 + math.pi) % (2 * math.pi) - math.pi
            res[n] = tuple(float(x) for x in e)
            acc = D
        out[f] = res
    inst.apply(scene.frame, None, True)
    return out


def bake_to_layer(scene, ri, result, chan_map, name="Dynamics"):
    """Writes the simulated rotations as offsets on a new additive layer. Returns the layer index."""
    inst = scene.rigs[ri]
    li = scene.add_layer(name)
    from .animation import AnimCurve
    layer = inst.layer_curves[li]
    for f in sorted(result):
        for n, e in result[f].items():
            chans = chan_map(n)
            for c, v in zip(("rx", "ry", "rz"), e):
                if c not in chans:
                    continue
                cid = chans[c]
                base = inst.channel_value(cid, f) - (layer[cid].evaluate(f) if cid in layer else 0.0)
                layer.setdefault(cid, AnimCurve()).set_key(f, v - base, "auto")
    scene.invalidate()
    return li
