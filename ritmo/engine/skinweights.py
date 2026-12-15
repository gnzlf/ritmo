"""Skin weights of a compiled rig: read them, rewrite them (paint), find which display mesh a skinCluster drives.

The SKIN op keeps its weights as CSR rows in the program's I / D arrays:
args = [gin, gout, nv, geomMatrix, method, envelope, ninfl, rowptr, cols, vals, (matrix, bindPre) * ninfl].
Edited weights get their own block at the end of I / D (with room to grow) and the op is pointed at it."""
import numpy as np

from .vm import OP

_A_NV, _A_NINFL, _A_RP, _A_CO, _A_VO = 2, 6, 7, 8, 9


def _args(prog, start):
    return start + 2


def skins(prog):
    """[{name, gi, start, influences, nv, mesh}] for every SKIN op; mesh = display mesh index it ends in (or None)."""
    c = prog.compiler
    P = prog.P
    code = OP["SKIN"]
    out = []
    starts = c.prog.starts
    owners = c.prog.owners
    seen_owner = {}
    for i, s in enumerate(starts):
        if P[s] != code:
            continue
        a = s + 2
        name = owners[i] if i < len(owners) else None
        if name not in c.nodes:
            continue
        k = seen_owner.get(name, 0)
        seen_owner[name] = k + 1
        gis = c.nodes[name]["data"].get("geoIndices", [0])
        gi = gis[k] if k < len(gis) else k
        if name not in c.nodes or c.nodes[name]["type"] != "skinCluster":
            continue
        out.append({"name": name, "gi": gi, "start": s, "influences": list(c.nodes[name]["data"]["influences"]),
                    "nv": int(P[a + _A_NV]), "mesh": None})
    # display mesh each skin ends in: walk from the shown mesh up its deformer chain
    by_name = {(e["name"], e["gi"]): e for e in out}
    for mi, d in enumerate(c.data.get("display", [])):
        node = d.get("node")
        seen = 0
        plug = "inMesh"
        while node and seen < 200:
            seen += 1
            src = c.incoming.get((node, plug, -1))
            if src is None:
                break
            sn, sp = src[0], src[1]
            t = c.nodes.get(sn, {}).get("type")
            if sp.startswith("outputGeometry["):
                gi = int(sp[15:sp.index("]")])
                e = by_name.get((sn, gi))
                if e is not None and t == "skinCluster":
                    if e["mesh"] is None and e["nv"] == d["geo"]["n"]:
                        e["mesh"] = mi
                    break
                node, plug = sn, "input[%d].inputGeometry" % gi
            elif t == "groupParts":
                node, plug = sn, "inputGeometry"
            elif t in ("mesh",):
                node, plug = sn, "inMesh"
            else:
                break
    return out


def get(prog, start):
    """(rowptr, cols, vals) copies of a SKIN op's weights."""
    a = start + 2
    nv = int(prog.P[a + _A_NV])
    rp, co, vo = int(prog.P[a + _A_RP]), int(prog.P[a + _A_CO]), int(prog.P[a + _A_VO])
    rowptr = prog.I[rp:rp + nv + 1].astype(np.int64)
    nnz = int(rowptr[-1])
    return rowptr - 0, prog.I[co:co + nnz].astype(np.int64).copy(), prog.D[vo:vo + nnz].astype(float).copy()


def influence_weights(prog, start, j):
    """(nv,) weights of influence j."""
    rowptr, cols, vals = get(prog, start)
    nv = len(rowptr) - 1
    w = np.zeros(nv)
    rows = np.repeat(np.arange(nv), np.diff(rowptr))
    m = cols == j
    w[rows[m]] = vals[m]
    return w


def rows(prog, start, verts):
    """{vertex: {influence: weight}} of some vertices."""
    a = start + 2
    rp, co, vo = int(prog.P[a + _A_RP]), int(prog.P[a + _A_CO]), int(prog.P[a + _A_VO])
    I, D = prog.I, prog.D
    out = {}
    for v in verts:
        b, e = int(I[rp + v]), int(I[rp + v + 1])
        out[int(v)] = {int(I[co + k]): float(D[vo + k]) for k in range(b, e)}
    return out


def set_rows(prog, start, new_rows):
    """Replace the weights of some vertices: new_rows {vertex: {influence: weight}} (zeros dropped)."""
    if not new_rows:
        return
    rowptr, cols, vals = get(prog, start)
    nv = len(rowptr) - 1
    counts = np.diff(rowptr).copy()
    for v, r in new_rows.items():
        counts[v] = sum(1 for w in r.values() if w > 0.0)
    nrp = np.zeros(nv + 1, np.int64)
    nrp[1:] = np.cumsum(counts)
    nnz = int(nrp[-1])
    nco = np.empty(nnz, np.int64); nvo = np.empty(nnz)
    # unchanged rows: copied in blocks
    keep = np.ones(nv, bool)
    keep[list(new_rows.keys())] = False
    src_rows = np.repeat(np.arange(nv), np.diff(rowptr))
    km = keep[src_rows]
    dst = nrp[src_rows[km]] + (np.arange(len(src_rows))[km] - rowptr[src_rows[km]])
    nco[dst] = cols[km]; nvo[dst] = vals[km]
    for v, r in new_rows.items():
        items = sorted((int(j), float(w)) for j, w in r.items() if w > 0.0)
        b = nrp[v]
        for k, (j, w) in enumerate(items):
            nco[b + k] = j; nvo[b + k] = w
    _store(prog, start, nrp, nco, nvo)


def _store(prog, start, rowptr, cols, vals):
    a = start + 2
    nv = len(rowptr) - 1
    nnz = len(cols)
    blocks = prog.__dict__.setdefault("_skin_blocks", {})
    blk = blocks.get(start)
    need_i = nv + 1 + nnz
    if blk is None or blk[1] < need_i or blk[3] < nnz:
        cap = nnz + max(nnz // 4, 1024)
        io = len(prog.I); do = len(prog.D)
        prog.I = np.concatenate([prog.I, np.zeros(nv + 1 + cap, prog.I.dtype)])
        prog.D = np.concatenate([prog.D, np.zeros(cap, prog.D.dtype)])
        blk = blocks[start] = (io, nv + 1 + cap, do, cap)
    io, _icap, do, _dcap = blk
    prog.I[io:io + nv + 1] = rowptr
    prog.I[io + nv + 1:io + nv + 1 + nnz] = cols
    prog.D[do:do + nnz] = vals
    prog.P[a + _A_RP] = io
    prog.P[a + _A_CO] = io + nv + 1
    prog.P[a + _A_VO] = do
    prog._last_in = None          # next run is a full one
