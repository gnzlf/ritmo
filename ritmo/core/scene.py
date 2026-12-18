"""Scene: rig instances, animation, frame cache, undo, save/load."""
import copy
import json
import math
import re
import os
import time

import numpy as np

from .graph import Rig
from .animation import AnimCurve


def _engine_part(edits):
    """The reference edits that change the rig itself (it compiles with them)."""
    return {k: sorted(v) for k, v in (edits or {}).items() if k in ("unlock", "keyable", "break") and v} or None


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
            d = interp(keys, frame)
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
        return (r, n, id(self.static), len(self.static), math.fsum(self.static.values()), self.stepped, self.active,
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
        return {k: sorted(self.attr_edits[k]) for k in ("unlock", "keyable", "break") if self.attr_edits.get(k)}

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

    def base_value(self, cid, frame):
        m = self.muted
        if m and cid in m:
            return m[cid]
        c = self.layer_curves[0].get(cid)
        if c is not None and c.keys:
            return self._ev(c, frame)
        return self.static.get(cid, 0.0)

    def layer_offset(self, cid, frame, skip=-1):
        off = 0.0
        for li in range(1, len(self.layer_curves)):
            if li == skip:
                continue
            c = self.layer_curves[li].get(cid)
            if c is not None and c.keys:
                w = self._layer_on(li)
                if w:
                    off += w * self._ev(c, frame)
        return off

    def channel_value(self, cid, frame):
        return self.base_value(cid, frame) + self.layer_offset(cid, frame)

    def to_layer_value(self, cid, frame, value, li=None):
        """Absolute channel value -> key value on layer li (offset for additive layers)."""
        li = self.active if li is None else li
        if li == 0:
            return value - self.layer_offset(cid, frame)
        w = self._layer_on(li) or 1.0
        return (value - self.base_value(cid, frame) - self.layer_offset(cid, frame, skip=li)) / w

    def all_values(self, frame):
        vals = dict(self.static)
        ev = self._ev
        for cid, c in self.layer_curves[0].items():
            if c.keys:
                vals[cid] = ev(c, frame)
        for li in range(1, len(self.layer_curves)):
            w = self._layer_on(li)
            if not w:
                continue
            for cid, c in self.layer_curves[li].items():
                if c.keys:
                    vals[cid] = vals.get(cid, 0.0) + w * ev(c, frame)
        if self.muted:
            vals.update(self.muted)
        return vals

    def apply(self, frame, pending=None, settle=True):
        rig = self.rig
        if self.engine:
            # the animation's values at this frame are kept (slot, value arrays) until the rig's animation
            # changes (Scene.invalidate drops them): a drag re-applies thousands of channels per step otherwise
            memo = getattr(self, "_vals_memo", None)
            sig = self._anim_sig()
            if memo is None or memo[0] != frame or memo[3] != sig:
                vals = self.all_values(frame)
                ch = rig.channels
                pairs = [(ch[c].slot, v) for c, v in vals.items() if c in ch]
                memo = self._vals_memo = (frame, np.fromiter((p_[0] for p_ in pairs), np.int64, len(pairs)),
                                          np.fromiter((p_[1] for p_ in pairs), np.float64, len(pairs)), sig,
                                          {c: i for i, c in enumerate(c for c in vals if c in ch)})
            rig.prog.V[memo[1]] = memo[2]
            if pending:
                rig.apply_values(pending)
            if self.driven:
                self._apply_driven(frame)
            if self.root_parent:
                self._apply_root_parent(frame)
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
        self.frame = 1
        self.pending = {}          # (rig index, cid) -> value (unkeyed edits at current frame)
        self.cache = {}            # frame -> [snapshot per rig]
        self.undo_stack = []
        self.redo_stack = []
        self.path = None
        self.listeners = []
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
        self.lights = []               # lights made in toolanim (ritmo.core.lights)
        self.prism_states = None       # Prism State Manager states (saved with the scene, like in Maya)
        self.prism_imports = []
        self.prism_import_paths = None
        # polygon models made in toolanim (ritmo.core.polymesh): {"name", "mesh": {points, faces}, "t", "r", "s",
        # "color", "smooth"}; their transforms are nodes of the "models" helper rig (keyable)
        self.models = []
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
        return st

    def import_animation(self, path, ri=None, reference=False):
        """Apply a .ranim.json (toolanim or Maya shot export) to the rig instances it names.
        Curves replace the base layer; statics set un-keyed channels. Returns (rigs touched, channels, missing)."""
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        touched = 0; nch = 0; missing = []
        seen = []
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
        if "fps" in data:
            self.fps = float(data["fps"])
        for inst in seen:      # the animation as Maya has it: saving keeps only what changes in toolanim
            inst._import_state = ({cid: (id(c), c.rev) for cid, c in inst.layer_curves[0].items()}, dict(inst.static))
        self.pending.clear()
        self.invalidate()
        return touched, nch, missing

    # ------------------------------------------------------------- references (Reference Editor)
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
                    pass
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
            if not hasattr(self, "_pool"):
                self._pool = ThreadPoolExecutor(max_workers=8)
            return dict(zip(ris, self._pool.map(one, ris)))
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
                            pass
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
        if not self.models:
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
            nodes.append({"name": m["name"], "type": "transform", "parent": "toolanim_models",
                          "values": _xform_values(m["t"], m["r"], m["s"]), "attrs": attrs, "isControl": True,
                          "shapes": []})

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
        used = {m["name"] for m in self.models}
        base = name or "p%s" % kind.capitalize()
        k = 1
        while "%s%d" % (base, k) in used:
            k += 1
        m = {"name": "%s%d" % (base, k), "kind": kind, "mesh": mesh.to_dict(), "t": list(t or [0.0, 0.0, 0.0]),
             "r": [0.0, 0.0, 0.0], "s": [1.0, 1.0, 1.0], "color": [0.62, 0.62, 0.62], "smooth": 0, "rev": 0,
             "params": params}                # Maya construction history: polyCube1 width / subdivisions...
        self.checkpoint()
        self.models.append(m)
        self.rebuild_model_rig()
        return m["name"]

    def model(self, name):
        return next((m for m in self.models if m["name"] == name), None)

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
        m["mesh"] = mesh.to_dict()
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
            if m.get("nurbs"):                   # Maya: nurbsCurve / nurbsSurface (cmds.curve / cmds.surface)
                from . import nurbsgeo as ng
                e["nurbs"] = ng.maya_data(m["nurbs"], m["mesh"]["points"])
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
        order = list(range(self.frame, self.end + 1)) + list(range(self.start, self.frame))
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
        return (h, tuple(len(lc) for lc in inst.layer_curves), hash(tuple(inst.static.values())),
                hash(tuple(sorted(getattr(inst, "rotate_orders", {}).items()))), id(sc), len(sc),
                getattr(inst, "sculpt_on", True), getattr(inst, "sculpt_weight", 1.0), id(getattr(inst, "mesh_vis", None)), id(getattr(inst, "driven", None)))

    def cache_ratio(self):
        n = self.end - self.start + 1
        return sum(1 for f in range(self.start, self.end + 1) if f in self.cache) / max(1, n)

    def invalidate(self, frames=None, rigs=None):
        """Drop cached frames. rigs: indices of the rigs that changed; by default the rigs whose animation
        changed are detected, and when none is (an edit the signature does not see) every rig is dropped."""
        layers_fp = repr(self.layers)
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
        st = ([{k: c.copy() for k, c in lc.items()} for lc in r.layer_curves], dict(r.static), fp)
        r._undo_copy = (fp, st)
        return st

    def _state(self):
        return {"rigs": [self._rig_state(r) for r in self.rigs],
                "sculpt": [{mi: {f: d.copy() for f, d in keys.items()} for mi, keys in r.sculpt.items()} for r in self.rigs],
                "skin": [{k: {v: dict(row) for v, row in d.items()} for k, d in r.skin_edits.items()} for r in self.rigs],
                "layers": copy.deepcopy(self.layers), "active": self.active_layer,
                "grease": copy.deepcopy(self.grease), "displayLayers": copy.deepcopy(self.display_layers),
                "shotLayers": copy.deepcopy(self.shot_layers),
                "deformers": copy.deepcopy(self.deformers),
                "constraints": copy.deepcopy(self.constraints),
                "lights": copy.deepcopy(self.lights),
                "models": copy.deepcopy(self.models),
                "imagePlanes": copy.deepcopy(self.image_planes),
                # clips never change once made: shared; agents / sources copied
                "crowd": ({"sources": copy.deepcopy(self.crowd.get("sources", [])), "clips": list(self.crowd.get("clips", [])),
                           "agents": copy.deepcopy(self.crowd.get("agents", [])), "seed": self.crowd.get("seed", 1),
                           "visible": self.crowd.get("visible", True),
                           "graph": copy.deepcopy(self.crowd.get("graph"))} if self.crowd else {}),
                "sets": copy.deepcopy(self.sets),
                "attrEdits": [(copy.deepcopy(r.attr_edits), dict(r.muted), r.ref_locked) for r in self.rigs]}

    def checkpoint(self):
        state = self._state()
        self.undo_stack.append(state)
        if len(self.undo_stack) > 200:
            self.undo_stack.pop(0)
        self.redo_stack.clear()

    def _restore(self, state):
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
            self.sets[:] = state["sets"]
        if getattr(self, "_restore_deformer_rig", False):
            self._restore_deformer_rig = False
            self.rebuild_deformer_rig()
        if getattr(self, "_restore_constraint_rig", False):
            self._restore_constraint_rig = False
            self.rebuild_constraint_rig()
        if getattr(self, "_restore_light_rig", False):
            self._restore_light_rig = False
            self.rebuild_light_rig()
        if getattr(self, "_restore_model_rig", False):
            self._restore_model_rig = False
            self.rebuild_model_rig()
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
            eng = {k: sorted(edits[k]) for k in ("unlock", "keyable", "break") if edits.get(k)}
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
        self.redo_stack.append(self._state())
        self._restore(self.undo_stack.pop())
        return True

    def redo(self):
        if not self.redo_stack:
            return False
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
                vals = {t: r.base_value(cid, t) + w * c.evaluate(t) for t in times}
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
        inst = self.rigs[ri]
        if inst.is_locked(cid):                # Maya: a locked attribute (or a locked reference) keeps its value
            return
        if cid in inst.muted:
            inst.muted[cid] = value
            self.invalidate()
            return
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
                c.set_key(self.frame, inst.to_layer_value(cid, self.frame, value))
                self.pending.pop((ri, cid), None)
                self.invalidate()
            else:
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
            inst.curves[cid].set_key(self.frame, inst.to_layer_value(cid, self.frame, value))
            self.pending.pop((ri, cid), None)
            self.invalidate()
        else:
            # additive layer without keys on this channel: the edit stays pending until keyed
            self.pending[(ri, cid)] = value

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
            c.set_key(frame, inst.to_layer_value(cid, frame, v), tangent)
            self.pending.pop((ri, cid), None)
        self.invalidate()

    def delete_keys(self, ri, cids, frame=None):
        frame = self.frame if frame is None else frame
        inst = self.rigs[ri]
        for cid in cids:
            c = inst.curves.get(cid)
            if c:
                v = c.evaluate(frame)
                c.remove_key(frame)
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
                ts.update(k.t for k in c.keys)
        return sorted(ts)

    def tween(self, ri, cids, amount):
        """Breakdown between previous and next key (0 = prev, 1 = next)."""
        inst = self.rigs[ri]
        for cid in cids:
            c = inst.curves.get(cid)
            if not c or not c.keys:
                continue
            prev = [k for k in c.keys if k.t < self.frame - 1e-6]
            nxt = [k for k in c.keys if k.t > self.frame + 1e-6]
            if not prev or not nxt:
                continue
            a, b = prev[-1].v, nxt[0].v
            c.set_key(self.frame, a + (b - a) * amount)
        self.invalidate()

    def reset_channels(self, ri, cids):
        inst = self.rigs[ri]
        for cid in cids:
            self.set_value(ri, cid, inst.rig.rest_values.get(cid, 0.0))

    # ------------------------------------------------------------- io
    def save(self, path, set_path=True):
        data = {"format": "ritmo-scene", "version": 1, "fps": self.fps, "start": self.start,
                "end": self.end, "frame": self.frame, "rigs": []}
        if self.maya_reference:
            data["mayaReference"] = self.maya_reference
        for r in self.rigs:
            if getattr(r.rig, "is_deformer_rig", False) or getattr(r.rig, "is_constraint_rig", False) \
                    or getattr(r.rig, "is_light_rig", False) or getattr(r.rig, "is_model_rig", False):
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
        data["layers"] = self.layers
        data["sets"] = self.sets
        data["selectionSets"] = self.selection_sets
        data["bookmarks"] = self.bookmarks
        data["displayLayers"] = self.display_layers
        data["shotLayers"] = self.shot_layers
        data["deformers"] = self.deformers
        data["constraints"] = self.constraints
        data["lights"] = self.lights
        if self.prism_states is not None or self.prism_imports:
            data["prism"] = {"states": self.prism_states, "imports": self.prism_imports,
                             "importPaths": self.prism_import_paths}
        data["models"] = self.models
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
        with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=5) as f:    # compact + compressed
            json.dump(data, f, separators=(",", ":"))
        os.replace(tmp, path)          # atomic: a crash never leaves a half-written scene
        if set_path:
            self.path = path

    def _resolve_maya_reference(self):
        """Animation file of the referenced Maya shot; exported again with Maya when the cache is gone."""
        ref = self.maya_reference
        anim = ref.get("anim")
        if anim and os.path.exists(anim):
            return anim
        scene_path = ref.get("scene")
        if scene_path and os.path.exists(scene_path):
            from .. import mayashot
            res = mayashot.export_shot(scene_path)
            ref["anim"] = res["anim"]
            ref["dir"] = os.path.dirname(res["anim"])
            return res["anim"]
        raise IOError("The Maya scene this file references was not found: %s" % scene_path)

    def _add_referenced_rig(self, rd, base):
        p = rd["path"]
        if not os.path.exists(p):
            alt = os.path.join(base, os.path.basename(p))
            if os.path.exists(alt):
                p = alt
            elif rd.get("source") and os.path.exists(rd["source"]):
                from .. import mayashot                      # cache gone: read the referenced Maya rig again
                p, _cached = mayashot.export_rig_cached(rd["source"])
        inst = self.add_rig(p, rd["namespace"])
        inst.source = rd.get("source")
        return inst

    def _load_attr_edits(self, ri, rd, reload=True):
        inst = self.rigs[ri]
        inst.attr_edits = {k: list(v) for k, v in (rd.get("attrEdits") or {}).items() if v}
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
        pr = data.get("prism") or {}
        self.prism_states = pr.get("states")
        self.prism_imports = pr.get("imports") or []
        self.prism_import_paths = pr.get("importPaths")
        self.models = data.get("models", [])
        self.crowd = data.get("crowd") or {}
        self.image_planes = data.get("imagePlanes") or []
        self._cdeps_key = None
        self._dm_cache = {}
        self.camera_overrides = data.get("cameraOverrides", {})
        self.grease = data.get("grease")
        self.render_resolution = data.get("renderResolution", [1920, 1080, 16 / 9.0, 1.0])
        self.cameras = data.get("cameras", [])
        self.audio = data.get("audio")
        self.sets = []
        for st in data.get("sets", []):
            sp = st.get("path", "")
            if not os.path.exists(sp):
                alt = os.path.join(os.path.dirname(os.path.abspath(path)), os.path.basename(sp))
                if os.path.exists(alt):
                    st = dict(st, path=alt)
            self.sets.append(st)
        self.active_layer = 0
        base = os.path.dirname(os.path.abspath(path))
        if ref_anim:
            # referenced shot: read the rigs (from the Maya files if the cache is gone) and Maya's animation first,
            # then the edits saved in this scene on top
            for rd in data["rigs"]:
                self._add_referenced_rig(rd, base)
            self.import_animation(ref_anim, reference=True)
        for k, rd in enumerate(data["rigs"]):
            if ref_anim:
                inst = self._load_attr_edits(k, rd)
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
            p = rd["path"]
            if not os.path.exists(p):
                p = os.path.join(base, os.path.basename(p))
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
        self.fps = data.get("fps", 24); self.start = data.get("start", 1); self.end = data.get("end", 120)
        self.frame = data.get("frame", self.start)
        self.path = path
        self.undo_stack.clear(); self.redo_stack.clear()
        self.invalidate()
        if self.models:
            mr_ = self.rebuild_model_rig()
            ma = data.get("modelAnim") or {}
            mr_.layer_curves = [{k: AnimCurve.from_dict(c) for k, c in ma.get("curves", {}).items()}] + \
                [{k: AnimCurve.from_dict(c) for k, c in lc.items()} for lc in ma.get("layerCurves", [])]
            while len(mr_.layer_curves) < len(self.layers) + 1:
                mr_.layer_curves.append({})
            mr_.static.update({k: v for k, v in ma.get("static", {}).items() if k in mr_.rig.channels})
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

    def export_animation(self, path):
        """Write .ranim.json that ritmo_maya.import_animation() applies in Maya."""
        data = {"format": "ritmo-anim", "version": 1, "fps": self.fps, "start": self.start, "end": self.end, "rigs": []}
        if self.deformers:
            data["deformers"] = self.export_deformers()
        data["displayLayers"] = self.export_display_layers()
        if self.constraints:
            data["constraints"] = self.export_constraints()
        if self.crowd and self.crowd.get("agents"):
            data["crowd"] = self.export_crowd()
        if self.lights:
            data["lights"] = self.export_lights()
        if self.models:
            data["models"] = self.export_models()
        if self.grease:
            from ..ui import grease as _gp           # pure data helpers (no widgets are made)
            gd = _gp.export_data(self)
            if gd:
                data["grease"] = gd
        for r in self.rigs:
            if getattr(r.rig, "is_deformer_rig", False) or getattr(r.rig, "is_constraint_rig", False) \
                    or getattr(r.rig, "is_light_rig", False) or getattr(r.rig, "is_model_rig", False):
                continue
            chans = {cid: {"type": ch.kind} for cid, ch in r.rig.channels.items()}
            curves = {k: c.to_dict() for k, c in r.layer_curves[0].items() if c.keys}
            layered = set()
            for li in range(1, len(r.layer_curves)):
                if r._layer_on(li):
                    layered |= {cid for cid, c in r.layer_curves[li].items() if c.keys}
            for cid in layered:
                # additive layers are baked per frame so Maya gets the exact result
                curves[cid] = {"keys": [[f, r.channel_value(cid, f), "linear", "linear", 0.0, 0.0]
                                        for f in range(self.start, self.end + 1)]}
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
