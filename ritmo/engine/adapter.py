"""EngineRig: exposes a compiled production rig (format v2) with the same interface the
scene / viewport use for v1 rigs (channels, controls, snapshot)."""
import math
import os
from collections import deque

import numpy as np
from numba import njit, prange

from .runtime import RigProgram
from ..core.animation import AnimCurve


@njit(cache=True, parallel=True)
def vertex_normals(P, T):
    n = np.zeros_like(P)
    for f in range(T.shape[0]):
        a, b, c = T[f, 0], T[f, 1], T[f, 2]
        ux = P[b, 0] - P[a, 0]; uy = P[b, 1] - P[a, 1]; uz = P[b, 2] - P[a, 2]
        vx = P[c, 0] - P[a, 0]; vy = P[c, 1] - P[a, 1]; vz = P[c, 2] - P[a, 2]
        nx = uy * vz - uz * vy; ny = uz * vx - ux * vz; nz = ux * vy - uy * vx
        n[a, 0] += nx; n[a, 1] += ny; n[a, 2] += nz
        n[b, 0] += nx; n[b, 1] += ny; n[b, 2] += nz
        n[c, 0] += nx; n[c, 1] += ny; n[c, 2] += nz
    for i in prange(P.shape[0]):
        l = math.sqrt(n[i, 0] ** 2 + n[i, 1] ** 2 + n[i, 2] ** 2)
        if l > 0:
            n[i, 0] /= l; n[i, 1] /= l; n[i, 2] /= l
    return n


class EngineChannel:
    __slots__ = ("rig", "node", "name", "slot", "plug", "comp", "kind", "minv", "maxv", "default", "enum", "nice")

    def __init__(self, rig, node, name, slot, meta):
        self.rig = rig; self.node = node; self.name = name; self.slot = slot
        self.plug = meta["plug"]; self.comp = meta.get("comp", -1)
        self.kind = meta.get("type", "double")
        self.minv = meta.get("min"); self.maxv = meta.get("max")
        self.default = meta.get("default", 0.0) or 0.0
        self.enum = meta.get("enum"); self.nice = meta.get("nice", name)

    @property
    def id(self):
        return "%s.%s" % (self.node.name, self.name)

    def get(self):
        return float(self.rig.prog.V[self.slot])

    def set(self, v):
        if self.minv is not None:
            v = max(self.minv, v)
        if self.maxv is not None:
            v = min(self.maxv, v)
        self.rig.prog.V[self.slot] = v


class EngineNode:
    def __init__(self, rig, d):
        self.rig = rig
        self.name = d["name"]
        self.type = d["type"]
        self.values = {}
        for k, v in d.get("values", {}).items():
            if isinstance(v, list):
                a = np.asarray(v, float)
                self.values[k] = a.reshape(4, 4) if a.size == 16 else a
            elif not isinstance(v, dict):
                self.values[k] = v
        self.attrs = d.get("attrs", {})
        self.is_control = bool(d.get("isControl"))
        self.shapes = d.get("shapes", [])
        self.parent = None
        self.children = []
        self.wslot = None

    @property
    def out(self):
        if self.wslot is None:
            return {}
        return {"worldMatrix": self.rig.prog.V[self.wslot:self.wslot + 16].reshape(4, 4).copy()}


class EngineRig:
    engine = True

    def __init__(self, path, edits=None):
        self.path = path
        self.prog = RigProgram(path, edits)
        c = self.prog.compiler
        self.name = self.prog.name
        self.warnings = list(self.prog.warnings)
        self.nodes = {}
        for d in c.data["nodes"]:
            if d["type"] in ("transform", "joint"):
                n = EngineNode(self, d)
                if (n.name, "worldMatrix") in c.oslots:
                    n.wslot = c.oslots[(n.name, "worldMatrix")][0]
                self.nodes[n.name] = n
        for d in c.data["nodes"]:
            n = self.nodes.get(d["name"])
            if n is not None and d.get("parent") in self.nodes:
                n.parent = self.nodes[d["parent"]]
                n.parent.children.append(n)
        self.controls = [n for n in self.nodes.values() if n.is_control]
        self.channels = {}
        for n in self.controls:
            for an, meta in n.attrs.items():
                cid = "%s.%s" % (n.name, an)
                if cid in self.prog.channels:
                    self.channels[cid] = EngineChannel(self, n, an, self.prog.channels[cid][0], meta)
        self.rest_values = {cid: ch.get() for cid, ch in self.channels.items()}
        self.initial_anim = {}
        self.meshes = []
        for m in self.prog.meshes:
            self.meshes.append({"name": m["name"], "tris": m["tris"], "n": m["n"], "dynamic": True,
                                "tri_face": m.get("tri_face"),
                                "visible": m.get("visible", True),
                                "color": [0.62, 0.64, 0.68], "src": m, "shading": m.get("shading"),
                                "base_dir": os.path.dirname(os.path.abspath(path))})
        self.order = list(range(self.prog.nops))
        self.ctrl_slots = [(n.name, n.wslot) for n in self.controls if n.wslot is not None]
        self.joint_slots = [(n.name, n.wslot) for n in self.nodes.values() if n.type == "joint" and n.wslot is not None]
        try:
            self._vis_setup()
        except Exception as e:                 # never lose the rig over display information
            self.warnings.append("visibility: %s" % e)
            self._vis = None
        self.pick_map = self._pick_map()
        try:
            self._mesh_picks()
        except Exception as e:
            self.warnings.append("pick map: %s" % e)

    # ------------------------------------------------------------------ visibility (Maya: hidden by the rig)
    def _own_vis(self, name):
        """Visibility of one node: a V slot when the rig drives it (FK/IK switch, toggles...), else a constant."""
        c = self.prog.compiler
        nV = len(self.prog.V)
        node = c.nodes.get(name)
        if node is None:
            return 1.0
        if (name, "visibility", -1) in c.incoming:
            kind, a, b, comp = c.resolve(name, "visibility", -1)
            k = max(comp, 0)
            if kind == "out":
                s = c.oslots.get((a, b))
                return s[0] + k if s is not None and s[0] + k < nV else 1.0
            if kind == "val":
                s = c.vslots.get((a, b))
                if s is not None and s[0] + k < nV:
                    return s[0] + k
                v = c.nodes[a]["values"].get(b, 1.0)
                v = v[k] if isinstance(v, list) and len(v) > k else v
                return float(v) if not isinstance(v, (list, dict)) else 1.0
            if kind == "const":
                return float(np.asarray(a, float).reshape(-1)[k])
            return 1.0
        s = c.vslots.get((name, "visibility"))           # animatable visibility channel
        if s is not None and s[0] < nV:
            return s[0]
        v = node["values"].get("visibility", 1.0)
        return float(v) if not isinstance(v, (list, dict)) else 1.0

    def _vis_table(self, names):
        """(constant ok per item, slots, owner of each slot) over each item and all its parents."""
        own = {}
        ok = np.ones(len(names), bool)
        slots, owners = [], []
        for i, name in enumerate(names):
            n = self.nodes.get(name)
            while n is not None:
                if n.name not in own:
                    own[n.name] = self._own_vis(n.name)
                v = own[n.name]
                if isinstance(v, float):
                    if v < 0.5:
                        ok[i] = False
                else:
                    slots.append(v); owners.append(i)
                n = n.parent
        return ok, np.asarray(slots, np.int64), np.asarray(owners, np.int64)

    def _vis_setup(self):
        self._vis = (self._vis_table([n for n, s in self.ctrl_slots]), self._vis_table([n for n, s in self.joint_slots]))

    @staticmethod
    def _vis_eval(V, table):
        ok, slots, owners = table
        vis = ok.copy()
        if len(slots):
            hidden = V[slots] < 0.5
            vis[owners[hidden]] = False
        return vis

    def _mesh_picks(self):
        c = self.prog.compiler
        for m in self.meshes:
            node = m["name"]
            skin = None
            cur, plug = node, "inMesh"
            for _ in range(80):
                src = c.incoming.get((cur, plug, -1))
                if src is None:
                    break
                sn, sp = src[0], src[1]
                t = c.nodes[sn]["type"]
                if t == "skinCluster":
                    skin = sn
                    break
                if sp.startswith("outputGeometry["):
                    plug = "input[%s].inputGeometry" % sp[15:sp.index("]")]
                elif t in ("mesh",):
                    plug = "inMesh"
                else:
                    plug = "inputGeometry"
                cur = sn
            d = c.nodes[skin]["data"] if skin is not None else {}
            w = d.get("w0")
            if not w:                          # no weights (eyes, teeth, props): the whole mesh follows its parent
                p = c.nodes.get(node, {}).get("parent")
                ctl = p if p in self.nodes and self.nodes[p].is_control else self.pick_map(p) if p else None
                if ctl is not None:
                    m["pick"] = {"names": [ctl], "idx": np.zeros(m["n"], np.int64), "joints": [p],
                                 "inf": np.zeros(m["n"], np.int64)}
                continue
            rows = c.blob[w["rows"]]; cols = c.blob[w["cols"]]; vals = c.blob[w["vals"]]
            nv = m["n"]
            rows = np.asarray(rows, np.int64); cols = np.asarray(cols, np.int64); vals = np.asarray(vals, float)
            ok = rows < nv
            rows, cols, vals = rows[ok], cols[ok], vals[ok]

            def heaviest(owner, n):
                """Per vertex: the owner (joint / control) with the largest sum of weights, -1 without any."""
                k, inv = np.unique(rows * n + owner, return_inverse=True)
                s = np.bincount(inv, vals)
                o = np.lexsort((-np.arange(len(k)), s))              # ties: the first influence
                res = np.full(nv, -1, np.int64)
                res[k[o] // n] = k[o] % n
                return res
            names = []
            ctl_of = np.full(max(len(d["influences"]), 1), -1, np.int64)
            for k, inf in enumerate(d["influences"]):
                ctl = self.pick_map(inf)
                if ctl is None:
                    continue
                if ctl not in names:
                    names.append(ctl)
                ctl_of[k] = names.index(ctl)
            # several joints of one control add up (twist joints): the part belongs to the control that moves it most
            n = len(names) + 1
            idx = heaviest(np.where(ctl_of[cols] < 0, n - 1, ctl_of[cols]), n)
            idx[idx == n - 1] = -1
            m["pick"] = {"names": names, "idx": idx, "joints": list(d["influences"]),
                         "inf": heaviest(cols, max(len(d["influences"]), 1))}

    def set_rotate_order(self, name, ro):
        """Change a control's rotate order live (the transform op reads it from its value slot)."""
        c = self.prog.compiler
        key = (name, "rotateOrder")
        if key in c.vslots:
            s = c.vslots[key][0]
            self.prog.watch(s, 1, name)
            self.prog.V[s] = float(ro)
            self.prog.V0[s] = float(ro)
        n = self.nodes.get(name)
        if n is not None:
            n.values["rotateOrder"] = float(ro)

    # ------------------------------------------------------------------
    def evaluate(self, settle=True):
        self.prog.run(settle)

    def set_node_plug(self, name, plug, vec):
        """Write a value slot of any rig node (shot-driven transforms baked per frame)."""
        key = (name, plug)
        slots = self.prog.compiler.vslots
        if key not in slots:
            return False
        s = slots[key][0]
        self.prog.watch(s, len(vec), name)
        self.prog.V[s:s + len(vec)] = vec
        return True

    def apply_values(self, values):
        V = self.prog.V
        for cid, v in values.items():
            ch = self.channels.get(cid)
            if ch is not None:
                V[ch.slot] = v

    def snapshot(self):
        V = self.prog.V
        if getattr(self, "_ctrl_idx", None) is None:
            self._ctrl_names = [name for name, s in self.ctrl_slots]
            self._ctrl_idx = (np.concatenate([np.arange(s, s + 16) for name, s in self.ctrl_slots])
                              if self.ctrl_slots else np.zeros(0, np.int64))
        arr = V[self._ctrl_idx].reshape(-1, 4, 4)           # every control world matrix in one array
        snap = {"ctrl": dict(zip(self._ctrl_names, arr)), "ctrl_arr": arr, "ctrl_names": self._ctrl_names,
                "mesh": [], "joints": {}}
        if getattr(self, "_vis", None) is not None:
            # what the rig itself hides (FK/IK switch, detail toggles, hidden groups) is hidden here too
            snap["ctrl_vis"] = self._vis_eval(V, self._vis[0])
            jv = self._vis_eval(V, self._vis[1])
            if getattr(self, "_jidx", None) is None:
                self._jnames = [n for n, s in self.joint_slots]
                self._jidx = (np.concatenate([np.arange(s, s + 16) for n, s in self.joint_slots])
                              if self.joint_slots else np.zeros(0, np.int64))
            if len(self._jidx):
                jarr = V[self._jidx].reshape(-1, 4, 4)
                snap["joints"] = {n: m for n, m, v in zip(self._jnames, jarr, jv) if v}
        snap["nrm"] = []
        for m in self.meshes:
            p64 = np.ascontiguousarray(self.prog.mesh_points(m["src"]), np.float64)
            if "tris64" not in m:
                m["tris64"] = np.ascontiguousarray(m["tris"].reshape(-1, 3), np.int64)
            snap["mesh"].append(p64.astype(np.float32))
            snap["nrm"].append(vertex_normals(p64, m["tris64"]).astype(np.float32))
        return snap

    def _pick_map(self):
        """Per display mesh: vertex -> control (via dominant skin influence -> upstream control)."""
        c = self.prog.compiler
        ctrl_names = {n.name for n in self.controls if not c.nodes.get(n.name, {}).get("attrsOnly")}
        up = {}
        for (dn, dp, dc), (sn, sp, sc) in c.incoming.items():
            up.setdefault(dn, set()).add(sn)
        cache = {}

        def find_control(j):
            if j in cache:
                return cache[j]
            seen = {j}
            q = deque([j])
            found = None
            steps = 0
            while q and steps < 4000:
                x = q.popleft(); steps += 1
                srcs = list(up.get(x, ()))
                p = c.nodes.get(x, {}).get("parent")
                if p:
                    srcs.append(p)
                for s in srcs:
                    if s in seen:
                        continue
                    if s in ctrl_names:
                        found = s
                        break
                    seen.add(s); q.append(s)
                if found:
                    break
            cache[j] = found
            return found

        def candidates(j, limit=24):
            """Controls upstream of a joint, nearest first (ritmo.core.geopick asks the rig which one moves it)."""
            seen = {j}; q = deque([j]); out = []
            steps = 0
            while q and steps < 4000 and len(out) < limit:
                x = q.popleft(); steps += 1
                srcs = sorted(up.get(x, ()))
                p = c.nodes.get(x, {}).get("parent")
                if p:
                    srcs.append(p)
                for s in srcs:
                    if s not in seen:
                        seen.add(s); q.append(s)
                        if s in ctrl_names:
                            out.append(s)
            return out
        self.pick_candidates = candidates
        return find_control
