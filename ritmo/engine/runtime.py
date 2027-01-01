"""High level wrapper around a compiled rig program."""
import math
import os

import numpy as np
from numba import njit

from .compiler import Compiler, norm_edits
from . import vm


@njit(cache=True)
def _propagate(uptr, uidx, seeds, n):
    """Parts reachable from the seed parts through their users (dirty propagation)."""
    dirty = np.zeros(n, np.bool_)
    stack = np.empty(n, np.int64)             # a part is pushed once (marked when pushed)
    top = 0
    for s in seeds:
        if not dirty[s]:
            dirty[s] = True
            stack[top] = s
            top += 1
    while top > 0:
        top -= 1
        i = stack[top]
        for k in range(uptr[i], uptr[i + 1]):
            u = uidx[k]
            if not dirty[u]:
                dirty[u] = True
                stack[top] = u
                top += 1
    return dirty


def _compile_key(path, edits=None):
    """The rig file, its geometry sidecar and the engine's own code: any change compiles the rig again."""
    import hashlib
    h = hashlib.sha1(os.path.normcase(os.path.abspath(path)).encode())
    for f in (path, os.path.splitext(os.path.splitext(path)[0])[0] + ".rgeo"):
        try:
            st = os.stat(f)
            h.update(("%d|%d" % (st.st_size, st.st_mtime_ns)).encode())
        except OSError:
            h.update(b"-")
    edits = norm_edits(edits)
    if edits:
        import json as _json
        h.update(_json.dumps(edits, sort_keys=True).encode())
    here = os.path.dirname(os.path.abspath(__file__))
    for name in sorted(os.listdir(here)):
        if name.endswith(".py"):
            with open(os.path.join(here, name), "rb") as fh:
                h.update(fh.read())
    return h.hexdigest()[:16]


def _compiled(path, edits=None):
    """(Compiler, program) of a rig. Compiling a production rig takes seconds: the result is kept on disk
    and read back the next time the same rig is opened."""
    import pickle
    f = None
    if not os.environ.get("TOOLANIM_NO_RIG_CACHE"):
        try:
            from ..app_paths import data_dir
            d = os.path.join(data_dir(), "maya_cache", "compiled")
            base = os.path.splitext(os.path.basename(path))[0][:40]
            f = os.path.join(d, "%s_%s.pkl" % (base, _compile_key(path, edits)))
            if os.path.exists(f):
                with open(f, "rb") as fh:
                    r = pickle.load(fh)
                os.utime(f)                        # in use: the oldest ones are the ones that go
                return r
        except Exception:
            f = None if f is None else f
    c = Compiler(path, edits)
    prog = c.compile()
    if f:
        try:
            os.makedirs(os.path.dirname(f), exist_ok=True)
            tmp = f + ".tmp"
            with open(tmp, "wb") as fh:
                pickle.dump((c, prog), fh, protocol=pickle.HIGHEST_PROTOCOL)
            os.replace(tmp, f)
            if edits:                  # every edit of a shot compiles a variant: keep the last ones
                old = sorted((os.path.join(d, x) for x in os.listdir(d) if x.startswith(base + "_") and x.endswith(".pkl")),
                             key=os.path.getmtime, reverse=True)
                for x in old[12:]:
                    os.remove(x)
        except Exception:          # a cache never stops a rig from opening
            pass
    return c, prog


def _closest_triangle(pts, T, q):
    """(triangle vertex ids, barycentrics) of the point of a triangle mesh closest to q."""
    A = pts[T[:, 0]]; B = pts[T[:, 1]]; C = pts[T[:, 2]]
    AB = B - A; AC = C - A; AQ = q - A
    d00 = np.einsum("ij,ij->i", AB, AB); d01 = np.einsum("ij,ij->i", AB, AC); d11 = np.einsum("ij,ij->i", AC, AC)
    d20 = np.einsum("ij,ij->i", AQ, AB); d21 = np.einsum("ij,ij->i", AQ, AC)
    den = d00 * d11 - d01 * d01
    flat = np.abs(den) <= 1e-12 * np.maximum(d00 * d11, 1e-300)      # degenerate triangles: use their edges
    den[flat] = 1.0
    v = (d11 * d20 - d01 * d21) / den
    w = (d00 * d21 - d01 * d20) / den
    # clamp into the triangle (project on the edges when outside), then pick the closest
    bary = np.stack([1.0 - v - w, v, w], 1)
    out = (bary < 0).any(1) | flat | ~np.isfinite(bary).all(1)
    if out.any():
        for k in np.nonzero(out)[0]:
            best = None
            for i0, i1 in ((0, 1), (1, 2), (2, 0)):
                p0 = pts[T[k, i0]]; p1 = pts[T[k, i1]]; e = p1 - p0
                t = float(np.clip(np.dot(q - p0, e) / max(np.dot(e, e), 1e-300), 0.0, 1.0))
                dd = np.sum((p0 + t * e - q) ** 2)
                if best is None or dd < best[0]:
                    bb = np.zeros(3); bb[i0] = 1.0 - t; bb[i1] = t
                    best = (dd, bb)
            bary[k] = best[1]
    P = bary[:, :1] * A + bary[:, 1:2] * B + bary[:, 2:] * C
    k = int(np.argmin(np.sum((P - q) ** 2, 1)))
    return T[k], bary[k]


class RigProgram:
    def __init__(self, path, edits=None):
        self.path = path
        self.edits = norm_edits(edits) or {}
        c, prog = _compiled(path, self.edits or None)
        self.compiler = c
        self.warnings = c.warnings
        self.P = prog["P"]; self.V0 = prog["V"]; self.G0 = prog["G"]; self.D = prog["D"]; self.I = prog["I"]
        self.nops = prog["nops"]
        self.segments = sorted(getattr(c, "repeat_ranges", []))
        self.data = c.data
        self.name = c.data.get("name", "rig")
        # channels
        self.channels = {}
        for n in c.data["nodes"]:
            if not n.get("isControl"):
                continue
            for an, meta in n.get("attrs", {}).items():
                base = c.vslot(n["name"], meta["plug"])
                slot = base + (meta["comp"] if meta.get("comp", -1) >= 0 else 0)
                self.channels["%s.%s" % (n["name"], an)] = (slot, meta)
        self.controls = [n["name"] for n in c.data["nodes"] if n.get("isControl")]
        self.ctrl_slot = {}
        for name in self.controls:
            if (name, "worldMatrix") in c.oslots:
                self.ctrl_slot[name] = c.oslots[(name, "worldMatrix")][0]
        # display meshes
        self.meshes = []
        for d in c.data["display"]:
            g = d["geo"]
            entry = {"name": d["name"], "tris": c.blob[g["tris"]].astype(np.uint32), "n": g["n"],
                     "visible": d.get("visible", True)}
            if isinstance(g.get("polyCounts"), str):          # wireframe: which triangles make one polygon
                from ..ui.wireedges import tri_face_from_counts
                entry["tri_face"] = tri_face_from_counts(c.blob[g["polyCounts"]], len(entry["tris"]) // 3
                                                         if entry["tris"].ndim == 1 else len(entry["tris"]))
            sh = d.get("shading")
            if sh:
                try:
                    entry["shading"] = {"uv": c.blob[sh["uv"]].reshape(-1, 2).astype(np.float32),
                                        "triUV": c.blob[sh["triUV"]].reshape(-1, 3).astype(np.int64),
                                        "triMat": c.blob[sh["triMat"]].astype(np.int64),
                                        "materials": sh["materials"]}
                except Exception as e:
                    self_warn = "shading of %s: %s" % (d["name"], e)
                    c.warnings.append(self_warn)
            key = ("disp", d["node"]) if d.get("node") else None
            if key and key in c.gslots:
                entry["goff"] = c.gslots[key][0]
            else:
                pts = c.blob[g["points"]].astype(float)
                W = np.asarray(d["staticWorld"], float).reshape(4, 4)
                entry["static"] = (np.hstack([pts, np.ones((len(pts), 1))]) @ W)[:, :3]
                if d.get("transform") and (d["transform"], "worldMatrix") in c.oslots:
                    entry["static"] = pts
                    entry["wslot"] = c.oslots[(d["transform"], "worldMatrix")][0]
            self.meshes.append(entry)
        # slots created after compile (channels / outputs) -> refresh buffers
        self.V0 = np.ascontiguousarray(np.asarray(c.prog.V, np.float64))
        self.G0 = np.ascontiguousarray(np.asarray(c.prog.G, np.float64))
        self.reset()
        if getattr(c, "follicle_binds", None):
            self.run()
            self._bind_follicles(c.follicle_binds)
        # settle the rest pose once (initialises IK rest references, stale cycle values)
        for _ in range(3):
            self.run()
        for (node, plug), (slot, size) in c.oslots.items():
            if plug == "restPoleWorld":
                self.V[slot:slot + 3] = 0.0
            if plug == "restHandleRot":
                self.V[slot:slot + 9] = 0.0
        self.run(); self.run()
        self.V0 = self.V.copy(); self.G0 = self.G.copy()
        self.partial = False
        self._partial_ready = False      # prepare_partial(): when idle, or on the first interactive edit
        self._plans = {}
        self._setup_inputs()

    def _bind_follicles(self, binds):
        """Follicles on meshes exported without UVs: pin each one to the closest triangle of the rest mesh, at its
        exported rest translate, with the rotation offset that reproduces its exported rest rotate."""
        from .mathk import euler_mat
        P = self.P.copy(); I = list(self.I); D = list(self.D)
        for b in binds:
            try:
                g, n = b["g"], b["n"]
                pts = self.G[g:g + 3 * n].reshape(-1, 3)
                pc, pv = b["pc_"], b["pv"]
                T = b["tris"]
                if T is None or not len(T):
                    starts = np.concatenate([[0], np.cumsum(pc)])
                    T = np.array([[pv[starts[f]], pv[starts[f] + k], pv[starts[f] + k + 1]]
                                  for f in range(len(pc)) for k in range(1, int(pc[f]) - 1)], np.int64)
                pcs = int(b["pc"]); a = pcs + 2
                if pcs + 1 >= len(P) or P[pcs] != vm.OP["FOLLICLEMESH"] or P[pcs + 1] != 6 or P[a + 1] != -1:
                    raise ValueError("program does not match the follicle binding")
                wm_slot = int(P[a + 5])
                WM = self.V[wm_slot:wm_slot + 16].reshape(4, 4)
                t0 = np.asarray(b["translate"], float)
                q = np.append(t0, 1.0) @ np.linalg.inv(WM)
                tri, bary = _closest_triangle(pts, T, q[:3])
                io = len(I)
                I.extend(self.compiler._pin_ring([int(x) for x in tri], [int(tri[0]), int(tri[1])], pc, pv))
                do = len(D)
                D.extend([float(x) for x in bary] + [0.0] + [1.0, 0, 0, 0, 1.0, 0, 0, 0, 1.0])
                Ia = np.asarray(I, np.int64); Da = np.asarray(D, np.float64)
                _, F = vm.mesh_pin_frame(self.G, Ia, Da, g, io, do)
                r = b["rotate"]
                R0 = euler_mat(float(r[0]), float(r[1]), float(r[2]), int(b["rotateOrder"]))[:3, :3]
                L = R0 @ np.linalg.inv(WM[:3, :3]) @ F.T
                D[do + 4:do + 13] = [float(x) for x in L.reshape(-1)]
                P[a + 1] = io; P[a + 2] = do
            except Exception as e:          # never lose the rig over one pin
                self.warnings.append("follicle %s: %s" % (b.get("node"), e))
        self.P = P
        self.I = np.ascontiguousarray(np.asarray(I, np.int64))
        self.D = np.ascontiguousarray(np.asarray(D, np.float64))

    def reset(self):
        self.V = self.V0.copy()
        self.G = self.G0.copy()
        self._last_in = None                  # next run is a full one

    def set_channel(self, cid, value, degrees=False):
        ch = self.channels.get(cid)
        if ch is None:
            return False
        slot, meta = ch
        if degrees and meta.get("type") == "angle":
            value = math.radians(value)
        if meta.get("min") is not None:
            value = max(meta["min"], value)
        if meta.get("max") is not None:
            value = min(meta["max"], value)
        self.V[slot] = value
        return True

    def get_channel(self, cid):
        slot, meta = self.channels[cid]
        return float(self.V[slot])

    CYCLE_ITERS = 2

    # ------------------------------------------------------------------ incremental evaluation
    # Like Maya's dirty propagation: the program remembers the inputs of its last evaluation; the next run only
    # executes the parts downstream of the inputs that changed (moving one control re-runs that limb and the skin
    # it drives, not the whole character). Verified against full runs when the rig loads; a rig whose result
    # differs keeps full evaluation.
    PARTIAL_MAX = 0.6              # above this share of the program a full run is cheaper than the bookkeeping

    def _setup_partial(self):
        c = self.compiler
        self.partial = False
        pcs = getattr(c, "part_pc", None)
        if not pcs:
            return
        self._parts = [(n, p) for n, p, a, b in pcs]
        self._part_rng = np.array([[a, b] for n, p, a, b in pcs], np.int64)
        index = {k: i for i, k in enumerate(self._parts)}
        users = [[] for _ in self._parts]
        dd = getattr(c, "_deps_last", None)
        for part, ds in (dd if dd is not None else c.deps()).items():
            i = index.get(part)
            if i is None:
                continue
            for d in ds:
                j = index.get(d)
                if j is not None and j != i:
                    users[j].append(i)
        self._node_parts = {}
        for i, (n, p) in enumerate(self._parts):
            self._node_parts.setdefault(n, []).append(i)
        # values read through connections are memory aliases of the source attribute (a control's FK/IK switch
        # read by a blend node): the ordering graph does not need them, the dirty propagation does
        for part, reads in (getattr(c, "reads", None) or {}).items():
            i = index.get(part)
            if i is None:
                continue
            srcs = set()
            for kind, node, plug in reads:
                if node not in c.nodes:
                    continue
                try:
                    rs = []
                    if (node, plug, -1) in c.incoming:
                        rs.append(c.resolve(node, plug, -1))
                    for c_, _sn, _sp, _sc in c.comp_in.get((node, plug), ()):
                        rs.append(c.resolve(node, plug, c_))
                    if not rs and node != part[0]:
                        rs.append(("val", node, plug, -1))
                    for r in rs:
                        if r[0] != "val":
                            continue
                        srcs.add(r[1])
                        if r[3] is not None and r[3] < 0:
                            for c2, _a, _b, _c in c.comp_in.get((r[1], r[2]), ()):
                                r2 = c.resolve(r[1], r[2], c2)
                                if r2[0] == "val":
                                    srcs.add(r2[1])
                except Exception:
                    continue
            for sn in srcs:
                if sn == part[0]:
                    continue
                for j in self._node_parts.get(sn, ()):
                    users[j].append(i)
        self._users = [list(set(u)) for u in users]
        cnt = np.array([len(u) for u in self._users], np.int64)
        self._uptr = np.concatenate([[0], np.cumsum(cnt)]).astype(np.int64)
        self._uidx = (np.concatenate([np.asarray(u, np.int64) for u in self._users if u])
                      if cnt.sum() else np.zeros(0, np.int64))
        # code outside any part (always run) and cycle groups (run whole, iterated)
        covered = np.zeros(len(self.P) + 1, bool)
        for a, b in self._part_rng:
            covered[a:b] = True
        self._always = []
        k = 0
        while k < len(self.P):
            if not covered[k]:
                e = k
                while e < len(self.P) and not covered[e]:
                    e += 1
                self._always.append((k, e))
                k = e
            else:
                k += 1
        self._part_seg = np.full(len(self._parts), -1, np.int64)
        for si, (a, b) in enumerate(self.segments):
            inside = (self._part_rng[:, 0] >= a) & (self._part_rng[:, 1] <= b) & (self._part_rng[:, 1] > self._part_rng[:, 0])
            self._part_seg[inside] = si
        self._last_in = None
        self._last_settled = False
        self._plans = {}
        self.partial = True

    def _setup_inputs(self):
        """Watched inputs: every channel slot (more are added by watch(): shot-driven plugs, rotate orders)."""
        self._watch_slots = []
        self._watch_node = []
        for cid, (slot, meta) in self.channels.items():
            self._watch_slots.append(slot)
            self._watch_node.append(cid.split(".", 1)[0])
        self._watch_set = set(self._watch_slots)
        self._watch_idx = np.asarray(self._watch_slots, np.int64)
        self._last_in = None
        self._last_settled = False

    def prepare_partial(self):
        """Build and verify the incremental evaluation (~0.3-0.5 s for a production character). Called when the
        application is idle, or by the first run that would use it."""
        if self._partial_ready:
            return self.partial
        self._partial_ready = True
        import os as _os
        if _os.environ.get("RITMO_FULL_EVAL") == "1":
            return False
        V, G = self.V.copy(), self.G.copy()
        self._setup_partial()
        self._verify_partial()
        self.V[:] = V; self.G[:] = G
        self._last_in = None
        return self.partial

    def watch(self, slot, size, node):
        """An input slot written from outside (shot-driven plug, rotate order): changes re-run its node."""
        added = False
        for s in range(slot, slot + size):
            if s not in self._watch_set:
                self._watch_set.add(s)
                self._watch_slots.append(s)
                self._watch_node.append(node)
                added = True
        if added:
            self._watch_idx = np.asarray(self._watch_slots, np.int64)
            self._last_in = None
            self._plans = {}

    def _plan(self, nodes):
        """Program ranges to run when the given nodes' inputs change (cached per set of nodes)."""
        key = frozenset(nodes)
        if key in self._plans:
            return self._plans[key]
        seeds = np.asarray([i for n in nodes for i in self._node_parts.get(n, ())], np.int64)
        dirty = _propagate(self._uptr, self._uidx, seeds, len(self._parts))
        segs = set(int(x) for x in self._part_seg[dirty] if x >= 0)
        sel = dirty & (self._part_seg < 0) & (self._part_rng[:, 1] > self._part_rng[:, 0])
        rng = [(int(a), int(b)) for a, b in self._part_rng[sel]]
        rng += [tuple(self.segments[si]) + (1,) for si in segs]      # (a, b, 1): a cycle group
        rng += [(a, b) for a, b in self._always]
        rng.sort()
        merged = []
        for r in rng:
            if merged and len(r) == 2 and len(merged[-1]) == 2 and r[0] <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], r[1]))
            else:
                merged.append(r)
        cost = sum(r[1] - r[0] for r in merged)
        pl = None if cost > self.PARTIAL_MAX * len(self.P) else merged
        if len(self._plans) > 256:
            self._plans.clear()
        self._plans[key] = pl
        return pl

    def set_weights(self, node, w, gi=0):
        """New painted weights on a compiled deformer, without compiling the rig again. False: it has to compile."""
        at = getattr(self.compiler, "weight_off", {}).get((node, gi))
        if at is None or at[1] != len(w):
            return False
        self.D[at[0]:at[0] + at[1]] = np.asarray(w, float)
        self._last_in = None                             # everything runs once with them
        return True

    _stop = None

    def probing(self, node):
        """with prog.probing(node): evaluations stop at the node's own matrices (the program is in
        dependency order), and everything is put back at the end. For measuring how a control moves without
        posing the whole character each time."""
        import contextlib

        @contextlib.contextmanager
        def ctx():
            ends = [b for n, _p, _a, b in getattr(self.compiler, "part_pc", None) or () if n == node]
            if not ends or self._stop is not None or not hasattr(self, "_watch_idx"):
                yield                                    # unknown: whole evaluations, as always
                return
            stop = max(ends)
            for a, b in self.segments:                   # a dependency cycle runs whole
                if a < stop < b:
                    stop = b
            V, G, last, settled = self.V.copy(), self.G.copy(), self._last_in, self._last_settled
            self._stop = stop
            try:
                yield
            finally:
                self._stop = None
                self.V[:] = V; self.G[:] = G
                self._last_in, self._last_settled = last, settled
        return ctx()

    def _run_full(self, settle, stop=None):
        """The whole program, or its first part up to stop (never inside a dependency cycle)."""
        P, V, G, D, I = self.P, self.V, self.G, self.D, self.I
        end = len(P) if stop is None else stop
        iters = self.CYCLE_ITERS if settle else 1
        pc = 0
        for a, b in self.segments:
            if b > end:
                break
            if a > pc:
                vm.run(P, V, G, D, I, pc, a)
            for _ in range(iters):
                vm.run(P, V, G, D, I, a, b)
            pc = b
        if pc < end:
            vm.run(P, V, G, D, I, pc, end)

    def run(self, settle=True, full=False):
        """settle=True iterates dependency cycles to their fixed point (exact pose);
        settle=False runs them once against the previous evaluation (interactive speed).
        Only what depends on changed inputs runs (full=True: everything)."""
        if not hasattr(self, "_watch_idx"):              # still compiling / settling the rest pose
            self._run_full(settle)
            return
        if not getattr(self, "partial", False) or full or not getattr(self, "incremental", True):
            self._run_full(settle, self._stop)
            self._last_in = self.V[self._watch_idx].copy()
            self._last_settled = settle
            return
        cur = self.V[self._watch_idx]
        last = self._last_in
        if last is None:
            plan = None
        else:
            ch = np.nonzero(cur != last)[0]
            if len(ch) == 0 and (self._last_settled or not settle):
                return                                   # nothing changed since the last evaluation
            nodes = {self._watch_node[i] for i in ch}
            plan = self._plan(nodes) if (len(ch) and len(nodes) <= 64) else None
            if len(ch) == 0:
                plan = None                              # settle a live pose: full exact pass
        if plan is None:
            self._run_full(settle, self._stop)
        else:
            P, V, G, D, I = self.P, self.V, self.G, self.D, self.I
            iters = self.CYCLE_ITERS if settle else 1
            for r in plan:
                if self._stop is not None:               # probing(): nothing past the node that is asked for
                    if r[0] >= self._stop:
                        break
                    r = (r[0], min(r[1], self._stop)) + tuple(r[2:])
                for _ in range(iters if len(r) == 3 else 1):
                    vm.run(P, V, G, D, I, r[0], r[1])
        self._last_in = cur.copy()
        self._last_settled = settle

    def _verify_partial(self, samples=10, seed=7):
        """Partial runs against full runs on a sample of channels; disables partial evaluation on a mismatch."""
        if not getattr(self, "partial", False) or not self.channels:
            return True
        rng = np.random.RandomState(seed)
        cids = list(self.channels)
        pick = [cids[i] for i in rng.choice(len(cids), min(samples, len(cids)), replace=False)]
        outs = [s for s in self.ctrl_slot.values()]
        oidx = np.concatenate([np.arange(s, s + 16) for s in outs]) if outs else np.zeros(0, np.int64)
        gidx = [(m["goff"], m["n"]) for m in self.meshes if "goff" in m]
        V0, G0 = self.V.copy(), self.G.copy()
        ok = True
        try:
            self.run(True, full=True)
            for cid in pick:
                slot, meta = self.channels[cid]
                old = self.V[slot]
                self.V[slot] = old + (0.37 if meta.get("type") != "bool" else 0.0) + 0.11
                self.run(True)
                pv = self.V[oidx].copy(); pg = [self.G[a:a + 3 * n].copy() for a, n in gidx]
                self.run(True, full=True)
                fv = self.V[oidx]; fg = [self.G[a:a + 3 * n] for a, n in gidx]
                tol = 1e-5 * max(1.0, float(np.abs(fv).max()) if len(fv) else 1.0)
                if (len(fv) and np.abs(pv - fv).max() > tol) or any(
                        len(a) and np.abs(a - b).max() > 1e-4 * max(1.0, float(np.abs(b).max())) for a, b in zip(pg, fg)):
                    ok = False
                    self.warnings.append("incremental evaluation off: %s does not match a full run" % cid)
                    break
                self.V[slot] = old
                self.run(True, full=True)
        finally:
            self.V[:] = V0; self.G[:] = G0
            self._last_in = None
        self.partial = ok
        return ok

    def control_world(self, name):
        s = self.ctrl_slot.get(name)
        if s is None:
            return None
        return self.V[s:s + 16].reshape(4, 4).copy()

    def mesh_world(self, name):
        for m in self.meshes:
            if m["name"] == name:
                return self.mesh_points(m)
        return None

    def mesh_points(self, m):
        if "goff" in m:
            return self.G[m["goff"]:m["goff"] + 3 * m["n"]].reshape(-1, 3)
        if "wslot" in m:
            W = self.V[m["wslot"]:m["wslot"] + 16].reshape(4, 4)
            p = m["static"]
            return p @ W[:3, :3] + W[3, :3]
        return m["static"]
