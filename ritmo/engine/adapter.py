"""EngineRig: exposes a compiled production rig (format v2) with the same interface the
scene / viewport use for v1 rigs (channels, controls, snapshot)."""
import math
import os
from collections import deque

import numpy as np
from numba import njit, prange

from .runtime import RigProgram
from ..core.animation import AnimCurve
from ..core.gather import sample_rows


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


# a float driving visibility becomes a bool the way Maya does it: on from 0.5. Advanced Skeleton's hybrid spine
# controls rely on it: their shapes take the average of "IK on", "hybrid vis on" and -0.5 (0.5 only when both are on).
VIS_ON = 0.5


def _vis_on(v):
    return v >= VIS_ON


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



def _bspline_basis(knots, p, u):
    """Values of the B-spline basis functions of degree p at u (full knot vector)."""
    U = np.asarray(knots, float)
    n = len(U) - p - 1
    N = np.zeros(len(U) - 1)
    hi = U[n]
    if u >= hi:
        k = max(i for i in range(len(U) - 1) if U[i] < U[i + 1] and U[i + 1] <= hi + 1e-12)
        N[k] = 1.0
    else:
        for i in range(len(U) - 1):
            if U[i] <= u < U[i + 1]:
                N[i] = 1.0
    for d in range(1, p + 1):
        M = np.zeros(len(U) - 1 - d)
        for i in range(len(M)):
            a = (u - U[i]) / (U[i + d] - U[i]) * N[i] if U[i + d] != U[i] else 0.0
            b = (U[i + d + 1] - u) / (U[i + d + 1] - U[i + 1]) * N[i + 1] if U[i + d + 1] != U[i + 1] else 0.0
            M[i] = a + b
        N = M
    return N[:n]


def _curve_sampler(desc, count):
    """Matrix (count x ncv) turning a curve's CVs into the points the exporter sampled, None for 'the CVs as
    they are', False when the counts do not match."""
    p, ncv = int(desc.get("degree", 3)), int(desc["n"])
    if p == 1:
        if count == ncv:
            return None
        if count == ncv + 1:
            B = np.zeros((count, ncv)); B[np.arange(ncv), np.arange(ncv)] = 1.0; B[ncv, 0] = 1.0
            return B
        return False
    kn = list(desc["knots"])
    full = [kn[0]] + kn + [kn[-1]]
    a, b = full[p], full[ncv]
    spans = ncv - p
    if count != max(8, spans * 8) + 1:
        return False
    B = np.zeros((count, ncv))
    for i in range(count):
        B[i] = _bspline_basis(full, p, a + (b - a) * i / float(count - 1))
    return B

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
    def _plug_vis(self, name, attr, default=1.0):
        """One visibility-like plug of a node: a V slot when the rig drives it (FK/IK switch, toggles...), else a
        constant."""
        c = self.prog.compiler
        nV = len(self.prog.V)
        node = c.nodes.get(name)
        if node is None:
            return default
        if (name, attr, -1) in c.incoming:
            kind, a, b, comp = c.resolve(name, attr, -1)
            k = max(comp, 0)
            if kind == "out":
                s = c.oslots.get((a, b))
                return s[0] + k if s is not None and s[0] + k < nV else default
            if kind == "val":
                s = c.vslots.get((a, b))
                if s is not None and s[0] + k < nV:
                    return s[0] + k
                v = c.nodes[a]["values"].get(b, default)
                v = v[k] if isinstance(v, list) and len(v) > k else v
                return float(v) if not isinstance(v, (list, dict)) else default
            if kind == "const":
                return float(np.asarray(a, float).reshape(-1)[k])
            return default
        s = c.vslots.get((name, attr))                   # animatable channel
        if s is not None and s[0] < nV:
            return s[0]
        v = node["values"].get(attr, default)
        return float(v) if not isinstance(v, (list, dict)) else default

    def _node_vis_terms(self, name):
        """What hides one node in Maya's viewport: visibility, lodVisibility and the drawing override
        (overrideEnabled on with overrideVisibility off). Each term is a V slot or a constant; any < 0.5 hides."""
        terms = [self._plug_vis(name, "visibility"), self._plug_vis(name, "lodVisibility")]
        en = self._plug_vis(name, "overrideEnabled", 0.0)
        if not isinstance(en, float) or _vis_on(en):      # a driven overrideEnabled: assume on (rigs turn it on)
            terms.append(self._plug_vis(name, "overrideVisibility"))
        return terms

    def _shapes_of(self, name):
        sh = self.__dict__.get("_shape_index")
        if sh is None:
            sh = {}
            for n, nd in self.prog.compiler.nodes.items():
                if nd.get("type") == "nurbsCurve" and nd.get("parent"):
                    sh.setdefault(nd["parent"], []).append(n)
            self._shape_index = sh
        return sh.get(name, ())

    def _own_vis(self, name):
        """Visibility terms of one node, inherited by its children (see _node_vis_terms)."""
        return [t for t in self._node_vis_terms(name) if not (isinstance(t, float) and _vis_on(t))]

    def _shape_vis(self, name):
        """Terms of the item's curve shapes: they hide the item itself, not its children. Rigs hide controls
        through the shape (Advanced Skeleton's IK / hybrid spine controls). With several shapes the control is
        hidden only when all are: exact when they are all constant or all driven the same way."""
        terms = []
        shapes = self._shapes_of(name)
        if shapes:
            per = [[t for t in self._node_vis_terms(sn) if not (isinstance(t, float) and _vis_on(t))] for sn in shapes]
            if len(per) == 1 or all(p == per[0] for p in per):
                terms += per[0]
            elif all(p and all(isinstance(t, float) for t in p) for p in per):
                terms.append(0.0)                         # every shape hidden by a constant
        return terms

    def _vis_table(self, names):
        """(constant ok per item, slots, owner of each slot) over each item and all its parents."""
        own = {}
        ok = np.ones(len(names), bool)
        slots, owners = [], []
        for i, name in enumerate(names):
            n = self.nodes.get(name)
            for v in self._shape_vis(name) if n is not None else ():
                if isinstance(v, float):
                    ok[i] = False
                else:
                    slots.append(v); owners.append(i)
            while n is not None:
                if n.name not in own:
                    own[n.name] = self._own_vis(n.name)
                for v in own[n.name]:
                    if isinstance(v, float):
                        if not _vis_on(v):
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
            hidden = V[slots] < VIS_ON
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

    def _dyn_shapes(self):
        """{(control, shape index): (G offset, cv count, sampling matrix or None)} of the control shapes a
        deformer drives, built once. The sampling matrix gives the same points the exporter wrote (degree 1: the
        CVs, closed with the first one; else numSpans * 8 + 1 samples over the knot domain)."""
        d = self.__dict__.get("_dyn_shape_cache")
        if d is not None:
            return d
        d = {}
        c = self.prog.compiler
        for n in self.controls:
            for si, shp in enumerate(n.shapes):
                nm = shp.get("node")
                pts = shp.get("points") or []
                if not nm or len(pts) < 2 or (nm, "create", -1) not in c.incoming:
                    continue
                go = c.gslots.get(("go", nm, "local"))
                if go is None:
                    continue
                off, desc = go
                if desc.get("kind") != "curve":
                    continue
                try:
                    B = _curve_sampler(desc, len(pts))
                except Exception:
                    continue
                if B is False:
                    continue
                d[(n.name, si)] = (off, int(desc["n"]), B)
        self._dyn_shape_cache = d
        return d

    def _dyn_table(self):
        """The same as one sparse matrix, so all the shapes are sampled in one go (a face rig has hundreds):
        (slices {(control, shape index): (first, end)}, row starts, offsets in G, weights)."""
        t = self.__dict__.get("_dyn_table_cache")
        if t is None:
            slices, cnt, cols, vals, n = {}, [], [], [], 0
            for key, (off, ncv, B) in self._dyn_shapes().items():
                B = np.eye(ncv) if B is None else B
                r, c = np.nonzero(B)
                per = np.bincount(r, minlength=len(B))
                if (per == 0).any():                     # a row without weights: keep one zero (reduceat needs it)
                    z = np.nonzero(per == 0)[0]
                    r, c = np.r_[r, z], np.r_[c, np.zeros(len(z), np.int64)]
                    o = np.argsort(r, kind="stable"); r, c = r[o], c[o]
                    per = np.maximum(per, 1)
                cnt.append(per); cols.append(off + 3 * c); vals.append(B[r, c])
                slices[key] = (n, n + len(B)); n += len(B)
            if not slices:
                t = ({}, None, None, None)
            else:
                t = (slices, np.concatenate([[0], np.cumsum(np.concatenate(cnt))]).astype(np.int64),
                     np.concatenate(cols).astype(np.int64), np.concatenate(vals).astype(np.float64))
            self._dyn_table_cache = t
        return t

    def _mesh_arrays(self, m):
        """(points, normals) of a display mesh as float32. A mesh that did not change since the last evaluation gives
        the same arrays again: no normals to compute and nothing to send to the graphics card."""
        p64 = np.ascontiguousarray(self.prog.mesh_points(m["src"]), np.float64)
        last = m.get("_last")
        if last is not None and np.array_equal(last[0], p64):
            return last[1], last[2]
        if "tris64" not in m:
            m["tris64"] = np.ascontiguousarray(m["tris"].reshape(-1, 3), np.int64)
        r = (p64.copy(), p64.astype(np.float32), vertex_normals(p64, m["tris64"]).astype(np.float32))
        m["_last"] = r
        return r[1], r[2]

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
        tab = self._dyn_table()
        if tab[0]:
            # control curves whose shape a deformer moves (Advanced Skeleton face controls on transformGeometry /
            # the squash lattice): their drawn points come from the evaluated shape, not the exported one
            snap["shape_pts"] = (tab[0], sample_rows(self.prog.G, *tab[1:]))      # ({shape: slice}, points)
        snap["nrm"] = []
        for m in self.meshes:
            p, n = self._mesh_arrays(m)
            snap["mesh"].append(p)
            snap["nrm"].append(n)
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
