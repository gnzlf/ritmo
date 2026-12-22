"""Matrix math using Maya's conventions.

* Row vectors: p' = p @ M, translation lives in row 3.
* Angles in radians (Maya internal units).
* rotateOrder ints follow Maya: 0=xyz 1=yzx 2=zxy 3=xzy 4=yxz 5=zyx.
  For order "xyz" the matrix is Rx @ Ry @ Rz (X is applied first).
"""
import math
import numpy as np

ORDERS = ["xyz", "yzx", "zxy", "xzy", "yxz", "zyx"]
IDENTITY = np.identity(4)


def ident():
    return np.identity(4)


def rot_x(a):
    c, s = math.cos(a), math.sin(a)
    m = np.identity(4)
    m[1, 1] = c; m[1, 2] = s
    m[2, 1] = -s; m[2, 2] = c
    return m


def rot_y(a):
    c, s = math.cos(a), math.sin(a)
    m = np.identity(4)
    m[0, 0] = c; m[0, 2] = -s
    m[2, 0] = s; m[2, 2] = c
    return m


def rot_z(a):
    c, s = math.cos(a), math.sin(a)
    m = np.identity(4)
    m[0, 0] = c; m[0, 1] = s
    m[1, 0] = -s; m[1, 1] = c
    return m


_AX = {"x": rot_x, "y": rot_y, "z": rot_z}


def euler_to_mat(r, order=0):
    o = ORDERS[int(order)]
    vals = {"x": r[0], "y": r[1], "z": r[2]}
    m = _AX[o[0]](vals[o[0]])
    m = m @ _AX[o[1]](vals[o[1]])
    m = m @ _AX[o[2]](vals[o[2]])
    return m


def translate_mat(t):
    m = np.identity(4)
    m[3, 0:3] = t[0], t[1], t[2]
    return m


def scale_mat(s):
    m = np.identity(4)
    m[0, 0], m[1, 1], m[2, 2] = s[0], s[1], s[2]
    return m


def shear_mat(sh):
    m = np.identity(4)
    m[1, 0] = sh[0]  # xy
    m[2, 0] = sh[1]  # xz
    m[2, 1] = sh[2]  # yz
    return m


def rot3_to_euler(m3, order=0):
    """Decompose a pure 3x3 rotation (row-vector convention) into euler angles."""
    o = ORDERS[int(order)]
    # We solve generically: the matrix for order abc is Ra@Rb@Rc.
    # Work on the column-vector equivalent R = m3.T = Rc'Rb'Ra' (standard form)
    # and use a mapping trick: permute axes so the order becomes xyz.
    idx = {"x": 0, "y": 1, "z": 2}
    i, j, k = idx[o[0]], idx[o[1]], idx[o[2]]
    parity = 1.0 if (j - i) % 3 == 1 else -1.0
    R = m3  # row-vector matrix; for xyz order: R = Rx@Ry@Rz
    # For row-vector xyz: R[0,2] = -sin(y) * ... derive using standard formulas on permuted matrix.
    P = np.zeros((3, 3))
    P[0, i] = 1; P[1, j] = 1; P[2, k] = 1
    Rp = P @ R @ P.T
    # Rp now corresponds to order "xyz" with sign-flipped middle/outer angles when parity<0.
    sy = -Rp[0, 2] * parity
    sy = max(-1.0, min(1.0, sy))
    b = math.asin(sy)
    if abs(sy) < 0.9999999:
        a = math.atan2(Rp[1, 2] * parity, Rp[2, 2])
        c = math.atan2(Rp[0, 1] * parity, Rp[0, 0])
    else:
        a = math.atan2(-Rp[2, 1] * parity, Rp[1, 1])
        c = 0.0
    out = [0.0, 0.0, 0.0]
    out[i] = a
    out[j] = b
    out[k] = c
    return out


def normalize_rows(m3):
    n = np.linalg.norm(m3, axis=1)
    n[n == 0] = 1.0
    return m3 / n[:, None]


def decompose(m, order=0):
    """Returns (translate, euler, scale) for a TRS matrix (row-vector, S@R@T)."""
    t = m[3, 0:3].copy()
    m3 = m[0:3, 0:3]
    s = np.linalg.norm(m3, axis=1)
    if np.linalg.det(m3) < 0:
        s[0] = -s[0]
    s_safe = np.where(np.abs(s) < 1e-12, 1.0, s)
    r3 = m3 / s_safe[:, None]
    return t, rot3_to_euler(r3, order), s


def compose(t=(0, 0, 0), r=(0, 0, 0), s=(1, 1, 1), order=0):
    return scale_mat(s) @ euler_to_mat(r, order) @ translate_mat(t)


# ---------------------------------------------------------------- quaternions
# (x, y, z, w); conversions consistent with row-vector rotation matrices.

def mat_to_quat(m):
    r = normalize_rows(np.array(m[0:3, 0:3], dtype=float))
    R = r.T  # column-vector form
    tr = R[0, 0] + R[1, 1] + R[2, 2]
    if tr > 0:
        S = math.sqrt(tr + 1.0) * 2
        w = 0.25 * S
        x = (R[2, 1] - R[1, 2]) / S
        y = (R[0, 2] - R[2, 0]) / S
        z = (R[1, 0] - R[0, 1]) / S
    elif R[0, 0] > R[1, 1] and R[0, 0] > R[2, 2]:
        S = math.sqrt(1.0 + R[0, 0] - R[1, 1] - R[2, 2]) * 2
        w = (R[2, 1] - R[1, 2]) / S
        x = 0.25 * S
        y = (R[0, 1] + R[1, 0]) / S
        z = (R[0, 2] + R[2, 0]) / S
    elif R[1, 1] > R[2, 2]:
        S = math.sqrt(1.0 + R[1, 1] - R[0, 0] - R[2, 2]) * 2
        w = (R[0, 2] - R[2, 0]) / S
        x = (R[0, 1] + R[1, 0]) / S
        y = 0.25 * S
        z = (R[1, 2] + R[2, 1]) / S
    else:
        S = math.sqrt(1.0 + R[2, 2] - R[0, 0] - R[1, 1]) * 2
        w = (R[1, 0] - R[0, 1]) / S
        x = (R[0, 2] + R[2, 0]) / S
        y = (R[1, 2] + R[2, 1]) / S
        z = 0.25 * S
    return np.array([x, y, z, w])


def quat_to_mat(q):
    x, y, z, w = q
    n = math.sqrt(x * x + y * y + z * z + w * w) or 1.0
    x, y, z, w = x / n, y / n, z / n, w / n
    R = np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ])
    m = np.identity(4)
    m[0:3, 0:3] = R.T
    return m


def quat_slerp(a, b, t):
    a = np.asarray(a, float); b = np.asarray(b, float)
    d = float(np.dot(a, b))
    if d < 0:
        b = -b; d = -d
    if d > 0.9995:
        r = a + t * (b - a)
        return r / np.linalg.norm(r)
    th = math.acos(d)
    s = math.sin(th)
    return (math.sin((1 - t) * th) / s) * a + (math.sin(t * th) / s) * b


def quat_blend(quats, weights):
    """Weighted average of quaternions (sign-aligned to first)."""
    acc = np.zeros(4)
    ref = None
    for q, w in zip(quats, weights):
        q = np.asarray(q, float)
        if ref is None:
            ref = q
        if np.dot(ref, q) < 0:
            q = -q
        acc += q * w
    n = np.linalg.norm(acc)
    if n < 1e-12:
        return np.array([0, 0, 0, 1.0])
    return acc / n


def axis_angle_mat(axis, angle):
    """Rotation about axis (row-vector convention: p @ M rotates p by +angle)."""
    a = np.asarray(axis, float)
    n = np.linalg.norm(a)
    if n < 1e-12:
        return np.identity(4)
    a = a / n
    s = math.sin(angle / 2)
    return quat_to_mat([a[0] * s, a[1] * s, a[2] * s, math.cos(angle / 2)])


def rotation_between(u, v):
    u = np.asarray(u, float); v = np.asarray(v, float)
    nu, nv = np.linalg.norm(u), np.linalg.norm(v)
    if nu < 1e-12 or nv < 1e-12:
        return np.identity(4)
    u = u / nu; v = v / nv
    c = np.cross(u, v)
    d = float(np.dot(u, v))
    if np.linalg.norm(c) < 1e-9:
        if d > 0:
            return np.identity(4)
        perp = np.cross(u, [1, 0, 0])
        if np.linalg.norm(perp) < 1e-6:
            perp = np.cross(u, [0, 1, 0])
        return axis_angle_mat(perp, math.pi)
    return axis_angle_mat(c, math.atan2(np.linalg.norm(c), d))


def inv(m):
    try:
        return np.linalg.inv(m)
    except np.linalg.LinAlgError:
        return np.identity(4)


def as_mat(v):
    if v is None:
        return np.identity(4)
    a = np.asarray(v, dtype=float)
    if a.shape == (4, 4):
        return a
    if a.size == 16:
        return a.reshape(4, 4)
    return np.identity(4)


def euler_closest(m3, order, prev):
    """Euler angles of rotation m3 closest to prev (radians): of the two equivalent solutions (first and last axes
    + 180, the middle one 180 - b) and their whole turns, the nearest. Keeps a rotation continuous past 180 degrees
    while it is dragged, like Maya (rx goes on to 270, 360... instead of jumping to -90)."""
    import math as _m
    o = ORDERS[int(order)]
    idx = {"x": 0, "y": 1, "z": 2}
    i, j, k = idx[o[0]], idx[o[1]], idx[o[2]]
    e = np.array(rot3_to_euler(m3, order), float)
    alt = e.copy()
    alt[i] += _m.pi; alt[k] += _m.pi; alt[j] = _m.pi - e[j]
    prev = np.asarray(prev, float)
    best, bd = None, None
    for cand in (e, alt):
        c = cand + 2 * _m.pi * np.round((prev - cand) / (2 * _m.pi))
        d = float(np.sum((c - prev) ** 2))
        if bd is None or d < bd - 1e-12:
            best, bd = c, d
    return best
