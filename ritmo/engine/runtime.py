"""High level wrapper around a compiled rig program."""
import math

import numpy as np

from .compiler import Compiler
from . import vm


class RigProgram:
    def __init__(self, path):
        self.path = path
        c = Compiler(path)
        prog = c.compile()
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

    def reset(self):
        self.V = self.V0.copy()
        self.G = self.G0.copy()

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

    def run(self, settle=True):
        """settle=True iterates dependency cycles to their fixed point (exact pose);
        settle=False runs them once against the previous evaluation (interactive speed)."""
        P, V, G, D, I = self.P, self.V, self.G, self.D, self.I
        iters = self.CYCLE_ITERS if settle else 1
        pc = 0
        for a, b in self.segments:
            if a > pc:
                vm.run(P, V, G, D, I, pc, a)
            for _ in range(iters):
                vm.run(P, V, G, D, I, a, b)
            pc = b
        if pc < len(P):
            vm.run(P, V, G, D, I, pc, len(P))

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
