"""Animate on the geometry (Rumba, Presto): which control moves the piece of skin under the mouse, and how.

Nothing to set up in the rig. The skin weights of the clicked vertex give its joint (adapter._mesh_picks); the rig's
graph gives the controls upstream of that joint, nearest first; and the rig itself is asked which of them really moves
the joint in the pose on screen. So the same arm gives its FK controls in FK and the hand's IK control in IK.
The answer is kept until a switch of the rig (any channel that is not translate / rotate / scale) changes.
"""
import numpy as np

_TRS = {a + x for a in ("translate", "rotate", "scale") for x in "XYZ"}
_TRS_SHORT = {"t": "translate", "r": "rotate"}


def _world(rig, name):
    n = rig.nodes.get(name)
    W = n.out.get("worldMatrix") if n is not None else None
    return None if W is None else np.array(W, float)


def _moved(a, b, size):
    if a is None or b is None:
        return False
    return np.abs(a[:3, :3] - b[:3, :3]).max() > 1e-4 or np.abs(a[3, :3] - b[3, :3]).max() > 1e-4 * size


def _limb_child(rig, joint):
    """The joint the limb goes on with: the child joint with most joints under it (None at the end of a chain)."""
    kids = rig.__dict__.get("_joint_kids")
    if kids is None:
        kids = rig._joint_kids = {}
        for n in rig.nodes.values():
            if n.type == "joint":
                p = n.parent
                while p is not None and p.type != "joint":
                    p = p.parent
                if p is not None:
                    kids.setdefault(p.name, []).append(n.name)

    def size(j, depth=0):
        return 1 + sum(size(k, depth + 1) for k in kids.get(j, ())) if depth < 60 else 1
    ks = kids.get(joint)
    return max(ks, key=size) if ks else None


def switches(scene, ri):
    """Signature of the rig's FK / IK, space... state."""
    inst = scene.rigs[ri]
    vals = inst.all_values(scene.frame)
    vals.update(scene.pending_for(ri) or {})
    return hash(tuple(sorted((c, round(float(v), 4)) for c, v in vals.items()
                             if c.rsplit(".", 1)[-1] not in _TRS)))


def vertex_joint(rig, mi, vi):
    pk = rig.meshes[mi].get("pick") or {}
    inf = pk.get("inf")
    if inf is None or vi >= len(inf) or inf[vi] < 0:
        return None
    return pk["joints"][int(inf[vi])]


def resolve(scene, ri, joint, fallback, visible=None):
    """(control, "translate" | "rotate" | None) for a joint. fallback: the control its weights point to."""
    inst = scene.rigs[ri]
    rig = inst.rig
    if not getattr(rig, "engine", False) or joint is None:
        return fallback, _by_channels(inst, fallback)
    memo = rig.__dict__.setdefault("_geo_memo", {})
    key = (joint, switches(scene, ri))
    if key in memo:
        return memo[key]
    cands = rig.pick_candidates(joint)
    if fallback and fallback not in cands:
        cands.append(fallback)
    if visible is not None:                            # controls the rig shows first (IK ones in IK...)
        cands.sort(key=lambda c: not visible(c))
    up = rig.nodes[joint].parent if joint in rig.nodes else None
    while up is not None and up.type != "joint":
        up = up.parent
    child = _limb_child(rig, joint)
    watch = [joint] + ([up.name] if up is not None else []) + ([child] if child else [])
    pend = dict(scene.pending_for(ri) or {})
    cur = lambda cid: scene.current_value(ri, cid)

    def shot(vals):
        p = dict(pend); p.update(vals)
        inst.apply(scene.frame, p, False)
        return [_world(rig, n) for n in watch]
    base = shot({})
    size = max(1.0, float(np.abs(base[0][3, :3]).max()) if base[0] is not None else 1.0)
    found = best = None
    try:
        for c in cands:
            tr = channels(inst, c, "t"); ro = channels(inst, c, "r")
            if not tr and not ro:
                continue
            got_t = shot({cid: cur(cid) + 0.01 * size for cid in tr}) if tr else base
            t_moves = _moved(base[0], got_t[0], size)
            got_r = shot({cid: cur(cid) + 0.15 for cid in ro}) if ro else base
            r_moves = _moved(base[0], got_r[0], size)
            if not t_moves and not r_moves:
                continue
            # moving it also moves the joint above (an IK goal, the hips) or there is none (the root): translate.
            # Otherwise it is a link of a chain: it turns
            chain = up is not None and not _moved(base[1], got_t[1], size)
            fk = "fk" in c.lower()         # (an FK neck also bends when its head moves)
            how = "translate" if t_moves and not r_moves or t_moves and not chain and not fk else "rotate"
            # best: it carries the rest of the limb and leaves the joint above alone (the arm's control, neither the
            # clavicle's nor a micro control). Then: it carries the limb (an IK goal). Then: the nearest that moves it
            got = got_r if r_moves else got_t
            carries = child is None or _moved(base[-1], got[-1], size)
            alone = child is None or up is None or not _moved(base[1], got[1], size)
            rank = 0 if carries and alone else 1 if carries else 2
            if best is None or rank < best:
                best, found = rank, (c, how)
            if rank == 0:
                break
    finally:
        shot({})                                       # the rig back on its pose
    if found is None:
        found = (fallback, _by_channels(inst, fallback))
    memo[key] = found
    return found


def channels(inst, ctl, kind):
    """Keyable translate ("t") / rotate ("r") channels of a control."""
    if ctl is None:
        return []
    return [cid for cid in ("%s.%s%s" % (ctl, _TRS_SHORT[kind], x) for x in "XYZ")
            if cid in inst.rig.channels and inst.is_keyable(cid)]


def _by_channels(inst, ctl):
    return "translate" if channels(inst, ctl, "t") else "rotate" if channels(inst, ctl, "r") else None
