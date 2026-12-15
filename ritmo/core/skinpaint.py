"""Maya's Paint Skin Weights brush on weight rows ({influence: weight} per vertex).

Modes as in Maya: replace (toward the value), add, scale (multiply), smooth (toward the 1-ring average).
Normalization is Maya's "interactive": the painted influence gets its weight and the other unlocked influences
of the vertex are scaled so the row adds up to 1; locked influences never change. A vertex whose only unlocked
influence is the painted one cannot lose weight (Maya: there is nothing to give it to)."""

MODES = ("replace", "add", "scale", "smooth")


def _normalize(row, j, target, locked):
    if j in locked:
        return row
    lsum = sum(w for k, w in row.items() if k in locked and k != j)
    top = max(0.0, 1.0 - lsum)
    target = min(max(target, 0.0), top)
    others = {k: w for k, w in row.items() if k != j and k not in locked and w > 0.0}
    osum = sum(others.values())
    remain = top - target
    out = {k: w for k, w in row.items() if k in locked}
    if osum > 1e-12:
        f = remain / osum
        for k, w in others.items():
            out[k] = w * f
    elif remain > 1e-9:
        return row                  # nothing to hand the rest of the weight to
    out[j] = target
    return {k: w for k, w in out.items() if w > 1e-12}


def paint(rows, j, mode, value, strengths, locked=(), neighbors=None, all_rows=None):
    """New rows of the touched vertices. rows / strengths: {vertex: row} / {vertex: 0..1 (opacity x falloff)};
    smooth needs neighbors(v) -> vertex ids and all_rows(ids) -> {vertex: row} for the ring outside `rows`."""
    locked = set(locked)
    out = {}
    if mode == "smooth":
        ring_ids = set()
        for v in rows:
            ring_ids.update(int(x) for x in neighbors(v))
        ring = dict(all_rows([x for x in ring_ids if x not in rows])) if all_rows else {}
        ring.update(rows)
        for v, row in rows.items():
            s = strengths.get(v, 0.0)
            nb = [int(x) for x in neighbors(v)]
            if s <= 0.0 or not nb:
                continue
            avg = {}
            for x in nb:
                for k, w in ring.get(x, {}).items():
                    avg[k] = avg.get(k, 0.0) + w / len(nb)
            new = {k: row.get(k, 0.0) * (1 - s) + avg.get(k, 0.0) * s for k in set(row) | set(avg)}
            for k in locked:                      # locked influences keep their weight
                if k in row or k in new:
                    new[k] = row.get(k, 0.0)
            lsum = sum(w for k, w in new.items() if k in locked)
            usum = sum(w for k, w in new.items() if k not in locked)
            if usum > 1e-12:
                f = max(0.0, 1.0 - lsum) / usum
                new = {k: (w if k in locked else w * f) for k, w in new.items()}
            out[v] = {k: w for k, w in new.items() if w > 1e-12}
        return out
    for v, row in rows.items():
        s = strengths.get(v, 0.0)
        if s <= 0.0:
            continue
        old = row.get(j, 0.0)
        if mode == "replace":
            t = old + (value - old) * s
        elif mode == "add":
            t = old + value * s
        elif mode == "scale":
            t = old * (1.0 - (1.0 - value) * s)
        else:
            raise ValueError("unknown paint mode %r" % mode)
        new = _normalize(row, j, t, locked)
        if new is not row:
            out[v] = new
    return out


def flood(rows, j, mode, value, locked=(), neighbors=None, all_rows=None):
    """Maya's Flood: the brush at full strength on every given vertex."""
    return paint(rows, j, mode, value, {v: 1.0 for v in rows}, locked, neighbors, all_rows)
