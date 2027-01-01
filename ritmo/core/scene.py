"""Scene: rig instances, animation, frame cache, undo, save/load."""
import copy
import json
import pickle
import math
import re
import os
import time

import numpy as np

from .graph import Rig
from .animation import AnimCurve, FrozenCurve, eval_curves

# Listeners of channel edits, called as hook(kind, rig index, channel ids) with kind "value" (a value was set:
# a drag, the Channel Box, setAttr) or "keys" (keys were written). The maya.cmds layer turns them into Maya's
# attribute-changed and animCurve-edited callbacks (MNodeMessage / MAnimMessage) that tools like AnimKey use.
CHANGE_HOOKS = []


def _notify(kind, ri, cids):
    for h in list(CHANGE_HOOKS):
        try:
            h(kind, ri, cids)
        except Exception:
            import traceback
            traceback.print_exc()
from .. import crashlog


class _Frozen:
    """A packed (pickled) part of an undo state; equal parts of consecutive steps share one."""
    __slots__ = ("blob",)

    def __init__(self, blob):
        self.blob = blob


def _engine_part(edits):
    """The reference edits that change the rig itself (it compiles with them): Channel Box unlock / keyable /
    break, and "graph" (Maya nodes added on the referenced rig)."""
    from ..engine.compiler import norm_edits
    return norm_edits(edits)


class RigInstance:
    def __init__(self, rig, namespace):
        self.rig = rig
        self.namespace = namespace
        # animation layers: [0] = base layer (absolute values), [1..] = additive layers (offsets)
        self.layer_curves = [{cid: c.copy() for cid, c in rig.initial_anim.items()}]
        self.layers_meta = None                # shared Scene.layers list (name/weight/mute/solo)
        self.active = 0
        self.static = dict(rig.rest_values)    # values of un-keyed channels (base layer)
        self.rotate_orders = {}                # control -> rotate order changed in toolanim
        self.mesh_vis = None                   # {"start": f, "tracks": {shape: [0/1 per frame]}} from a Maya shot
        self.driven = None                     # rig nodes the Maya shot drives (constraints made in the shot), baked
        self.look = {}                         # Attribute Editor edits: {"materials": {name: {...}}, "curves": {ctrl: rgb}}
        self.sculpt = {}                       # sculpt layer: {mesh index: {frame: (nv, 3) local deltas}}
        self.sculpt_on = True
        self.sculpt_weight = 1.0
        self.skin_edits = {}                   # painted skin weights: {(skinCluster, geometry index): {vertex: {influence: w}}}
        self._skin_orig = {}                   # the rig's own rows of the painted vertices
        self._skins = None
        self._topo = {}
        self._visible = True
        self.hidden_nodes = set()             # outliner eye: rig nodes hidden with everything under them
        # Channel Box edits, like Maya's reference edits: {"lock", "hide", "nonkeyable"} made here, and
        # {"unlock", "keyable", "break"} that change the rig (it is compiled again with them)
        self.attr_edits = {}
        self.muted = {}                        # Channel Box Mute: {cid: value held while muted}
        self.ref_locked = False                # Reference Editor > Lock Reference: no edits at all
        self.root_parent = None                # the Maya shot group the rig sits in: {"tops": {node: {"start", "m"}}}
        self.layer_hidden = False              # hidden by a display layer (V off, or P off while playing)
        self.layer_locked = False              # display layer in template / reference mode: not selectable
        self.source = None                     # Maya rig file this rig references (Reference Editor)
        self.loaded = True                     # unloaded references are not evaluated (lighter scene)
        self._frozen = None                    # snapshot shown while unloaded
        self._import_state = None              # curves / statics as read from the Maya shot (save keeps only edits)
        self.engine = getattr(rig, "engine", False)
        self.pick_map = {} if self.engine else self._build_pick_map()

    @property
    def visible(self):
        return self._visible and not self.layer_hidden

    @visible.setter
    def visible(self, v):
        self._visible = bool(v)

    # ------------------------------------------------------------------ skin weights (Paint Skin Weights)
    def skins(self):
        """Skin clusters of the rig that end in a shown mesh: [{name, gi, start, influences, nv, mesh}]."""
        if self._skins is None:
            prog = getattr(self.rig, "prog", None)
            if prog is None:
                self._skins = []
            else:
                from ..engine import skinweights as sw
                self._skins = [s for s in sw.skins(prog) if s["mesh"] is not None]
        return self._skins

    def skin_for_mesh(self, mi):
        return next((s for s in self.skins() if s["mesh"] == mi), None)

    def skin_rows(self, sk, verts):
        from ..engine import skinweights as sw
        return sw.rows(self.rig.prog, sk["start"], verts)

    def set_skin_rows(self, sk, new_rows):
        """Write painted rows into the rig (remembering the rig's own rows for undo / reset)."""
        if not new_rows:
            return
        from ..engine import skinweights as sw
        key = (sk["name"], sk["gi"])
        orig = self._skin_orig.setdefault(key, {})
        missing = [v for v in new_rows if v not in orig]
        if missing:
            orig.update(sw.rows(self.rig.prog, sk["start"], missing))
        sw.set_rows(self.rig.prog, sk["start"], new_rows)
        ed = self.skin_edits.setdefault(key, {})
        for v, r in new_rows.items():
            ed[int(v)] = dict(r)

    def apply_skin_edits(self, edits):
        """Make the painted weights exactly `edits` (vertices painted now but not in it go back to the rig's)."""
        from ..engine import skinweights as sw
        by_key = {(s["name"], s["gi"]): s for s in self.skins()}
        for key in set(self.skin_edits) | set(edits):
            sk = by_key.get(key)
            if sk is None:
                continue
            want = edits.get(key, {})
            cur = self.skin_edits.get(key, {})
            orig = self._skin_orig.setdefault(key, {})
            missing = [v for v in want if v not in orig]
            if missing:
                orig.update(sw.rows(self.rig.prog, sk["start"], missing))
            rows = {v: orig[v] for v in cur if v not in want and v in orig}
            rows.update({v: r for v, r in want.items() if cur.get(v) != r})
            if rows:
                sw.set_rows(self.rig.prog, sk["start"], rows)
        self.skin_edits = {k: {v: dict(r) for v, r in d.items()} for k, d in edits.items() if d}

    def serialize_skin(self):
        out = {}
        by_key = {(s["name"], s["gi"]): s for s in self.skins()}
        for (name, gi), rows in self.skin_edits.items():
            sk = by_key.get((name, gi))
            if sk is None or not rows:
                continue
            infl = sk["influences"]
            out.setdefault(name, {})[str(gi)] = {str(v): [[infl[j], round(float(w), 7)] for j, w in sorted(r.items())]
                                                 for v, r in sorted(rows.items())}
        return out

    def load_skin(self, data):
        """Painted weights from a saved scene (influences by name: a rig re-exported in another order still works)."""
        edits = {}
        by_key = {(s["name"], s["gi"]): s for s in self.skins()}
        for name, per_gi in (data or {}).items():
            for gi, rows in per_gi.items():
                sk = by_key.get((name, int(gi)))
                if sk is None:
                    continue
                idx = {n: j for j, n in enumerate(sk["influences"])}
                ed = {}
                for v, pairs in rows.items():
                    v = int(v)
                    if v >= sk["nv"]:
                        continue
                    ed[v] = {idx[n]: float(w) for n, w in pairs if n in idx}
                edits[(name, int(gi))] = ed
        self.apply_skin_edits(edits)

    def topo(self, mi):
        if mi not in self._topo:
            from .sculpt import MeshTopo
            m = self.rig.meshes[mi]
            self._topo[mi] = MeshTopo(m["tris"], m["n"])
        return self._topo[mi]

    def apply_sculpt(self, snap, frame):
        """Add the sculpt layer to the deformed meshes of a snapshot."""
        if not self.sculpt or not self.sculpt_on or self.sculpt_weight == 0.0:
            return snap
        from .sculpt import interp, to_world
        for mi, keys in self.sculpt.items():
            d = interp(keys, self.wt(frame))
            if d is None or mi >= len(snap["mesh"]):
                continue
            P = np.asarray(snap["mesh"][mi], float)
            if P.ndim != 2 or len(P) != len(d):
                continue
            snap["mesh"][mi] = (P + to_world(self.topo(mi), P, d) * self.sculpt_weight).astype(snap["mesh"][mi].dtype)
        return snap

    def apply_look(self):
        """Material / control colour edits made in the Attribute Editor, applied to the rig's display data."""
        mats = (self.look or {}).get("materials", {})
        if mats:
            for m in self.rig.meshes:
                sh = m.get("shading") or (m.get("src") or {}).get("shading")
                for md in (sh or {}).get("materials", []) if isinstance(sh, dict) else []:
                    md.update(mats.get(md.get("name"), {}))
        for name, col in (self.look or {}).get("curves", {}).items():
            n = self.rig.nodes.get(name)
            if n is not None:
                for shp in n.shapes:
                    shp["color"] = list(col)

    def _apply_root_parent(self, frame):
        """The shot group's world matrix as the rig top node's offsetParentMatrix (Maya: the rig is a child of it)."""
        import numpy as _np
        prog = self.rig.prog
        base = self.__dict__.setdefault("_opm0", {})
        for name, d in (self.root_parent.get("tops") or {}).items():
            ms = d["m"]
            k = min(max(int(round(float(frame) - d.get("start", 0))), 0), len(ms) - 1)
            M = _np.asarray(ms[k], float).reshape(4, 4)
            if name not in base:
                nd = prog.compiler.nodes.get(name) or {}
                v = nd.get("values", {}).get("offsetParentMatrix")
                base[name] = _np.asarray(v, float).reshape(4, 4) if v is not None and _np.size(v) == 16 else _np.identity(4)
            self.rig.set_node_plug(name, "offsetParentMatrix", list((base[name] @ M).ravel()))

    def _folded_children(self, name):
        """A shot-driven node the rig export folded away (a static group like MainSystem): the compiled nodes right
        under it, with the constant parent world they were compiled with. [(child, P_rest, OPM0)], X_rest or None."""
        import numpy as _np
        cache = self.__dict__.setdefault("_folded", {})
        if name in cache:
            return cache[name]
        c = self.rig.prog.compiler
        data = self.rig.prog.data
        kids = {}
        for row in data.get("outliner") or ():
            kids.setdefault(row[1], []).append(row[0])
        out, rest = [], None
        stack = [(k, True) for k in kids.get(name, ())]
        while stack:
            k, direct = stack.pop()
            nd = c.nodes.get(k)
            if nd is not None and not nd.get("parent"):
                pw = nd.get("values", {}).get("parentWorld")
                P = _np.asarray(pw, float).reshape(4, 4) if pw is not None and _np.size(pw) == 16 else _np.identity(4)
                o = nd.get("values", {}).get("offsetParentMatrix")
                O = _np.asarray(o, float).reshape(4, 4) if o is not None and _np.size(o) == 16 else _np.identity(4)
                out.append((k, P, O))
                if direct and rest is None:
                    rest = P                       # the folded node's own rest world
            elif nd is None:
                stack.extend((g, False) for g in kids.get(k, ()))
        cache[name] = (out, rest)
        return cache[name]

    def _apply_driven(self, frame):
        import math
        import numpy as _np
        for name, d in self.driven.items():
            n = len(d["t"])
            if not n:
                continue
            x = min(max(float(frame) - d["start"], 0.0), n - 1.0)
            i = int(math.floor(x)); j = min(i + 1, n - 1); a = x - i
            if d.get("w") and (name, "translate") not in self.rig.prog.compiler.vslots:
                kids, rest = self._folded_children(name)
                if kids and rest is not None:
                    W = _np.asarray(d["w"][int(round(x))], float).reshape(4, 4)
                    D = _np.linalg.inv(rest) @ W            # how far the shot moved it from the rig's rest
                    for k, P, O in kids:
                        self.rig.set_node_plug(k, "offsetParentMatrix", list((O @ P @ D @ _np.linalg.inv(P)).ravel()))
                continue
            pb = d.get("pb") or {}
            for plug, key in (("translate", "t"), ("rotate", "r"), ("scale", "s")):
                A, B = d[key][i], d[key][j]
                vec = [A[k] + (B[k] - A[k]) * a for k in range(3)]
                for k, ax in enumerate("XYZ"):
                    e = pb.get(plug + ax)
                    ch = self.rig.channels.get("%s.%s%s" % (name, plug, ax)) if e else None
                    if ch is None:
                        continue
                    # blendParent (Maya pairBlend): the control's own animation, editable here, blended with the
                    # constraint side baked from the shot
                    w = e["w"][i] + (e["w"][j] - e["w"][i]) * a
                    v2 = e["v2"][i] + (e["v2"][j] - e["v2"][i]) * a
                    vec[k] = float(self.rig.prog.V[ch.slot]) * (1.0 - w) + v2 * w
                self.rig.set_node_plug(name, plug, vec)

    def _build_pick_map(self):
        """joint name -> control node that (closest) drives it. Used for picking on geometry."""
        rig = self.rig
        res = {}
        for n in rig.nodes.values():
            if n.type != "joint":
                continue
            seen = {n.name}
            frontier = [n]
            found = None
            for _ in range(40):
                nxt = []
                for x in frontier:
                    srcs = [p[3] for p in x.pulls if p[3] is not None]
                    if x.parent is not None and x.type != "joint":
                        srcs.append(x.parent)
                    if x.type == "ikSolver":
                        srcs = [p[3] for p in x.pulls if p[0] == "handleWorld" and p[3] is not None] + srcs
                    for s in srcs:
                        if s.name in seen:
                            continue
                        seen.add(s.name)
                        if s.is_control:
                            found = s
                            break
                        nxt.append(s)
                    if found:
                        break
                if found or not nxt:
                    break
                frontier = nxt
            if found is None and n.parent is not None and n.parent.name in res:
                found = res[n.parent.name]
            if found is not None:
                res[n.name] = found
        return res

    # ---- layers
    @property
    def curves(self):
        """Curves of the active layer (what the graph editor and keying tools edit)."""
        return self.layer_curves[self.active]

    @curves.setter
    def curves(self, d):
        self.layer_curves[self.active] = d

    def _layer_on(self, li):
        metas = self.layers_meta or []
        if li - 1 >= len(metas):
            return 0.0
        m = metas[li - 1]
        if m.get("mute"):
            return 0.0
        if any(x.get("solo") for x in metas) and not m.get("solo"):
            return 0.0
        return float(m.get("weight", 1.0))

    warp = None                              # time warps on this rig (ritmo.core.timewarp.bind)

    def wt(self, frame, cid=None):
        """Curve time read at a scene frame (time warps); without cid: what moves with the whole character."""
        if self.warp is None:
            return frame
        from .timewarp import to_curve_time
        return to_curve_time(self.warp, frame, cid)

    def unwt(self, t, cid=None):
        """Scene frame at which curve time t plays: where a key shows on the time slider."""
        if self.warp is None:
            return t
        from .timewarp import to_scene_time
        return to_scene_time(self.warp, t, cid)

    def _warp_sig(self):
        if self.warp is None:
            return 0
        from .timewarp import sig
        return sig(self.warp)

    stepped = False                          # blocking preview: keys held (Animation > Stepped Preview)

    def _anim_sig(self):
        """Cheap signature of everything all_values reads (curve edits bump AnimCurve.rev)."""
        r = 0
        n = 0
        for lc in self.layer_curves:
            n = n * 31 + len(lc)
            for c in lc.values():
                r += c.rev
        metas = self.layers_meta or []
        return (r, n, self._warp_sig(), id(self.static), len(self.static), math.fsum(self.static.values()), self.stepped, self.active,
                tuple((m.get("weight", 1.0), m.get("mute", False), m.get("solo", False)) for m in metas))

    def _ev(self, c, frame):
        if self.stepped:
            from .keytools import evaluate_stepped
            return evaluate_stepped(c, frame)
        return c.evaluate(frame)

    # ---- Channel Box edits (Maya: lock / hide / keyable / mute / break connections)
    def edit_set(self, kind):
        return set(self.attr_edits.get(kind, ()))

    def engine_edits(self):
        return _engine_part(self.attr_edits) or {}

    # ---- Maya nodes added on the referenced rig (deformers, controls, utility nodes...)
    def graph_edits(self):
        g = self.attr_edits.get("graph") or {}
        return {"nodes": list(g.get("nodes") or ()), "connect": list(g.get("connect") or ()),
                "disconnect": list(g.get("disconnect") or ()), "attrs": copy.deepcopy(g.get("attrs") or {})}

    def edit_node_names(self):
        return [n["name"] for n in self.graph_edits()["nodes"]]

    def set_edit(self, kind, cids, on=True):
        cur = self.edit_set(kind)
        cur = cur | set(cids) if on else cur - set(cids)
        if cur:
            self.attr_edits[kind] = sorted(cur)
        else:
            self.attr_edits.pop(kind, None)

    def is_locked(self, cid):
        return self.ref_locked or cid in self.attr_edits.get("lock", ())

    def is_keyable(self, cid):
        return not self.is_locked(cid) and cid not in self.attr_edits.get("nonkeyable", ())

    def base_value(self, cid, frame, raw=False):
        """raw: frame is already curve time (no time warp)."""
        m = self.muted
        if m and cid in m:
            return m[cid]
        c = self.layer_curves[0].get(cid)
        if c is not None and c.keys:
            return self._ev(c, frame if raw else self.wt(frame, cid))
        return self.static.get(cid, 0.0)

    def layer_offset(self, cid, frame, skip=-1, raw=False):
        off = 0.0
        if len(self.layer_curves) > 1 and not raw:
            frame = self.wt(frame, cid)
        for li in range(1, len(self.layer_curves)):
            if li == skip:
                continue
            c = self.layer_curves[li].get(cid)
            if c is not None and c.keys:
                w = self._layer_on(li)
                if w:
                    off += w * self._ev(c, frame)
        return off

    def channel_value(self, cid, frame, raw=False):
        v = self.base_value(cid, frame, raw) + self.layer_offset(cid, frame, raw=raw)
        if raw:
            return v
        ch = self.rig.channels.get(cid)
        if ch is not None:                   # Maya: an attribute's min / max and the transform limits hold
            if ch.minv is not None and v < ch.minv:
                return ch.minv
            if ch.maxv is not None and v > ch.maxv:
                return ch.maxv
        return v

    def _limit_arrays(self):
        """(slots, min, max) of the channels with limits (attribute min / max, transform limits), once per rig."""
        b = getattr(self, "_limit_memo", None)
        if b is None or b[0] is not self.rig:
            ch = self.rig.channels
            cids = [c for c, x in ch.items() if (x.minv is not None or x.maxv is not None)
                    and getattr(x, "slot", None) is not None]
            b = self._limit_memo = (self.rig, np.fromiter((ch[c].slot for c in cids), np.int64, len(cids)),
                                    np.array([-np.inf if ch[c].minv is None else ch[c].minv for c in cids], float),
                                    np.array([np.inf if ch[c].maxv is None else ch[c].maxv for c in cids], float))
        return b[1], b[2], b[3]

    def to_layer_value(self, cid, frame, value, li=None):
        """Absolute channel value -> key value on layer li (offset for additive layers)."""
        li = self.active if li is None else li
        if li == 0:
            return value - self.layer_offset(cid, frame)
        w = self._layer_on(li) or 1.0
        return (value - self.base_value(cid, frame) - self.layer_offset(cid, frame, skip=li)) / w

    def all_values(self, frame):
        vals = dict(self.static)
        vals.update(self.anim_values(frame))
        return vals

    def anim_values(self, frame):
        """The values that come from curves (and mutes) at frame: all_values without the static channels."""
        st = self.static
        vals = {}
        ev = self._ev
        own = {}                                   # channels with their own time warp: their curve time
        if self.warp is not None:
            own = {cid: self.wt(frame, cid) for cid in self.warp[2]}
            frame = self.wt(frame)
        if not self.stepped:
            vals = eval_curves(self.layer_curves[0], frame, own)
        else:
            for cid, c in self.layer_curves[0].items():
                if c.keys:
                    vals[cid] = ev(c, own.get(cid, frame) if own else frame)
        for li in range(1, len(self.layer_curves)):
            w = self._layer_on(li)
            if not w:
                continue
            for cid, c in self.layer_curves[li].items():
                if c.keys:
                    base = vals[cid] if cid in vals else st.get(cid, 0.0)
                    vals[cid] = base + w * ev(c, own.get(cid, frame) if own else frame)
        if self.muted:
            vals.update(self.muted)
        return vals

    def _static_arrays(self, sig):
        """Slots / values of the static channels, built once per static edit (not per frame): a rig has thousands."""
        key = sig[3:6]
        b = getattr(self, "_static_memo", None)
        if b is None or b[0] != key or b[4] is not self.rig:
            ch = self.rig.channels
            cids = [c for c in self.static if c in ch]
            b = self._static_memo = (key, np.fromiter((ch[c].slot for c in cids), np.int64, len(cids)),
                                     np.fromiter((self.static[c] for c in cids), np.float64, len(cids)),
                                     {c: i for i, c in enumerate(cids)}, self.rig)
        return b

    def apply(self, frame, pending=None, settle=True):
        rig = self.rig
        if self.engine:
            # the animation's values at this frame are kept (slot, value arrays) until the rig's animation
            # changes (Scene.invalidate drops them): a drag re-applies thousands of channels per step otherwise
            memo = getattr(self, "_vals_memo", None)
            sig = self._anim_sig()
            if memo is None or memo[0] != frame or memo[3] != sig:
                _k, slots, base, index, _r = self._static_arrays(sig)
                ch = rig.channels
                vals = base.copy()
                xs, xv = [], []
                for c, v in self.anim_values(frame).items():
                    i = index.get(c)
                    if i is not None:
                        vals[i] = v
                    elif c in ch:
                        xs.append(ch[c].slot); xv.append(v)
                if xs:
                    slots = np.concatenate([slots, np.asarray(xs, np.int64)])
                    vals = np.concatenate([vals, np.asarray(xv, np.float64)])
                memo = self._vals_memo = (frame, slots, vals, sig, index)
            rig.prog.V[memo[1]] = memo[2]
            if pending:
                rig.apply_values(pending)
            ls, lo, hi = self._limit_arrays()
            if len(ls):                      # curves past a limit (keys, tweens, layers) stop at it, as in Maya
                V = rig.prog.V
                V[ls] = np.clip(V[ls], lo, hi)
            if self.driven:
                self._apply_driven(self.wt(frame))
            if self.root_parent:
                self._apply_root_parent(self.wt(frame))
            rig.evaluate(settle)
            return
        vals = self.all_values(frame)
        for cid, ch in rig.channels.items():
            if pending and cid in pending:
                ch.set(pending[cid])
            else:
                ch.set(vals.get(cid, 0.0))
        rig.evaluate()


class Scene:
    def __init__(self):
        self.rigs = []
        self.fps = 24.0
        self.start = 1
        self.end = 120
        self.anim_range = None     # (start, end) of the whole animation (Maya's outer range); None = the playback range
        self.frame = 1
        self.pending = {}          # (rig index, cid) -> value (unkeyed edits at current frame)
        self.cache = {}            # frame -> [snapshot per rig]
        self.undo_stack = []
        self.redo_stack = []
        self.path = None
        self.listeners = []
        self.timewarps = []        # ritmo.core.timewarp: time warps of the scene, characters or controls
        self.layers = []           # additive animation layers: {name, weight, mute, solo}
        self.sets = []             # referenced environments / props: {path, name, visible}
        self.snapshot_hooks = []   # fn(rig index, snapshot) called when a frame enters the cache
        self.bookmarks = []        # time slider bookmarks (Maya / Rumba): {"name", "start", "end", "color"}
        # Maya display layers made in toolanim: {"name", "visible", "playback", "display": 0 normal / 1 template /
        # 2 reference, "color": [r, g, b] or None, "members": [["rig", ns] | ["ctrl", ns, name] | ["mesh", ns, mesh]]}
        self.display_layers = []
        self.shot_layers = {}          # Maya display layers of the shot {name: {visible, playback, display, members}}
        # deformers made in toolanim (ritmo.core.deformers): {"name", "type", "targets": [[ns, mesh]], "handle":
        # {"t", "r", "s"}, "params", "rest": handle world matrix at creation (cluster), "restFrame" (delta mush)}
        self.deformers = []
        self._dm_cache = {}
        # constraints made in toolanim (ritmo.core.constraints): {"name", "type", "driven": [ns, node],
        # "targets": [[ns, node]], "offset", "frame", "mo"}
        self.constraints = []
        self.crowd = {}                # crowds (ritmo.core.crowd): sources, clips, agents
        self.cams = []                 # cameras made in toolanim (ritmo.core.cams)
        self.lights = []               # lights made in toolanim (ritmo.core.lights)
        self.prism_states = None       # Prism State Manager states (saved with the scene, like in Maya)
        self.prism_imports = []
        self.prism_import_paths = None
        # polygon models made in toolanim (ritmo.core.polymesh): {"name", "mesh": {points, faces}, "t", "r", "s",
        # "color", "smooth"}; their transforms are nodes of the "models" helper rig (keyable)
        self.models = []
        self.materials = []                   # Hypershade (ritmo.core.materials): lambert / aiStandardSurface
        self.mat_assign = []
        self.mat_rev = 0
        self.shade_nodes = {}                 # textures / utilities made or edited here (ritmo.core.shadenet)
        self.shade_base = {}                  # the networks read from Maya
        # Maya evaluation settings: "parallel" (characters in parallel threads + incremental evaluation) or "dg"
        # (one after the other, every node every time); cached playback keeps evaluated frames (filled in the
        # background, played from memory)
        self.eval_mode = "parallel"
        self.cached_playback = True
        self.image_planes = []         # reference images on cameras (ritmo.ui.imageplane)
        self.camera_overrides = {} # camera name -> {Maya camera attribute: value} edited in toolanim
        self.grease = None         # grease pencil drawings (ritmo.ui.grease)
        self.maya_reference = None # {"scene": Maya .ma/.mb, "anim": exported animation}: the shot this scene references
        self.render_resolution = [1920, 1080, 16 / 9.0, 1.0]   # width, height, device aspect, pixel aspect
        self.selection_sets = []   # {name, items: [[rig index, control]]}
        self.audio = None          # {path, offset (frame where the sound starts)}
        self.cameras = []          # imported shot cameras: {path, name}
        self.active_layer = 0      # 0 = base

    # ------------------------------------------------------------- rigs
    def add_rig(self, path, namespace=None, edits=None):
        with open(path, "r", encoding="utf-8") as f:
            head = f.read(400)
        if '"version": 2' in head or '"version":2' in head:
            from ..engine.adapter import EngineRig
            rig = EngineRig(path, edits)
        else:
            rig = Rig(path)
        ns = namespace or rig.name
        names = {r.namespace for r in self.rigs}
        base, i = ns, 1
        while ns in names:
            i += 1
            ns = "%s%d" % (base, i)
        inst = RigInstance(rig, ns)
        inst.path = os.path.abspath(path)
        inst.layers_meta = self.layers
        for _ in self.layers:
            inst.layer_curves.append({})
        inst.active = self.active_layer
        inst.stepped = getattr(self, "stepped_preview", False)
        if getattr(inst.rig, "prog", None) is not None:
            inst.rig.prog.incremental = (getattr(self, "eval_mode", "parallel") == "parallel")
        self.rigs.append(inst)
        data_ = getattr(getattr(getattr(rig, "prog", None), "compiler", None), "data", None) or {}
        if data_.get("shading") and not any(n.startswith(ns + ":") for n in self.shade_base):
            from . import shadenet
            shadenet.merge_base(self, data_["shading"], ns)      # the Hypershade shows its material networks
        anim_end = [k.t for c in inst.curves.values() for k in c.keys]
        if anim_end and len(self.rigs) == 1:
            self.end = max(self.end, int(max(anim_end)))
        self.invalidate()
        return inst

    # ------------------------------------------------------------- set references
    def add_set(self, path):
        st = {"path": os.path.abspath(path), "name": os.path.splitext(os.path.basename(path))[0], "visible": True,
              "overrides": {}}
        self.sets.append(st)
        self.rebuild_model_rig()                   # its keyable group
        return st

    def import_geometry(self, path):
        """Maya File > Import of an Alembic / FBX / USD file (not a reference): still meshes become editable
        polygon models saved in the scene; moving or deforming ones stay linked to the file for their animation,
        as an imported group that moves freely. Returns {"models": [names], "animated": n, "set": index or None}."""
        from ..io import sets as setio, importgeo
        meshes = setio.load(path)[0]
        static, anim = importgeo.split(meshes)
        self.checkpoint()
        used = {m["name"] for m in self.models}
        names = []
        for md in static:
            try:
                mesh = importgeo.model_mesh(md)
            except Exception as e:
                print("import: %s skipped (%s)" % (md.get("name"), e))
                continue
            if not mesh["faces"]:
                continue
            base, k = importgeo.base_name(md), 1
            nm = base
            while nm in used:
                nm, k = "%s%d" % (base, k), k + 1
            used.add(nm)
            mats = md.get("materials") or []
            col = list((mats[0].get("color") if mats else None) or [0.62, 0.62, 0.62])[:3]
            self.models.append({"name": nm, "kind": "polyMesh", "mesh": mesh, "t": [0.0] * 3, "r": [0.0] * 3,
                                "s": [1.0] * 3, "color": col, "smooth": 0, "rev": 0, "soft": True,
                                "imported_from": os.path.abspath(path)})
            names.append(nm)
        si = None
        if anim:
            st = self.add_set(path)
            st["imported"] = True                  # moves like any object, not a reference
            st["exclude"] = sorted({m.get("path", m.get("name")) for m in static})
            si = len(self.sets) - 1
        if names:
            self.rebuild_model_rig()
        self.invalidate()
        return {"models": names, "animated": len(anim), "set": si}

    SET_ATTRS = ("translateX", "translateY", "translateZ", "rotateX", "rotateY", "rotateZ",
                 "scaleX", "scaleY", "scaleZ", "visibility")

    def set_attr(self, si, path, attr):
        """Channel Box value of a referenced / imported set: the whole set (path "") or one of its groups / objects.
        Rotations in degrees, as Maya shows them."""
        st = self.sets[si]
        if attr == "visibility":
            if not path:
                return 1.0 if st.get("visible", True) else 0.0
            return 0.0 if path in set(st.get("hidden") or ()) else 1.0
        ov = (st.get("xform") if not path else st.get("overrides", {}).get(path)) or {}
        key = "t" if attr.startswith("translate") else "r" if attr.startswith("rotate") else "s"
        dflt = [1.0, 1.0, 1.0] if key == "s" else [0.0, 0.0, 0.0]
        return float((ov.get(key) or dflt)["XYZ".index(attr[-1])])

    def set_set_attr(self, si, path, attr, value):
        """Set a Channel Box value of a set (see set_attr): translate / rotate / scale / visibility."""
        st = self.sets[si]
        self.checkpoint()
        if attr == "visibility":
            on = float(value) > 0.5
            if not path:
                st["visible"] = on
            else:
                hid = [h for h in (st.get("hidden") or []) if h != path]
                if not on:
                    hid.append(path)
                st["hidden"] = hid
        else:
            ov = dict((st.get("xform") if not path else st.setdefault("overrides", {}).get(path))
                      or {"t": [0.0, 0.0, 0.0], "r": [0.0, 0.0, 0.0], "s": [1.0, 1.0, 1.0]})
            key = "t" if attr.startswith("translate") else "r" if attr.startswith("rotate") else "s"
            vec = list(ov.get(key) or ([1.0] * 3 if key == "s" else [0.0] * 3))
            vec["XYZ".index(attr[-1])] = float(value)
            ov[key] = vec
            if path:
                st.setdefault("overrides", {})[path] = ov
            else:
                st["xform"] = ov
        self.set_rev = getattr(self, "set_rev", 0) + 1

    def import_animation(self, path, ri=None, reference=False):
        """Apply a .ranim.json (toolanim or Maya shot export) to the rig instances it names.
        Curves replace the base layer; statics set un-keyed channels. Returns (rigs touched, channels, missing)."""
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        touched = 0; nch = 0; missing = []
        seen = []
        shot_warps = data.get("timewarps")
        for rd in data.get("rigs", []):
            if ri is not None:
                targets = [ri]
            else:        # namespace first; the rig name only when no namespace matches
                targets = [i for i, r in enumerate(self.rigs) if rd.get("namespace") and r.namespace == rd["namespace"]]
                if not targets:
                    targets = [i for i, r in enumerate(self.rigs) if r.rig.name == rd.get("rigName")]
            if not targets and len(self.rigs) == 1 and len(data.get("rigs", [])) == 1:
                targets = [0]
            for ti in targets:
                inst = self.rigs[ti]
                g = (rd.get("attrEdits") or {}).get("graph")
                if g is not None and g != inst.attr_edits.get("graph"):
                    # nodes made in the Maya shot on this rig (fix clusters, softMods and their controls)
                    if g.get("nodes") or g.get("connect") or g.get("disconnect"):
                        inst.attr_edits["graph"] = copy.deepcopy(g)
                    else:
                        inst.attr_edits.pop("graph", None)
                    inst = self.reload_rig(ti, edits=inst.engine_edits())
                touched += 1
                if reference:
                    seen.append(inst)
                for cid, cd in rd.get("curves", {}).items():
                    if cid not in inst.rig.channels:
                        missing.append(cid); continue
                    inst.layer_curves[0][cid] = AnimCurve.from_dict(cd)
                    nch += 1
                for cid, v in rd.get("static", {}).items():
                    if cid in inst.rig.channels and cid not in rd.get("curves", {}):
                        inst.static[cid] = float(v)
                        inst.layer_curves[0].pop(cid, None)
                        nch += 1
                if rd.get("meshVisibility"):
                    inst.mesh_vis = rd["meshVisibility"]
                if rd.get("driven"):
                    inst.driven = rd["driven"]
                if rd.get("rootParent"):
                    inst.root_parent = rd["rootParent"]
                for node, ro in rd.get("rotateOrders", {}).items():
                    if node in inst.rig.nodes and hasattr(inst.rig, "set_rotate_order"):
                        inst.rig.set_rotate_order(node, int(ro)); inst.rotate_orders[node] = int(ro)
        if "start" in data:
            self.start, self.end = int(data["start"]), int(data["end"])
            self.anim_range = (min(self.start, int(data.get("animStart", self.start))),
                               max(self.end, int(data.get("animEnd", self.end))))
        if "fps" in data:
            self.fps = float(data["fps"])
        for inst in seen:      # the animation as Maya has it: saving keeps only what changes in toolanim
            inst._import_state = ({cid: (id(c), c.rev) for cid, c in inst.layer_curves[0].items()}, dict(inst.static))
        self.pending.clear()
        if shot_warps is not None and ri is None:
            from . import timewarp
            timewarp.load(self, shot_warps)
        self.invalidate()
        return touched, nch, missing

    # ------------------------------------------------------------- references (Reference Editor)
    def fast_unlock(self, ri, cid, unlock=True):
        """Unlock an attribute locked in the rig file (or lock it back) without compiling the rig again: when its
        value is a plain value already held in a slot of the compiled program (nothing drives it), the channel is
        added to (or taken from) the running rig. False: the rig has to compile with the edit (reload_rig)."""
        inst = self.rigs[ri]
        rig = inst.rig
        prog = getattr(rig, "prog", None)
        if prog is None or not hasattr(rig, "nodes"):
            return False
        c = prog.compiler
        node, attr = cid.split(".", 1)
        byname = c.__dict__.get("_nodes_by_name")
        if byname is None:
            byname = c._nodes_by_name = {n["name"]: n for n in c.data["nodes"]}
        nd = byname.get(node)
        row = next((r for r in (nd or {}).get("channelBox") or () if r[0] == attr), None)
        if nd is None or row is None or row[2] != "free":
            return False
        plug, comp = row[7], row[8] if row[8] is not None else -1
        en = rig.nodes.get(node)
        if unlock:
            if cid in rig.channels:
                row[3] = False
                return True
            if (node, plug) not in c.vslots or en is None:
                return False                       # the value was folded into the program: compile
            from ..engine.adapter import EngineChannel
            meta = {"plug": plug, "comp": comp, "type": row[5], "nice": row[1], "keyable": True}
            if row[5] == "enum" and len(row) > 9 and row[9]:
                meta["enum"] = row[9]
            row[3] = False
            nd.setdefault("attrs", {})[attr] = meta
            en.attrs[attr] = meta
            slot = c.vslots[(node, plug)][0] + (comp if comp >= 0 else 0)
            prog.channels[cid] = (slot, meta)
            if hasattr(prog, "_watch_idx"):
                prog.watch(slot, 1, node)
            ch = rig.channels[cid] = EngineChannel(rig, en, attr, slot, meta)
            inst.static[cid] = float(ch.get())
        else:
            if cid not in rig.channels:
                row[3] = True
                return True
            v = float(rig.channels[cid].get())
            row[3] = True
            row[4] = math.degrees(v) if row[5] == "angle" else v
            for d in (nd.get("attrs") or {}, en.attrs if en is not None else {}):
                d.pop(attr, None)
            prog.channels.pop(cid, None)
            rig.channels.pop(cid, None)
            inst.static.pop(cid, None)
            for lc in inst.layer_curves:
                lc.pop(cid, None)
        for k in ("_static_memo", "_vals_memo", "_limit_memo", "_cb_states"):
            inst.__dict__.pop(k, None)
        rig.__dict__.pop("_cb_rows", None)
        self.invalidate()
        return True

    def reload_rig(self, ri, path=None, source=None, edits=None):
        """Read a rig again (new version of the Maya file, or another file, or with other reference edits): the
        animation, statics, sculpt, looks... stay on the controls that still exist."""
        old = self.rigs[ri]
        p = path or old.path
        with open(p, "r", encoding="utf-8") as f:
            head = f.read(400)
        if edits is None:
            edits = old.engine_edits()
        if '"version": 2' in head or '"version":2' in head:
            from ..engine.adapter import EngineRig
            rig = EngineRig(p, edits)
        else:
            rig = Rig(p)
        inst = RigInstance(rig, old.namespace)
        inst.path = os.path.abspath(p)
        inst.source = source or old.source
        inst.layers_meta = self.layers
        inst.layer_curves = [{cid: c for cid, c in lc.items() if cid in rig.channels} for lc in old.layer_curves]
        inst.static.update({cid: v for cid, v in old.static.items() if cid in rig.channels})
        for k in ("rotate_orders", "mesh_vis", "driven", "look", "sculpt_on", "sculpt_weight", "visible", "active", "hidden_nodes",
                  "root_parent", "attr_edits", "muted", "ref_locked", "loaded", "layer_hidden", "layer_locked"):
            setattr(inst, k, getattr(old, k))
        for cid, ch in rig.channels.items():        # channels the edits made keep the value they showed
            if cid not in old.rig.channels and cid not in inst.static:
                try:
                    inst.static[cid] = float(ch.get())
                except Exception:
                    crashlog.warn("static value of %s not read" % cid)
        inst._import_state = old._import_state
        if old.skin_edits:
            inst.load_skin(old.serialize_skin())
        for node, ro in inst.rotate_orders.items():
            if node in rig.nodes and hasattr(rig, "set_rotate_order"):
                rig.set_rotate_order(node, int(ro))
        if inst.look:
            inst.apply_look()
        self.rigs[ri] = inst
        self.invalidate()
        return inst

    def edit_graph(self, ri, nodes=(), connect=(), disconnect=(), remove=(), set_values=None, reload=True):
        """Add Maya nodes to a referenced rig, like Maya does in a shot (createNode / connectAttr / disconnectAttr
        kept as reference edits): the rig compiles again with them and they go back to Maya as the same nodes.
        nodes: node dicts in the rig format (name, type, values, data, parent; isControl / attrs / channelBox /
        shapes for animatable controls). connect: [src, srcPlug, srcComp, dst, dstPlug, dstComp]. disconnect:
        [dst, dstPlug]. remove: names of added nodes to delete (with their connections). set_values:
        {node: {plug: value}} on added nodes. Returns the rig instance (a new one when it compiled again)."""
        inst = self.rigs[ri]
        g = inst.graph_edits()
        gone = set(remove)
        if gone:
            fed = {(c[3], c[4]) for c in g["connect"] if c[0] in gone and c[3] not in gone}
            g["nodes"] = [n for n in g["nodes"] if n["name"] not in gone]
            g["connect"] = [c for c in g["connect"] if c[0] not in gone and c[3] not in gone]
            still = {(c[3], c[4]) for c in g["connect"]}
            # a rig plug a removed node was feeding gets its own connection back (Maya: deleting an inserted
            # deformer reconnects the mesh to the rest of its history)
            g["disconnect"] = [d for d in g["disconnect"] if d[0] not in gone
                               and not ((d[0], d[1]) in fed and (d[0], d[1]) not in still)]
        names = {n["name"] for n in g["nodes"]}
        for nd in nodes:
            if nd["name"] in names:
                raise ValueError("node %s already added" % nd["name"])
            g["nodes"].append(copy.deepcopy(nd))
            names.add(nd["name"])
        for node, vals in (set_values or {}).items():
            for nd in g["nodes"]:
                if nd["name"] == node:
                    nd.setdefault("values", {}).update(copy.deepcopy(vals))
        for d in disconnect:                          # [dst, plug] (+ [src, srcPlug] that fed it, for Maya)
            d = list(d)
            if not any(x[0] == d[0] and x[1] == d[1] for x in g["disconnect"]):
                g["disconnect"].append(d)
            g["connect"] = [c for c in g["connect"] if not (c[3] == d[0] and c[4] == d[1])]
        for c in connect:
            c = [c[0], c[1], int(c[2]), c[3], c[4], int(c[5])] + list(c[6:7])     # (+ value of a folded rig node)
            g["connect"] = [x for x in g["connect"] if not (x[3] == c[3] and x[4] == c[4] and x[5] == c[5])]
            g["connect"].append(c)
        if not g.get("attrs"):
            g.pop("attrs", None)
        if g["nodes"] or g["connect"] or g["disconnect"] or g.get("attrs"):
            inst.attr_edits["graph"] = g
        else:
            inst.attr_edits.pop("graph", None)
        if reload:
            inst = self.reload_rig(ri, edits=inst.engine_edits())
        return inst

    def set_rig_loaded(self, ri, loaded):
        """Unload: the rig keeps its animation but is hidden and not evaluated (Maya: Unload Reference)."""
        inst = self.rigs[ri]
        if not loaded and inst.loaded:
            snaps = self.snapshot(self.frame)
            inst._frozen = snaps[ri] if ri < len(snaps) else None
            inst.loaded = False
            inst.visible = False
        elif loaded and not inst.loaded:
            inst.loaded = True
            inst._frozen = None
            inst.visible = True
        self.invalidate(rigs=[ri])

    # ------------------------------------------------------------- evaluation
    def pending_for(self, ri):
        return {cid: v for (r, cid), v in self.pending.items() if r == ri}

    def evaluate(self, frame=None, use_pending=True, settle=True):
        frame = self.frame if frame is None else frame
        if len(self.rigs) > 1:
            # rigs are independent programs: evaluate them in parallel (the VM releases the GIL)
            from concurrent.futures import ThreadPoolExecutor
            if not hasattr(self, "_pool"):
                self._pool = ThreadPoolExecutor(max_workers=8)

            def one(ri):
                inst = self.rigs[ri]
                inst.apply(frame, self.pending_for(ri) if use_pending else None, settle)
                return inst.apply_sculpt(inst.rig.snapshot(), frame)
            return list(self._pool.map(one, range(len(self.rigs))))
        snaps = []
        for ri, inst in enumerate(self.rigs):
            inst.apply(frame, self.pending_for(ri) if use_pending else None, settle)
            snaps.append(inst.apply_sculpt(inst.rig.snapshot(), frame))
        return snaps

    # Per-rig frame cache: editing one character only re-evaluates that character; the other rigs
    # of the shot keep their cached frames (a crowd shot stays as fluid as a single rig).
    def _rig_cache(self, inst):
        c = getattr(inst, "_fcache", None)
        if c is None:
            c = inst._fcache = {}
        return c

    def _eval_rigs(self, frame, ris, use_pending, settle):
        def one(ri):
            inst = self.rigs[ri]
            if not inst.loaded and inst._frozen is not None:
                return inst._frozen
            pend = self.pending_for(ri) if use_pending else None
            if pend:                     # an edit on this character: incremental evaluation from now on
                prog = getattr(inst.rig, "prog", None)
                if prog is not None and not getattr(prog, "_partial_ready", True):
                    prog.prepare_partial()
            inst.apply(frame, pend, settle)
            return inst.apply_sculpt(inst.rig.snapshot(), frame)
        if len(ris) > 1 and self.eval_mode == "parallel":
            from concurrent.futures import ThreadPoolExecutor
            import numba
            if not hasattr(self, "_pool"):
                self._pool = ThreadPoolExecutor(max_workers=8)
            # the cores are shared between the characters: each rig's kernels using every core at once made
            # the threads fight (4 rigs: 31 ms -> 17 ms per frame). numba's thread count is per thread.
            share = max(1, (os.cpu_count() or 4) // min(len(ris), 8))

            def one_shared(ri):
                if numba.get_num_threads() != share:
                    numba.set_num_threads(min(share, numba.config.NUMBA_NUM_THREADS))
                return one(ri)
            return dict(zip(ris, self._pool.map(one_shared, ris)))
        return {ri: one(ri) for ri in ris}

    def _assemble(self, frame, use_pending=False, settle=True):
        """Snapshots of every rig at frame: rigs with pending edits live, the others from their cache."""
        f = int(round(frame))
        whole = f == frame
        live = {ri for (ri, _c) in self.pending} if use_pending else set()
        out, todo = [None] * len(self.rigs), []
        for ri, inst in enumerate(self.rigs):
            c = self._rig_cache(inst)
            if ri not in live and whole and f in c:
                out[ri] = c[f]
            else:
                todo.append(ri)
        if self.constraints and todo:
            todo = self._with_constrained(todo)
            live = live | {ri for ri in todo if ri in self._constraint_deps() and
                           any(d in live for d in self._constraint_deps()[ri])}
        if todo:
            res = self._eval_rigs(frame, todo, use_pending, settle)
            if self.constraints:
                res = self._solve_constraints(frame, out, res, use_pending, settle)
            for ri, sn in res.items():
                out[ri] = sn
                if whole and ri not in live and (self.cached_playback or f == int(round(self.frame))):
                    self._rig_cache(self.rigs[ri])[f] = sn
                    for hook in self.snapshot_hooks:      # e.g. the viewport prepares GPU buffers while caching
                        try:
                            hook(ri, sn)
                        except Exception:
                            crashlog.warn("snapshot hook failed")
        if self.deformers:
            out = self._apply_deformers(frame, out)
        return out

    # ------------------------------------------------------------- constraints
    def constraint_rig(self):
        for r in self.rigs:
            if getattr(r.rig, "is_constraint_rig", False):
                return r
        return None

    def _rig_index(self, ns):
        for ri, r in enumerate(self.rigs):
            if r.namespace == ns:
                return ri
        return None

    def _constraint_deps(self):
        """{driven rig index: {rig indices it depends on}} (targets and the constraint helper rig)."""
        key = (id(self.constraints), len(self.constraints), len(self.rigs), tuple(r.namespace for r in self.rigs))
        if getattr(self, "_cdeps_key", None) == key:
            return self._cdeps
        deps = {}
        cr = self.constraint_rig()
        cri = self.rigs.index(cr) if cr is not None else None
        for c in self.constraints:
            di = self._rig_index(c["driven"][0])
            if di is None:
                continue
            d = deps.setdefault(di, set())
            for tns, _n in c["targets"]:
                ti = self._rig_index(tns)
                if ti is not None and ti != di:
                    d.add(ti)
            if cri is not None:
                d.add(cri)
        self._cdeps, self._cdeps_key = deps, key
        return deps

    def _with_constrained(self, ris):
        deps = self._constraint_deps()
        out = set(ris)
        changed = True
        while changed:
            changed = False
            for di, ds in deps.items():
                if di not in out and ds & out:
                    out.add(di); changed = True
        return sorted(out)

    def _node_world(self, sn, name):
        if sn is None:
            return None
        W = sn.get("ctrl", {}).get(name)
        if W is None:
            W = (sn.get("joints") or {}).get(name)
        return None if W is None else np.asarray(W, float)

    def _solve_constraints(self, frame, out, res, use_pending, settle):
        """Constrained controls of the rigs just evaluated: solve, then evaluate those rigs again with the
        constrained channel values (incremental evaluation makes the second pass cheap)."""
        from . import constraints as cn
        from . import mathutil as mu
        cr = self.constraint_rig()
        if cr is None:
            return res
        cri = self.rigs.index(cr)
        psn = res.get(cri) if cri in res else out[cri]
        params = (psn or {}).get("params") or {}
        deps = self._constraint_deps()
        order = [ri for ri in res if ri in deps]
        # targets first (a constrained rig can be the target of another one)
        order.sort(key=lambda ri: sum(1 for d in deps[ri] if d in deps))
        by_rig = {}
        for c in self.constraints:
            di = self._rig_index(c["driven"][0])
            if di is not None:
                by_rig.setdefault(di, []).append(c)
        for ri in order:
            inst = self.rigs[ri]
            sn = res[ri]
            over = {}
            for c in by_rig.get(ri, ()):
                node = c["driven"][1]
                prm = params.get(c["name"])
                if prm is None or float(prm.get("blend", 1.0)) <= 0.0:
                    continue
                W = self._node_world(sn, node)
                tws, ws = [], []
                for k, (tns, tn) in enumerate(c["targets"]):
                    ti = self._rig_index(tns)
                    tsn = res.get(ti) if ti in res else (out[ti] if ti is not None else None)
                    Wt = self._node_world(tsn, tn)
                    if Wt is not None:
                        tws.append(Wt); ws.append(float(prm.get("w%d" % k, 1.0)))
                if W is None or not tws:
                    continue
                ch = inst.rig.channels
                def val(a, d):
                    x = ch.get("%s.%s" % (node, a))
                    return x.get() if x is not None else d
                t = [val(a, 0.0) for a in cn._T]; r = [val(a, 0.0) for a in cn._R]; sc = [val(a, 1.0) for a in cn._S]
                ro = int(getattr(inst, "rotate_orders", {}).get(node, getattr(inst.rig.nodes.get(node), "values", {}).get("rotateOrder", 0) or 0))
                want = cn.solve(c, W, t, r, sc, ro, tws, ws)
                b = float(prm.get("blend", 1.0))
                for a, v in want.items():
                    cid = "%s.%s" % (node, a)
                    if cid in ch:
                        cur = ch[cid].get()
                        over[cid] = cur + (v - cur) * b
            if over:
                merged = dict(self.pending_for(ri)) if use_pending else {}
                merged.update(over)
                inst.apply(frame, merged, settle)
                res[ri] = inst.apply_sculpt(inst.rig.snapshot(), frame)
                res[ri]["constrained"] = over
        return res

    # ------------------------------------------------------------- polygon models
    def _set_group_nodes(self):
        """A keyable group transform per referenced / imported set (Maya: the reference's or the import's top
        node): translate / rotate / scale / visibility, animated like any control (autokey, S, Graph Editor)."""
        from .deformers import _xform_values
        used = {m["name"] for m in self.models}
        out = []
        for st in self.sets:
            nm = st.get("node")
            if not nm or nm in used:
                base = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in st.get("name", "set")) + "_grp"
                nm, k = base, 1
                while nm in used:
                    nm, k = "%s%d" % (base, k), k + 1
                st["node"] = nm
            used.add(nm)
            xf = st.get("xform") or {}
            attrs = {}
            for a in ("translate", "rotate", "scale"):
                for j, ax in enumerate("XYZ"):
                    attrs[a + ax] = {"plug": a, "comp": j, "nice": "%s %s" % (a.capitalize(), ax),
                                     "type": "angle" if a == "rotate" else "double"}
            attrs["visibility"] = {"plug": "visibility", "nice": "Visibility", "type": "bool", "default": 1.0,
                                   "min": 0.0, "max": 1.0}
            vals = _xform_values(xf.get("t", [0, 0, 0]), xf.get("r", [0, 0, 0]), xf.get("s", [1, 1, 1]))
            vals["visibility"] = 1.0 if st.get("visible", True) else 0.0
            out.append({"name": nm, "type": "transform", "parent": "toolanim_models", "values": vals, "attrs": attrs,
                        "isControl": True, "shapes": [], "isSetGroup": True})
        return out

    def set_node(self, si):
        """(model rig index, node name) of a set's keyable group, or None."""
        mr = self.model_rig()
        if mr is None or si >= len(self.sets):
            return None
        nm = self.sets[si].get("node")
        return (self.rigs.index(mr), nm) if nm and nm in mr.rig.nodes else None

    def set_group_moves(self, si):
        """True when set si's keyable group has keys or values off its rest (it moves or hides the set)."""
        hit = self.set_node(si)
        if hit is None:
            return False
        ri, nm = hit
        inst = self.rigs[ri]
        pre = nm + "."
        for lc in inst.layer_curves:
            for cid, c in lc.items():
                if c.keys and cid.startswith(pre):
                    return True
        for cid, v in list(inst.static.items()) + [(c, v) for (r, c), v in self.pending.items() if r == ri]:
            if cid.startswith(pre):
                a = cid[len(pre):]
                dflt = 1.0 if a.startswith("scale") or a == "visibility" else 0.0
                if abs(v - dflt) > 1e-9:
                    return True
        return False

    def set_group_export(self, si):
        """A set's keyable group for exports: {"name", "curves": {attr: [[frame, value, in, out], ...]},
        "static": {attr: value}} with rotations in degrees, or None when it never moves."""
        hit = self.set_node(si)
        if hit is None:
            return None
        ri, nm = hit
        mr = self.rigs[ri]
        out = {"name": nm, "curves": {}, "static": {}}
        moved = False
        for cid in mr.rig.channels:
            node, attr = cid.split(".", 1)
            if node != nm:
                continue
            conv = (lambda v: math.degrees(v)) if attr.startswith("rotate") else (lambda v: v)
            cv = mr.layer_curves[0].get(cid)
            if cv is not None and cv.keys:
                out["curves"][attr] = [[k.t, conv(k.v), k.itype, k.otype] for k in cv.keys]
                moved = True
            else:
                v = conv(mr.channel_value(cid, self.frame))
                out["static"][attr] = v
                dflt = 1.0 if attr.startswith("scale") or attr == "visibility" else 0.0
                moved = moved or abs(v - dflt) > 1e-9
        return out if moved else None

    def model_rig(self):
        for r in self.rigs:
            if getattr(r.rig, "is_model_rig", False):
                return r
        return None

    def rebuild_model_rig(self):
        """One transform node per model (keyable, moved with the manipulators); geometry lives in self.models."""
        from .deformers import _xform_values
        from .graph import Rig
        old = self.model_rig()
        set_nodes = self._set_group_nodes()
        if not self.models and not set_nodes:
            if old is not None:
                self.rigs.remove(old)
                self.invalidate()
            return None
        nodes = [{"name": "toolanim_models", "type": "transform", "values": _xform_values([0, 0, 0], [0, 0, 0], [1, 1, 1]),
                  "attrs": {}, "shapes": []}]
        for m in self.models:
            attrs = {}
            for a in ("translate", "rotate", "scale"):
                for j, ax in enumerate("XYZ"):
                    attrs[a + ax] = {"plug": a, "comp": j, "nice": "%s %s" % (a.capitalize(), ax),
                                     "type": "angle" if a == "rotate" else "double"}
            attrs["visibility"] = {"plug": "visibility", "nice": "Visibility", "type": "bool", "default": 1.0,
                                   "min": 0.0, "max": 1.0}          # Maya: every transform has it, keyable
            vals = _xform_values(m["t"], m["r"], m["s"])
            vals["visibility"] = 1.0 if m.get("visible", True) else 0.0
            if m.get("pivot"):                     # Maya: rotate / scale pivot, rotatePivotTranslate keeps it in place
                vals["rotatePivot"] = list(map(float, m["pivot"]))
                vals["scalePivot"] = list(map(float, m["pivot"]))
                vals["rotatePivotTranslate"] = list(map(float, m.get("pivotT") or [0.0, 0.0, 0.0]))
            nodes.append({"name": m["name"], "type": "transform", "parent": "toolanim_models",
                          "values": vals, "attrs": attrs, "isControl": True, "shapes": []})
        nodes += set_nodes

        class ModelRig(Rig):
            is_model_rig = True
        rig = ModelRig()
        rig.build({"format": "ritmo-rig", "version": 1, "name": "models", "nodes": nodes, "connections": []})
        rig.path = None
        inst = RigInstance(rig, "models")
        inst.path = None
        inst.layers_meta = self.layers
        inst.layer_curves = [{} for _ in range(len(self.layers) + 1)]
        if old is not None:
            inst.layer_curves = [{cid: c for cid, c in lc.items() if cid in rig.channels} for lc in old.layer_curves]
            inst.static.update({cid: v for cid, v in old.static.items() if cid in rig.channels})
            self.rigs[self.rigs.index(old)] = inst
        else:
            self.rigs.append(inst)
        while len(inst.layer_curves) < len(self.layers) + 1:
            inst.layer_curves.append({})
        inst.active = self.active_layer
        self._cdeps_key = None
        self.invalidate()
        return inst

    def add_model(self, kind, size=1.0, t=None, name=None, **params):
        """Maya Create > Polygon Primitives (cube, sphere, cylinder, cone, plane, torus); size scales Maya's
        default primitive. Returns the model's name."""
        from . import polymesh as pm
        if kind not in pm.PRIMITIVES:
            raise ValueError("primitives: %s" % ", ".join(pm.PRIMITIVES))
        params = pm.primitive_params(kind, float(size), **params)
        mesh = pm.PRIMITIVES[kind](**params)
        from . import uvs as _uv
        md = mesh.to_dict()
        _uv.default_for(kind, md)                # Maya primitives come with UVs (map1)
        used = {m["name"] for m in self.models}
        base = name or "p%s" % kind.capitalize()
        k = 1
        while "%s%d" % (base, k) in used:
            k += 1
        m = {"name": "%s%d" % (base, k), "kind": kind, "mesh": md, "t": list(t or [0.0, 0.0, 0.0]),
             "r": [0.0, 0.0, 0.0], "s": [1.0, 1.0, 1.0], "color": [0.62, 0.62, 0.62], "smooth": 0, "rev": 0,
             "params": params}                # Maya construction history: polyCube1 width / subdivisions...
        self.checkpoint()
        self.models.append(m)
        self.rebuild_model_rig()
        return m["name"]

    def model(self, name):
        return next((m for m in self.models if m["name"] == name), None)

    def set_model_pivot(self, name, pivot):
        """Maya D / Insert: move a model's rotate + scale pivot (object space) without moving the object:
        rotatePivotTranslate takes the difference, as Maya does."""
        from . import mathutil as mu
        m = self.model(name)
        if m is None:
            return
        old = np.asarray(m.get("pivot") or [0.0, 0.0, 0.0], float)
        new = np.asarray(pivot, float)
        mr = self.model_rig()
        ri = self.rigs.index(mr) if mr is not None else None

        def cur(a, i, dflt):
            cid = "%s.%s%s" % (name, a, "XYZ"[i])
            return self.current_value(ri, cid) if ri is not None and cid in mr.rig.channels else dflt
        R = mu.euler_to_mat([cur("rotate", i, 0.0) for i in range(3)], 0)[:3, :3]
        S = np.diag([cur("scale", i, 1.0) for i in range(3)])
        dl = new - old
        m["pivot"] = new.tolist()
        m["pivotT"] = (np.asarray(m.get("pivotT") or [0.0, 0.0, 0.0], float) + dl @ S @ R - dl).tolist()
        self.rebuild_model_rig()
        self.invalidate()

    def _new_model(self, base, kind, mesh, nurbs, params, t):
        used = {m["name"] for m in self.models}
        k = 1
        while "%s%d" % (base, k) in used:
            k += 1
        m = {"name": "%s%d" % (base, k), "kind": kind, "mesh": mesh, "nurbs": nurbs, "t": list(t or [0.0, 0.0, 0.0]),
             "r": [0.0, 0.0, 0.0], "s": [1.0, 1.0, 1.0], "color": [0.62, 0.62, 0.62], "smooth": 0, "rev": 0}
        if params:
            m["params"] = params
        self.checkpoint()
        self.models.append(m)
        self.rebuild_model_rig()
        return m["name"]

    def add_nurbs(self, kind, size=1.0, t=None, **params):
        """Maya Create > NURBS Primitives: "sphere", "cylinder", "cone", "plane", "torus", "circle" (Maya's
        defaults: Y axis, radius 1, 8 sections). Returns the model's name (nurbsSphere1...)."""
        from . import nurbsgeo as ng
        kind = kind if kind.startswith("nurbs") else "nurbs" + kind.capitalize()
        if kind not in ng.INPUTS:
            raise ValueError("NURBS primitives: %s" % ", ".join(ng.PRIMITIVES))
        params = ng.primitive_params(kind, float(size), **params)
        nb, cvs = ng.make_primitive(kind, **params)
        return self._new_model(kind, kind, {"points": [list(map(float, c)) for c in cvs], "faces": []}, nb, params, t)

    def add_curve(self, points, degree=3, ep=False, name=None):
        """Maya CV Curve Tool (points are the CVs) / EP Curve Tool (the curve passes through the points)."""
        from . import nurbsgeo as ng
        nb, cvs = (ng.ep_curve if ep else ng.cv_curve)(points, degree)
        return self._new_model(name or "curve", "epCurve" if ep else "cvCurve",
                               {"points": [list(map(float, c)) for c in cvs], "faces": []}, nb, None, None)

    def set_model_mesh(self, name, mesh, checkpoint=True):
        """Replace a model's geometry (a modelling operation): undoable."""
        m = self.model(name)
        if checkpoint:
            self.checkpoint()
        from . import uvs as _uv
        new = mesh.to_dict()
        _uv.carry(m["mesh"], new)                # faces that are still there keep their UVs
        m["mesh"] = new
        m["rev"] = m.get("rev", 0) + 1
        m.pop("params", None)                 # edited by hand: the creation inputs no longer rebuild it

    def set_model_param(self, name, key, value, checkpoint=True):
        """Channel Box INPUTS (Maya polyCube1.width, .subdivisionsWidth...): the primitive is built again."""
        from . import polymesh as pm
        m = self.model(name)
        if m is None or not m.get("params") or key not in m["params"]:
            return False
        if checkpoint:
            self.checkpoint()
        params = dict(m["params"]); params[key] = value
        if m.get("nurbs"):
            from . import nurbsgeo as ng
            params = ng.primitive_params(m["kind"], 1.0, **params)
            nb, cvs = ng.make_primitive(m["kind"], **params)
            m["nurbs"] = nb
            m["mesh"] = {"points": [list(map(float, c)) for c in cvs], "faces": []}
        else:
            params = pm.primitive_params(m["kind"], 1.0, **params)
            m["mesh"] = pm.PRIMITIVES[m["kind"]](**params).to_dict()
            from . import uvs as _uv
            _uv.default_for(m["kind"], m["mesh"])
        m["params"] = params
        m["rev"] = m.get("rev", 0) + 1
        return True

    def model_history_name(self, name):
        """Maya name of a model's creation node: pCube1 -> polyCube1."""
        from . import polymesh as pm
        m = self.model(name)
        if m is None or not m.get("params"):
            return None
        digits = "".join(ch for ch in name if ch.isdigit()) or "1"
        return "%s%s" % (self.model_inputs(name)[0], digits)

    def model_inputs(self, name):
        """(Maya creation node type, [(attribute, key, default)]) of a model with history."""
        from . import polymesh as pm
        from . import nurbsgeo as ng
        m = self.model(name)
        return (ng.INPUTS if m.get("nurbs") else pm.INPUTS)[m["kind"]]

    def delete_model(self, name):
        self.checkpoint()
        self.models = [m for m in self.models if m["name"] != name]
        self.rebuild_model_rig()

    def export_models(self):
        """Models for Maya (ritmo_maya.import_models): local points / faces, transform keys (degrees)."""
        mr = self.model_rig()
        out = []
        for m in self.models:
            e = {"name": m["name"], "points": m["mesh"]["points"], "faces": m["mesh"]["faces"],
                 "smooth": int(m.get("smooth", 0)), "curves": {}, "static": {}}
            from . import uvs as _uv
            if _uv.valid(m["mesh"]):              # Maya map1
                e["uvs"], e["fuv"] = m["mesh"]["uvs"], m["mesh"]["fuv"]
            if m.get("nurbs"):                   # Maya: nurbsCurve / nurbsSurface (cmds.curve / cmds.surface)
                from . import nurbsgeo as ng
                e["nurbs"] = ng.maya_data(m["nurbs"], m["mesh"]["points"])
            if m.get("pivot"):
                e["pivot"], e["pivotT"] = list(m["pivot"]), list(m.get("pivotT") or [0.0, 0.0, 0.0])
            for cid in (mr.rig.channels if mr is not None else []):
                node, attr = cid.split(".", 1)
                if node != m["name"]:
                    continue
                cv = mr.layer_curves[0].get(cid)
                conv = (lambda v: math.degrees(v)) if attr.startswith("rotate") else (lambda v: v)
                if cv is not None and cv.keys:
                    e["curves"][attr] = [[k.t, conv(k.v), k.itype, k.otype] for k in cv.keys]
                else:
                    e["static"][attr] = conv(mr.channel_value(cid, self.frame))
            out.append(e)
        return out

    # ------------------------------------------------------------- cameras made here (Create > Cameras)
    def cam_rig(self):
        for r in self.rigs:
            if getattr(r.rig, "is_cam_rig", False):
                return r
        return None

    def cam(self, name):
        return next((c for c in self.cams if c["name"] == name), None)

    def camera_names(self):
        """Every camera one can look through: the ones read from files, then the ones made here."""
        return [c["name"] for c in self.cameras] + [c["name"] for c in self.cams]

    def rebuild_cam_rig(self):
        from . import cams as cs
        old = self.cam_rig()
        if not self.cams:
            if old is not None:
                self.rigs.remove(old)
                self.invalidate()
            return None
        rig = cs.make_rig(self.cams)
        inst = RigInstance(rig, "cameras")
        inst.path = None
        inst.layers_meta = self.layers
        inst.layer_curves = [{} for _ in range(len(self.layers) + 1)]
        if old is not None:
            inst.layer_curves = [{cid: c for cid, c in lc.items() if cid in rig.channels} for lc in old.layer_curves]
            inst.static.update({cid: v for cid, v in old.static.items() if cid in rig.channels})
            inst.attr_edits = old.attr_edits; inst.muted = old.muted
            inst.hidden_nodes = old.hidden_nodes; inst._visible = old._visible
            self.rigs[self.rigs.index(old)] = inst
        else:
            self.rigs.append(inst)
        while len(inst.layer_curves) < len(self.layers) + 1:
            inst.layer_curves.append({})
        inst.active = self.active_layer
        self._cdeps_key = None
        self.invalidate()
        return inst

    def _cam_name(self, name):
        used = set(self.camera_names()) | {"persp", "top", "front", "side"}
        for c in self.cams:
            used.update(c["name"] + x for x in ("_group", "_aim", "_up"))
        if name and name not in used:
            return name
        base = (name or "camera").rstrip("0123456789") or "camera"
        k = 1
        while "%s%d" % (base, k) in used:
            k += 1
        return "%s%d" % (base, k)

    def add_camera(self, typ="camera", t=None, r=None, name=None, params=None, icon=1.0, aim=None):
        """Maya Create > Cameras: "camera", "aim" (camera and aim) or "up" (camera, aim and up). r in degrees.
        Returns its name (a node of the cameras rig: every attribute of Maya's camera is a channel of it)."""
        from . import cams as cs
        from . import mathutil as mu
        if typ not in cs.TYPES:
            raise ValueError("camera types: %s" % ", ".join(cs.TYPES))
        t = [float(x) for x in (t if t is not None else (0.0, 0.0, 0.0))]
        r = [float(x) for x in (r if r is not None else (0.0, 0.0, 0.0))]
        params = dict(params or {})
        R = mu.euler_to_mat([math.radians(x) for x in r], 0)[:3, :3]
        coi = float(params.get("centerOfInterest", 5.0))
        c = {"name": self._cam_name(name), "type": typ, "t": t, "r": r, "s": [1.0, 1.0, 1.0], "params": params,
             "strings": {}, "icon": float(icon)}
        c["aim"] = [float(x) for x in (aim if aim is not None else np.asarray(t) - R[2] * coi)]
        c["up"] = [float(x) for x in np.asarray(t) + R[1] * 2.0 * icon]
        self.checkpoint()
        self.cams.append(c)
        self.rebuild_cam_rig()
        return c["name"]

    def delete_camera(self, name):
        self.checkpoint()
        self.cams = [c for c in self.cams if c["name"] != name]
        self.camera_overrides.pop(name, None)
        self.rebuild_cam_rig()

    def rename_camera(self, name, new):
        """Rename a camera made here; its keys, image planes and drawings follow. Returns the name it got."""
        import re
        from . import cams as cs
        c = self.cam(name)
        new = re.sub(r"[^A-Za-z0-9_]", "_", new.strip())
        if c is None or not new or new[0].isdigit() or new == name:
            return name
        self.checkpoint()
        old_nodes = [name] + cs.extra_nodes(c)
        c["name"] = new = self._cam_name(new)
        ren = dict(zip(old_nodes, [new] + cs.extra_nodes(c)))
        fix = lambda d: {("%s.%s" % (ren.get(k.split(".", 1)[0], k.split(".", 1)[0]), k.split(".", 1)[1])): v for k, v in d.items()}
        inst = self.cam_rig()
        inst.layer_curves = [fix(lc) for lc in inst.layer_curves]
        inst.static = fix(inst.static)
        if name in self.camera_overrides:
            self.camera_overrides[new] = self.camera_overrides.pop(name)
        for ip in self.image_planes:
            if ip.get("camera") == name:
                ip["camera"] = new
        for lay in (self.grease or {}).get("layers", []) if isinstance(self.grease, dict) else []:
            for e in [lay] + [st for k in (lay.get("keys") or []) if isinstance(k, dict) for st in k.get("strokes", [])]:
                if isinstance(e, dict) and e.get("cam") == name:
                    e["cam"] = new
        self.rebuild_cam_rig()
        return new

    def set_camera_type(self, name, typ):
        """Attribute Editor > Controls: camera / camera and aim / camera, aim and up, where it is now."""
        c = self.cam(name)
        if c is None or c.get("type", "camera") == typ:
            return
        self.checkpoint()
        inst = self.cam_rig()
        snap = self.snapshot(self.frame)[self.rigs.index(inst)]
        W = np.asarray(snap["ctrl"][name], float)
        coi = snap["params"][name]["centerOfInterest"]
        if c.get("type", "camera") == "camera":
            c["aim"] = (W[3, :3] - W[2, :3] * coi).tolist()
            c["up"] = (W[3, :3] + W[1, :3] * 2.0 * c.get("icon", 1.0)).tolist()
        c["type"] = typ
        inst = self.rebuild_cam_rig()
        if typ == "camera":                                     # keeps the direction it has at this frame
            from .constraints import _euler_near
            from . import mathutil as mu
            e = _euler_near(mu.normalize_rows(W[:3, :3].copy()), 0, [0.0, 0.0, 0.0])
            inst.static.update({"%s.rotate%s" % (name, x): float(e[k]) for k, x in enumerate("XYZ")})
            inst.static.update({"%s.translate%s" % (name, x): float(W[3, k]) for k, x in enumerate("XYZ")
                                if "%s.translate%s" % (name, x) not in inst.layer_curves[0]})
            self.invalidate()

    def export_cameras(self):
        """The cameras made here for Maya (ritmo_maya.import_cameras); rotations in degrees."""
        from . import cams as cs
        inst = self.cam_rig()
        out = []
        for c in self.cams if inst is not None else []:
            e = {"name": c["name"], "type": c.get("type", "camera"), "nodes": {}, "strings": dict(c.get("strings") or {})}
            for nm in [c["name"]] + cs.extra_nodes(c):
                d = e["nodes"][nm] = {"curves": {}, "static": {}}
                for attr in inst.rig.nodes[nm].attrs:
                    cid = "%s.%s" % (nm, attr)
                    if cid not in inst.rig.channels:
                        continue
                    conv = math.degrees if attr.startswith("rotate") else float
                    layered = any(inst._layer_on(li) and inst.layer_curves[li].get(cid) is not None
                                  and inst.layer_curves[li][cid].keys for li in range(1, len(inst.layer_curves)))
                    cv = inst.layer_curves[0].get(cid)
                    if layered:                                  # animation layers: the result, frame by frame
                        d["curves"][attr] = [[f, conv(inst.channel_value(cid, f, raw=True)), "linear", "linear"]
                                             for f in range(int(self.start), int(self.end) + 1)]
                    elif cv is not None and cv.keys:
                        d["curves"][attr] = [[k.t, conv(k.v), k.itype, k.otype] for k in cv.keys]
                    else:
                        d["static"][attr] = conv(inst.channel_value(cid, self.frame))
            out.append(e)
        return out

    def export_camera_edits(self):
        """What was changed here on the cameras read from the Maya shot: {camera: {attribute: value}}."""
        out = {}
        names = {c["name"] for c in self.cameras}
        for nm, ov in (self.camera_overrides or {}).items():
            if nm in names:
                d = {a: v for a, v in ov.items() if not a.startswith("_")
                     and not (a == "overscan" and ov.get("_auto_overscan"))}
                if d:
                    out[nm] = d
        return out

    # ------------------------------------------------------------- lights
    def light_rig(self):
        for r in self.rigs:
            if getattr(r.rig, "is_light_rig", False):
                return r
        return None

    def rebuild_light_rig(self):
        from . import lights as lt
        old = self.light_rig()
        if not self.lights:
            if old is not None:
                self.rigs.remove(old)
                self.invalidate()
            return None
        rig = lt.make_rig(self.lights)
        inst = RigInstance(rig, "lights")
        inst.path = None
        inst.layers_meta = self.layers
        inst.layer_curves = [{} for _ in range(len(self.layers) + 1)]
        if old is not None:
            inst.layer_curves = [{cid: c for cid, c in lc.items() if cid in rig.channels} for lc in old.layer_curves]
            inst.static.update({cid: v for cid, v in old.static.items() if cid in rig.channels})
            self.rigs[self.rigs.index(old)] = inst
        else:
            self.rigs.append(inst)
        while len(inst.layer_curves) < len(self.layers) + 1:
            inst.layer_curves.append({})
        inst.active = self.active_layer
        self._cdeps_key = None
        self.invalidate()
        return inst

    def add_light(self, typ, t=None, r=None, name=None, params=None, icon=None):
        """Maya Create > Lights: ambient / directional / point / spot. Returns its name (a node of the lights rig:
        move / rotate it, key intensity, colour, cone...)."""
        from . import lights as lt
        if typ not in lt.TYPES:
            raise ValueError("light types: %s" % ", ".join(lt.TYPES))
        used = {L["name"] for L in self.lights}
        base = name or {"ambient": "ambientLight", "directional": "directionalLight", "point": "pointLight",
                        "spot": "spotLight"}[typ]
        k = 1
        while "%s%d" % (base, k) in used:
            k += 1
        L = {"name": "%s%d" % (base, k), "type": typ, "t": list(t if t is not None else [0.0, 0.0, 0.0]),
             "r": list(r if r is not None else ([-45.0, 45.0, 0.0] if typ in ("directional", "spot") else [0.0, 0.0, 0.0])),
             "s": [1.0, 1.0, 1.0], "params": dict(params or {}), "icon": float(icon or 10.0)}
        self.checkpoint()
        self.lights.append(L)
        self.rebuild_light_rig()
        return L["name"]

    def delete_light(self, name):
        self.checkpoint()
        self.lights = [L for L in self.lights if L["name"] != name]
        self.rebuild_light_rig()

    def export_lights(self):
        """Lights with their animation for Maya (ritmo_maya.import_lights); rotations in degrees."""
        lr = self.light_rig()
        out = []
        for L in self.lights:
            e = {"name": L["name"], "type": L["type"], "curves": {}, "static": {}}
            for cid in (lr.rig.channels if lr is not None else []):
                node, attr = cid.split(".", 1)
                if node != L["name"]:
                    continue
                cv = lr.layer_curves[0].get(cid)
                conv = (lambda v: math.degrees(v)) if attr.startswith("rotate") else (lambda v: v)
                if cv is not None and cv.keys:
                    e["curves"][attr] = [[k.t, conv(k.v), k.itype, k.otype] for k in cv.keys]
                else:
                    e["static"][attr] = conv(lr.channel_value(cid, self.frame))
            out.append(e)
        return out

    def rebuild_constraint_rig(self):
        from . import constraints as cn
        old = self.constraint_rig()
        if not self.constraints:
            if old is not None:
                self.rigs.remove(old)
                self.invalidate()
            return None
        rig = cn.make_rig(self.constraints)
        inst = RigInstance(rig, "constraints")
        inst.path = None
        inst.layers_meta = self.layers
        inst.layer_curves = [{} for _ in range(len(self.layers) + 1)]
        if old is not None:
            inst.layer_curves = [{cid: c for cid, c in lc.items() if cid in rig.channels} for lc in old.layer_curves]
            inst.static.update({cid: v for cid, v in old.static.items() if cid in rig.channels})
            self.rigs[self.rigs.index(old)] = inst
        else:
            self.rigs.append(inst)
        while len(inst.layer_curves) < len(self.layers) + 1:
            inst.layer_curves.append({})
        inst.active = self.active_layer
        self._cdeps_key = None
        self.invalidate()
        return inst

    def add_constraint(self, typ, driven, targets, maintain_offset=True, name=None):
        """Maya-style constraint: driven = (rig index, control), targets = [(rig index, node)] (controls or
        joints). Returns its name (the node holding its weights and blend in the "constraints" rig)."""
        from . import constraints as cn
        if typ not in cn.TYPES:
            raise ValueError("constraint types: %s" % ", ".join(cn.TYPES))
        di, node = driven
        inst = self.rigs[di]
        if node not in getattr(inst.rig, "nodes", {}) or not any(c.startswith(node + ".") for c in inst.rig.channels):
            raise ValueError("%s is not a control with channels" % node)
        f = self.frame
        snaps = self.snapshot(f)
        W = self._node_world(snaps[di], node)
        tws = [self._node_world(snaps[ti], tn) for ti, tn in targets]
        if W is None or any(x is None for x in tws) or not tws:
            raise ValueError("targets must be controls or joints of loaded characters")
        ch = inst.rig.channels
        def val(a, d):
            cid = "%s.%s" % (node, a)
            return self.current_value(di, cid) if cid in ch else d
        t = [val(a, 0.0) for a in cn._T]; r = [val(a, 0.0) for a in cn._R]; sc = [val(a, 1.0) for a in cn._S]
        ro = int(getattr(inst, "rotate_orders", {}).get(node, getattr(inst.rig.nodes.get(node), "values", {}).get("rotateOrder", 0) or 0))
        used = {c["name"] for c in self.constraints}
        base = name or "%s_%sConstraint" % (node, typ)
        k = 1
        while "%s%d" % (base, k) in used:
            k += 1
        c = {"name": "%s%d" % (base, k), "type": typ, "driven": [inst.namespace, node],
             "targets": [[self.rigs[ti].namespace, tn] for ti, tn in targets], "frame": f,
             "mo": bool(maintain_offset)}
        c["offset"] = cn.offsets(c, W, t, r, sc, ro, tws) if maintain_offset else {}
        self.checkpoint()
        self.constraints.append(c)
        self._cdeps_key = None
        self.rebuild_constraint_rig()
        self.invalidate()
        return c["name"]

    def delete_constraint(self, name):
        self.checkpoint()
        self.constraints = [c for c in self.constraints if c["name"] != name]
        self._cdeps_key = None
        self.rebuild_constraint_rig()
        self.invalidate()

    def bake_constraint(self, name, start=None, end=None):
        """Key the constrained channels on every frame of the range, then remove the constraint (Maya: Bake)."""
        c = next(x for x in self.constraints if x["name"] == name)
        di = self._rig_index(c["driven"][0])
        a0 = self.start if start is None else int(start)
        a1 = self.end if end is None else int(end)
        vals = {}
        for f in range(a0, a1 + 1):
            sn = self.snapshot(f)[di]
            for cid, v in (sn.get("constrained") or {}).items():
                if cid.split(".")[0] == c["driven"][1]:
                    vals.setdefault(cid, []).append((f, v))
        self.checkpoint()
        inst = self.rigs[di]
        from .animation import AnimCurve
        for cid, kv in vals.items():
            cur = inst.layer_curves[0].get(cid)
            if cur is None:
                cur = inst.layer_curves[0][cid] = AnimCurve()
            for f, v in kv:
                cur.set_key(f, inst.to_layer_value(cid, f, v, 0))
        self.constraints = [x for x in self.constraints if x["name"] != name]
        self._cdeps_key = None
        self.rebuild_constraint_rig()
        self.invalidate()
        return sorted(vals)

    def export_crowd(self):
        """Crowd for Maya (ritmo_maya.import_crowd): per agent its variant's Maya file, placement (with the clip's
        origin) and the clip values on every frame of the playback range (loops and time offsets applied)."""
        from . import crowd as cr
        c = self.crowd
        out = {"sources": [], "agents": []}
        for src in c["sources"]:
            out["sources"].append({"name": src["name"], "maya": src.get("maya"), "rig": src["rig"]})
        types = {}
        for clip in c["clips"]:
            ri = self._rig_index(clip.get("from"))
            if ri is not None:
                for cid, ch in self.rigs[ri].rig.channels.items():
                    types[cid] = getattr(ch, "kind", "double")
        frames = list(range(self.start, self.end + 1))
        for a in c["agents"]:
            src, clip = c["sources"][a["source"]], c["clips"][a["clip"]]
            b = cr.bake(src, clip)
            O = np.identity(4); O[3, :3] = -np.asarray(b.get("origin", (0, 0, 0)), float)
            M = O @ np.asarray(a["M"], float).reshape(4, 4)
            idx = [cr.agent_frame(a, clip, f) for f in frames]
            keys = {}
            for cid, vs in clip["values"].items():
                v = np.asarray(vs, float)[idx]
                if types.get(cid) == "angle":
                    v = np.degrees(v)
                keys[cid] = np.round(v, 5).tolist()
            out["agents"].append({"id": a["id"], "source": a["source"], "matrix": M.reshape(-1).tolist(),
                                  "frames": frames, "keys": keys})
        return out

    def export_constraints(self):
        """Constraints with their weight / blend animation for Maya (ritmo_maya.import_constraints)."""
        cr = self.constraint_rig()
        out = []
        for c in self.constraints:
            e = {"name": c["name"], "type": c["type"], "driven": c["driven"], "targets": c["targets"],
                 "frame": c.get("frame", self.start), "mo": c.get("mo", True), "curves": {}, "static": {}}
            for cid in (cr.rig.channels if cr is not None else []):
                node, attr = cid.split(".", 1)
                if node != c["name"]:
                    continue
                cv = cr.layer_curves[0].get(cid)
                if cv is not None and cv.keys:
                    e["curves"][attr] = [[k.t, k.v, k.itype, k.otype] for k in cv.keys]
                else:
                    e["static"][attr] = cr.channel_value(cid, self.frame)
            # the solved values on every frame: Maya falls back to them when it cannot constrain a channel
            di = self._rig_index(c["driven"][0])
            if di is not None:
                from . import constraints as cn
                inst = self.rigs[di]
                baked = {}
                for f in range(self.start, self.end + 1):
                    for cid, v in (self.snapshot(f)[di].get("constrained") or {}).items():
                        node, attr = cid.split(".", 1)
                        if node == c["driven"][1] and attr in cn.DRIVES[c["type"]]:
                            ch = inst.rig.channels[cid]
                            baked.setdefault(attr, []).append([f, math.degrees(v) if attr.startswith("rotate") else v])
                e["baked"] = baked
            out.append(e)
        return out

    def set_stepped_preview(self, on):
        """Blocking: every character shows its keys held (no interpolation) without touching the tangents."""
        self.stepped_preview = bool(on)
        for r in self.rigs:
            r.stepped = self.stepped_preview
        self.invalidate(rigs=list(range(len(self.rigs))))

    def snapshot(self, frame, live=False):
        """Snapshot for display: live when there are pending edits, cached otherwise.
        live=True (dragging a manipulator): single pass through dependency cycles."""
        f = int(round(frame))
        if self.pending and abs(frame - self.frame) < 1e-6:
            return self._assemble(frame, True, settle=not live)
        if f == frame and f in self.cache:
            return self.cache[f]
        if f != frame:                            # a sub-frame: kept while it is on screen (tumbling must not evaluate)
            if self._sub is None or self._sub[0] != frame:
                self._sub = (frame, self._assemble(frame))
            return self._sub[1]
        snaps = self._assemble(frame)
        if f == frame and self.cached_playback:
            self.cache[f] = snaps
        elif f == frame:                          # no cached playback: only the frame on screen is kept
            for k in [k for k in self.cache if k != f]:
                del self.cache[k]
            for r in self.rigs:
                rc = self._rig_cache(r)
                for k in [k for k in rc if k != f]:
                    del rc[k]
            self.cache[f] = snaps
        return snaps

    _sub = None                                   # (frame, snapshots) of the sub-frame on screen

    def set_evaluation(self, mode=None, cached=None):
        """Maya: Evaluation mode (DG / Parallel) and Cached Playback (on / off)."""
        if mode is not None:
            if mode not in ("dg", "parallel"):
                raise ValueError("evaluation mode: dg or parallel")
            self.eval_mode = mode
            for r in self.rigs:
                prog = getattr(r.rig, "prog", None)
                if prog is not None:
                    prog.incremental = (mode == "parallel")
        if cached is not None:
            self.cached_playback = bool(cached)
        self.invalidate(rigs=list(range(len(self.rigs))))

    def fill_cache(self, budget_s=0.006):
        """Evaluate un-cached frames for up to budget seconds. Returns True when complete."""
        if not self.cached_playback:
            return True
        t0 = time.perf_counter()
        now = int(self.frame)
        order = list(range(now, self.end + 1)) + list(range(self.start, now))
        for f in order:
            if f in self.cache:
                continue
            self.cache[f] = self._assemble(f)
            if time.perf_counter() - t0 > budget_s:
                return False
        return True

    def _fingerprint(self, inst):
        """Cheap signature of everything that changes a rig's animation (curve edits bump AnimCurve.rev)."""
        h = 0
        for lc in inst.layer_curves:
            for c in lc.values():
                h += id(c) + c.rev * 1000003
        sc = getattr(inst, "sculpt", None) or ()
        return (h, inst._warp_sig(), tuple(len(lc) for lc in inst.layer_curves), hash(tuple(inst.static.values())),
                hash(tuple(sorted(getattr(inst, "rotate_orders", {}).items()))), id(sc), len(sc),
                getattr(inst, "sculpt_on", True), getattr(inst, "sculpt_weight", 1.0), id(getattr(inst, "mesh_vis", None)), id(getattr(inst, "driven", None)))

    def cache_ratio(self):
        n = self.end - self.start + 1
        return sum(1 for f in range(self.start, self.end + 1) if f in self.cache) / max(1, n)

    def invalidate(self, frames=None, rigs=None):
        """Drop cached frames. rigs: indices of the rigs that changed; by default the rigs whose animation
        changed are detected, and when none is (an edit the signature does not see) every rig is dropped."""
        layers_fp = repr(self.layers)
        self._sub = None
        if self.timewarps or any(r.warp is not None for r in self.rigs):
            from .timewarp import bind
            bind(self)
            if rigs is not None and any(getattr(self.rigs[ri].rig, "is_warp_rig", False) for ri in rigs):
                rigs = None                       # the warp changed: whatever it acts on too
        if rigs is None:
            rigs = []
            for ri, inst in enumerate(self.rigs):
                fp = self._fingerprint(inst)
                if getattr(inst, "_fp", None) != fp:
                    inst._fp = fp
                    rigs.append(ri)
            if not rigs or layers_fp != getattr(self, "_layers_fp", None):
                rigs = list(range(len(self.rigs)))
        else:
            for ri in rigs:
                self.rigs[ri]._fp = self._fingerprint(self.rigs[ri])
        self._layers_fp = layers_fp
        if self.constraints:
            rigs = self._with_constrained(rigs)
        for ri in rigs:
            self.rigs[ri]._vals_memo = None
            c = self._rig_cache(self.rigs[ri])
            if frames is None:
                c.clear()
            else:
                for f in frames:
                    c.pop(f, None)
        if frames is None:
            self.cache.clear()
        else:
            for f in frames:
                self.cache.pop(f, None)
        for l in self.listeners:
            l()

    def set_frame(self, f):
        if f != self.frame:
            self.pending.clear()
        self.frame = f

    # ------------------------------------------------------------- editing
    def _rig_state(self, r):
        """Copy of a rig's curves + statics for undo. A rig untouched since its last copy reuses it (a click in a
        crowd shot must not copy every character's animation); _restore copies it again before using it."""
        fp = self._fingerprint(r)
        cached = getattr(r, "_undo_copy", None)
        if cached is not None and cached[0] == fp:
            return cached[1]
        st = ([{k: FrozenCurve(c) for k, c in lc.items()} for lc in r.layer_curves], dict(r.static), fp)
        r._undo_copy = (fp, st)
        return st

    def _freeze(self, key, obj):
        """A part of an undo state, stored packed (`_Frozen`). When it did not change since the last step the
        packed bytes of that step are reused: 200 undo steps of an unchanged model cost one copy, not 200.
        Unpacking gives a new object, so a stored state can never be changed by later edits."""
        try:
            blob = pickle.dumps(obj, protocol=pickle.HIGHEST_PROTOCOL)
        except Exception:
            crashlog.warn("undo: %s copied without packing" % key)
            return copy.deepcopy(obj)
        cache = self.__dict__.setdefault("_undo_blobs", {})
        old = cache.get(key)
        if old is not None and old.blob == blob:
            return old
        cache[key] = fr = _Frozen(blob)
        return fr

    def _state(self):
        fz = self._freeze
        crowd = {}
        if self.crowd:
            # clips never change once made: shared, not packed
            crowd = {"clips": list(self.crowd.get("clips", [])),
                     "rest": fz("crowd", {"sources": self.crowd.get("sources", []), "agents": self.crowd.get("agents", []),
                                         "seed": self.crowd.get("seed", 1), "visible": self.crowd.get("visible", True),
                                         "graph": self.crowd.get("graph")})}
        return {"rigs": [self._rig_state(r) for r in self.rigs],
                "sculpt": fz("sculpt", [r.sculpt for r in self.rigs]),
                "skin": fz("skin", [r.skin_edits for r in self.rigs]),
                "timewarps": fz("timewarps", self.timewarps),
                "layers": fz("layers", self.layers), "active": self.active_layer,
                "grease": fz("grease", self.grease), "displayLayers": fz("displayLayers", self.display_layers),
                "shotLayers": fz("shotLayers", self.shot_layers),
                "deformers": fz("deformers", self.deformers),
                "constraints": fz("constraints", self.constraints),
                "lights": fz("lights", self.lights),
                "cams": fz("cams", self.cams), "cameraOverrides": fz("cameraOverrides", self.camera_overrides),
                "models": fz("models", self.models),
                "materials": fz("materials", self.materials), "matAssign": fz("matAssign", self.mat_assign),
                "shadeNodes": fz("shadeNodes", self.shade_nodes),
                "imagePlanes": fz("imagePlanes", self.image_planes),
                "crowd": crowd,
                "sets": fz("sets", self.sets),
                "attrEdits": fz("attrEdits", [(r.attr_edits, r.muted, r.ref_locked) for r in self.rigs])}

    @staticmethod
    def _thaw(state):
        """An undo state with its packed parts unpacked (new objects, safe to use directly)."""
        out = {k: (pickle.loads(v.blob) if isinstance(v, _Frozen) else v) for k, v in state.items()}
        cr = out.get("crowd")
        if cr and "rest" in cr:
            rest = pickle.loads(cr["rest"].blob) if isinstance(cr["rest"], _Frozen) else cr["rest"]
            out["crowd"] = dict(rest, clips=list(cr["clips"]))
        return out

    # a value dragged in a field (ui.dragfield): everything it changes is one undo step
    _drag_undo = None                             # None, "armed" (the next checkpoint counts) or "held" (done)

    UNDO_LEVELS = 200                             # scene states kept (selection steps do not count)
    selection_io = None                           # (get, set) of the application's selection, given by the UI

    def checkpoint(self):
        if Scene._drag_undo == "held":
            return
        if Scene._drag_undo == "armed":
            Scene._drag_undo = "held"
        state = self._state()
        self.undo_stack.append(state)
        self._trim_undo()
        self.redo_stack.clear()

    def _trim_undo(self):
        st = self.undo_stack
        if len(st) <= self.UNDO_LEVELS:
            return
        full = sum(1 for x in st if "__sel__" not in x)
        while st and (full > self.UNDO_LEVELS or len(st) > 4 * self.UNDO_LEVELS):
            if "__sel__" not in st.pop(0):
                full -= 1

    def push_selection(self, before):
        """A selection change is an undo step, as in Maya: Z after deselecting a control selects it again.
        before: the selection as it was (whatever the UI's selection_io get returns)."""
        self.undo_stack.append({"__sel__": before})
        self._trim_undo()
        self.redo_stack.clear()

    def _swap_selection(self, entry, other_stack):
        io = self.selection_io
        if io is not None:
            other_stack.append({"__sel__": io[0]()})
            io[1](entry["__sel__"])
        return True

    def _restore(self, state):
        state = self._thaw(state)
        self.layers[:] = state["layers"]
        if "grease" in state:
            self.grease = copy.deepcopy(state["grease"])
        if "imagePlanes" in state:
            self.image_planes = copy.deepcopy(state["imagePlanes"])
        if "crowd" in state:
            st = state["crowd"]
            self.crowd = ({"sources": copy.deepcopy(st["sources"]), "clips": list(st["clips"]),
                           "agents": copy.deepcopy(st["agents"]), "seed": st.get("seed", 1),
                           "visible": st.get("visible", True)} if st else {})
            if st and st.get("graph"):
                self.crowd["graph"] = copy.deepcopy(st["graph"])
        if "models" in state and state["models"] != self.models:
            self.models = copy.deepcopy(state["models"])
            self._restore_model_rig = True
        if "materials" in state and (state["materials"] != self.materials or state["matAssign"] != self.mat_assign
                                     or state.get("shadeNodes", self.shade_nodes) != self.shade_nodes):
            self.shade_nodes = copy.deepcopy(state.get("shadeNodes", self.shade_nodes))
            self.materials = copy.deepcopy(state["materials"])
            self.mat_assign = copy.deepcopy(state["matAssign"])
            self.mat_rev = getattr(self, "mat_rev", 0) + 1
        if "timewarps" in state and state["timewarps"] != self.timewarps:
            self.timewarps = copy.deepcopy(state["timewarps"])
            self._restore_warps = True
        if "cameraOverrides" in state:
            self.camera_overrides = copy.deepcopy(state["cameraOverrides"])
        if "cams" in state and state["cams"] != self.cams:
            self.cams = copy.deepcopy(state["cams"])
            self._restore_cam_rig = True
        if "lights" in state and state["lights"] != self.lights:
            self.lights = copy.deepcopy(state["lights"])
            self._restore_light_rig = True
        if "constraints" in state and state["constraints"] != self.constraints:
            self.constraints = copy.deepcopy(state["constraints"])
            self._cdeps_key = None
            self._restore_constraint_rig = True
        if "deformers" in state and state["deformers"] != self.deformers:
            self.deformers = copy.deepcopy(state["deformers"])
            self._restore_deformer_rig = True
        if "shotLayers" in state:
            self.shot_layers.clear(); self.shot_layers.update(copy.deepcopy(state["shotLayers"]))
        if "displayLayers" in state:
            self.display_layers = copy.deepcopy(state["displayLayers"])
            self.apply_display_layers(False)
        if "sets" in state:
            n_before = [st.get("node") for st in self.sets]
            self.sets[:] = state["sets"]
            if [st.get("node") for st in self.sets] != n_before:
                self._restore_model_rig = True        # a set came or went: its keyable group too
        if getattr(self, "_restore_deformer_rig", False):
            self._restore_deformer_rig = False
            self.rebuild_deformer_rig()
        if getattr(self, "_restore_constraint_rig", False):
            self._restore_constraint_rig = False
            self.rebuild_constraint_rig()
        if getattr(self, "_restore_light_rig", False):
            self._restore_light_rig = False
            self.rebuild_light_rig()
        if getattr(self, "_restore_cam_rig", False):
            self._restore_cam_rig = False
            self.rebuild_cam_rig()
        if getattr(self, "_restore_model_rig", False):
            self._restore_model_rig = False
            self.rebuild_model_rig()
        if getattr(self, "_restore_warps", False):
            self._restore_warps = False
            from . import timewarp
            timewarp.rebuild(self)
        for r, st in zip(self.rigs, state["rigs"]):
            lcs, static = st[0], st[1]
            if len(st) > 2 and self._fingerprint(r) == st[2]:
                continue                     # this rig did not change since that state
            r.layer_curves = [{k: c.copy() for k, c in lc.items()} for lc in lcs]   # stored states stay untouched
            r.static = dict(static)
            r._undo_copy = None
        for ri, ae in enumerate(state.get("attrEdits", [])):
            if ri >= len(self.rigs):
                break
            r = self.rigs[ri]
            edits, muted, rl = ae
            eng = _engine_part(edits) or {}
            r.attr_edits = copy.deepcopy(edits); r.muted = dict(muted); r.ref_locked = rl
            prog = getattr(r.rig, "prog", None)
            if prog is not None and eng != (prog.edits or {}):
                self.reload_rig(ri, edits=eng)         # the rig as it was with those reference edits
        for r, sc in zip(self.rigs, state.get("sculpt", [])):
            r.sculpt = sc
        for r, sk in zip(self.rigs, state.get("skin", [])):
            if sk != r.skin_edits:
                r.apply_skin_edits({k: {v: dict(row) for v, row in d.items()} for k, d in sk.items()})
        self.set_active_layer(min(state["active"], len(self.layers)))
        self.pending.clear()
        self.invalidate()

    def undo(self):
        if not self.undo_stack:
            return False
        if "__sel__" in self.undo_stack[-1]:
            return self._swap_selection(self.undo_stack.pop(), self.redo_stack)
        self.redo_stack.append(self._state())
        self._restore(self.undo_stack.pop())
        return True

    def redo(self):
        if not self.redo_stack:
            return False
        if "__sel__" in self.redo_stack[-1]:
            return self._swap_selection(self.redo_stack.pop(), self.undo_stack)
        self.undo_stack.append(self._state())
        self._restore(self.redo_stack.pop())
        return True

    # ------------------------------------------------------------- layers
    def set_active_layer(self, li):
        self.active_layer = li
        for r in self.rigs:
            r.active = li
        self.pending.clear()

    def add_layer(self, name=None):
        self.checkpoint()
        name = name or "Layer%d" % (len(self.layers) + 1)
        self.layers.append({"name": name, "weight": 1.0, "mute": False, "solo": False})
        for r in self.rigs:
            r.layer_curves.append({})
        self.set_active_layer(len(self.layers))
        self.invalidate()
        return len(self.layers)

    def delete_layer(self, li):
        if li <= 0 or li > len(self.layers):
            return
        self.checkpoint()
        del self.layers[li - 1]
        for r in self.rigs:
            del r.layer_curves[li]
        self.set_active_layer(li - 1 if self.active_layer >= li else self.active_layer)
        self.invalidate()

    def move_layer(self, li, d):
        j = li + d
        if li <= 0 or j <= 0 or j > len(self.layers):
            return
        self.layers[li - 1], self.layers[j - 1] = self.layers[j - 1], self.layers[li - 1]
        for r in self.rigs:
            r.layer_curves[li], r.layer_curves[j] = r.layer_curves[j], r.layer_curves[li]
        if self.active_layer == li:
            self.set_active_layer(j)
        self.invalidate()

    def merge_layer(self, li, mode="union"):
        """Flatten layer li into the base layer. union: keys at every key time of either curve;
        bake: a key on every frame (exact)."""
        if li <= 0 or li > len(self.layers):
            return
        self.checkpoint()
        for r in self.rigs:
            w = r._layer_on(li)
            for cid, c in r.layer_curves[li].items():
                if not c.keys or not w:
                    continue
                base = r.layer_curves[0].get(cid)
                times = set(k.t for k in c.keys)
                if base is not None and base.keys:
                    times |= set(k.t for k in base.keys)
                if mode == "bake":
                    times = set(range(int(min(times)), int(max(times)) + 1))
                vals = {t: r.base_value(cid, t, raw=True) + w * c.evaluate(t) for t in times}
                nb = base.copy() if base is not None else AnimCurve()
                for t, v in vals.items():
                    nb.set_key(t, v)
                r.layer_curves[0][cid] = nb
        del self.layers[li - 1]
        for r in self.rigs:
            del r.layer_curves[li]
        self.set_active_layer(0)
        self.invalidate()

    def current_value(self, ri, cid):
        if (ri, cid) in self.pending:
            return self.pending[(ri, cid)]
        return self.rigs[ri].channel_value(cid, self.frame)

    def set_value(self, ri, cid, value, autokey=False):
        if self.rigs[ri].is_locked(cid):       # Maya: a locked attribute (or a locked reference) keeps its value
            return
        keyed = self._set_value(ri, cid, value, autokey)
        if CHANGE_HOOKS:
            _notify("value", ri, (cid,))
            if keyed:
                _notify("keys", ri, (cid,))

    def _set_value(self, ri, cid, value, autokey):
        """Sets the value; True when it wrote a key (autokey)."""
        inst = self.rigs[ri]
        if cid in inst.muted:
            inst.muted[cid] = value
            self.invalidate()
            return False
        ch = inst.rig.channels[cid]
        if ch.minv is not None:
            value = max(ch.minv, value)
        if ch.maxv is not None:
            value = min(ch.maxv, value)
        c = inst.curves.get(cid)
        if self.layer_locked():
            autokey = False
        if c is not None and c.keys:
            if autokey:
                c.set_key(inst.wt(self.frame, cid), inst.to_layer_value(cid, self.frame, value))
                self.pending.pop((ri, cid), None)
                self.invalidate()
                return True
            self.pending[(ri, cid)] = value
        elif inst.active == 0:
            # dragging an unkeyed control: the rig's other values at this frame stay valid, only this one changes
            memo = getattr(inst, "_vals_memo", None)
            keep = memo is not None and len(memo) > 4 and memo[0] == self.frame and cid in memo[4] \
                and memo[3] == inst._anim_sig()
            inst.static[cid] = value - inst.layer_offset(cid, self.frame)
            self.invalidate()
            if keep:
                vals = memo[2].copy(); vals[memo[4][cid]] = value
                inst._vals_memo = (memo[0], memo[1], vals, inst._anim_sig(), memo[4])
        elif autokey:
            inst.curves[cid] = AnimCurve()
            inst.curves[cid].set_key(inst.wt(self.frame, cid), inst.to_layer_value(cid, self.frame, value))
            self.pending.pop((ri, cid), None)
            self.invalidate()
            return True
        else:
            # additive layer without keys on this channel: the edit stays pending until keyed
            self.pending[(ri, cid)] = value
        return False

    def _rig_subtree(self, inst, name):
        """Controls and mesh indices under a DAG node of a rig (Maya: a layer member hides its children)."""
        cache = inst.__dict__.setdefault("_subtree", {})
        if name in cache:
            return cache[name]
        if "_kids" not in inst.__dict__:
            kids = {}
            data = getattr(getattr(inst.rig, "prog", None), "data", None) or {}
            for e in data.get("outliner") or []:
                kids.setdefault(e[1], []).append(e[0])
            if not kids:                                   # v1 rigs: their node tree
                for n in getattr(inst.rig, "nodes", {}).values():
                    par = getattr(getattr(n, "parent", None), "name", None)
                    kids.setdefault(par, []).append(n.name)
            inst._kids = kids
            mesh_of = {}
            for mi, m in enumerate(inst.rig.meshes):
                nm = m.get("name", "")
                mesh_of.setdefault(re.sub(r"_?Shape(Deformed)?\d*$", "", nm), []).append(mi)
                mesh_of.setdefault(nm, []).append(mi)
            inst._mesh_of = mesh_of
        ctrl_names = {n.name for n in inst.rig.controls}
        ctrls, meshes = set(), set()
        stack = [name]
        seen = set()
        while stack:
            x = stack.pop()
            if x in seen:
                continue
            seen.add(x)
            if x in ctrl_names:
                ctrls.add(x)
            meshes.update(inst._mesh_of.get(x, ()))
            stack.extend(inst._kids.get(x, ()))
        cache[name] = (ctrls, meshes)
        return cache[name]

    def _layer_rigs(self, layer_name):
        """Rigs a Maya layer belongs to: its namespace ("Hero_Rigging:GEO_LAYER"), else every rig."""
        lns = layer_name.rpartition(":")[0]
        if not lns:
            return list(range(len(self.rigs)))
        exact = [ri for ri, r in enumerate(self.rigs) if (r.namespace or "") == lns]
        if exact:
            return exact
        out = []
        for ri, r in enumerate(self.rigs):
            ns = r.namespace or ""
            if ns.endswith(":" + lns) or lns.endswith(":" + ns):
                out.append(ri)
        return out

    def apply_display_layers(self, playing=False):
        """Rig / control / mesh visibility and selectability from the display layers (Maya: V, P, T/R): the
        animator's layers and the layers of the Maya shot (members hide everything under them)."""
        hidden_ctrls, locked_ctrls = set(), set()
        by_ns = {r.namespace: i for i, r in enumerate(self.rigs)}
        for r in self.rigs:
            r.layer_hidden = False
            r.layer_locked = False
            for m in r.rig.meshes:
                m.pop("layer_hidden", None)
        # Maya: a node's display layer is the closest layered node above it (itself included)
        per_rig = {}
        for lname, lay in (self.shot_layers or {}).items():
            for ri in self._layer_rigs(lname):
                d = per_rig.setdefault(ri, {})
                for mem in lay.get("members", ()):
                    d[mem] = lay
        for ri, owner in per_rig.items():
            inst = self.rigs[ri]
            self._rig_subtree(inst, "")                    # builds the child / mesh maps
            ctrl_names = {n.name for n in inst.rig.controls}
            kids = inst._kids
            roots = list(kids.get(None, ())) + list(kids.get("", ()))
            stack = [(r, None) for r in roots]
            seen = set()
            while stack:
                x, lay = stack.pop()
                if x in seen:
                    continue
                seen.add(x)
                lay = owner.get(x, lay)
                if lay is not None:
                    off = (not lay.get("visible", True)) or (playing and not lay.get("playback", True))
                    lock = int(lay.get("display", 0)) in (1, 2)
                    if x in ctrl_names:
                        if off:
                            hidden_ctrls.add((ri, x))
                        if lock:
                            locked_ctrls.add((ri, x))
                    if off:
                        for mi in inst._mesh_of.get(x, ()):
                            inst.rig.meshes[mi]["layer_hidden"] = True
                stack.extend((k, lay) for k in kids.get(x, ()))
        for lay in self.display_layers:
            off = (not lay.get("visible", True)) or (playing and not lay.get("playback", True))
            lock = int(lay.get("display", 0)) in (1, 2)
            for mem in lay.get("members", []):
                ri = by_ns.get(mem[1]) if len(mem) > 1 else None
                if ri is None:
                    continue
                inst = self.rigs[ri]
                if mem[0] == "rig":
                    inst.layer_hidden = inst.layer_hidden or off
                    inst.layer_locked = inst.layer_locked or lock
                elif mem[0] == "ctrl":
                    if off:
                        hidden_ctrls.add((ri, mem[2]))
                    if lock:
                        locked_ctrls.add((ri, mem[2]))
                elif mem[0] == "mesh":
                    for m in inst.rig.meshes:
                        if m.get("name") == mem[2] and off:
                            m["layer_hidden"] = True
                elif mem[0] == "node" and len(mem) > 2:          # a group: everything under it
                    ctrls, meshes = self._rig_subtree(inst, mem[2])
                    for c in ctrls:
                        if off:
                            hidden_ctrls.add((ri, c))
                        if lock:
                            locked_ctrls.add((ri, c))
                    if off:
                        for mi in meshes:
                            inst.rig.meshes[mi]["layer_hidden"] = True
        # the outliner's eye (Maya: a node's visibility hides everything under it, keyed visibility included)
        for ri, inst in enumerate(self.rigs):
            hn = getattr(inst, "hidden_nodes", None)
            if not hn:
                continue
            for name in hn:
                ctrls, meshes = self._rig_subtree(inst, name)
                hidden_ctrls.update((ri, c) for c in ctrls)
                for mi in meshes:
                    inst.rig.meshes[mi]["layer_hidden"] = True
        for r in self.rigs:                          # collaboration: claimed by another animator = not editable
            if getattr(r, "collab_locked", False):
                r.layer_locked = True
        self.layer_hidden_ctrls = hidden_ctrls
        self.layer_locked_ctrls = locked_ctrls

    def export_display_layers(self):
        """Layer states for Maya: the shot's layers (visibility, playback, T/R) and the layers made in toolanim
        with their members as Maya node names."""
        out = {"shot": {}, "own": []}
        for name, l in (self.shot_layers or {}).items():
            out["shot"][name] = {"visible": bool(l.get("visible", True)), "playback": bool(l.get("playback", True)),
                                 "display": int(l.get("display", 0))}
        for l in self.display_layers:
            mem = []
            for m in l.get("members", []):
                inst = next((r for r in self.rigs if r.namespace == (m[1] if len(m) > 1 else None)), None)
                if inst is None or getattr(inst.rig, "is_deformer_rig", False):
                    continue
                ns = inst.namespace
                if m[0] == "rig":
                    data = getattr(getattr(inst.rig, "prog", None), "data", None) or {}
                    tops = [e[0] for e in data.get("outliner") or [] if not e[1]]
                    mem += [[ns, t] for t in tops]
                elif m[0] in ("ctrl", "node"):
                    mem.append([ns, m[2]])
                elif m[0] == "mesh":
                    mem.append([ns, re.sub(r"Deformed$", "", m[2])])
            out["own"].append({"name": l["name"], "visible": bool(l.get("visible", True)),
                               "playback": bool(l.get("playback", True)), "display": int(l.get("display", 0)),
                               "color": l.get("color"), "members": mem})
        return out

    # ------------------------------------------------------------- deformers made in toolanim
    def deformer_rig(self):
        for r in self.rigs:
            if getattr(r.rig, "is_deformer_rig", False):
                return r
        return None

    def rebuild_deformer_rig(self):
        """The rig holding one control per deformer (handle + parameters): rebuilt when deformers change,
        keeping the animation of the ones that stay."""
        from . import deformers as dfm
        old = self.deformer_rig()
        if not self.deformers:
            if old is not None:
                self.rigs.remove(old)
                self.invalidate()
            return None
        rig = dfm.make_rig(self.deformers)
        inst = RigInstance(rig, "deformers")
        inst.path = None
        inst.layers_meta = self.layers
        inst.layer_curves = [{} for _ in range(len(self.layers) + 1)]
        if old is not None:
            inst.layer_curves = [{cid: c for cid, c in lc.items() if cid in rig.channels} for lc in old.layer_curves]
            inst.static.update({cid: v for cid, v in old.static.items() if cid in rig.channels})
            inst.visible = old.visible
            self.rigs[self.rigs.index(old)] = inst
        else:
            self.rigs.append(inst)
        while len(inst.layer_curves) < len(self.layers) + 1:
            inst.layer_curves.append({})
        inst.active = self.active_layer
        self.invalidate()
        return inst

    def _target(self, ns, mesh):
        for ri, r in enumerate(self.rigs):
            if r.namespace == ns:
                for mi, m in enumerate(r.rig.meshes):
                    if m.get("name") == mesh:
                        return ri, mi
        return None

    def add_deformer(self, typ, targets, name=None):
        """New deformer on [(rig index, mesh index)], its handle around them like Maya. Returns its name."""
        from . import deformers as dfm
        if typ not in dfm.TYPES:
            raise ValueError("deformer types: %s" % ", ".join(dfm.TYPES))
        snaps = self.snapshot(self.frame)
        pts = [np.asarray(snaps[ri]["mesh"][mi], float) for ri, mi in targets
               if ri < len(snaps) and np.asarray(snaps[ri]["mesh"][mi]).ndim == 2]
        if not pts:
            raise ValueError("deformers work on character meshes (select geometry)")
        allp = np.vstack(pts)
        lo, hi = allp.min(0), allp.max(0)
        c = (lo + hi) / 2
        half = np.maximum((hi - lo) / 2, 1e-3)
        used = {d["name"] for d in self.deformers}
        k = 1
        while (name or "%s%d" % (typ, k)) in used:
            k += 1
        name = name if name and name not in used else "%s%d" % (typ, k)
        if typ in dfm.NONLINEAR:
            handle = {"t": c.tolist(), "r": [0, 0, 0], "s": half.tolist()}     # Maya fits the handle to the bounding box
        else:
            handle = {"t": c.tolist(), "r": [0, 0, 0], "s": [1, 1, 1]}
        d = {"name": name, "type": typ, "handle": handle, "params": dict(dfm.PARAMS[typ]),
             "targets": [[self.rigs[ri].namespace, self.rigs[ri].rig.meshes[mi].get("name")] for ri, mi in targets]}
        if typ == "cluster":
            W = np.identity(4); W[3, :3] = c
            d["rest"] = W.reshape(-1).tolist()
        if typ == "deltaMush":
            d["restFrame"] = int(round(self.frame))
        self.checkpoint()
        self.deformers.append(d)
        self.rebuild_deformer_rig()
        return name

    def delete_deformer(self, name):
        self.checkpoint()
        self.deformers = [d for d in self.deformers if d["name"] != name]
        self._dm_cache = {k: v for k, v in self._dm_cache.items() if k[0] != name}
        self.rebuild_deformer_rig()

    def _apply_deformers(self, frame, out, stop=None):
        """Deform the target meshes of the frame's snapshots (new snapshot dicts: the rig caches stay clean)."""
        from . import deformers as dfm
        dr = self.deformer_rig()
        if dr is None:
            return out
        di = self.rigs.index(dr)
        if di >= len(out) or out[di] is None:
            return out
        ds = out[di]
        out = list(out)
        changed = {}
        for d in self.deformers:
            if d["name"] == stop:                     # (delta mush rest pose: only the deformers before it)
                break
            W = ds["ctrl"].get(d["name"])
            prm = (ds.get("params") or {}).get(d["name"])
            if W is None or prm is None or float(prm.get("envelope", 1.0)) == 0.0:
                continue
            for ns, mesh in d.get("targets", []):
                t = self._target(ns, mesh)
                if t is None:
                    continue
                ri, mi = t
                if ri >= len(out) or out[ri] is None:
                    continue
                if ri not in changed:
                    sn = dict(out[ri]); sn.pop("_gpu", None); sn.pop("_cbW", None)
                    sn["mesh"] = list(sn["mesh"]); sn["nrm"] = list(sn.get("nrm", []))
                    out[ri] = sn
                    changed[ri] = set()
                P = np.asarray(out[ri]["mesh"][mi], float)
                if P.ndim != 2:
                    continue
                if d["type"] in dfm.NONLINEAR:
                    Q = dfm.nonlinear(d["type"], P, W, prm)
                elif d["type"] == "cluster":
                    Q = dfm.cluster(P, W, np.asarray(d["rest"], float).reshape(4, 4), prm)
                else:
                    dm = self._delta_mush(d, ri, mi)
                    Q = dm.apply(P, prm) if dm is not None else P
                out[ri]["mesh"][mi] = Q.astype(np.float32)
                changed[ri].add(mi)
        for ri, mis in changed.items():
            m_ = self.rigs[ri].rig.meshes
            if not out[ri].get("nrm"):
                continue
            from ..engine.adapter import vertex_normals
            for mi in mis:
                tris = np.ascontiguousarray(np.asarray(m_[mi]["tris"], np.int64).reshape(-1, 3))
                out[ri]["nrm"][mi] = vertex_normals(np.ascontiguousarray(out[ri]["mesh"][mi], np.float64), tris).astype(np.float32)
        return out

    def _delta_mush(self, d, ri, mi):
        from . import deformers as dfm
        key = (d["name"], ri, mi)
        if key not in self._dm_cache:
            # rest pose = the mesh this deformer received at its creation frame (Maya: its input at bind)
            f = int(d.get("restFrame", self.start))
            inst = self.rigs[ri]
            dr = self.deformer_rig()
            need = [ri] + ([self.rigs.index(dr)] if dr is not None else [])
            raw = [None] * len(self.rigs)
            missing = []
            for k in need:
                c = self._rig_cache(self.rigs[k]).get(f)
                if c is None:
                    missing.append(k)
                else:
                    raw[k] = c
            for k, sn in (self._eval_rigs(f, missing, False, True).items() if missing else []):
                raw[k] = sn
            raw = self._apply_deformers(f, raw, stop=d["name"])
            self._dm_cache[key] = dfm.DeltaMush(np.asarray(raw[ri]["mesh"][mi], float), inst.rig.meshes[mi]["tris"])
        return self._dm_cache[key]

    def export_deformers(self):
        """The deformers with their handle / parameter animation for Maya (ritmo_maya.import_animation)."""
        dr = self.deformer_rig()
        out = []
        for d in self.deformers:
            e = {"name": d["name"], "type": d["type"], "targets": d["targets"], "rest": d.get("rest"),
                 "restFrame": d.get("restFrame"), "curves": {}, "static": {}}
            for cid in dr.rig.channels if dr is not None else []:
                node, attr = cid.split(".", 1)
                if node != d["name"]:
                    continue
                c = dr.layer_curves[0].get(cid)
                conv = (lambda v: math.degrees(v)) if attr.startswith("rotate") else (lambda v: v)
                if c is not None and c.keys:
                    e["curves"][attr] = [[k.t, conv(k.v), k.itype, k.otype] for k in c.keys]
                else:
                    e["static"][attr] = conv(dr.channel_value(cid, self.frame))
            out.append(e)
        return out

    def layer_locked(self):
        li = self.active_layer
        return li > 0 and li <= len(self.layers) and bool(self.layers[li - 1].get("lock"))

    def set_key(self, ri, cids, frame=None, tangent=None):
        if self.layer_locked():                # Maya: a locked animation layer does not take keys
            return
        frame = self.frame if frame is None else frame
        inst = self.rigs[ri]
        for cid in cids:
            if not inst.is_keyable(cid):       # Maya: locked / non-keyable attributes take no keys
                continue
            v = self.current_value(ri, cid) if frame == self.frame else inst.channel_value(cid, frame)
            c = inst.curves.get(cid)
            if c is None:
                c = inst.curves[cid] = AnimCurve()
            c.set_key(inst.wt(frame, cid), inst.to_layer_value(cid, frame, v), tangent)
            self.pending.pop((ri, cid), None)
        self.invalidate()
        if CHANGE_HOOKS:
            _notify("keys", ri, tuple(c for c in cids if c in inst.curves))

    def delete_keys(self, ri, cids, frame=None):
        frame = self.frame if frame is None else frame
        inst = self.rigs[ri]
        for cid in cids:
            c = inst.curves.get(cid)
            if c:
                t = inst.wt(frame, cid)
                v = c.evaluate(t)
                c.remove_key(t)
                if not c.keys:
                    del inst.curves[cid]
                    if inst.active == 0:
                        inst.static[cid] = v
        self.invalidate()

    def key_times(self, ri, cids):
        ts = set()
        inst = self.rigs[ri]
        for cid in cids:
            c = inst.curves.get(cid)
            if c:
                ts.update(inst.unwt(k.t, cid) for k in c.keys)
        return sorted(ts)

    def tween(self, ri, cids, amount):
        """Breakdown between previous and next key (0 = prev, 1 = next)."""
        inst = self.rigs[ri]
        for cid in cids:
            c = inst.curves.get(cid)
            if not c or not c.keys:
                continue
            now = inst.wt(self.frame, cid)
            prev = [k for k in c.keys if k.t < now - 1e-6]
            nxt = [k for k in c.keys if k.t > now + 1e-6]
            if not prev or not nxt:
                continue
            a, b = prev[-1].v, nxt[0].v
            c.set_key(now, a + (b - a) * amount)
        self.invalidate()

    def reset_channels(self, ri, cids):
        inst = self.rigs[ri]
        for cid in cids:
            self.set_value(ri, cid, inst.rig.rest_values.get(cid, 0.0))

    # ------------------------------------------------------------- io
    def save(self, path, set_path=True):
        data = {"format": "ritmo-scene", "version": 1, "fps": self.fps, "start": self.start,
                "end": self.end, "frame": self.frame, "rigs": []}
        if self.anim_range:
            data["animRange"] = list(self.anim_range)
        from . import relink
        base = os.path.dirname(os.path.abspath(path))
        if self.maya_reference:
            data["mayaReference"] = dict(self.maya_reference, rel=relink.relative(self.maya_reference.get("scene"), base))
        for r in self.rigs:
            if getattr(r.rig, "is_deformer_rig", False) or getattr(r.rig, "is_constraint_rig", False) \
                    or getattr(r.rig, "is_light_rig", False) or getattr(r.rig, "is_cam_rig", False) or getattr(r.rig, "is_model_rig", False) \
                    or getattr(r.rig, "is_warp_rig", False):
                continue                              # saved with the deformers / constraints / lights / models
            ref = self.maya_reference and r._import_state is not None
            if ref:      # only what changed since the Maya shot was read: the file stays small
                orig_c, orig_s = r._import_state
                curves = {k: c.to_dict() for k, c in r.layer_curves[0].items() if orig_c.get(k) != (id(c), c.rev)}
                removed = [k for k in orig_c if k not in r.layer_curves[0]]
                static = {k: v for k, v in r.static.items() if orig_s.get(k) != v}
            else:
                curves = {k: c.to_dict() for k, c in r.layer_curves[0].items()}
                removed, static = [], r.static
            data["rigs"].append({"path": r.path, "namespace": r.namespace, "source": r.source, "loaded": r.loaded,
                                 "rel": relink.relative(r.path, base),
                                 "sourceRel": relink.relative(r.source, base) if r.source else None,
                                 "animDiff": bool(ref), "removedCurves": removed,
                                 "curves": curves,
                                 "layerCurves": [{k: c.to_dict() for k, c in lc.items()} for lc in r.layer_curves[1:]],
                                 "static": static, "rotateOrders": r.rotate_orders,
                                 "sculpt": __import__("ritmo.core.sculpt", fromlist=["x"]).serialize(r.sculpt),
                                 "skinWeights": r.serialize_skin() if r.skin_edits else {},
                                 "meshVisibility": r.mesh_vis, "driven": r.driven, "look": r.look,
                                 "rootParent": getattr(r, "root_parent", None),
                                 "visible": bool(getattr(r, "_visible", True)),
                                 "hiddenNodes": sorted(getattr(r, "hidden_nodes", ()) or ()),
                                 "attrEdits": r.attr_edits, "muted": r.muted, "refLocked": r.ref_locked})
        data["rigs"] += [rd for rd in getattr(self, "_missing_rigs", [])]    # not found when opened: kept
        data["layers"] = self.layers
        data["sets"] = [dict(st, rel=relink.relative(st.get("path"), base),
                             sourceRel=relink.relative(st.get("source"), base) if st.get("source") else None)
                        for st in self.sets]
        data["selectionSets"] = self.selection_sets
        data["bookmarks"] = self.bookmarks
        data["displayLayers"] = self.display_layers
        data["shotLayers"] = self.shot_layers
        data["deformers"] = self.deformers
        data["constraints"] = self.constraints
        data["lights"] = self.lights
        data["cams"] = self.cams
        cm_ = self.cam_rig()
        if cm_ is not None:
            data["camAnim"] = {"curves": {k: c.to_dict() for k, c in cm_.layer_curves[0].items()},
                               "layerCurves": [{k: c.to_dict() for k, c in lc.items()} for lc in cm_.layer_curves[1:]],
                               "static": cm_.static, "attrEdits": cm_.attr_edits, "muted": cm_.muted}
        if self.timewarps or self.maya_reference:
            from . import timewarp
            data["timewarps"] = timewarp.save(self)
        if self.prism_states is not None or self.prism_imports:
            data["prism"] = {"states": self.prism_states, "imports": self.prism_imports,
                             "importPaths": self.prism_import_paths}
        data["models"] = self.models
        if self.materials or self.mat_assign or self.shade_nodes:
            data["materials"] = {"shaders": self.materials, "assign": self.mat_assign, "nodes": self.shade_nodes}
        if self.shade_base:
            data["shading"] = self.shade_base              # read from Maya; kept so the Hypershade works anywhere
        mr = self.model_rig()
        if mr is not None:
            data["modelAnim"] = {"curves": {k: c.to_dict() for k, c in mr.layer_curves[0].items()},
                                 "layerCurves": [{k: c.to_dict() for k, c in lc.items()} for lc in mr.layer_curves[1:]],
                                 "static": mr.static}
        lr = self.light_rig()
        if lr is not None:
            data["lightAnim"] = {"curves": {k: c.to_dict() for k, c in lr.layer_curves[0].items()},
                                 "layerCurves": [{k: c.to_dict() for k, c in lc.items()} for lc in lr.layer_curves[1:]],
                                 "static": lr.static}
        if self.crowd:
            data["crowd"] = self.crowd
        if self.image_planes:
            data["imagePlanes"] = self.image_planes
        cr = self.constraint_rig()
        if cr is not None:
            data["constraintAnim"] = {"curves": {k: c.to_dict() for k, c in cr.layer_curves[0].items()},
                                      "layerCurves": [{k: c.to_dict() for k, c in lc.items()} for lc in cr.layer_curves[1:]],
                                      "static": cr.static}
        dr = self.deformer_rig()
        if dr is not None:
            data["deformerAnim"] = {"curves": {k: c.to_dict() for k, c in dr.layer_curves[0].items()},
                                    "layerCurves": [{k: c.to_dict() for k, c in lc.items()} for lc in dr.layer_curves[1:]],
                                    "static": dr.static}
        data["cameraOverrides"] = self.camera_overrides
        data["grease"] = self.grease
        data["renderResolution"] = self.render_resolution
        data["cameras"] = self.cameras
        data["audio"] = {k: v for k, v in self.audio.items() if not k.startswith("_")} if self.audio else None
        tmp = path + ".tmp"
        import gzip
        from . import fileformat
        fileformat.stamp(data)
        with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=5) as f:    # compact + compressed
            json.dump(data, f, separators=(",", ":"))
        os.replace(tmp, path)          # atomic: a crash never leaves a half-written scene
        if set_path:
            self.path = path

    def _resolve_maya_reference(self):
        """Animation file of the referenced Maya shot; exported again with Maya when the cache is gone."""
        from . import relink
        ref = self.maya_reference
        anim = ref.get("anim")
        base = getattr(self, "_load_base", None)
        scene_path = relink.find(ref.get("scene"), [base], ref.get("rel"))
        if scene_path:
            ref["scene"] = scene_path
        if anim and os.path.exists(anim):
            return anim
        if scene_path:
            from .. import mayashot
            if not mayashot.find_mayapy():
                raise IOError("This scene reads the Maya shot %s, and Maya is not installed on this computer "
                              "(toolanim needs mayapy to read it the first time)." % os.path.basename(scene_path))
            res = mayashot.export_shot(scene_path)
            self._ref_shot = res                      # its sets replace the ones cached on the other computer
            ref["anim"] = res["anim"]
            ref["dir"] = os.path.dirname(res["anim"])
            self.load_problems += res.get("problems") or []
            return res["anim"]
        raise IOError("The Maya scene this file references was not found: %s" % ref.get("scene"))

    def _rig_file(self, rd, base):
        """The rig of a saved entry on this computer: where it was, moved, or exported again from its Maya file."""
        from . import relink
        p = relink.find(rd["path"], [base], rd.get("rel"))
        if p:
            return p
        src = relink.find(rd.get("source"), [base], rd.get("sourceRel"))
        if src:
            from .. import mayashot
            if not mayashot.find_mayapy():
                raise IOError("%s: its rig cache is not on this computer and Maya is not installed to read %s"
                              % (rd["namespace"], os.path.basename(src)))
            p, _cached = mayashot.export_rig_cached(src)       # cache gone: read the referenced Maya rig again
            rd["source"] = src
            return p
        raise IOError("%s: rig not found (%s)" % (rd["namespace"], rd.get("source") or rd["path"]))

    def _add_referenced_rig(self, rd, base):
        inst = self.add_rig(self._rig_file(rd, base), rd["namespace"])
        inst.source = rd.get("source")
        return inst

    def _load_attr_edits(self, ri, rd, reload=True):
        inst = self.rigs[ri]
        inst.attr_edits = {k: (copy.deepcopy(v) if isinstance(v, dict) else list(v))
                           for k, v in (rd.get("attrEdits") or {}).items() if v}
        inst.muted = {k: float(v) for k, v in (rd.get("muted") or {}).items()}
        inst.ref_locked = bool(rd.get("refLocked", False))
        if reload and inst.engine_edits():
            inst = self.reload_rig(ri, edits=inst.engine_edits())
        return inst

    def _load_rig_extras(self, inst, rd):
        if rd.get("skinWeights"):
            inst.load_skin(rd["skinWeights"])
        inst.root_parent = rd.get("rootParent")
        inst.hidden_nodes = set(rd.get("hiddenNodes") or ())
        if rd.get("visible") is False:
            inst.visible = False
        if rd.get("sculpt"):
            from .sculpt import deserialize
            inst.sculpt = deserialize(rd["sculpt"], lambda mi, _i=inst: _i.rig.meshes[mi]["n"])
        if rd.get("meshVisibility"):
            inst.mesh_vis = rd["meshVisibility"]
        if rd.get("driven"):
            inst.driven = rd["driven"]
        if rd.get("look"):
            inst.look = rd["look"]
            inst.apply_look()
        for node, ro in rd.get("rotateOrders", {}).items():
            inst.rotate_orders[node] = int(ro)
            if hasattr(inst.rig, "set_rotate_order"):
                inst.rig.set_rotate_order(node, int(ro))
        if rd.get("loaded") is False:
            inst.loaded = True
            self._unload_after_load = getattr(self, "_unload_after_load", []) + [inst]

    def load(self, path):
        with open(path, "rb") as f:
            magic = f.read(2)
        if magic == b"\x1f\x8b":
            import gzip
            with gzip.open(path, "rt", encoding="utf-8") as f:
                data = json.load(f)
        else:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        from . import relink, fileformat
        self.load_problems = fileformat.migrate(data)  # older files brought up to date; a newer one is told
        # load_problems: also what could not be found on this computer (shown to the user)
        self._missing_rigs = []
        self._ref_shot = None
        self._load_base = os.path.dirname(os.path.abspath(path))
        self.maya_reference = data.get("mayaReference")
        ref_anim = self._resolve_maya_reference() if self.maya_reference else None
        self.rigs = []
        self.layers[:] = data.get("layers", [])
        self.selection_sets = data.get("selectionSets", [])
        self.bookmarks = data.get("bookmarks", [])
        self.display_layers = data.get("displayLayers", [])
        self.shot_layers = data.get("shotLayers") or {}
        if not self.shot_layers:                      # older scenes: the layers were kept on the sets
            for st in self.sets:
                for k, v in (st.get("layers") or {}).items():
                    self.shot_layers.setdefault(k, v)
        for st in self.sets:
            if st.get("layers"):
                st["layers"] = self.shot_layers       # one dict: toggling a layer affects sets and rigs
        self.deformers = data.get("deformers", [])
        self.constraints = data.get("constraints", [])
        self.lights = data.get("lights", [])
        self.cams = data.get("cams", [])
        pr = data.get("prism") or {}
        self.prism_states = pr.get("states")
        self.prism_imports = pr.get("imports") or []
        self.prism_import_paths = pr.get("importPaths")
        self.models = data.get("models", [])
        md_ = data.get("materials") or {}
        self.materials = list(md_.get("shaders") or [])
        self.mat_assign = list(md_.get("assign") or [])
        self.shade_nodes = dict(md_.get("nodes") or {})
        self.shade_base = dict(data.get("shading") or {})
        self._shade_index = None
        self.mat_rev = getattr(self, "mat_rev", 0) + 1
        self.crowd = data.get("crowd") or {}
        self.image_planes = data.get("imagePlanes") or []
        self._cdeps_key = None
        self._dm_cache = {}
        self.camera_overrides = data.get("cameraOverrides", {})
        self.grease = data.get("grease")
        self.render_resolution = data.get("renderResolution", [1920, 1080, 16 / 9.0, 1.0])
        self.cameras = data.get("cameras", [])
        self.audio = data.get("audio")
        base0 = os.path.dirname(os.path.abspath(path))
        shot_cams = (self._ref_shot or {}).get("cameras")
        for cam in self.cameras:                      # cameras read from a Maya shot live in this computer's cache
            p_ = relink.find(cam.get("path"), [base0])
            if not p_ and shot_cams and str(cam.get("path", "")).endswith(".rcam.json"):
                p_ = shot_cams
            if p_:
                cam["path"] = p_
            else:
                self.load_problems.append("camera %s: not found on this computer (%s)" % (cam.get("name"), cam.get("path")))
        if self.audio and self.audio.get("path"):
            p_ = relink.find(self.audio["path"], [base0])
            if p_:
                self.audio["path"] = p_
            else:
                self.load_problems.append("audio: not found on this computer (%s)" % self.audio["path"])
        for ip in self.image_planes:
            for k in ("path", "file"):
                if ip.get(k) and not os.path.exists(ip[k]) and not any(c in str(ip[k]) for c in "#%@<"):
                    p_ = relink.find(ip[k], [base0])
                    if p_:
                        ip[k] = p_
                    else:
                        self.load_problems.append("image plane: not found on this computer (%s)" % ip[k])
        if not any(True for _ in data.get("shading") or ()):     # saved before networks were kept: the shot's cache
            p_ = (self._ref_shot or {}).get("shading")
            if not p_ and (self.maya_reference or {}).get("anim"):
                p_ = os.path.join(os.path.dirname(self.maya_reference["anim"]), "shading.json")
            if p_ and os.path.exists(p_):
                from . import shadenet
                with open(p_, encoding="utf-8") as fh:
                    shadenet.merge_base(self, json.load(fh))
        self.sets = []
        base_ = os.path.dirname(os.path.abspath(path))
        shot_sets = (self._ref_shot or {}).get("sets") or []
        for st in data.get("sets", []):
            st = dict(st)
            rel, srel = st.pop("rel", None), st.pop("sourceRel", None)
            sp = relink.find(st.get("path", ""), [base_], rel)
            if not sp:                                 # a set read from the Maya shot on another computer
                hit = [x for x in shot_sets if st.get("source") and os.path.normcase(x.get("path", "")) ==
                       os.path.normcase(st["source"]) or x.get("namespace") == st.get("name")]
                if hit:
                    sp = hit[0]["abc"]
            if not sp and st.get("source") and (str(st["source"]).lower().endswith(
                    (".abc", ".fbx", ".usd", ".usda", ".usdc", ".usdz"))):
                sp = relink.find(st["source"], [base_], srel)
            if sp:
                st["path"] = sp
            else:
                self.load_problems.append("%s: not found on this computer (%s)" % (
                    st.get("name", "set"), st.get("source") or st.get("path")))
            if st.get("source"):
                st["source"] = relink.find(st["source"], [base_], srel) or st["source"]
            self.sets.append(st)
        self.active_layer = 0
        base = os.path.dirname(os.path.abspath(path))
        ref_ri = {}
        if ref_anim:
            # referenced shot: read the rigs (from the Maya files if the cache is gone) and Maya's animation first,
            # then the edits saved in this scene on top
            for k, rd in enumerate(data["rigs"]):
                try:
                    self._add_referenced_rig(rd, base)
                    ref_ri[k] = len(self.rigs) - 1
                except Exception as e:                # one missing rig never stops the scene from opening
                    self.load_problems.append(str(e))
                    self._missing_rigs.append(rd)
            self.import_animation(ref_anim, reference=True)
        for k, rd in enumerate(data["rigs"]):
            if ref_anim:
                if k not in ref_ri:
                    continue
                inst = self._load_attr_edits(ref_ri[k], rd)
                for cid, cd in rd.get("curves", {}).items():
                    if cid in inst.rig.channels:
                        inst.layer_curves[0][cid] = AnimCurve.from_dict(cd)
                for cid in rd.get("removedCurves", []):
                    inst.layer_curves[0].pop(cid, None)
                inst.static.update({k2: v for k2, v in rd.get("static", {}).items() if k2 in inst.rig.channels})
                for lc in rd.get("layerCurves", []):
                    inst.layer_curves.append({c: AnimCurve.from_dict(d) for c, d in lc.items()})
                while len(inst.layer_curves) < len(self.layers) + 1:
                    inst.layer_curves.append({})
                inst.active = 0
                self._load_rig_extras(inst, rd)
                continue
            try:
                p = self._rig_file(rd, base)
            except Exception as e:                    # one missing rig never stops the scene from opening
                self.load_problems.append(str(e))
                self._missing_rigs.append(rd)
                continue
            inst = self.add_rig(p, rd["namespace"], edits=_engine_part(rd.get("attrEdits")))
            inst.source = rd.get("source")
            self._load_attr_edits(len(self.rigs) - 1, rd, reload=False)
            if rd.get("loaded") is False:
                self._unload_after_load = getattr(self, "_unload_after_load", []) + [inst]
            if rd.get("sculpt"):
                from .sculpt import deserialize
                inst.sculpt = deserialize(rd["sculpt"], lambda mi, _i=inst: _i.rig.meshes[mi]["n"])
            if rd.get("skinWeights"):
                inst.load_skin(rd["skinWeights"])
            inst.hidden_nodes = set(rd.get("hiddenNodes") or ())
            if rd.get("visible") is False:
                inst.visible = False
            if rd.get("meshVisibility"):
                inst.mesh_vis = rd["meshVisibility"]
            inst.root_parent = rd.get("rootParent")
            if rd.get("driven"):
                inst.driven = rd["driven"]
            if rd.get("look"):
                inst.look = rd["look"]
                inst.apply_look()
            inst.layer_curves = [{k: AnimCurve.from_dict(c) for k, c in rd["curves"].items()}] + \
                [{k: AnimCurve.from_dict(c) for k, c in lc.items()} for lc in rd.get("layerCurves", [])]
            while len(inst.layer_curves) < len(self.layers) + 1:
                inst.layer_curves.append({})
            inst.active = 0
            for node, ro in rd.get("rotateOrders", {}).items():
                inst.rotate_orders[node] = int(ro)
                if hasattr(inst.rig, "set_rotate_order"):
                    inst.rig.set_rotate_order(node, int(ro))
            inst.static.update(rd.get("static", {}))
        self.fps = data.get("fps", 24); ref_range = (self.start, self.end, self.anim_range) if self.maya_reference else None
        self.start = data.get("start", 1); self.end = data.get("end", 120)
        ar = data.get("animRange")
        if ar is None and ref_range is not None:
            ar = ref_range[2]
            if self.end - self.start <= 1 < ref_range[1] - ref_range[0]:      # range lost by an older version
                self.start, self.end = ref_range[:2]
        self.anim_range = (min(int(ar[0]), self.start), max(int(ar[1]), self.end)) if ar else None
        self.frame = data.get("frame", self.start)
        self.path = path
        self.undo_stack.clear(); self.redo_stack.clear()
        self.invalidate()
        if self.models or self.sets:
            mr_ = self.rebuild_model_rig()
            ma = data.get("modelAnim") or {}
            mr_.layer_curves = [{k: AnimCurve.from_dict(c) for k, c in ma.get("curves", {}).items()}] + \
                [{k: AnimCurve.from_dict(c) for k, c in lc.items()} for lc in ma.get("layerCurves", [])]
            while len(mr_.layer_curves) < len(self.layers) + 1:
                mr_.layer_curves.append({})
            mr_.static.update({k: v for k, v in ma.get("static", {}).items() if k in mr_.rig.channels})
            self.invalidate()
        if self.cams:
            cm_ = self.rebuild_cam_rig()
            ca_ = data.get("camAnim") or {}
            cm_.layer_curves = [{k: AnimCurve.from_dict(c) for k, c in ca_.get("curves", {}).items()}] + \
                [{k: AnimCurve.from_dict(c) for k, c in lc.items()} for lc in ca_.get("layerCurves", [])]
            while len(cm_.layer_curves) < len(self.layers) + 1:
                cm_.layer_curves.append({})
            cm_.static.update({k: v for k, v in ca_.get("static", {}).items() if k in cm_.rig.channels})
            cm_.attr_edits = ca_.get("attrEdits") or {}; cm_.muted = ca_.get("muted") or {}
            self.invalidate()
        if self.lights:
            lr_ = self.rebuild_light_rig()
            la = data.get("lightAnim") or {}
            lr_.layer_curves = [{k: AnimCurve.from_dict(c) for k, c in la.get("curves", {}).items()}] + \
                [{k: AnimCurve.from_dict(c) for k, c in lc.items()} for lc in la.get("layerCurves", [])]
            while len(lr_.layer_curves) < len(self.layers) + 1:
                lr_.layer_curves.append({})
            lr_.static.update({k: v for k, v in la.get("static", {}).items() if k in lr_.rig.channels})
            self.invalidate()
        if self.constraints:
            cr_ = self.rebuild_constraint_rig()
            ca = data.get("constraintAnim") or {}
            cr_.layer_curves = [{k: AnimCurve.from_dict(c) for k, c in ca.get("curves", {}).items()}] + \
                [{k: AnimCurve.from_dict(c) for k, c in lc.items()} for lc in ca.get("layerCurves", [])]
            while len(cr_.layer_curves) < len(self.layers) + 1:
                cr_.layer_curves.append({})
            cr_.static.update({k: v for k, v in ca.get("static", {}).items() if k in cr_.rig.channels})
            self.invalidate()
        if "timewarps" in data:
            from . import timewarp
            timewarp.load(self, data["timewarps"])
        if self.deformers:
            dr = self.rebuild_deformer_rig()
            da = data.get("deformerAnim") or {}
            dr.layer_curves = [{k: AnimCurve.from_dict(c) for k, c in da.get("curves", {}).items()}] + \
                [{k: AnimCurve.from_dict(c) for k, c in lc.items()} for lc in da.get("layerCurves", [])]
            while len(dr.layer_curves) < len(self.layers) + 1:
                dr.layer_curves.append({})
            dr.static.update({k: v for k, v in da.get("static", {}).items() if k in dr.rig.channels})
            self.invalidate()
        for inst in getattr(self, "_unload_after_load", []):       # references saved as unloaded
            if inst in self.rigs:
                self.set_rig_loaded(self.rigs.index(inst), False)
        self._unload_after_load = []

    def export_sculpt(self, start=None, end=None):
        """The sculpt layer baked for Maya: per mesh, the world offset of every sculpted vertex at every frame of
        the range (the layer's deltas follow the deformed surface, so each frame has its own offsets).
        [{"namespace", "mesh", "nv", "frames": [[frame, [vertex...], [dx, dy, dz, ...]]]}]"""
        from .sculpt import interp, to_world
        lo = int(self.start if start is None else start)
        hi = int(self.end if end is None else end)
        out = []
        for inst in self.rigs:
            if not inst.sculpt or not inst.sculpt_on or inst.sculpt_weight == 0.0:
                continue
            meshes = {mi: {"namespace": inst.namespace, "mesh": inst.rig.meshes[mi].get("name"),
                           "nv": int(inst.rig.meshes[mi].get("n") or 0), "frames": []}
                      for mi, keys in inst.sculpt.items() if keys and mi < len(inst.rig.meshes)}
            if not meshes:
                continue
            for f in range(lo, hi + 1):
                inst.apply(f, None, True)
                snap = inst.rig.snapshot()
                for mi, e in meshes.items():
                    d = interp(inst.sculpt[mi], inst.wt(f))
                    if d is None or mi >= len(snap["mesh"]):
                        continue
                    P = np.asarray(snap["mesh"][mi], float)
                    if P.ndim != 2 or len(P) != len(d):
                        continue
                    W = to_world(inst.topo(mi), P, d) * inst.sculpt_weight
                    nz = np.nonzero(np.abs(W).sum(1) > 1e-7)[0]
                    if len(nz):
                        e["frames"].append([f, nz.tolist(), W[nz].round(6).ravel().tolist()])
            out += [e for e in meshes.values() if e["frames"]]
        if out:
            self.invalidate()                     # the rigs were evaluated at other frames
        return out

    def export_animation(self, path):
        """Write .ranim.json that ritmo_maya.import_animation() applies in Maya."""
        data = {"format": "ritmo-anim", "version": 1, "fps": self.fps, "start": self.start, "end": self.end, "rigs": []}
        if self.anim_range:
            data["animStart"], data["animEnd"] = self.anim_range
        if self.deformers:
            data["deformers"] = self.export_deformers()
        sculpt = self.export_sculpt()
        if sculpt:
            data["sculpt"] = sculpt
        data["displayLayers"] = self.export_display_layers()
        lo, hi = self.start, self.end
        if self.anim_range:                        # layers are baked over the whole animation range, not only playback
            lo, hi = min(lo, int(self.anim_range[0])), max(hi, int(self.anim_range[1]))
        from . import timewarp
        data["timewarps"] = timewarp.export(self)
        if self.constraints:
            data["constraints"] = self.export_constraints()
        if self.crowd and self.crowd.get("agents"):
            data["crowd"] = self.export_crowd()
        if self.lights:
            data["lights"] = self.export_lights()
        if self.cams:
            data["cameras"] = self.export_cameras()
        ce_ = self.export_camera_edits()
        if ce_:
            data["cameraEdits"] = ce_
        if self.models:
            data["models"] = self.export_models()
        groups = []
        for si, st in enumerate(self.sets):
            g = self.set_group_export(si)
            if g:                                  # a set moved / keyed in toolanim: a group over it in Maya
                groups.append(dict(g, set=st.get("name"), path=st.get("source") or st.get("path")))
        if groups:
            data["setGroups"] = groups
        if self.materials or self.mat_assign or self.shade_nodes:
            from . import materials as _mt
            data["materials"] = _mt.export(self)
        if self.grease:
            from ..ui import grease as _gp           # pure data helpers (no widgets are made)
            gd = _gp.export_data(self)
            if gd:
                data["grease"] = gd
        for r in self.rigs:
            if getattr(r.rig, "is_deformer_rig", False) or getattr(r.rig, "is_constraint_rig", False) \
                    or getattr(r.rig, "is_light_rig", False) or getattr(r.rig, "is_cam_rig", False) or getattr(r.rig, "is_model_rig", False) \
                    or getattr(r.rig, "is_warp_rig", False):
                continue
            chans = {cid: {"type": ch.kind} for cid, ch in r.rig.channels.items()}
            curves = {k: c.to_dict() for k, c in r.layer_curves[0].items() if c.keys}
            layered = set()
            for li in range(1, len(r.layer_curves)):
                if r._layer_on(li):
                    layered |= {cid for cid, c in r.layer_curves[li].items() if c.keys}
            for cid in layered:
                # additive layers are baked per frame so Maya gets the exact result
                # (in curve time: a time warp goes to Maya as a warp)
                ws = [r.wt(f, cid) for f in range(lo, hi + 1)] if r.warp is not None else (lo, hi)
                ks = [[f, r.channel_value(cid, f, raw=True), "linear", "linear", 0.0, 0.0]
                      for f in range(int(math.floor(min(ws))), int(math.ceil(max(ws))) + 1)]
                for i, k in enumerate(ks):         # the slopes Maya writes as given: straight between frames
                    if i > 0:
                        k[4] = k[1] - ks[i - 1][1]
                    if i + 1 < len(ks):
                        k[5] = ks[i + 1][1] - k[1]
                curves[cid] = {"keys": ks}
            # statics that differ from rest become single keys so Maya gets the pose
            for cid, v in r.static.items():
                if cid not in curves and abs(v - r.rig.rest_values.get(cid, 0.0)) > 1e-9:
                    curves[cid] = {"keys": [[self.start, v, "auto", "auto", 0.0, 0.0]]}
            if r.attr_edits or r.muted or r.ref_locked:
                extra_ = {"attrEdits": r.attr_edits, "muted": sorted(r.muted), "refLocked": r.ref_locked}
            else:
                extra_ = {}
            data["rigs"].append({**extra_, "namespace": r.namespace, "rigName": r.rig.name, "curves": curves, "channels": chans,
                                 "rotateOrders": r.rotate_orders})
        with open(path, "w") as f:
            json.dump(data, f, indent=1)
