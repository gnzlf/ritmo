"""python tests/abc_compare.py a.abc b.abc [tolerance] : are two Alembic files the same?

Compares the object tree (names, schemas), every property (name, type, sample count, metadata) and every sample
of every property: exact for text / integers (topology, UV indices, visibility), within tolerance for floats
(points, matrices, UVs). Prints the differences and a summary; exit code 0 when they match.
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from ritmo.io.alembic import Archive  # noqa: E402


def props_of(arc):
    """{(object path, property path): Prop}"""
    out, objs = {}, {}

    def walk_props(path, props, prefix):
        for n, p in (props or {}).items():
            k = prefix + "/" + n
            out[(path, k)] = p
            if p.children:
                walk_props(path, p.children, k)
    for o, _d in arc.walk():
        objs[o.path] = o.schema
        walk_props(o.path, o.props, "")
    return objs, out


def compare(pa, pb, tol=1e-4, show=40):
    A, B = Archive(pa), Archive(pb)
    oa, ra = props_of(A)
    ob, rb = props_of(B)
    diffs = []
    for k in sorted(set(oa) | set(ob)):
        if k not in oa or k not in ob:
            diffs.append("object %s only in %s" % (k, "A" if k in oa else "B"))
        elif oa[k] != ob[k]:
            diffs.append("object %s schema %s vs %s" % (k, oa[k], ob[k]))
    worst = {}
    nsamples = 0
    for k in sorted(set(ra) | set(rb)):
        if k not in ra or k not in rb:
            diffs.append("property %s %s only in %s" % (k[0], k[1], "A" if k in ra else "B"))
            continue
        a, b = ra[k], rb[k]
        if a.ptype == 0:
            continue
        if (a.pod, a.extent, a.ptype) != (b.pod, b.extent, b.ptype):
            diffs.append("property %s %s type differs" % k); continue
        if a.nsamples != b.nsamples:
            diffs.append("property %s %s: %d samples vs %d" % (k[0], k[1], a.nsamples, b.nsamples)); continue
        if a.meta != b.meta:
            diffs.append("property %s %s metadata %s vs %s" % (k[0], k[1], a.meta, b.meta))
        for i in range(a.nsamples):
            va, vb = A.read(a, i), B.read(b, i)
            nsamples += 1
            if isinstance(va, list) or isinstance(vb, list):
                if va != vb:
                    diffs.append("property %s %s sample %d: text differs" % (k[0], k[1], i))
                continue
            if va is None or vb is None or np.shape(va) != np.shape(vb):
                diffs.append("property %s %s sample %d: size %s vs %s" % (k[0], k[1], i, np.shape(va), np.shape(vb)))
                break
            if va.dtype.kind in "iub":
                if not np.array_equal(va, vb):
                    diffs.append("property %s %s sample %d: values differ" % (k[0], k[1], i))
                    break
            elif va.size:
                d = float(np.nanmax(np.abs(va.astype(float) - vb.astype(float))))
                if d > worst.get(k, (0, 0))[0]:
                    worst[k] = (d, i)
    for k, (d, i) in sorted(worst.items(), key=lambda x: -x[1][0]):
        if d > tol:
            diffs.append("property %s %s: max difference %.6g (sample %d)" % (k[0], k[1], d, i))
    print("objects %d / %d, properties %d / %d, samples compared %d" % (len(oa), len(ob), len(ra), len(rb), nsamples))
    top = sorted(worst.items(), key=lambda x: -x[1][0])[:5]
    for k, (d, i) in top:
        print("  largest float difference: %.3g  %s %s (sample %d)" % (d, k[0], k[1], i))
    for d in diffs[:show]:
        print("DIFF", d)
    if len(diffs) > show:
        print("... %d more" % (len(diffs) - show))
    print("SAME" if not diffs else "%d DIFFERENCES" % len(diffs))
    return not diffs


if __name__ == "__main__":
    ok = compare(sys.argv[1], sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else 1e-4)
    sys.exit(0 if ok else 1)
