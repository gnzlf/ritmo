"""Rig runtime: loads an exported rig (.rrig.json + .npz), compiles the node graph
into a flat evaluation program and evaluates it per frame."""
import json
import os
import time
import numpy as np

from . import nodes as N
from . import mathutil as mu
from .animation import AnimCurve


class Node:
    __slots__ = ("name", "type", "parent", "values", "out", "extra", "pulls", "compute",
                 "children", "shapes", "attrs", "is_control", "display")

    def __init__(self, name, typ):
        self.name = name
        self.type = typ
        self.parent = None
        self.values = {}
        self.out = {}
        self.extra = {}
        self.pulls = []
        self.compute = None
        self.children = []
        self.shapes = []
        self.attrs = {}
        self.is_control = False
        self.display = True

    def __repr__(self):
        return "<Node %s:%s>" % (self.type, self.name)


def _to_value(v):
    if isinstance(v, list):
        a = np.asarray(v, dtype=float)
        if a.size == 16:
            return a.reshape(4, 4)
        return a
    return v


def _norm_plug(p):
    if p == "worldMatrix[0]":
        return "worldMatrix"
    if p == "worldInverseMatrix[0]":
        return "worldInverseMatrix"
    if p in ("parentMatrix[0]",):
        return "parentMatrix"
    if p in ("parentInverseMatrix[0]",):
        return "parentInverseMatrix"
    return p


class Channel:
    """An animatable scalar attribute of a control."""
    __slots__ = ("node", "name", "plug", "comp", "kind", "minv", "maxv", "default", "enum", "nice")

    def __init__(self, node, name, meta):
        self.node = node
        self.name = name
        self.plug = meta["plug"]
        self.comp = meta.get("comp", -1)
        self.kind = meta.get("type", "double")
        self.minv = meta.get("min")
        self.maxv = meta.get("max")
        self.default = meta.get("default", 0.0)
        self.enum = meta.get("enum")
        self.nice = meta.get("nice", name)

    @property
    def id(self):
        return "%s.%s" % (self.node.name, self.name)

    def get(self):
        v = self.node.values.get(self.plug, 0.0)
        if self.comp >= 0:
            return float(np.asarray(v).reshape(-1)[self.comp])
        return float(np.asarray(v).reshape(-1)[0]) if isinstance(v, np.ndarray) else float(v)

    def set(self, value):
        if self.minv is not None:
            value = max(self.minv, value)
        if self.maxv is not None:
            value = min(self.maxv, value)
        if self.comp >= 0:
            cur = self.node.values.get(self.plug)
            if not isinstance(cur, np.ndarray):
                cur = np.zeros(max(3, self.comp + 1))
            else:
                cur = cur.copy()
            cur[self.comp] = value
            self.node.values[self.plug] = cur
        else:
            self.node.values[self.plug] = float(value)


class Rig:
    def __init__(self, path=None):
        self.name = "rig"
        self.nodes = {}
        self.order = []
        self.channels = {}       # id -> Channel
        self.controls = []       # nodes flagged as controls
        self.meshes = []         # dicts with geometry + skin info
        self.warnings = []
        self.initial_anim = {}
        self.namespace = ""
        self.path = path
        if path:
            self.load(path)

    # ------------------------------------------------------------- loading
    def load(self, path):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        geo = None
        gp = data.get("geometry") and os.path.join(os.path.dirname(path), data["geometry"])
        if gp and os.path.exists(gp):
            raw = open(gp, "rb").read()
            geo = {}
            for key, info in data.get("geometryIndex", {}).items():
                dt = np.dtype(info["dtype"]).newbyteorder("<")
                cnt = int(np.prod(info["shape"]))
                geo[key] = np.frombuffer(raw, dtype=dt, count=cnt, offset=info["offset"]).reshape(info["shape"])
        self.build(data, geo)

    def build(self, data, geo=None):
        self.name = data.get("name", "rig")
        nodes = {}
        for nd in data["nodes"]:
            n = Node(nd["name"], nd["type"])
            for k, v in nd.get("values", {}).items():
                n.values[k] = _to_value(v)
            n.extra = dict(nd.get("extra", {}))
            n.shapes = nd.get("shapes", [])
            n.attrs = nd.get("attrs", {})
            n.is_control = bool(nd.get("isControl"))
            n.display = nd.get("display", True)
            if n.type.startswith("animCurveU") and "curve" in n.extra:
                n.extra["curve"] = AnimCurve.from_dict(n.extra["curve"])
            nodes[n.name] = n
        for nd in data["nodes"]:
            p = nd.get("parent")
            if p and p in nodes:
                nodes[nd["name"]].parent = nodes[p]
                nodes[p].children.append(nodes[nd["name"]])
        self.nodes = nodes

        # IK chains -> runtime node references
        for n in nodes.values():
            if n.type == "ikSolver":
                n.extra["chain"] = [nodes[j] for j in n.extra.get("chainNames", []) if j in nodes]

        conns = [tuple(c) for c in data.get("connections", [])]
        self._compile(conns)

        for n in nodes.values():
            if n.is_control:
                self.controls.append(n)
            for cname, meta in n.attrs.items():
                if meta.get("keyable", True) and not meta.get("driven"):
                    ch = Channel(n, cname, meta)
                    self.channels[ch.id] = ch
        self.rest_values = {cid: ch.get() for cid, ch in self.channels.items()}

        for cid, cd in data.get("animation", {}).items():
            self.initial_anim[cid] = AnimCurve.from_dict(cd)

        # meshes
        for md in data.get("meshes", []):
            m = dict(md)
            p = md["prefix"]
            if geo is None:
                continue
            m["points"] = geo[p + "_points"].astype(np.float32)
            m["tris"] = geo[p + "_tris"].astype(np.uint32)
            m["normals"] = geo[p + "_normals"].astype(np.float32) if (p + "_normals") in geo else None
            if md.get("skin"):
                m["wIdx"] = geo[p + "_widx"].astype(np.float32)
                m["wVal"] = geo[p + "_wval"].astype(np.float32)
                sk = md["skin"]
                m["inf_nodes"] = [nodes.get(i) for i in sk["influences"]]
                m["bindPre"] = np.asarray(sk["bindPre"], float).reshape(-1, 4, 4)
                m["geomMatrix"] = np.asarray(sk.get("geomMatrix", np.identity(4).ravel()), float).reshape(4, 4)
                missing = [i for i, x in zip(sk["influences"], m["inf_nodes"]) if x is None]
                if missing:
                    self.warnings.append("Mesh %s: influences missing %s" % (md["name"], missing[:5]))
            m["xform"] = nodes.get(md.get("transform"))
            self.meshes.append(m)
        self.evaluate()

    def _compile(self, conns):
        nodes = self.nodes
        incoming = {}
        for sn, sp, sc, dn, dp, dc in conns:
            if sn not in nodes or dn not in nodes:
                continue
            incoming[(dn, _norm_plug(dp), int(dc))] = (sn, _norm_plug(sp), int(sc))

        def resolve(nname, plug, comp, depth=0):
            plug = _norm_plug(plug)
            n = nodes[nname]
            if plug in ("parentMatrix", "parentInverseMatrix"):
                if n.parent is None:
                    return ("const", None, None, -1)
                return ("out", n.parent.name, "worldMatrix" if plug == "parentMatrix" else "worldInverseMatrix", comp)
            if plug in N.outputs_for(n.type):
                return ("out", nname, plug, comp)
            if depth > 64:
                return ("val", nname, plug, comp)
            src = incoming.get((nname, plug, comp))
            if src is None and comp >= 0:
                src = incoming.get((nname, plug, -1))
                if src is not None:
                    return resolve(src[0], src[1], comp if src[2] < 0 else src[2], depth + 1)
            if src is not None:
                return resolve(src[0], src[1], src[2], depth + 1)
            return ("val", nname, plug, comp)

        deps = {name: set() for name in nodes}
        pulls = {name: [] for name in nodes}
        for (dn, dp, dc), (sn, sp, sc) in incoming.items():
            if dp in N.outputs_for(nodes[dn].type):
                continue
            kind, rn, rp, rc = resolve(sn, sp, sc)
            if kind == "out":
                if rn != dn:
                    deps[dn].add(rn)
                else:
                    self.warnings.append("self-dependency %s.%s" % (dn, dp))
                    continue
            elif kind == "val" and rn == dn and rp == dp:
                continue
            pulls[dn].append((dp, dc, kind, nodes[rn] if rn else None, rp, rc))
        for n in nodes.values():
            if n.parent is not None:
                deps[n.name].add(n.parent.name)
            if n.type == "ikSolver":
                for j in n.extra.get("chain", [])[1:]:
                    pass

        # topological sort (Kahn); cycles appended with a warning
        indeg = {k: len(v) for k, v in deps.items()}
        users = {k: [] for k in nodes}
        for k, v in deps.items():
            for d in v:
                users[d].append(k)
        ready = [k for k, d in indeg.items() if d == 0]
        order = []
        while ready:
            k = ready.pop()
            order.append(k)
            for u in users[k]:
                indeg[u] -= 1
                if indeg[u] == 0:
                    ready.append(u)
        if len(order) < len(nodes):
            left = [k for k in nodes if k not in set(order)]
            self.warnings.append("cycle detected, %d nodes evaluated in arbitrary order: %s" % (len(left), left[:8]))
            order += left
        prog = []
        unsupported = set()
        for k in order:
            n = nodes[k]
            n.pulls = pulls[k]
            n.compute = N.COMPUTE.get(n.type)
            if n.compute is None:
                unsupported.add(n.type)
            prog.append(n)
        if unsupported:
            self.warnings.append("unsupported node types (static values used): %s" % sorted(unsupported))
        self.order = prog
        # static outputs for unsupported nodes
        for n in nodes.values():
            if n.compute is None:
                for k, v in n.extra.get("staticOut", {}).items():
                    n.out[k] = _to_value(v)

    # ------------------------------------------------------------- evaluation
    def evaluate(self):
        for n in self.order:
            for dp, dc, kind, src, sp, sc in n.pulls:
                if kind == "out":
                    v = src.out.get(sp)
                elif kind == "val":
                    v = src.values.get(sp)
                else:
                    v = None
                if v is None:
                    if kind == "const":
                        v = np.identity(4)
                    else:
                        continue
                if sc >= 0 and isinstance(v, np.ndarray):
                    v = float(v.reshape(-1)[sc])
                if dc >= 0:
                    cur = n.values.get(dp)
                    if not isinstance(cur, np.ndarray) or cur.ndim != 1 or cur.size <= dc:
                        cur = np.zeros(max(3, dc + 1)) if not isinstance(cur, np.ndarray) else np.resize(cur.reshape(-1), max(3, dc + 1))
                    else:
                        cur = cur.copy()
                    cur[dc] = float(np.asarray(v).reshape(-1)[0])
                    n.values[dp] = cur
                else:
                    n.values[dp] = v
            if n.compute is not None:
                n.compute(n)

    def apply_anim(self, curves, frame):
        for cid, c in curves.items():
            ch = self.channels.get(cid)
            if ch is not None and c.keys:
                ch.set(c.evaluate(frame))

    # ------------------------------------------------------------- results
    def world(self, node):
        return node.out.get("worldMatrix", mu.IDENTITY)

    def snapshot(self):
        """Pack everything the viewport needs for one frame."""
        snap = {"ctrl": {}, "mesh": []}
        for n in self.controls:
            snap["ctrl"][n.name] = n.out.get("worldMatrix", mu.IDENTITY)
        for m in self.meshes:
            if "bindPre" in m:
                ws = np.stack([x.out.get("worldMatrix", mu.IDENTITY) if x is not None else mu.IDENTITY for x in m["inf_nodes"]])
                pal = np.einsum("ij,njk,nkl->nil", m["geomMatrix"], m["bindPre"], ws)
                snap["mesh"].append(pal.astype(np.float32))
            else:
                x = m["xform"]
                snap["mesh"].append((x.out.get("worldMatrix", mu.IDENTITY) if x else mu.IDENTITY)[None].astype(np.float32))
        snap["joints"] = {n.name: n.out["worldMatrix"] for n in self.nodes.values() if n.type == "joint" and "worldMatrix" in n.out}
        return snap


def bench(rig, n=100):
    t0 = time.perf_counter()
    for _ in range(n):
        rig.evaluate()
    return (time.perf_counter() - t0) / n
