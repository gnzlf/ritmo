"""Files a scene points to that are somewhere else on this computer (another PC: other drive letter, other user
folder, project copied elsewhere). Used when a scene or a Maya shot is opened."""
import os
import string


def _parts(path):
    return [p for p in str(path).replace("\\", "/").split("/") if p]


def _ancestors(d):
    out = []
    d = os.path.abspath(d)
    while True:
        out.append(d)
        up = os.path.dirname(d)
        if up == d:
            break
        d = up
    return out


def find(path, near=(), rel=None):
    """path if it exists; else the same file found by: rel (saved relative to `near[0]`), the user's home folder
    (C:/Users/<someone else>/...), the folders in `near` and their parents, any drive letter. None if not found."""
    if not path:
        return None
    if os.path.exists(path):
        return path
    near = [n for n in near if n]
    if rel and near:
        cand = os.path.normpath(os.path.join(near[0], rel))
        if os.path.exists(cand):
            return cand
    parts = _parts(path)
    if len(parts) >= 3 and parts[1].lower() == "users":          # someone else's home: this user's home
        cand = os.path.join(os.path.expanduser("~"), *parts[3:])
        if os.path.exists(cand):
            return cand
    for n in near:                                                # next to the scene
        cand = os.path.join(n, parts[-1]) if parts else None
        if cand and os.path.exists(cand):
            return cand
    roots = []
    for n in near:
        for a in _ancestors(n):
            if a not in roots:
                roots.append(a)
    roots += ["%s:\\" % c for c in string.ascii_uppercase if os.path.exists("%s:\\" % c)] if os.name == "nt" else ["/"]
    for k in range(1, max(1, len(parts) - 1)):                    # longest tail first: the closest match
        tail = parts[k:]
        for r in roots:
            cand = os.path.join(r, *tail)
            if os.path.exists(cand):
                return cand
    return None


def relative(path, base):
    """path relative to base, or None (another drive)."""
    try:
        return os.path.relpath(path, base)
    except (ValueError, TypeError):
        return None
