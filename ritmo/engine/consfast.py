"""Constraint and matrix operations without allocations (tuples instead of small arrays).

A production rig runs them thousands of times per frame, and making each little array cost more than the arithmetic.
Same formulas as the array versions they replace in vm.py, which stay there as the reference:
tests/test_fast_ops.py compares both. Matrices are row-vector; a 3x3 is a tuple of 9, row by row."""
import math

from numba import njit

from .fast import aff_get, aff_inv, euler3, m3mul
from .mathk import ORD

ONE3 = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)


@njit(cache=True, error_model='numpy', inline='always')
def v3(V, o):
    return (V[o], V[o + 1], V[o + 2])


@njit(cache=True, error_model='numpy', inline='always')
def put3(V, o, v):
    V[o] = v[0]; V[o + 1] = v[1]; V[o + 2] = v[2]


@njit(cache=True, error_model='numpy', inline='always')
def m3(V, o):
    return (V[o], V[o + 1], V[o + 2], V[o + 4], V[o + 5], V[o + 6], V[o + 8], V[o + 9], V[o + 10])


@njit(cache=True, error_model='numpy', inline='always')
def det9(M):
    return (M[0] * (M[4] * M[8] - M[5] * M[7]) - M[1] * (M[3] * M[8] - M[5] * M[6]) + M[2] * (M[3] * M[7] - M[4] * M[6]))


@njit(cache=True, error_model='numpy', inline='always')
def neg9(M):
    return (-M[0], -M[1], -M[2], -M[3], -M[4], -M[5], -M[6], -M[7], -M[8])


@njit(cache=True, error_model='numpy', inline='always')
def t9(M):
    return (M[0], M[3], M[6], M[1], M[4], M[7], M[2], M[5], M[8])


@njit(cache=True, error_model='numpy')
def ortho9(M):
    """Orthonormal rows, X first (Gram-Schmidt); Z = X cross Y."""
    n = max(math.sqrt(M[0] * M[0] + M[1] * M[1] + M[2] * M[2]), 1e-300)
    x0 = M[0] / n; x1 = M[1] / n; x2 = M[2] / n
    d = M[3] * x0 + M[4] * x1 + M[5] * x2
    y0 = M[3] - d * x0; y1 = M[4] - d * x1; y2 = M[5] - d * x2
    n = max(math.sqrt(y0 * y0 + y1 * y1 + y2 * y2), 1e-300)
    y0 /= n; y1 /= n; y2 /= n
    return (x0, x1, x2, y0, y1, y2, x1 * y2 - x2 * y1, x2 * y0 - x0 * y2, x0 * y1 - x1 * y0)


@njit(cache=True, error_model='numpy')
def rot9(M):
    """mathk.rot_part: normalized rows; mirrored: every axis negated."""
    a = math.sqrt(M[0] ** 2 + M[1] ** 2 + M[2] ** 2); b = math.sqrt(M[3] ** 2 + M[4] ** 2 + M[5] ** 2)
    c = math.sqrt(M[6] ** 2 + M[7] ** 2 + M[8] ** 2)
    if a < 1e-300:
        a = 1.0
    if b < 1e-300:
        b = 1.0
    if c < 1e-300:
        c = 1.0
    R = (M[0] / a, M[1] / a, M[2] / a, M[3] / b, M[4] / b, M[5] / b, M[6] / c, M[7] / c, M[8] / c)
    if det9(R) < 0:
        return neg9(R)
    return R


@njit(cache=True, error_model='numpy')
def quat9(M):
    """mathk.mat_quat"""
    R = rot9(M)
    # R[row, col] of the transposed matrix, as mat_quat names them
    r00 = R[0]; r01 = R[3]; r02 = R[6]; r10 = R[1]; r11 = R[4]; r12 = R[7]; r20 = R[2]; r21 = R[5]; r22 = R[8]
    tr = r00 + r11 + r22
    if tr > 0:
        S = math.sqrt(tr + 1.0) * 2
        return ((r21 - r12) / S, (r02 - r20) / S, (r10 - r01) / S, 0.25 * S)
    if r00 > r11 and r00 > r22:
        S = math.sqrt(1.0 + r00 - r11 - r22) * 2
        return (0.25 * S, (r01 + r10) / S, (r02 + r20) / S, (r21 - r12) / S)
    if r11 > r22:
        S = math.sqrt(1.0 + r11 - r00 - r22) * 2
        return ((r01 + r10) / S, 0.25 * S, (r12 + r21) / S, (r02 - r20) / S)
    S = math.sqrt(1.0 + r22 - r00 - r11) * 2
    return ((r02 + r20) / S, (r12 + r21) / S, 0.25 * S, (r10 - r01) / S)


@njit(cache=True, error_model='numpy')
def quat_gs9(M):
    """vm.quat_gs"""
    if det9(M) < 0:
        M = neg9(M)
    return quat9(ortho9(M))


@njit(cache=True, error_model='numpy')
def mat9(q):
    """mathk.quat_mat"""
    x, y, z, w = q[0], q[1], q[2], q[3]
    n = math.sqrt(x * x + y * y + z * z + w * w)
    if n < 1e-300:
        n = 1.0
    x /= n; y /= n; z /= n; w /= n
    return (1 - 2 * (y * y + z * z), 2 * (x * y + z * w), 2 * (x * z - y * w),
            2 * (x * y - z * w), 1 - 2 * (x * x + z * z), 2 * (y * z + x * w),
            2 * (x * z + y * w), 2 * (y * z - x * w), 1 - 2 * (x * x + y * y))


@njit(cache=True, error_model='numpy', inline='always')
def dot4(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3]


@njit(cache=True, error_model='numpy', inline='always')
def mix4(a, s, b, t):
    return (a[0] * s + b[0] * t, a[1] * s + b[1] * t, a[2] * s + b[2] * t, a[3] * s + b[3] * t)


@njit(cache=True, error_model='numpy')
def slerp4(a, b, t):
    """mathk.slerp"""
    d = dot4(a, b)
    k = 1.0
    if d < 0:
        k = -1.0; d = -d
    if d > 0.9995:
        r = mix4(a, 1.0 - t, b, k * t)
        n = math.sqrt(dot4(r, r))
        return (r[0] / n, r[1] / n, r[2] / n, r[3] / n)
    th = math.acos(d); s = math.sin(th)
    return mix4(a, math.sin((1 - t) * th) / s, b, k * math.sin(t * th) / s)


@njit(cache=True, error_model='numpy')
def qslerp4(a, b, t):
    """vm.qslerp2"""
    d = dot4(a, b)
    k = 1.0
    if d < 0:
        k = -1.0; d = -d
    if d > 0.9999995:
        r = mix4(a, 1 - t, b, k * t)
        n = math.sqrt(dot4(r, r))
        return (r[0] / n, r[1] / n, r[2] / n, r[3] / n)
    th = math.acos(min(d, 1.0))
    return mix4(a, math.sin((1 - t) * th) / math.sin(th), b, k * math.sin(t * th) / math.sin(th))


@njit(cache=True, error_model='numpy')
def euler_of9(R, ro):
    """mathk.rot3_euler"""
    o = int(ro) % 6
    i = ORD[o, 0]; j = ORD[o, 1]; k = ORD[o, 2]
    parity = 1.0 if (j - i) % 3 == 1 else -1.0
    sy = min(max(-R[3 * i + k] * parity, -1.0), 1.0)
    b = math.asin(sy)
    if abs(sy) < 0.9999999:
        a = math.atan2(R[3 * j + k] * parity, R[3 * k + k])
        c = math.atan2(R[3 * i + j] * parity, R[3 * i + i])
    else:
        a = math.atan2(-R[3 * k + j] * parity, R[3 * j + j])
        c = 0.0
    if i == 0:
        return (a, b, c) if j == 1 else (a, c, b)
    if i == 1:
        return (c, a, b) if j == 2 else (b, a, c)
    return (b, c, a) if j == 0 else (c, b, a)


@njit(cache=True, error_model='numpy', inline='always')
def near1(c, p):
    return c - 2 * math.pi * round((c - p) / (2 * math.pi))


@njit(cache=True, error_model='numpy')
def euler_near3(e, p, ro):
    """vm.euler_near"""
    mid = 1
    if ro == 1 or ro == 3:
        mid = 2
    elif ro == 2 or ro == 4:
        mid = 0
    a = (near1(e[0], p[0]), near1(e[1], p[1]), near1(e[2], p[2]))
    b = (near1(math.pi - e[0] if mid == 0 else e[0] + math.pi, p[0]),
         near1(math.pi - e[1] if mid == 1 else e[1] + math.pi, p[1]),
         near1(math.pi - e[2] if mid == 2 else e[2] + math.pi, p[2]))
    da = (a[0] - p[0]) ** 2 + (a[1] - p[1]) ** 2 + (a[2] - p[2]) ** 2
    db = (b[0] - p[0]) ** 2 + (b[1] - p[1]) ** 2 + (b[2] - p[2]) ** 2
    if da < 1e300 and not (db < da):
        return a
    return b if db < 1e300 else e


@njit(cache=True, error_model='numpy')
def shear9(M):
    """mathk.decompose_shear of the 3x3 part: (rotation rows, scale, shear)."""
    sx = math.sqrt(M[0] * M[0] + M[1] * M[1] + M[2] * M[2])
    d = sx if sx > 0 else 1.0
    x0 = M[0] / d; x1 = M[1] / d; x2 = M[2] / d
    d01 = M[3] * x0 + M[4] * x1 + M[5] * x2
    y0 = M[3] - d01 * x0; y1 = M[4] - d01 * x1; y2 = M[5] - d01 * x2
    sy = math.sqrt(y0 * y0 + y1 * y1 + y2 * y2)
    d = sy if sy > 0 else 1.0
    y0 /= d; y1 /= d; y2 /= d
    z0 = x1 * y2 - x2 * y1; z1 = x2 * y0 - x0 * y2; z2 = x0 * y1 - x1 * y0
    sz = M[6] * z0 + M[7] * z1 + M[8] * z2
    sxy = d01 / sy if sy != 0 else 0.0
    sxz = (M[6] * x0 + M[7] * x1 + M[8] * x2) / sz if sz != 0 else 0.0
    syz = (M[6] * y0 + M[7] * y1 + M[8] * y2) / sz if sz != 0 else 0.0
    return (x0, x1, x2, y0, y1, y2, z0, z1, z2), (sx, sy, sz), (sxy, sxz, syz)


@njit(cache=True, error_model='numpy')
def scale_shear9(s, h, R):
    """S * SH * R"""
    return m3mul((s[0], 0.0, 0.0, s[1] * h[0], s[1], 0.0, s[2] * h[1], s[2] * h[2], s[2]), R)


@njit(cache=True, error_model='numpy', inline='always')
def put_mat(V, o, R, t):
    V[o] = R[0]; V[o + 1] = R[1]; V[o + 2] = R[2]; V[o + 3] = 0.0
    V[o + 4] = R[3]; V[o + 5] = R[4]; V[o + 6] = R[5]; V[o + 7] = 0.0
    V[o + 8] = R[6]; V[o + 9] = R[7]; V[o + 10] = R[8]; V[o + 11] = 0.0
    V[o + 12] = t[0]; V[o + 13] = t[1]; V[o + 14] = t[2]; V[o + 15] = 1.0


@njit(cache=True, error_model='numpy')
def local_rot(V, R3, cpim, cjo, cro, full):
    """vm.to_local_rot"""
    pinv = m3(V, cpim)
    if full:
        M = m3mul(R3, pinv)
        if det9(M) < 0:
            M = neg9(M)
        local = ortho9(M)
    else:
        A = aff_inv(aff_get(V, cpim))
        P = (A[0], A[1], A[2], A[3], A[4], A[5], A[6], A[7], A[8])
        if det9(P) < 0:
            local = ortho9(m3mul((R3[0], R3[1], R3[2], R3[3], R3[4], R3[5], -R3[6], -R3[7], -R3[8]), pinv))
        else:
            local = m3mul(R3, t9(rot9(P)))
    jo = v3(V, cjo)
    if jo[0] != 0 or jo[1] != 0 or jo[2] != 0:
        local = m3mul(local, t9(euler3(jo[0], jo[1], jo[2], 0)))
    return euler_of9(local, int(V[cro]))


# --------------------------------------------------------------------------- operations (arguments as in vm.py)
@njit(cache=True, error_model='numpy')
def op_decompose_fast(V, a):
    o = a[0]; M = m3(V, o); t = v3(V, o + 12); ro = int(V[a[1]])
    R, s, h = shear9(M)
    r = euler_of9(R, ro); q = quat9(M)
    put3(V, a[2], t); put3(V, a[3], r); put3(V, a[4], s)
    V[a[5]] = q[0]; V[a[5] + 1] = q[1]; V[a[5] + 2] = q[2]; V[a[5] + 3] = q[3]
    put3(V, a[6], h)


@njit(cache=True, error_model='numpy')
def op_pickmatrix_fast(V, a):
    t = v3(V, a[0] + 12)
    R, s, h = shear9(m3(V, a[0]))
    if not V[a[3]] > 0.5:
        s = (1.0, 1.0, 1.0)
    if not V[a[4]] > 0.5:
        h = (0.0, 0.0, 0.0)
    if not V[a[2]] > 0.5:
        R = ONE3
    if not V[a[1]] > 0.5:
        t = (0.0, 0.0, 0.0)
    put_mat(V, a[5], scale_shear9(s, h, R), t)


@njit(cache=True, error_model='numpy', inline='always')
def toward(a, b, w):
    return (a[0] + (b[0] - a[0]) * w, a[1] + (b[1] - a[1]) * w, a[2] + (b[2] - a[2]) * w)


@njit(cache=True, error_model='numpy')
def op_blendmatrix_fast(V, a):
    t = v3(V, a[0] + 12)
    R, s, h = shear9(m3(V, a[0]))
    q = quat9(R)
    for i in range(a[2]):
        b = 3 + 6 * i
        w = V[a[b + 1]]
        if w == 0:
            continue
        R1, s1, h1 = shear9(m3(V, a[b]))
        t = toward(t, v3(V, a[b] + 12), V[a[b + 3]] * w)
        s = toward(s, s1, V[a[b + 2]] * w)
        h = toward(h, h1, V[a[b + 5]] * w)
        q = slerp4(q, quat9(R1), V[a[b + 4]] * w)
    put_mat(V, a[1], scale_shear9(s, h, mat9(q)), t)


@njit(cache=True, error_model='numpy')
def blend_targets(q, q0, acc, w):
    if dot4(q0, q) < 0:
        w = -w
    return (acc[0] + q[0] * w, acc[1] + q[1] * w, acc[2] + q[2] * w, acc[3] + q[3] * w)


@njit(cache=True, error_model='numpy')
def unit4(q):
    n = math.sqrt(dot4(q, q))
    return (q[0] / n, q[1] / n, q[2] / n, q[3] / n) if n > 0 else (0.0, 0.0, 0.0, 1.0)


@njit(cache=True, error_model='numpy')
def op_parentcon_fast(V, a):
    n = a[9]
    tot = 0.0
    for i in range(n):
        tot += V[a[10 + 5 * i + 1]]
    if n == 0 or tot < 1e-12:
        put3(V, a[7], v3(V, a[5])); put3(V, a[8], v3(V, a[6]))
        return
    p0 = 0.0; p1 = 0.0; p2 = 0.0
    acc = (0.0, 0.0, 0.0, 0.0); q0 = acc; q1 = acc
    for i in range(n):
        b = 10 + 5 * i
        w = V[a[b + 1]] / tot
        oT = v3(V, a[b + 2]); oR = v3(V, a[b + 3]); rp = v3(V, a[b + 4]); o = a[b]
        T = m3(V, o)
        x = oT[0] + rp[0]; y = oT[1] + rp[1]; z = oT[2] + rp[2]
        p0 += (x * T[0] + y * T[3] + z * T[6] + V[o + 12]) * w
        p1 += (x * T[1] + y * T[4] + z * T[7] + V[o + 13]) * w
        p2 += (x * T[2] + y * T[5] + z * T[8] + V[o + 14]) * w
        q = quat_gs9(m3mul(euler3(oR[0], oR[1], oR[2], 0), T))
        if i == 0:
            q0 = q
        elif i == 1:
            q1 = q
        acc = blend_targets(q, q0, acc, w)
    acc = qslerp4(q0, q1, V[a[16]] / tot) if n == 2 else unit4(acc)
    o = a[0]; I = m3(V, o); c1 = v3(V, a[1]); c2 = v3(V, a[2])
    prev = v3(V, a[8])
    e = local_rot(V, mat9(acc), a[0], a[3], a[4], True)
    put3(V, a[7], (p0 * I[0] + p1 * I[3] + p2 * I[6] + V[o + 12] - c1[0] - c2[0],
                   p0 * I[1] + p1 * I[4] + p2 * I[7] + V[o + 13] - c1[1] - c2[1],
                   p0 * I[2] + p1 * I[5] + p2 * I[8] + V[o + 14] - c1[2] - c2[2]))
    put3(V, a[8], euler_near3(e, prev, int(V[a[4]])))


@njit(cache=True, error_model='numpy')
def op_orientcon_fast(V, a):
    n = a[6]
    tot = 0.0
    for i in range(n):
        tot += V[a[7 + 2 * i + 1]]
    if n == 0 or tot < 1e-12:
        put3(V, a[5], v3(V, a[4]))
        return
    acc = (0.0, 0.0, 0.0, 0.0); q0 = acc; q1 = acc
    for i in range(n):
        q = quat_gs9(m3(V, a[7 + 2 * i]))
        if i == 0:
            q0 = q
        elif i == 1:
            q1 = q
        acc = blend_targets(q, q0, acc, V[a[7 + 2 * i + 1]] / tot)
    acc = qslerp4(q0, q1, V[a[10]] / tot) if n == 2 else unit4(acc)
    off = v3(V, a[3])
    R = m3mul(euler3(off[0], off[1], off[2], 0), mat9(acc))
    put3(V, a[5], euler_near3(local_rot(V, R, a[0], a[1], a[2], False), v3(V, a[5]), int(V[a[2]])))


@njit(cache=True, error_model='numpy')
def op_scalecon_fast(V, a):
    n = a[6]
    tot = 0.0
    for i in range(n):
        tot += V[a[7 + 2 * i + 1]]
    if n == 0 or tot < 1e-12:
        put3(V, a[3], v3(V, a[2]))
        return
    x = 0.0; y = 0.0; z = 0.0
    for i in range(n):
        R, s, h = shear9(m3(V, a[7 + 2 * i])); w = V[a[7 + 2 * i + 1]] / tot
        x += s[0] * w; y += s[1] * w; z += s[2] * w
    R, p, h = shear9(m3(V, a[0]))
    off = v3(V, a[1])
    x = x * p[0] * off[0]; y = y * p[1] * off[1]; z = z * p[2] * off[2]
    if V[a[4]] > 0.5:          # constraintScaleCompensate
        c = v3(V, a[5])
        x *= c[0]; y *= c[1]; z *= c[2]
    put3(V, a[3], (x, y, z))


# --------------------------------------------------------------------------- curves
@njit(cache=True, error_model='numpy')
def curve_point(D, topo, G, goff, u, N, left, right):
    """nurbs.curve_eval(..., 0)[0] without allocations (scratch arrays of size > degree)."""
    p = int(D[topo]); ncv = int(D[topo + 2])
    U0 = topo + 4
    u = min(max(u, D[U0 + p]), D[U0 + ncv])
    if u >= D[U0 + ncv]:
        span = ncv - 1
    elif u <= D[U0 + p]:
        span = p
    else:
        lo = p; hi = ncv; span = (lo + hi) // 2
        while u < D[U0 + span] or u >= D[U0 + span + 1]:
            if u < D[U0 + span]:
                hi = span
            else:
                lo = span
            span = (lo + hi) // 2
    N[0] = 1.0
    for j in range(1, p + 1):
        left[j] = u - D[U0 + span + 1 - j]
        right[j] = D[U0 + span + j] - u
        saved = 0.0
        for r in range(j):
            den = right[r + 1] + left[j - r]
            temp = N[r] / den if den != 0 else 0.0
            N[r] = saved + right[r + 1] * temp
            saved = left[j - r] * temp
        N[j] = saved
    x = 0.0; y = 0.0; z = 0.0
    for j in range(p + 1):
        g = goff + 3 * (span - p + j)
        x += N[j] * G[g]; y += N[j] * G[g + 1]; z += N[j] * G[g + 2]
    return x, y, z


@njit(cache=True, error_model='numpy')
def march(D, topo, G, g, u, hi, step, q, L, N, left, right):
    """Spline IK: first parameter from u on whose point is at distance L of q (found, u)."""
    while u < hi:
        u2 = min(u + step, hi)
        x, y, z = curve_point(D, topo, G, g, u2, N, left, right)
        if math.sqrt((x - q[0]) ** 2 + (y - q[1]) ** 2 + (z - q[2]) ** 2) >= L:
            a0 = u; b0 = u2
            for _ in range(40):
                m = 0.5 * (a0 + b0)
                x, y, z = curve_point(D, topo, G, g, m, N, left, right)
                if math.sqrt((x - q[0]) ** 2 + (y - q[1]) ** 2 + (z - q[2]) ** 2) < L:
                    a0 = m
                else:
                    b0 = m
            return True, 0.5 * (a0 + b0)
        u = u2
    return False, u
