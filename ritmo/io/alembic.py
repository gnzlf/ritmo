"""Pure-Python Alembic (Ogawa) reader: polygon meshes, transforms (animated) and cameras.

Ogawa layout: groups (child offset tables) and data blocks. AbcCoreOgawa stores, per object, a compound
property group, the child object groups and a header block; property samples are data blocks prefixed
with a 16-byte digest. Only what toolanim needs is decoded: PolyMesh (P, faces, uv, N, face sets),
Xform (.ops/.vals/.inherits) and Camera (.core), with time samplings for animation.
"""
import math
import os
import struct

import numpy as np

DATA_BIT = 0x8000000000000000
POD = {0: ("?", 1), 1: ("B", 1), 2: ("b", 1), 3: ("H", 2), 4: ("h", 2), 5: ("I", 4), 6: ("i", 4), 7: ("Q", 8),
       8: ("q", 8), 9: ("e", 2), 10: ("f", 4), 11: ("d", 8), 12: ("s", 1), 13: ("s", 4)}
NP_POD = {0: np.bool_, 1: np.uint8, 2: np.int8, 3: np.uint16, 4: np.int16, 5: np.uint32, 6: np.int32, 7: np.uint64,
          8: np.int64, 9: np.float16, 10: np.float32, 11: np.float64}
ACYCLIC = 1.7976931348623157e308 / 32.0


class Ogawa:
    def __init__(self, path):
        with open(path, "rb") as f:
            self.d = f.read()
        if self.d[:5] != b"Ogawa":
            raise ValueError("not an Alembic Ogawa file (HDF5 Alembic is not supported)")
        self.root = struct.unpack_from("<Q", self.d, 8)[0]

    def group(self, off):
        if off == 0:
            return []
        n = struct.unpack_from("<Q", self.d, off)[0]
        return list(struct.unpack_from("<%dQ" % n, self.d, off + 8)) if n else []

    def data(self, off):
        off &= ~DATA_BIT
        if off == 0:
            return b""
        n = struct.unpack_from("<Q", self.d, off)[0]
        return self.d[off + 8:off + 8 + n]


def _is_data(off):
    return bool(off & DATA_BIT)


class _Buf:
    def __init__(self, b):
        self.b = b; self.p = 0

    def u(self, hint):
        fmt, n = {0: ("B", 1), 1: ("H", 2), 2: ("I", 4)}[hint]
        v = struct.unpack_from("<" + fmt, self.b, self.p)[0]; self.p += n
        return v

    def u32(self):
        v = struct.unpack_from("<I", self.b, self.p)[0]; self.p += 4
        return v

    def s(self, n):
        v = self.b[self.p:self.p + n].decode("utf-8", "replace"); self.p += n
        return v


def _parse_meta(s):
    out = {}
    for kv in s.split(";"):
        if "=" in kv:
            k, v = kv.split("=", 1)
            out[k] = v
    return out


class Prop:
    __slots__ = ("name", "ptype", "pod", "extent", "tsi", "nsamples", "first", "last", "meta", "off", "children", "homog")

    def __repr__(self):
        return "Prop(%s, type %d, pod %d, extent %d, samples %d)" % (self.name, self.ptype, self.pod, self.extent, self.nsamples)


class Obj:
    def __init__(self, name, meta, off, parent=None):
        self.name = name; self.meta = meta; self.off = off; self.parent = parent
        self.children = []; self.props = None

    @property
    def schema(self):
        return self.meta.get("schema", "")

    @property
    def path(self):
        return (self.parent.path + "/" + self.name) if self.parent is not None and self.parent.name else "/" + self.name


class Archive:
    def __init__(self, path):
        self.og = Ogawa(path)
        top = self.og.group(self.og.root)
        self.top = top
        self.indexed_meta = self._indexed_meta(top[5]) if len(top) > 5 else [""]
        self.time_samplings = self._time_samplings(top[4]) if len(top) > 4 else [(1.0, [0.0], False)]
        self.root = Obj("", {}, top[2])
        self._load_object(self.root)

    # ---- archive level
    def _indexed_meta(self, off):
        b = _Buf(self.og.data(off)); out = [""]
        while b.p < len(b.b):
            n = b.b[b.p]; b.p += 1
            out.append(b.s(n))
        return out

    def _time_samplings(self, off):
        raw = self.og.data(off); p = 0; out = []
        while p < len(raw):
            max_sample, tpc, n = struct.unpack_from("<IdI", raw, p); p += 16
            times = list(struct.unpack_from("<%dd" % n, raw, p)); p += 8 * n
            out.append((tpc, times, tpc >= ACYCLIC * 0.99))
        return out or [(1.0, [0.0], False)]

    def sample_time(self, tsi, index):
        tpc, times, acyclic = self.time_samplings[tsi] if tsi < len(self.time_samplings) else (1.0, [0.0], False)
        if acyclic:
            return times[min(index, len(times) - 1)]
        n = len(times)
        cycle, k = divmod(index, n)
        return times[k] + cycle * tpc

    def sample_index(self, prop, t):
        """Nearest-floor sample index for time t (seconds) plus blend factor to the next sample."""
        n = prop.nsamples
        if n <= 1:
            return 0, 0, 0.0
        lo, hi = 0, n - 1
        if t <= self.sample_time(prop.tsi, 0):
            return 0, 0, 0.0
        if t >= self.sample_time(prop.tsi, n - 1):
            return n - 1, n - 1, 0.0
        while hi - lo > 1:
            m = (lo + hi) // 2
            if self.sample_time(prop.tsi, m) <= t:
                lo = m
            else:
                hi = m
        t0 = self.sample_time(prop.tsi, lo); t1 = self.sample_time(prop.tsi, hi)
        return lo, hi, (t - t0) / (t1 - t0) if t1 > t0 else 0.0

    # ---- objects / properties
    def _load_object(self, obj):
        kids = self.og.group(obj.off)
        if not kids:
            obj.props = {}
            return
        obj.props = self._load_compound(kids[0]) if not _is_data(kids[0]) else {}
        headers = self.og.data(kids[-1]) if _is_data(kids[-1]) else b""
        hb = _Buf(headers[:-32] if len(headers) >= 32 else headers)
        idx = 1
        while hb.p < len(hb.b):
            name = hb.s(hb.u32())
            mi = hb.b[hb.p]; hb.p += 1
            meta = hb.s(hb.u32()) if mi == 0xff else (self.indexed_meta[mi] if mi < len(self.indexed_meta) else "")
            if idx >= len(kids) - 1:
                break
            child = Obj(name, _parse_meta(meta), kids[idx], obj)
            obj.children.append(child)
            idx += 1
            self._load_object(child)

    def _load_compound(self, off):
        kids = self.og.group(off)
        if not kids:
            return {}
        hb = _Buf(self.og.data(kids[-1]))
        props = {}
        i = 0
        while hb.p < len(hb.b) and i < len(kids) - 1:
            info = hb.u32()
            p = Prop()
            p.ptype = info & 0x3
            hint = (info & 0xc) >> 2
            p.pod = p.extent = p.tsi = 0; p.nsamples = 0; p.first = p.last = 0; p.homog = False
            if p.ptype != 0:
                p.pod = (info & 0xf0) >> 4
                p.homog = bool(info & 0x400)
                p.extent = (info & 0xff000) >> 12
                p.nsamples = hb.u(hint)
                if info & 0x200:
                    p.first = hb.u(hint); p.last = hb.u(hint)
                elif info & 0x800:
                    p.first = 0; p.last = 0
                else:
                    p.first = 1; p.last = p.nsamples - 1
                if info & 0x100:
                    p.tsi = hb.u(hint)
            p.name = hb.s(hb.u(hint))
            mi = (info & 0xff00000) >> 20
            p.meta = _parse_meta(hb.s(hb.u(hint)) if mi == 0xff else (self.indexed_meta[mi] if mi < len(self.indexed_meta) else ""))
            p.off = kids[i]
            p.children = self._load_compound(p.off) if p.ptype == 0 and not _is_data(p.off) else None
            props[p.name] = p
            i += 1
        return props

    def _stored_index(self, p, index):
        if index < p.first:
            return 0
        if index > p.last:
            return p.last - p.first + 1 if p.last >= p.first and p.nsamples > 1 else 0
        return index - p.first + 1 if p.nsamples > 1 else 0

    def read(self, p, index=0):
        """Sample `index` of a scalar / array property as a numpy array (strings as list)."""
        if p is None:
            return None
        if p.nsamples == 0:
            return None
        si = self._stored_index(p, min(index, max(p.nsamples - 1, 0)))
        kids = self.og.group(p.off)
        if p.ptype == 1:      # scalar: one data block per stored sample
            if si >= len(kids):
                si = len(kids) - 1
            raw = self.og.data(kids[si])[16:]
        else:                 # array: (data, dims) pairs
            k = 2 * si
            if k >= len(kids):
                k = len(kids) - 2
            raw = self.og.data(kids[k])[16:] if self.og.data(kids[k]) else b""
        if p.pod in (12, 13):
            return [x.decode("utf-8", "replace") for x in raw.split(b"\0") if x]
        arr = np.frombuffer(raw, NP_POD[p.pod])
        if p.extent > 1:
            arr = arr[:len(arr) // p.extent * p.extent].reshape(-1, p.extent)
        return arr

    def walk(self, obj=None, depth=0):
        obj = obj or self.root
        yield obj, depth
        for c in obj.children:
            yield from self.walk(c, depth + 1)


def dump(path):
    a = Archive(path)
    for o, d in a.walk():
        print("  " * d + "%s [%s]" % (o.name or "/", o.schema))
        def show(props, ind):
            for n, p in (props or {}).items():
                print("  " * (d + ind) + "- " + repr(p))
                if p.children:
                    show(p.children, ind + 1)
        show(o.props, 1)
