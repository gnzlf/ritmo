"""numba math kernels (row-vector matrices, Maya conventions, radians)."""
import math
import numpy as np
from numba import njit

ORD = np.array([[0, 1, 2], [1, 2, 0], [2, 0, 1], [0, 2, 1], [1, 0, 2], [2, 1, 0]], dtype=np.int64)


@njit(cache=True, error_model='numpy')
def getm(V, o):
    M = np.empty((4, 4))
    for i in range(4):
        for j in range(4):
            M[i, j] = V[o + i * 4 + j]
    return M


@njit(cache=True, error_model='numpy')
def setm(V, o, M):
    for i in range(4):
        for j in range(4):
            V[o + i * 4 + j] = M[i, j]


@njit(cache=True, error_model='numpy')
def getv(V, o):
    return np.array([V[o], V[o + 1], V[o + 2]])


@njit(cache=True, error_model='numpy')
def setv(V, o, v):
    V[o] = v[0]; V[o + 1] = v[1]; V[o + 2] = v[2]


@njit(cache=True, error_model='numpy')
def ident():
    return np.eye(4)


@njit(cache=True, error_model='numpy')
def mm(A, B):
    C = np.zeros((4, 4))
    for i in range(4):
        for k in range(4):
            a = A[i, k]
            if a != 0.0:
                for j in range(4):
                    C[i, j] += a * B[k, j]
    return C


@njit(cache=True, error_model='numpy')
def inv4(m):
    a = m.ravel()
    inv = np.empty(16)
    inv[0] = a[5]*a[10]*a[15]-a[5]*a[11]*a[14]-a[9]*a[6]*a[15]+a[9]*a[7]*a[14]+a[13]*a[6]*a[11]-a[13]*a[7]*a[10]
    inv[4] = -a[4]*a[10]*a[15]+a[4]*a[11]*a[14]+a[8]*a[6]*a[15]-a[8]*a[7]*a[14]-a[12]*a[6]*a[11]+a[12]*a[7]*a[10]
    inv[8] = a[4]*a[9]*a[15]-a[4]*a[11]*a[13]-a[8]*a[5]*a[15]+a[8]*a[7]*a[13]+a[12]*a[5]*a[11]-a[12]*a[7]*a[9]
    inv[12] = -a[4]*a[9]*a[14]+a[4]*a[10]*a[13]+a[8]*a[5]*a[14]-a[8]*a[6]*a[13]-a[12]*a[5]*a[10]+a[12]*a[6]*a[9]
    inv[1] = -a[1]*a[10]*a[15]+a[1]*a[11]*a[14]+a[9]*a[2]*a[15]-a[9]*a[3]*a[14]-a[13]*a[2]*a[11]+a[13]*a[3]*a[10]
    inv[5] = a[0]*a[10]*a[15]-a[0]*a[11]*a[14]-a[8]*a[2]*a[15]+a[8]*a[3]*a[14]+a[12]*a[2]*a[11]-a[12]*a[3]*a[10]
    inv[9] = -a[0]*a[9]*a[15]+a[0]*a[11]*a[13]+a[8]*a[1]*a[15]-a[8]*a[3]*a[13]-a[12]*a[1]*a[11]+a[12]*a[3]*a[9]
    inv[13] = a[0]*a[9]*a[14]-a[0]*a[10]*a[13]-a[8]*a[1]*a[14]+a[8]*a[2]*a[13]+a[12]*a[1]*a[10]-a[12]*a[2]*a[9]
    inv[2] = a[1]*a[6]*a[15]-a[1]*a[7]*a[14]-a[5]*a[2]*a[15]+a[5]*a[3]*a[14]+a[13]*a[2]*a[7]-a[13]*a[3]*a[6]
    inv[6] = -a[0]*a[6]*a[15]+a[0]*a[7]*a[14]+a[4]*a[2]*a[15]-a[4]*a[3]*a[14]-a[12]*a[2]*a[7]+a[12]*a[3]*a[6]
    inv[10] = a[0]*a[5]*a[15]-a[0]*a[7]*a[13]-a[4]*a[1]*a[15]+a[4]*a[3]*a[13]+a[12]*a[1]*a[7]-a[12]*a[3]*a[5]
    inv[14] = -a[0]*a[5]*a[14]+a[0]*a[6]*a[13]+a[4]*a[1]*a[14]-a[4]*a[2]*a[13]-a[12]*a[1]*a[6]+a[12]*a[2]*a[5]
    inv[3] = -a[1]*a[6]*a[11]+a[1]*a[7]*a[10]+a[5]*a[2]*a[11]-a[5]*a[3]*a[10]-a[9]*a[2]*a[7]+a[9]*a[3]*a[6]
    inv[7] = a[0]*a[6]*a[11]-a[0]*a[7]*a[10]-a[4]*a[2]*a[11]+a[4]*a[3]*a[10]+a[8]*a[2]*a[7]-a[8]*a[3]*a[6]
    inv[11] = -a[0]*a[5]*a[11]+a[0]*a[7]*a[9]+a[4]*a[1]*a[11]-a[4]*a[3]*a[9]-a[8]*a[1]*a[7]+a[8]*a[3]*a[5]
    inv[15] = a[0]*a[5]*a[10]-a[0]*a[6]*a[9]-a[4]*a[1]*a[10]+a[4]*a[2]*a[9]+a[8]*a[1]*a[6]-a[8]*a[2]*a[5]
    det = a[0]*inv[0]+a[1]*inv[4]+a[2]*inv[8]+a[3]*inv[12]
    if abs(det) < 1e-300:
        return np.eye(4)
    return (inv / det).reshape(4, 4)


@njit(cache=True, error_model='numpy')
def rot_axis(ax, a):
    c = math.cos(a); s = math.sin(a)
    m = np.eye(4)
    if ax == 0:
        m[1, 1] = c; m[1, 2] = s; m[2, 1] = -s; m[2, 2] = c
    elif ax == 1:
        m[0, 0] = c; m[0, 2] = -s; m[2, 0] = s; m[2, 2] = c
    else:
        m[0, 0] = c; m[0, 1] = s; m[1, 0] = -s; m[1, 1] = c
    return m


@njit(cache=True, error_model='numpy')
def euler_mat(rx, ry, rz, ro):
    r = np.array([rx, ry, rz])
    o = ORD[int(ro) % 6]
    return mm(mm(rot_axis(o[0], r[o[0]]), rot_axis(o[1], r[o[1]])), rot_axis(o[2], r[o[2]]))


@njit(cache=True, error_model='numpy')
def tmat(x, y, z):
    m = np.eye(4)
    m[3, 0] = x; m[3, 1] = y; m[3, 2] = z
    return m


@njit(cache=True, error_model='numpy')
def smat(x, y, z):
    m = np.eye(4)
    m[0, 0] = x; m[1, 1] = y; m[2, 2] = z
    return m


@njit(cache=True, error_model='numpy')
def shmat(xy, xz, yz):
    m = np.eye(4)
    m[1, 0] = xy; m[2, 0] = xz; m[2, 1] = yz
    return m


@njit(cache=True, error_model='numpy')
def rot3_euler(R, ro):
    o = ORD[int(ro) % 6]
    i = o[0]; j = o[1]; k = o[2]
    parity = 1.0 if (j - i) % 3 == 1 else -1.0
    Rp = np.empty((3, 3))
    idx = np.array([i, j, k])
    for a in range(3):
        for b in range(3):
            Rp[a, b] = R[idx[a], idx[b]]
    sy = -Rp[0, 2] * parity
    if sy > 1.0:
        sy = 1.0
    if sy < -1.0:
        sy = -1.0
    b_ = math.asin(sy)
    if abs(sy) < 0.9999999:
        a_ = math.atan2(Rp[1, 2] * parity, Rp[2, 2])
        c_ = math.atan2(Rp[0, 1] * parity, Rp[0, 0])
    else:
        a_ = math.atan2(-Rp[2, 1] * parity, Rp[1, 1])
        c_ = 0.0
    out = np.zeros(3)
    out[i] = a_; out[j] = b_; out[k] = c_
    return out


@njit(cache=True, error_model='numpy')
def norm_rows3(M):
    R = np.empty((3, 3))
    for i in range(3):
        n = math.sqrt(M[i, 0] ** 2 + M[i, 1] ** 2 + M[i, 2] ** 2)
        if n < 1e-300:
            n = 1.0
        for j in range(3):
            R[i, j] = M[i, j] / n
    return R


@njit(cache=True, error_model='numpy')
def decompose(M, ro):
    t = np.array([M[3, 0], M[3, 1], M[3, 2]])
    s = np.zeros(3)
    for i in range(3):
        s[i] = math.sqrt(M[i, 0] ** 2 + M[i, 1] ** 2 + M[i, 2] ** 2)
    m3 = M[:3, :3].copy()
    det = np.linalg.det(m3) if False else (m3[0, 0] * (m3[1, 1] * m3[2, 2] - m3[1, 2] * m3[2, 1])
                                           - m3[0, 1] * (m3[1, 0] * m3[2, 2] - m3[1, 2] * m3[2, 0])
                                           + m3[0, 2] * (m3[1, 0] * m3[2, 1] - m3[1, 1] * m3[2, 0]))
    if det < 0:
        s[0] = -s[0]
    R = np.empty((3, 3))
    for i in range(3):
        d = s[i] if abs(s[i]) > 1e-300 else 1.0
        for j in range(3):
            R[i, j] = m3[i, j] / d
    return t, rot3_euler(R, ro), s


@njit(cache=True, error_model='numpy')
def decompose_shear(M, ro):
    """Maya decomposition M = S * SH * R * T (row vectors). Gram-Schmidt from X;
    a negative determinant goes into scaleZ (z = x cross y)."""
    t = np.array([M[3, 0], M[3, 1], M[3, 2]])
    r0 = M[0, :3].copy(); r1 = M[1, :3].copy(); r2 = M[2, :3].copy()
    sx = math.sqrt(np.dot(r0, r0))
    x = r0 / (sx if sx > 0 else 1.0)
    d01 = np.dot(r1, x)
    yb = r1 - d01 * x
    sy = math.sqrt(np.dot(yb, yb))
    y = yb / (sy if sy > 0 else 1.0)
    z = np.cross(x, y)
    sz = np.dot(r2, z)
    sxy = d01 / sy if sy != 0 else 0.0
    sxz = np.dot(r2, x) / sz if sz != 0 else 0.0
    syz = np.dot(r2, y) / sz if sz != 0 else 0.0
    R = np.empty((3, 3))
    R[0] = x; R[1] = y; R[2] = z
    return t, rot3_euler(R, ro), np.array([sx, sy, sz]), np.array([sxy, sxz, syz]), R


@njit(cache=True, error_model='numpy')
def rot_part(M):
    """Orthonormal rotation of a (possibly mirrored) matrix, Maya convention: det<0 -> negate all axes."""
    R = norm_rows3(M[:3, :3])
    det = (R[0, 0] * (R[1, 1] * R[2, 2] - R[1, 2] * R[2, 1]) - R[0, 1] * (R[1, 0] * R[2, 2] - R[1, 2] * R[2, 0])
           + R[0, 2] * (R[1, 0] * R[2, 1] - R[1, 1] * R[2, 0]))
    if det < 0:
        R = -R
    return R


@njit(cache=True, error_model='numpy')
def mat_quat(M):
    R = rot_part(M).T
    tr = R[0, 0] + R[1, 1] + R[2, 2]
    if tr > 0:
        S = math.sqrt(tr + 1.0) * 2
        w = 0.25 * S; x = (R[2, 1] - R[1, 2]) / S; y = (R[0, 2] - R[2, 0]) / S; z = (R[1, 0] - R[0, 1]) / S
    elif R[0, 0] > R[1, 1] and R[0, 0] > R[2, 2]:
        S = math.sqrt(1.0 + R[0, 0] - R[1, 1] - R[2, 2]) * 2
        w = (R[2, 1] - R[1, 2]) / S; x = 0.25 * S; y = (R[0, 1] + R[1, 0]) / S; z = (R[0, 2] + R[2, 0]) / S
    elif R[1, 1] > R[2, 2]:
        S = math.sqrt(1.0 + R[1, 1] - R[0, 0] - R[2, 2]) * 2
        w = (R[0, 2] - R[2, 0]) / S; x = (R[0, 1] + R[1, 0]) / S; y = 0.25 * S; z = (R[1, 2] + R[2, 1]) / S
    else:
        S = math.sqrt(1.0 + R[2, 2] - R[0, 0] - R[1, 1]) * 2
        w = (R[1, 0] - R[0, 1]) / S; x = (R[0, 2] + R[2, 0]) / S; y = (R[1, 2] + R[2, 1]) / S; z = 0.25 * S
    return np.array([x, y, z, w])


@njit(cache=True, error_model='numpy')
def quat_mat(q):
    x, y, z, w = q[0], q[1], q[2], q[3]
    n = math.sqrt(x * x + y * y + z * z + w * w)
    if n < 1e-300:
        n = 1.0
    x /= n; y /= n; z /= n; w /= n
    m = np.eye(4)
    m[0, 0] = 1 - 2 * (y * y + z * z); m[1, 0] = 2 * (x * y - z * w); m[2, 0] = 2 * (x * z + y * w)
    m[0, 1] = 2 * (x * y + z * w); m[1, 1] = 1 - 2 * (x * x + z * z); m[2, 1] = 2 * (y * z - x * w)
    m[0, 2] = 2 * (x * z - y * w); m[1, 2] = 2 * (y * z + x * w); m[2, 2] = 1 - 2 * (x * x + y * y)
    return m


@njit(cache=True, error_model='numpy')
def slerp(a, b, t):
    d = a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3]
    bb = b.copy()
    if d < 0:
        bb = -bb; d = -d
    if d > 0.9995:
        r = a + t * (bb - a)
        return r / math.sqrt(np.dot(r, r))
    th = math.acos(d); s = math.sin(th)
    return (math.sin((1 - t) * th) / s) * a + (math.sin(t * th) / s) * bb


@njit(cache=True, error_model='numpy')
def axis_angle(axis, ang):
    n = math.sqrt(axis[0] ** 2 + axis[1] ** 2 + axis[2] ** 2)
    if n < 1e-300:
        return np.eye(4)
    s = math.sin(ang / 2)
    return quat_mat(np.array([axis[0] / n * s, axis[1] / n * s, axis[2] / n * s, math.cos(ang / 2)]))


@njit(cache=True, error_model='numpy')
def rot_between(u, v):
    nu = math.sqrt(np.dot(u, u)); nv = math.sqrt(np.dot(v, v))
    if nu < 1e-300 or nv < 1e-300:
        return np.eye(4)
    u = u / nu; v = v / nv
    c = np.cross(u, v)
    d = np.dot(u, v)
    nc = math.sqrt(np.dot(c, c))
    if nc < 1e-12:
        if d > 0:
            return np.eye(4)
        p = np.cross(u, np.array([1.0, 0.0, 0.0]))
        if math.sqrt(np.dot(p, p)) < 1e-6:
            p = np.cross(u, np.array([0.0, 1.0, 0.0]))
        return axis_angle(p, math.pi)
    return axis_angle(c, math.atan2(nc, d))


@njit(cache=True, error_model='numpy')
def xform_pt(p, M):
    return np.array([p[0] * M[0, 0] + p[1] * M[1, 0] + p[2] * M[2, 0] + M[3, 0],
                     p[0] * M[0, 1] + p[1] * M[1, 1] + p[2] * M[2, 1] + M[3, 1],
                     p[0] * M[0, 2] + p[1] * M[1, 2] + p[2] * M[2, 2] + M[3, 2]])


@njit(cache=True, error_model='numpy')
def xform_vec(p, M):
    return np.array([p[0] * M[0, 0] + p[1] * M[1, 0] + p[2] * M[2, 0],
                     p[0] * M[0, 1] + p[1] * M[1, 1] + p[2] * M[2, 1],
                     p[0] * M[0, 2] + p[1] * M[1, 2] + p[2] * M[2, 2]])
