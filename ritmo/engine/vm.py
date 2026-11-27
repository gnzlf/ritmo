"""toolanim VM: executes a compiled rig program.

V : float64 value slots          G : float64 geometry points (x,y,z packed)
D : float64 static data          I : int64 static int data
P : int64 program  [op, nargs, args...]*
"""
import math
import numpy as np
from numba import njit, prange

from .mathk import (rot_part, getm, setm, getv, setv, mm, inv4, euler_mat, tmat, smat, shmat, rot3_euler, norm_rows3,
                    decompose, decompose_shear, mat_quat, quat_mat, slerp, axis_angle, rot_between, xform_pt, xform_vec)
from .nurbs import curve_eval, curve_domain, arc_length, param_at_fraction, surface_eval, deriv_len, GL_X, GL_W
from .fast import op_transform_fast, op_multmatrix_fast, op_invmatrix_fast

OPS = ["COPY", "COPYN", "TRANSFORM", "MULTDIV", "PMA", "REVERSE", "CONDITION", "BLENDCOLORS", "BLENDTWO", "CLAMP",
       "SETRANGE", "REMAP", "UNITCONV", "ADL", "MDL", "DISTANCE", "VECPROD", "CHOICE", "MULTMATRIX", "INVMATRIX",
       "DECOMPOSE", "COMPOSE", "PICKMATRIX", "BLENDMATRIX", "AIMMATRIX", "QUAT2EULER", "EULER2QUAT", "BLENDWEIGHTED",
       "ANIMCURVE", "PARENTCON", "POINTCON", "ORIENTCON", "SCALECON", "AIMCON", "POLECON", "IKRP", "IKSPLINE",
       "GEOCOPY", "GEOXFORM", "SKIN", "BLENDSHAPE", "CLUSTER", "SOFTMOD", "FFD", "TWEAK", "CFME", "POCI",
       "MOTIONPATH", "CURVEINFO", "FOLLICLE", "LOCATOR", "WTADDMATRIX", "CLUSTERHANDLE", "PAIRBLEND", "ARCTABLE", "BSLIVE", "V2G"]
OP = {n: i for i, n in enumerate(OPS)}
for _n, _i in OP.items():
    globals()["OP_" + _n] = _i


@njit(cache=True, error_model='numpy')
def qslerp2(q0, q1, t):
    d = np.dot(q0, q1)
    if d < 0:
        q1 = -q1; d = -d
    if d > 0.9999995:
        r = q0 * (1 - t) + q1 * t
        return r / math.sqrt(np.dot(r, r))
    th = math.acos(min(d, 1.0))
    s0 = math.sin((1 - t) * th) / math.sin(th); s1 = math.sin(t * th) / math.sin(th)
    return q0 * s0 + q1 * s1


@njit(cache=True, error_model='numpy')
def quat_gs(M):
    """Rotation quaternion of a matrix with scale/shear: X-first Gram-Schmidt (Maya), mirrored -> negate all."""
    M3 = M[:3, :3].copy()
    if (M3[0, 0] * (M3[1, 1] * M3[2, 2] - M3[1, 2] * M3[2, 1]) - M3[0, 1] * (M3[1, 0] * M3[2, 2] - M3[1, 2] * M3[2, 0])
            + M3[0, 2] * (M3[1, 0] * M3[2, 1] - M3[1, 1] * M3[2, 0])) < 0:
        M3 = -M3
    x = M3[0] / max(math.sqrt(np.dot(M3[0], M3[0])), 1e-300)
    y = M3[1] - np.dot(M3[1], x) * x
    y = y / max(math.sqrt(np.dot(y, y)), 1e-300)
    R = np.eye(4)
    R[0, :3] = x; R[1, :3] = y; R[2, :3] = np.cross(x, y)
    return mat_quat(R)


# --------------------------------------------------------------------------- animation curves
@njit(cache=True, error_model='numpy')
def eval_curve(D, o, nk, x, pre, post):
    """Keys at D[o:]: t, v, islope, oslope, step (5 per key).
    infinity: 0 constant, 1 linear, 3 cycle, 4 cycle relative, 5 oscillate."""
    if nk == 0:
        return 0.0
    t0 = D[o]; tn = D[o + 5 * (nk - 1)]
    v0 = D[o + 1]; vn = D[o + 5 * (nk - 1) + 1]
    span = tn - t0
    offset = 0.0
    if x < t0:
        if pre == 1 and nk > 1:
            return v0 + (x - t0) * D[o + 2]
        if pre >= 3 and nk > 1 and span > 0:
            ncyc = math.floor((x - t0) / span)
            xr = x - ncyc * span
            if pre == 5 and int(abs(ncyc)) % 2 == 1:
                xr = tn - (xr - t0)
            if pre == 4:
                offset = ncyc * (vn - v0)
            x = xr
        else:
            return v0
    elif x > tn:
        if post == 1 and nk > 1:
            return vn + (x - tn) * D[o + 5 * (nk - 1) + 3]
        if post >= 3 and nk > 1 and span > 0:
            ncyc = math.floor((x - t0) / span)
            xr = x - ncyc * span
            if post == 5 and int(abs(ncyc)) % 2 == 1:
                xr = tn - (xr - t0)
            if post == 4:
                offset = ncyc * (vn - v0)
            x = xr
        else:
            return vn
    if x <= t0:
        return v0 + offset
    if x >= tn:
        return vn + offset
    lo = 0; hi = nk - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if D[o + 5 * mid] <= x:
            lo = mid
        else:
            hi = mid
    a = o + 5 * lo; b = o + 5 * hi
    if D[a + 4] > 0.5:
        return D[a + 1] + offset
    h = D[b] - D[a]
    if h <= 0:
        return D[a + 1] + offset
    s = (x - D[a]) / h
    s2 = s * s; s3 = s2 * s
    return offset + ((2 * s3 - 3 * s2 + 1) * D[a + 1] + (s3 - 2 * s2 + s) * h * D[a + 3]
                     + (-2 * s3 + 3 * s2) * D[b + 1] + (s3 - s2) * h * D[b + 2])


@njit(cache=True, error_model='numpy')
def apply_channels(V, D, chan, frame):
    """chan rows: [slot, dataoff, nkeys, pre, post]"""
    for i in range(chan.shape[0]):
        if chan[i, 2] > 0:
            V[chan[i, 0]] = eval_curve(D, chan[i, 1], chan[i, 2], frame, chan[i, 3], chan[i, 4])


# --------------------------------------------------------------------------- transform
@njit(cache=True, error_model='numpy')
def op_transform(V, a):
    mode = a[21]
    if mode != 2:
        t = getv(V, a[0]); r = getv(V, a[1]); s = getv(V, a[2]); ro = V[a[3]]; ra = getv(V, a[4])
        if a[17] == 1:
            jo = getv(V, a[18])
            m = mm(mm(mm(smat(s[0], s[1], s[2]), euler_mat(ra[0], ra[1], ra[2], 0)), euler_mat(r[0], r[1], r[2], ro)),
                   euler_mat(jo[0], jo[1], jo[2], 0))
            if V[a[19]] > 0.5:
                isc = getv(V, a[20])
                for k in range(3):
                    if abs(isc[k]) < 1e-12:
                        isc[k] = 1.0
                m = mm(m, smat(1.0 / isc[0], 1.0 / isc[1], 1.0 / isc[2]))
            m = mm(m, tmat(t[0], t[1], t[2]))
        else:
            sh = getv(V, a[5]); rp = getv(V, a[6]); rpt = getv(V, a[7]); sp = getv(V, a[8]); spt = getv(V, a[9])
            m = mm(mm(mm(tmat(-sp[0], -sp[1], -sp[2]), smat(s[0], s[1], s[2])), shmat(sh[0], sh[1], sh[2])),
                   tmat(sp[0] + spt[0] - rp[0], sp[1] + spt[1] - rp[1], sp[2] + spt[2] - rp[2]))
            m = mm(mm(m, euler_mat(ra[0], ra[1], ra[2], 0)), euler_mat(r[0], r[1], r[2], ro))
            m = mm(m, tmat(rp[0] + rpt[0] + t[0], rp[1] + rpt[1] + t[1], rp[2] + rpt[2] + t[2]))
        setm(V, a[13], m)
        setm(V, a[14], inv4(m))
        if mode == 1:
            return
    else:
        m = getm(V, a[13])
    local = mm(m, getm(V, a[10]))
    if V[a[11]] > 0.5:
        world = mm(local, getm(V, a[12]))
    else:
        world = local
    setm(V, a[15], world)
    setm(V, a[16], inv4(world))


# --------------------------------------------------------------------------- utility nodes
@njit(cache=True, error_model='numpy')
def op_multdiv(V, a):
    op = int(V[a[2]])
    for k in range(3):
        x = V[a[0] + k]; y = V[a[1] + k]
        if op == 0:
            r = x
        elif op == 1:
            r = x * y
        elif op == 2:
            r = x / y if y != 0 else (x / 1e-12 if x != 0 else 0.0)
        else:
            if x < 0 and y != math.floor(y):
                r = 0.0
            else:
                try_ok = True
                r = x ** y if not (x == 0 and y < 0) else 0.0
        V[a[3] + k] = r


@njit(cache=True, error_model='numpy')
def op_pma(V, a):
    op = int(V[a[0]])
    o1, o2, o3 = a[1], a[2], a[3]
    n1, n2, n3 = a[4], a[5], a[6]
    base = 7
    for dim, n, out in ((1, n1, o1), (2, n2, o2), (3, n3, o3)):
        acc = np.zeros(3)
        for i in range(n):
            s = a[base + i]
            for k in range(dim):
                v = V[s + k]
                if i == 0:
                    acc[k] = v
                elif op == 2:
                    acc[k] -= v
                else:
                    acc[k] += v
        if op == 3 and n > 0:
            acc /= n
        if op == 0:
            acc[:] = 0.0
        if out >= 0:
            for k in range(dim):
                V[out + k] = acc[k]
        base += n


@njit(cache=True, error_model='numpy')
def op_reverse(V, a):
    for k in range(3):
        V[a[1] + k] = 1.0 - V[a[0] + k]


@njit(cache=True, error_model='numpy')
def op_condition(V, a):
    x = V[a[0]]; y = V[a[1]]; op = int(V[a[2]])
    if op == 0:
        c = x == y
    elif op == 1:
        c = x != y
    elif op == 2:
        c = x > y
    elif op == 3:
        c = x >= y
    elif op == 4:
        c = x < y
    else:
        c = x <= y
    src = a[3] if c else a[4]
    for k in range(3):
        V[a[5] + k] = V[src + k]


@njit(cache=True, error_model='numpy')
def op_blendcolors(V, a):
    b = V[a[2]]
    for k in range(3):
        V[a[3] + k] = V[a[0] + k] * b + V[a[1] + k] * (1 - b)


@njit(cache=True, error_model='numpy')
def op_blendtwo(V, a):
    b = V[a[0]]; n = a[2]
    if n == 0:
        V[a[1]] = 0.0
        return
    i0 = V[a[3]]
    i1 = V[a[4]] if n > 1 else 0.0
    V[a[1]] = i0 * (1 - b) + i1 * b


@njit(cache=True, error_model='numpy')
def op_clamp(V, a):
    for k in range(3):
        x = V[a[0] + k]; lo = V[a[1] + k]; hi = V[a[2] + k]
        V[a[3] + k] = min(max(x, lo), hi)


@njit(cache=True, error_model='numpy')
def op_setrange(V, a):
    for k in range(3):
        v = V[a[0] + k]; mn = V[a[1] + k]; mx = V[a[2] + k]; omn = V[a[3] + k]; omx = V[a[4] + k]
        d = omx - omn
        if d == 0:
            V[a[5] + k] = mn
            continue
        # Maya clamps the value to the old range
        lo = min(omn, omx); hi = max(omn, omx)
        v = min(max(v, lo), hi)
        V[a[5] + k] = mn + (v - omn) / d * (mx - mn)


@njit(cache=True, error_model='numpy')
def ramp_eval(D, o, n, x):
    """points (pos, value, interp) sorted by pos; interp 0 none 1 linear 2 smooth 3 spline."""
    if n == 0:
        return 0.0
    if x <= D[o]:
        return D[o + 1]
    if x >= D[o + 3 * (n - 1)]:
        return D[o + 3 * (n - 1) + 1]
    for i in range(n - 1):
        x0 = D[o + 3 * i]; x1 = D[o + 3 * (i + 1)]
        if x0 <= x <= x1:
            y0 = D[o + 3 * i + 1]; y1 = D[o + 3 * (i + 1) + 1]
            it = int(D[o + 3 * i + 2])
            t = (x - x0) / (x1 - x0) if x1 > x0 else 0.0
            if it == 0:
                return y0
            if it == 2:
                t = t * t * (3 - 2 * t)
            elif it == 3:
                # Catmull-Rom with neighbours
                ym = D[o + 3 * (i - 1) + 1] if i > 0 else y0 - (y1 - y0)
                yp = D[o + 3 * (i + 2) + 1] if i + 2 < n else y1 + (y1 - y0)
                t2 = t * t; t3 = t2 * t
                return 0.5 * ((2 * y0) + (-ym + y1) * t + (2 * ym - 5 * y0 + 4 * y1 - yp) * t2 + (-ym + 3 * y0 - 3 * y1 + yp) * t3)
            return y0 + (y1 - y0) * t
    return D[o + 1]


@njit(cache=True, error_model='numpy')
def op_remap(V, D, a):
    x = V[a[0]]; imn = V[a[1]]; imx = V[a[2]]; omn = V[a[3]]; omx = V[a[4]]
    t = (x - imn) / (imx - imn) if imx != imn else 0.0
    y = ramp_eval(D, a[6], a[7], t)
    V[a[5]] = omn + y * (omx - omn)


@njit(cache=True, error_model='numpy')
def op_unitconv(V, a):
    f = V[a[1]]
    for k in range(a[3]):
        V[a[2] + k] = V[a[0] + k] * f


@njit(cache=True, error_model='numpy')
def op_distance(V, a):
    p1 = xform_pt(getv(V, a[0]), getm(V, a[1]))
    p2 = xform_pt(getv(V, a[2]), getm(V, a[3]))
    d = p1 - p2
    V[a[4]] = math.sqrt(np.dot(d, d))


@njit(cache=True, error_model='numpy')
def op_vecprod(V, a):
    x = getv(V, a[0]); y = getv(V, a[1]); M = getm(V, a[2]); op = int(V[a[3]]); nrm = V[a[4]] > 0.5
    if op == 0:
        r = x
    elif op == 1:
        d = np.dot(x, y)
        r = np.array([d, d, d])
    elif op == 2:
        r = np.cross(x, y)
    elif op == 3:
        r = xform_vec(x, M)
    else:
        r = xform_pt(x, M)
    if nrm and op != 1:
        n = math.sqrt(np.dot(r, r))
        if n > 0:
            r = r / n
    if nrm and op == 1:
        nx = math.sqrt(np.dot(x, x)); ny = math.sqrt(np.dot(y, y))
        if nx * ny > 0:
            r = r / (nx * ny)
    setv(V, a[5], r)


@njit(cache=True, error_model='numpy')
def op_choice(V, a):
    sel = int(V[a[0]]); size = a[2]; n = a[3]
    if 0 <= sel < n:
        s = a[4 + sel]
        for k in range(size):
            V[a[1] + k] = V[s + k]


@njit(cache=True, error_model='numpy')
def op_multmatrix(V, a):
    n = a[1]
    m = np.eye(4)
    for i in range(n):
        m = mm(m, getm(V, a[2 + i]))
    setm(V, a[0], m)


@njit(cache=True, error_model='numpy')
def op_wtaddmatrix(V, a):
    n = a[1]
    acc = np.zeros((4, 4))
    for i in range(n):
        acc += getm(V, a[2 + 2 * i]) * V[a[3 + 2 * i]]
    setm(V, a[0], acc)


@njit(cache=True, error_model='numpy')
def op_decompose(V, a):
    M = getm(V, a[0]); ro = int(V[a[1]])
    t, r, s, sh, R = decompose_shear(M, ro)
    setv(V, a[2], t); setv(V, a[3], r); setv(V, a[4], s)
    q = mat_quat(M)
    for k in range(4):
        V[a[5] + k] = q[k]
    setv(V, a[6], sh)


@njit(cache=True, error_model='numpy')
def op_compose(V, a):
    t = getv(V, a[0]); r = getv(V, a[1]); s = getv(V, a[2]); ro = int(V[a[4]]); sh = getv(V, a[6])
    if V[a[5]] > 0.5:
        R = euler_mat(r[0], r[1], r[2], ro)
    else:
        R = quat_mat(np.array([V[a[3]], V[a[3] + 1], V[a[3] + 2], V[a[3] + 3]]))
    m = mm(mm(mm(smat(s[0], s[1], s[2]), shmat(sh[0], sh[1], sh[2])), R), tmat(t[0], t[1], t[2]))
    setm(V, a[7], m)


@njit(cache=True, error_model='numpy')
def op_pickmatrix(V, a):
    M = getm(V, a[0])
    t, r, s, sh, R = decompose_shear(M, 0)
    out = np.eye(4)
    if V[a[3]] > 0.5:
        out = smat(s[0], s[1], s[2])
    if V[a[4]] > 0.5:
        out = mm(out, shmat(sh[0], sh[1], sh[2]))
    if V[a[2]] > 0.5:
        RR = np.eye(4); RR[:3, :3] = R
        out = mm(out, RR)
    if V[a[1]] > 0.5:
        out = mm(out, tmat(t[0], t[1], t[2]))
    setm(V, a[5], out)


@njit(cache=True, error_model='numpy')
def quat_of3(R3):
    M = np.eye(4)
    M[:3, :3] = R3
    return mat_quat(M)


@njit(cache=True, error_model='numpy')
def op_blendmatrix(V, a):
    M = getm(V, a[0])
    t0, r0, s0, sh0, R0 = decompose_shear(M, 0)
    q0 = quat_of3(R0)
    n = a[2]
    for i in range(n):
        b = 3 + 6 * i
        w = V[a[b + 1]]
        if w == 0:
            continue
        T = getm(V, a[b])
        t1, r1, s1, sh1, R1 = decompose_shear(T, 0)
        ws = V[a[b + 2]] * w; wt = V[a[b + 3]] * w; wr = V[a[b + 4]] * w; wsh = V[a[b + 5]] * w
        t0 = t0 + (t1 - t0) * wt
        s0 = s0 + (s1 - s0) * ws
        sh0 = sh0 + (sh1 - sh0) * wsh
        q0 = slerp(q0, quat_of3(R1), wr)
    out = mm(mm(mm(smat(s0[0], s0[1], s0[2]), shmat(sh0[0], sh0[1], sh0[2])), quat_mat(q0)), tmat(t0[0], t0[1], t0[2]))
    setm(V, a[1], out)


@njit(cache=True, error_model='numpy')
def op_aimmatrix(V, a):
    """aimMatrix: args inputMatrix, pTM, pAxis, pMode, pVec, sTM, sAxis, sMode, sVec, out, postSpace"""
    M = getm(V, a[0])
    pos = np.array([M[3, 0], M[3, 1], M[3, 2]])
    R = norm_rows3(M[:3, :3])
    scl = np.array([math.sqrt(M[i, 0] ** 2 + M[i, 1] ** 2 + M[i, 2] ** 2) for i in range(3)])
    paxis = getv(V, a[2]); pmode = int(V[a[3]]); pvec = getv(V, a[4])
    saxis = getv(V, a[6]); smode = int(V[a[7]]); svec = getv(V, a[8])
    PT = getm(V, a[1]); ST = getm(V, a[5])
    # primary
    if pmode == 1:
        dirp = np.array([PT[3, 0], PT[3, 1], PT[3, 2]]) - pos
    elif pmode == 2:
        dirp = xform_vec(pvec, PT)
    else:
        dirp = xform_vec(paxis, M)
    cur_p = xform_vec(paxis, M)
    rot = rot_between(cur_p, dirp)[:3, :3]
    R1 = R @ rot
    if smode != 0:
        if smode == 1:
            dirs = np.array([ST[3, 0], ST[3, 1], ST[3, 2]]) - pos
        else:
            dirs = xform_vec(svec, ST)
        ap = dirp / max(math.sqrt(np.dot(dirp, dirp)), 1e-300)
        sa = saxis @ R1  # secondary axis in world after primary alignment
        sa_p = sa - np.dot(sa, ap) * ap
        ds_p = dirs - np.dot(dirs, ap) * ap
        if math.sqrt(np.dot(sa_p, sa_p)) > 1e-12 and math.sqrt(np.dot(ds_p, ds_p)) > 1e-12:
            ang = math.atan2(np.dot(np.cross(sa_p, ds_p), ap), np.dot(sa_p, ds_p))
            R1 = R1 @ axis_angle(ap, ang)[:3, :3]
    env = V[a[10]]
    if env < 1.0:
        # envelope: slerp from the input orientation to the aimed one
        q = qslerp2(mat_quat(R), mat_quat(R1), max(env, 0.0))
        R1 = quat_mat(q)[:3, :3]
    out = np.eye(4)
    for i in range(3):
        for j in range(3):
            out[i, j] = R1[i, j] * scl[i]
    out[3, 0] = pos[0]; out[3, 1] = pos[1]; out[3, 2] = pos[2]
    setm(V, a[9], out)


@njit(cache=True, error_model='numpy')
def op_quat2euler(V, a):
    q = np.array([V[a[0]], V[a[0] + 1], V[a[0] + 2], V[a[0] + 3]])
    setv(V, a[2], rot3_euler(quat_mat(q)[:3, :3], int(V[a[1]])))


@njit(cache=True, error_model='numpy')
def op_euler2quat(V, a):
    r = getv(V, a[0])
    q = mat_quat(euler_mat(r[0], r[1], r[2], int(V[a[1]])))
    for k in range(4):
        V[a[2] + k] = q[k]


@njit(cache=True, error_model='numpy')
def op_blendweighted(V, a):
    n = a[1]
    acc = 0.0
    for i in range(n):
        acc += V[a[2 + 2 * i]] * V[a[3 + 2 * i]]
    V[a[0]] = acc


@njit(cache=True, error_model='numpy')
def op_pairblend(V, a):
    w = V[a[4]]
    t1 = getv(V, a[0]); t2 = getv(V, a[1]); r1 = getv(V, a[2]); r2 = getv(V, a[3])
    setv(V, a[5], t1 * (1 - w) + t2 * w)
    if V[a[7]] > 0.5:
        q = slerp(mat_quat(euler_mat(r1[0], r1[1], r1[2], 0)), mat_quat(euler_mat(r2[0], r2[1], r2[2], 0)), w)
        setv(V, a[6], rot3_euler(quat_mat(q)[:3, :3], 0))
    else:
        setv(V, a[6], r1 * (1 - w) + r2 * w)


# --------------------------------------------------------------------------- constraints
@njit(cache=True, error_model='numpy')
def det3(M):
    return (M[0, 0] * (M[1, 1] * M[2, 2] - M[1, 2] * M[2, 1]) - M[0, 1] * (M[1, 0] * M[2, 2] - M[1, 2] * M[2, 0])
            + M[0, 2] * (M[1, 0] * M[2, 1] - M[1, 1] * M[2, 0]))


@njit(cache=True, error_model='numpy')
def euler_near(e, prev, ro):
    """Equivalent Euler solution closest to prev (Maya constraints keep continuity)."""
    mid = 1
    if ro == 1 or ro == 3:
        mid = 2
    elif ro == 2 or ro == 4:
        mid = 0
    best = e.copy(); bd = 1e300
    for alt in range(2):
        c = e.copy()
        if alt == 1:
            for k in range(3):
                if k == mid:
                    c[k] = math.pi - c[k]
                else:
                    c[k] = c[k] + math.pi
        for k in range(3):
            c[k] = c[k] - 2 * math.pi * round((c[k] - prev[k]) / (2 * math.pi))
        dd = (c[0] - prev[0]) ** 2 + (c[1] - prev[1]) ** 2 + (c[2] - prev[2]) ** 2
        if dd < bd:
            bd = dd; best = c
    return best


@njit(cache=True, error_model='numpy')
def to_local_rot(V, R3, cpim, cjo, cro, full=False):
    # Maya: local = target * parentInverse (with its scale/shear), rotation by X-first Gram-Schmidt
    pinv = getm(V, cpim)
    if not full:
        # orient/aim constraints: pure rotation of the parent world
        local = R3 @ rot_part(inv4(pinv)).T
        jo = getv(V, cjo)
        if jo[0] != 0 or jo[1] != 0 or jo[2] != 0:
            local = local @ euler_mat(jo[0], jo[1], jo[2], 0)[:3, :3].T
        return rot3_euler(local, int(V[cro]))
    M = R3 @ pinv[:3, :3]
    if det3(M) < 0:
        M = -M  # mirrored: Maya negates all axes
    x = M[0] / max(math.sqrt(np.dot(M[0], M[0])), 1e-300)
    y = M[1] - np.dot(M[1], x) * x
    y = y / max(math.sqrt(np.dot(y, y)), 1e-300)
    z = np.cross(x, y)
    local = np.empty((3, 3))
    local[0] = x; local[1] = y; local[2] = z
    jo = getv(V, cjo)
    if jo[0] != 0 or jo[1] != 0 or jo[2] != 0:
        local = local @ euler_mat(jo[0], jo[1], jo[2], 0)[:3, :3].T
    return rot3_euler(local, int(V[cro]))


@njit(cache=True, error_model='numpy')
def op_parentcon(V, a):
    # cpim crp crt cjo cro restT restR outT outR n [tw w offT offR]
    n = a[9]
    tot = 0.0
    for i in range(n):
        tot += V[a[10 + 4 * i + 1]]
    if n == 0 or tot < 1e-12:
        setv(V, a[7], getv(V, a[5])); setv(V, a[8], getv(V, a[6]))
        return
    pos = np.zeros(3)
    q0 = np.zeros(4)
    acc = np.zeros(4)
    for i in range(n):
        b = 10 + 4 * i
        w = V[a[b + 1]] / tot
        oT = getv(V, a[b + 2]); oR = getv(V, a[b + 3])
        r = mm(mm(euler_mat(oR[0], oR[1], oR[2], 0), tmat(oT[0], oT[1], oT[2])), getm(V, a[b]))
        pos += np.array([r[3, 0], r[3, 1], r[3, 2]]) * w
        q = quat_gs(r)
        if i == 0:
            q0 = q
        if np.dot(q0, q) < 0:
            q = -q
        acc += q * w
    nq = math.sqrt(np.dot(acc, acc))
    acc = acc / nq if nq > 0 else np.array([0.0, 0.0, 0.0, 1.0])
    if n == 2:
        # per target: tw w offT offR ; Maya blends two targets with a true slerp
        o0 = getv(V, a[13]); t0 = getv(V, a[12]); o1 = getv(V, a[17]); t1 = getv(V, a[16])
        r0 = mm(mm(euler_mat(o0[0], o0[1], o0[2], 0), tmat(t0[0], t0[1], t0[2])), getm(V, a[10]))
        r1 = mm(mm(euler_mat(o1[0], o1[1], o1[2], 0), tmat(t1[0], t1[1], t1[2])), getm(V, a[14]))
        acc = qslerp2(quat_gs(r0), quat_gs(r1), V[a[15]] / tot)
    lp = xform_pt(pos, getm(V, a[0]))
    setv(V, a[7], lp - getv(V, a[1]) - getv(V, a[2]))
    setv(V, a[8], euler_near(to_local_rot(V, quat_mat(acc)[:3, :3], a[0], a[3], a[4], True), getv(V, a[8]), int(V[a[4]])))


@njit(cache=True, error_model='numpy')
def op_pointcon(V, D, a):
    # cpim crp crt offset restT outT n [tw w pivotD]
    n = a[6]
    tot = 0.0
    for i in range(n):
        tot += V[a[7 + 3 * i + 1]]
    if n == 0 or tot < 1e-12:
        setv(V, a[5], getv(V, a[4]))
        return
    pos = np.zeros(3)
    for i in range(n):
        b = 7 + 3 * i
        piv = np.array([D[a[b + 2]], D[a[b + 2] + 1], D[a[b + 2] + 2]])
        pos += xform_pt(piv, getm(V, a[b])) * (V[a[b + 1]] / tot)
    lp = xform_pt(pos, getm(V, a[0])) + getv(V, a[3])
    setv(V, a[5], lp - getv(V, a[1]) - getv(V, a[2]))


@njit(cache=True, error_model='numpy')
def op_orientcon(V, a):
    # cpim cjo cro offset restR outR n [tw w]
    n = a[6]
    tot = 0.0
    for i in range(n):
        tot += V[a[7 + 2 * i + 1]]
    if n == 0 or tot < 1e-12:
        setv(V, a[5], getv(V, a[4]))
        return
    acc = np.zeros(4); q0 = np.zeros(4)
    for i in range(n):
        q = quat_gs(getm(V, a[7 + 2 * i]))
        if i == 0:
            q0 = q
        if np.dot(q0, q) < 0:
            q = -q
        acc += q * (V[a[7 + 2 * i + 1]] / tot)
    nq = math.sqrt(np.dot(acc, acc))
    acc = acc / nq if nq > 0 else np.array([0.0, 0.0, 0.0, 1.0])
    if n == 2:
        # Maya blends two targets with a true slerp
        acc = qslerp2(quat_gs(getm(V, a[7])), quat_gs(getm(V, a[9])), V[a[10]] / tot)
    off = getv(V, a[3])
    R = euler_mat(off[0], off[1], off[2], 0)[:3, :3] @ quat_mat(acc)[:3, :3]
    setv(V, a[5], euler_near(to_local_rot(V, R, a[0], a[1], a[2]), getv(V, a[5]), int(V[a[2]])))


@njit(cache=True, error_model='numpy')
def op_scalecon(V, a):
    # cpim offset restS outS n [tw w]
    n = a[4]
    tot = 0.0
    for i in range(n):
        tot += V[a[5 + 2 * i + 1]]
    if n == 0 or tot < 1e-12:
        setv(V, a[3], getv(V, a[2]))
        return
    s = np.zeros(3)
    for i in range(n):
        M = getm(V, a[5 + 2 * i]); w = V[a[5 + 2 * i + 1]] / tot
        t_, r_, sc, sh_, R_ = decompose_shear(M, 0)
        s += sc * w
    P = getm(V, a[0])
    t_, r_, ps, sh_, R_ = decompose_shear(P, 0)
    off = getv(V, a[1])
    setv(V, a[3], s * ps * off)


@njit(cache=True, error_model='numpy')
def frame3(x, y):
    z = np.cross(x, y)
    nz = math.sqrt(np.dot(z, z))
    if nz < 1e-12:
        y = np.array([0.0, 1.0, 0.0]) if abs(x[1]) < 0.9 else np.array([1.0, 0.0, 0.0])
        z = np.cross(x, y); nz = math.sqrt(np.dot(z, z))
    z = z / nz
    y = np.cross(z, x)
    F = np.empty((3, 3))
    F[0] = x; F[1] = y; F[2] = z
    return F


@njit(cache=True, error_model='numpy')
def op_aimcon(V, a):
    # cpim ct crp crt cjo cro aim up wut wuv wum offset restR outR n [tw w]
    n = a[14]
    tot = 0.0
    for i in range(n):
        tot += V[a[15 + 2 * i + 1]]
    if n == 0 or tot < 1e-12:
        setv(V, a[13], getv(V, a[12]))
        return
    tgt = np.zeros(3)
    for i in range(n):
        M = getm(V, a[15 + 2 * i])
        tgt += np.array([M[3, 0], M[3, 1], M[3, 2]]) * (V[a[15 + 2 * i + 1]] / tot)
    pw = inv4(getm(V, a[0]))
    src = xform_pt(getv(V, a[1]) + getv(V, a[2]) + getv(V, a[3]), pw)
    aw = tgt - src
    na = math.sqrt(np.dot(aw, aw))
    if na < 1e-12:
        setv(V, a[13], getv(V, a[12]))
        return
    aw = aw / na
    av = getv(V, a[6]); av = av / max(math.sqrt(np.dot(av, av)), 1e-300)
    uv = getv(V, a[7]); uv = uv / max(math.sqrt(np.dot(uv, uv)), 1e-300)
    wut = int(V[a[8]]); wuv = getv(V, a[9]); wum = getm(V, a[10])
    if wut == 0:
        upw = np.array([0.0, 1.0, 0.0])
    elif wut == 1:
        upw = np.array([wum[3, 0], wum[3, 1], wum[3, 2]]) - src
    elif wut == 2:
        upw = xform_vec(wuv, wum)
    elif wut == 3:
        upw = wuv
    else:
        upw = np.zeros(3)
    if wut == 4:
        rot = rot_between(av, aw)[:3, :3]
    else:
        L = frame3(av, uv); W = frame3(aw, upw)
        rot = L.T @ W
    off = getv(V, a[11])
    R = euler_mat(off[0], off[1], off[2], 0)[:3, :3] @ rot
    setv(V, a[13], euler_near(to_local_rot(V, R, a[0], a[4], a[5]), getv(V, a[13]), int(V[a[5]])))


@njit(cache=True, error_model='numpy')
def op_polecon(V, a):
    # cpim startT startPW restT outT n [tw w]
    n = a[5]
    tot = 0.0
    for i in range(n):
        tot += V[a[6 + 2 * i + 1]]
    if n == 0 or tot < 1e-12:
        setv(V, a[4], getv(V, a[3]))
        return
    pos = np.zeros(3)
    for i in range(n):
        M = getm(V, a[6 + 2 * i])
        pos += np.array([M[3, 0], M[3, 1], M[3, 2]]) * (V[a[6 + 2 * i + 1]] / tot)
    start = xform_pt(getv(V, a[1]), getm(V, a[2]))
    setv(V, a[4], xform_vec(pos - start, getm(V, a[0])))


# --------------------------------------------------------------------------- IK
@njit(cache=True, error_model='numpy')
def ik_local(V, D, tslot, doff):
    """joint record in D at doff: ra(3) jo(3) ro rest(3)"""
    t = getv(V, tslot)
    ra = euler_mat(D[doff], D[doff + 1], D[doff + 2], 0)
    jo = euler_mat(D[doff + 3], D[doff + 4], D[doff + 5], 0)
    ro = D[doff + 6]
    R = euler_mat(D[doff + 7], D[doff + 8], D[doff + 9], ro)
    return mm(mm(mm(ra, R), jo), tmat(t[0], t[1], t[2])), ra, jo, ro


@njit(cache=True, error_model='numpy')
def op_ikrp(V, D, a):
    # rootPW handleW handlePW pv twist blend nj [tslot doff outR]*nj
    rootP = getm(V, a[0]); goal = getm(V, a[1])[3, :3].copy()
    nj = a[6]
    P = np.zeros((nj, 3)); W = np.zeros((nj, 3, 3))
    parent = rootP
    for i in range(nj):
        m, ra, jo, ro = ik_local(V, D, a[7 + 3 * i], a[8 + 3 * i])
        m = mm(m, parent)
        P[i] = m[3, :3]
        W[i] = norm_rows3(m[:3, :3])
        parent = m
    nb = nj - 1
    WR = np.zeros((2, 3, 3))
    if nj == 2:
        # single chain: follow the handle's rotation (delta from rest), then aim at the handle
        hs = a[7 + 3 * nj + 1]
        H = norm_rows3(getm(V, a[1])[:3, :3])
        # K = joint rest world rotation relative to the handle, captured once at the settled rest pose
        if V[hs] == 0.0 and V[hs + 4] == 0.0 and V[hs + 8] == 0.0:
            K0 = W[0] @ H.T
            for i in range(3):
                for j in range(3):
                    V[hs + 3 * i + j] = K0[i, j]
        K = np.empty((3, 3))
        for i in range(3):
            for j in range(3):
                K[i, j] = V[hs + 3 * i + j]
        W0 = K @ H
        bone = ((P[1] - P[0]) @ W[0].T) @ W0
        R = rot_between(bone, goal - P[0])[:3, :3]
        WR[0] = W0 @ R
    else:
        A = P[0]; B = P[1]; C = P[2]
        l1 = math.sqrt(np.dot(B - A, B - A)); l2 = math.sqrt(np.dot(C - B, C - B))
        tgt = goal - A
        d = math.sqrt(np.dot(tgt, tgt))
        d = min(max(d, abs(l1 - l2)), l1 + l2)
        axis = np.cross(B - A, C - B)
        if math.sqrt(np.dot(axis, axis)) < 1e-10:
            axis = np.array([0.0, 0.0, 1.0])
        axis = axis / math.sqrt(np.dot(axis, axis))
        ac = math.sqrt(np.dot(C - A, C - A))
        c1 = (l1 * l1 + l2 * l2 - ac * ac) / (2 * l1 * l2); c1 = min(1.0, max(-1.0, c1))
        c2 = (l1 * l1 + l2 * l2 - d * d) / (2 * l1 * l2); c2 = min(1.0, max(-1.0, c2))
        delta = math.acos(c1) - math.acos(c2)
        Rb = axis_angle(axis, delta)[:3, :3]
        newc = B + (C - B) @ Rb
        W1 = W[1] @ Rb
        Ra = rot_between(newc - A, tgt)[:3, :3]
        W0 = W[0] @ Ra
        W1 = W1 @ Ra
        pv = getv(V, a[3])
        pvw = xform_vec(pv, getm(V, a[2]))
        tl = math.sqrt(np.dot(tgt, tgt))
        x1 = tgt / tl if tl > 0 else np.array([1.0, 0.0, 0.0])
        # align the chain plane (normal = bend axis after the aim rotation) with the plane (handle, pole)
        cn = axis @ Ra
        cn = cn - np.dot(cn, x1) * x1
        pp = pvw - np.dot(pvw, x1) * x1
        wn = np.cross(pp, x1)
        Rt = Ra
        if math.sqrt(np.dot(cn, cn)) > 1e-10 and math.sqrt(np.dot(wn, wn)) > 1e-10:
            ang = math.atan2(np.dot(np.cross(cn, wn), x1), np.dot(cn, wn))
            Rt = Ra @ axis_angle(x1, ang)[:3, :3]
        W0 = W[0]
        W1 = W[1] @ Rb
        tw = V[a[4]]
        if tw != 0:
            Rt = Rt @ axis_angle(x1, tw)[:3, :3]
        WR[0] = W0 @ Rt
        WR[1] = W1 @ Rt
    prot = norm_rows3(rootP[:3, :3])
    blend = V[a[5]]
    for i in range(min(nb, 2)):
        doff = a[8 + 3 * i]
        ra = euler_mat(D[doff], D[doff + 1], D[doff + 2], 0)[:3, :3]
        jo = euler_mat(D[doff + 3], D[doff + 4], D[doff + 5], 0)[:3, :3]
        ro = D[doff + 6]
        r3 = ra.T @ (WR[i] @ prot.T) @ jo.T
        e = rot3_euler(r3, ro)
        if blend < 1.0:
            qa = mat_quat(euler_mat(D[doff + 7], D[doff + 8], D[doff + 9], ro))
            qb = mat_quat(euler_mat(e[0], e[1], e[2], ro))
            e = rot3_euler(quat_mat(slerp(qa, qb, blend))[:3, :3], ro)
        setv(V, a[9 + 3 * i], e)
        prot = WR[i]


@njit(cache=True, error_model='numpy')
def op_ikspline(V, G, D, a):
    """Spline IK: joints follow the curve keeping bone lengths (sphere intersection).
    args: rootPW gcurve topo twist roll nj upType upM upMEnd upV upVEnd fwdAxis upAxis twistEnable [tslot doff outR]*nj"""
    rootP = getm(V, a[0]); g = a[1]; topo = a[2]
    nj = a[5]
    base = 15
    # rest chain (FK from rest rotations)
    P = np.zeros((nj, 3)); W = np.zeros((nj, 3, 3))
    parent = rootP
    for i in range(nj):
        m, ra, jo, ro = ik_local(V, D, a[base + 3 * i], a[base + 1 + 3 * i])
        m = mm(m, parent)
        P[i] = m[3, :3]; W[i] = norm_rows3(m[:3, :3]); parent = m
    lo, hi = curve_domain(D, topo)
    # new positions
    NP = np.zeros((nj, 3))
    NP[0] = curve_eval(D, topo, G, g, lo, 0)[0]
    rslot = a[base + 3 * nj]
    if rslot >= 0:
        # root on curve: move the root joint onto the curve start (in its parent space)
        lt = xform_pt(NP[0], inv4(rootP))
        setv(V, rslot, lt)
        parent = rootP
        for i in range(nj):
            m, ra, jo, ro = ik_local(V, D, a[base + 3 * i], a[base + 1 + 3 * i])
            m = mm(m, parent)
            P[i] = m[3, :3]; W[i] = norm_rows3(m[:3, :3]); parent = m
    u = lo
    for i in range(1, nj):
        L = math.sqrt(np.dot(P[i] - P[i - 1], P[i] - P[i - 1]))
        # march along curve until chord distance >= L
        step = (hi - lo) / 400.0
        prev_u = u
        found = False
        while u < hi:
            u2 = min(u + step, hi)
            p2 = curve_eval(D, topo, G, g, u2, 0)[0]
            dd = math.sqrt(np.dot(p2 - NP[i - 1], p2 - NP[i - 1]))
            if dd >= L:
                # bisection
                a0 = u; b0 = u2
                for _ in range(40):
                    mmid = 0.5 * (a0 + b0)
                    pm = curve_eval(D, topo, G, g, mmid, 0)[0]
                    if math.sqrt(np.dot(pm - NP[i - 1], pm - NP[i - 1])) < L:
                        a0 = mmid
                    else:
                        b0 = mmid
                u = 0.5 * (a0 + b0)
                found = True
                break
            u = u2
        if found:
            NP[i] = curve_eval(D, topo, G, g, u, 0)[0]
        else:
            # beyond the curve end: Maya clamps the joint onto the curve end point
            NP[i] = curve_eval(D, topo, G, g, hi, 0)[0]
    # orientation: minimal rotation of each rest bone onto new bone, accumulated down the chain
    WR = np.zeros((nj, 3, 3))
    Racc = np.eye(3)
    for i in range(nj - 1):
        rest_dir = (P[i + 1] - P[i]) @ Racc
        R = rot_between(rest_dir, NP[i + 1] - NP[i])[:3, :3]
        Racc = Racc @ R
        WR[i] = W[i] @ Racc
    WR[nj - 1] = W[nj - 1] @ Racc
    # twist distribution (roll at start, twist spread)
    twist = V[a[3]]; roll = V[a[4]]
    utype = int(V[a[6]])
    if V[a[14]] > 0.5 and utype >= 3 and utype <= 6:
        # advanced twist. 3/4: object rotation up (vectors in the matrices' space); 5/6: vector up (world)
        upv = getv(V, a[9]); upve = getv(V, a[10])
        if utype == 3 or utype == 4:
            us = xform_vec(upv, getm(V, a[7]))
            ue = xform_vec(upve, getm(V, a[8])) if utype == 4 else us
        else:
            us = upv
            ue = upve if utype == 6 else upv
        uax = int(V[a[12]])
        ax = 1 if uax <= 2 else (2 if uax <= 5 else 0)
        sgn = -1.0 if uax in (1, 4, 7) else 1.0
        closest = uax in (2, 5, 8)
        # Maya: per joint i (0..nj-2) the up vector is the great-circle slerp of the start/end up vectors
        # at f = i/(nj-2), projected on the bone; extra twist (ramp / start-end / total) about the bone.
        ex = base + 3 * nj + 1
        vtype = int(V[a[ex]]); tend = V[a[ex + 1]]; ro_ = a[ex + 2]; nr = a[ex + 3]
        usn = us / max(math.sqrt(np.dot(us, us)), 1e-300)
        uen = ue / max(math.sqrt(np.dot(ue, ue)), 1e-300)
        om = math.acos(min(1.0, max(-1.0, np.dot(usn, uen))))
        for i in range(nj - 1):
            if i > 0 and math.sqrt(np.dot(NP[i + 1] - NP[i], NP[i + 1] - NP[i])) < 1e-9:
                # zero-length bone: keep the rest relation to the parent joint
                WR[i] = (W[i] @ W[i - 1].T) @ WR[i - 1]
                continue
            fwd = WR[i][0]
            f = (i / (nj - 2)) if nj > 2 else 0.0
            if om > 1e-9:
                target_up = (math.sin((1 - f) * om) * usn + math.sin(f * om) * uen) / math.sin(om)
            else:
                target_up = usn
            cur_up = WR[i][ax] * sgn
            if closest and np.dot(cur_up, target_up) < 0:
                cur_up = -cur_up
            cu = cur_up - np.dot(cur_up, fwd) * fwd
            tu = target_up - np.dot(target_up, fwd) * fwd
            ang = 0.0
            if math.sqrt(np.dot(cu, cu)) > 1e-10 and math.sqrt(np.dot(tu, tu)) > 1e-10:
                ang = math.atan2(np.dot(np.cross(cu, tu), fwd), np.dot(cu, tu))
            extra = 0.0
            if vtype == 2 and nr > 0:
                # ramp entries (position, value in degrees), linear interpolation
                pv = D[ro_ + 1]; vv = V[a[ex + 4]]
                if f <= pv:
                    extra = vv
                else:
                    extra = V[a[ex + 4 + nr - 1]]
                    for k in range(nr - 1):
                        p0 = D[ro_ + 1 + 2 * k]; p1 = D[ro_ + 1 + 2 * (k + 1)]
                        if f >= p0 and f <= p1:
                            v0 = V[a[ex + 4 + k]]; v1 = V[a[ex + 4 + k + 1]]
                            extra = v0 + (v1 - v0) * ((f - p0) / (p1 - p0) if p1 > p0 else 0.0)
                            break
                extra = math.radians(extra)
            elif vtype == 1:
                extra = V[a[13]] + (tend - V[a[13]]) * f
            elif vtype == 0:
                extra = V[a[13]] * f
            WR[i] = WR[i] @ axis_angle(fwd, ang + extra)[:3, :3]
        if twist != 0 or roll != 0:
            for i in range(nj):
                fwd = WR[i][0]
                f = i / max(nj - 1, 1)
                WR[i] = WR[i] @ axis_angle(fwd, roll + twist * f)[:3, :3]
    elif twist != 0 or roll != 0:
        for i in range(nj):
            fwd = WR[i][0]
            f = i / max(nj - 1, 1)
            WR[i] = WR[i] @ axis_angle(fwd, roll + twist * f)[:3, :3]
    prot = norm_rows3(rootP[:3, :3])
    for i in range(nj - 1):
        doff = a[base + 1 + 3 * i]
        ra = euler_mat(D[doff], D[doff + 1], D[doff + 2], 0)[:3, :3]
        jo = euler_mat(D[doff + 3], D[doff + 4], D[doff + 5], 0)[:3, :3]
        ro = D[doff + 6]
        r3 = ra.T @ (WR[i] @ prot.T) @ jo.T
        setv(V, a[base + 2 + 3 * i], rot3_euler(r3, ro))
        prot = WR[i]


# --------------------------------------------------------------------------- geometry
@njit(cache=True, error_model='numpy')
def op_geocopy(G, a):
    s = a[0]; d = a[1]; n = a[2]
    if s != d:
        for i in range(3 * n):
            G[d + i] = G[s + i]


@njit(cache=True, parallel=True, error_model='numpy')
def op_geoxform(V, G, a):
    s = a[0]; d = a[1]; n = a[2]
    M = getm(V, a[3])
    if a[4] == 1:
        M = inv4(M)
    for i in prange(n):
        x = G[s + 3 * i]; y = G[s + 3 * i + 1]; z = G[s + 3 * i + 2]
        G[d + 3 * i] = x * M[0, 0] + y * M[1, 0] + z * M[2, 0] + M[3, 0]
        G[d + 3 * i + 1] = x * M[0, 1] + y * M[1, 1] + z * M[2, 1] + M[3, 1]
        G[d + 3 * i + 2] = x * M[0, 2] + y * M[1, 2] + z * M[2, 2] + M[3, 2]


@njit(cache=True, error_model='numpy')
def dq_from_mat(R3, t):
    q = mat_quat_from3(R3)
    tx, ty, tz = t[0], t[1], t[2]
    x, y, z, w = q[0], q[1], q[2], q[3]
    dx = 0.5 * (tx * w + ty * z - tz * y)
    dy = 0.5 * (-tx * z + ty * w + tz * x)
    dz = 0.5 * (tx * y - ty * x + tz * w)
    dw = -0.5 * (tx * x + ty * y + tz * z)
    return q, np.array([dx, dy, dz, dw])


@njit(cache=True, error_model='numpy')
def mat_quat_from3(R3):
    M = np.eye(4)
    M[:3, :3] = R3
    return mat_quat(M)


@njit(cache=True, error_model='numpy')
def skin_prep(V, a, method, ninf):
    """Per-influence matrices (and DQ decomposition), serial: array code here must not become parfors."""
    Gm = getm(V, a[3])
    Gi = inv4(Gm)
    mats = np.zeros((ninf, 4, 4))
    for k in range(ninf):
        mats[k] = mm(mm(mm(Gm, getm(V, a[11 + 2 * k])), getm(V, a[10 + 2 * k])), Gi)
    dq = method == 1 or method == 3
    nq = ninf if dq else 1
    Qr = np.zeros((nq, 4)); Qd = np.zeros((nq, 4)); Sc = np.zeros((nq, 4, 4))
    if dq:
        # Maya DQ: each influence M = G BP W G^-1 is decomposed X-first into scale * shear * rotation.
        # Rotation+translation blend as dual quaternions; the scale part blends linearly and is applied
        # first. Legacy mode (dqsSupportNonRigid off, method 1) keeps only the diagonal scale (no shear).
        for k in range(ninf):
            M3 = mats[k][:3, :3]
            if det3(M3) < 0:
                M3 = -M3
            x = M3[0]; sx = math.sqrt(np.dot(x, x)); xn = x / max(sx, 1e-300)
            yb = M3[1] - np.dot(M3[1], xn) * xn; sy = math.sqrt(np.dot(yb, yb)); yn = yb / max(sy, 1e-300)
            zn = np.cross(xn, yn); sz = np.dot(M3[2], zn)
            R3 = np.empty((3, 3)); R3[0] = xn; R3[1] = yn; R3[2] = zn
            S4 = np.eye(4)
            if method == 3:
                S4[:3, :3] = M3 @ R3.T
            else:
                S4[0, 0] = sx; S4[1, 1] = sy; S4[2, 2] = sz
            Sc[k] = S4
            q, d = dq_from_mat(R3, mats[k][3, :3])
            Qr[k] = q; Qd[k] = d
    return mats, Qr, Qd, Sc


@njit(cache=True, parallel=True, error_model='numpy')
def op_skin(V, G, I, D, a):
    # gin gout nv geomM method env ninf rowptr(I) cols(I) vals(D) [mat bp]*ninf
    gin = a[0]; gout = a[1]; nv = a[2]; method = a[4]; env = V[a[5]]; ninf = a[6]
    rp = a[7]; co = a[8]; vo = a[9]
    mats, Qr, Qd, Sc = skin_prep(V, a, method, ninf)
    dq = method == 1 or method == 3
    for i in prange(nv):
        x = G[gin + 3 * i]; y = G[gin + 3 * i + 1]; z = G[gin + 3 * i + 2]
        s = I[rp + i]; e = I[rp + i + 1]
        if e <= s:
            # no weights: geometry passes through transformed by geom matrix
            G[gout + 3 * i] = x; G[gout + 3 * i + 1] = y; G[gout + 3 * i + 2] = z
            continue
        ox = 0.0; oy = 0.0; oz = 0.0
        if not dq:
            for j in range(s, e):
                k = I[co + j]; w = D[vo + j]
                M = mats[k]
                ox += w * (x * M[0, 0] + y * M[1, 0] + z * M[2, 0] + M[3, 0])
                oy += w * (x * M[0, 1] + y * M[1, 1] + z * M[2, 1] + M[3, 1])
                oz += w * (x * M[0, 2] + y * M[1, 2] + z * M[2, 2] + M[3, 2])
        else:
            # allocation-free DQ blend. Maya: influences in order, each flipped when it points away from
            # the running weighted sum (sequential hemisphere test)
            r0 = 0.0; r1 = 0.0; r2 = 0.0; r3 = 0.0; d0 = 0.0; d1 = 0.0; d2 = 0.0; d3 = 0.0
            s00 = 0.0; s01 = 0.0; s02 = 0.0; s10 = 0.0; s11 = 0.0; s12 = 0.0
            s20 = 0.0; s21 = 0.0; s22 = 0.0; s30 = 0.0; s31 = 0.0; s32 = 0.0
            for j in range(s, e):
                k = I[co + j]; w = D[vo + j]
                if Qr[k, 0] * r0 + Qr[k, 1] * r1 + Qr[k, 2] * r2 + Qr[k, 3] * r3 < 0:
                    ws = -w
                else:
                    ws = w
                r0 += Qr[k, 0] * ws; r1 += Qr[k, 1] * ws; r2 += Qr[k, 2] * ws; r3 += Qr[k, 3] * ws
                d0 += Qd[k, 0] * ws; d1 += Qd[k, 1] * ws; d2 += Qd[k, 2] * ws; d3 += Qd[k, 3] * ws
                s00 += Sc[k, 0, 0] * w; s01 += Sc[k, 0, 1] * w; s02 += Sc[k, 0, 2] * w
                s10 += Sc[k, 1, 0] * w; s11 += Sc[k, 1, 1] * w; s12 += Sc[k, 1, 2] * w
                s20 += Sc[k, 2, 0] * w; s21 += Sc[k, 2, 1] * w; s22 += Sc[k, 2, 2] * w
                s30 += Sc[k, 3, 0] * w; s31 += Sc[k, 3, 1] * w; s32 += Sc[k, 3, 2] * w
            nrm = math.sqrt(r0 * r0 + r1 * r1 + r2 * r2 + r3 * r3)
            r0 /= nrm; r1 /= nrm; r2 /= nrm; r3 /= nrm
            d0 /= nrm; d1 /= nrm; d2 /= nrm; d3 /= nrm
            # scale first (affine)
            px = x * s00 + y * s10 + z * s20 + s30
            py = x * s01 + y * s11 + z * s21 + s31
            pz = x * s02 + y * s12 + z * s22 + s32
            # rotate by unit quaternion (x,y,z,w) = (r0,r1,r2,r3): v' = v + 2w(q x v) + 2 q x (q x v)
            cx = r1 * pz - r2 * py; cy = r2 * px - r0 * pz; cz = r0 * py - r1 * px
            ccx = r1 * cz - r2 * cy; ccy = r2 * cx - r0 * cz; ccz = r0 * cy - r1 * cx
            rx = px + 2.0 * (r3 * cx + ccx); ry = py + 2.0 * (r3 * cy + ccy); rz = pz + 2.0 * (r3 * cz + ccz)
            # translation t = 2 * qd * conj(qr)
            tx = 2 * (-d3 * r0 + d0 * r3 - d1 * r2 + d2 * r1)
            ty = 2 * (-d3 * r1 + d0 * r2 + d1 * r3 - d2 * r0)
            tz = 2 * (-d3 * r2 - d0 * r1 + d1 * r0 + d2 * r3)
            ox = rx + tx; oy = ry + ty; oz = rz + tz
        G[gout + 3 * i] = x + (ox - x) * env
        G[gout + 3 * i + 1] = y + (oy - y) * env
        G[gout + 3 * i + 2] = z + (oz - z) * env


@njit(cache=True, error_model='numpy')
def op_blendshape(V, G, I, D, a):
    # gin gout nv env nt [wslot rows(I) deltas(D) n]
    gin = a[0]; gout = a[1]; nv = a[2]; env = V[a[3]]; nt = a[4]
    if gin != gout:
        for i in range(3 * nv):
            G[gout + i] = G[gin + i]
    for t in range(nt):
        b = 5 + 4 * t
        w = V[a[b]] * env
        if w == 0.0:
            continue
        ro = a[b + 1]; do = a[b + 2]; n = a[b + 3]
        for j in range(n):
            vi = I[ro + j]
            G[gout + 3 * vi] += w * D[do + 3 * j]
            G[gout + 3 * vi + 1] += w * D[do + 3 * j + 1]
            G[gout + 3 * vi + 2] += w * D[do + 3 * j + 2]


@njit(cache=True, parallel=True, error_model='numpy')
def op_cluster(V, G, I, D, a):
    # gin gout nv env geomM M(deform matrix slot) weights(D or -1) members(I or -1) nmem
    gin = a[0]; gout = a[1]; nv = a[2]; env = V[a[3]]
    Gm = getm(V, a[4]); Gi = inv4(Gm)
    T = mm(mm(Gm, getm(V, a[5])), Gi)
    wo = a[6]; mo = a[7]; nm = a[8]
    if gin != gout:
        for i in range(3 * nv):
            G[gout + i] = G[gin + i]
    cnt = nm if mo >= 0 else nv
    for jj in prange(cnt):
        i = np.int64(I[mo + jj]) if mo >= 0 else np.int64(jj)
        w = env * (D[wo + i] if wo >= 0 else 1.0)
        if w == 0.0:
            continue
        x = G[gin + 3 * i]; y = G[gin + 3 * i + 1]; z = G[gin + 3 * i + 2]
        nx = x * T[0, 0] + y * T[1, 0] + z * T[2, 0] + T[3, 0]
        ny = x * T[0, 1] + y * T[1, 1] + z * T[2, 1] + T[3, 1]
        nz = x * T[0, 2] + y * T[1, 2] + z * T[2, 2] + T[3, 2]
        G[gout + 3 * i] = x + (nx - x) * w
        G[gout + 3 * i + 1] = y + (ny - y) * w
        G[gout + 3 * i + 2] = z + (nz - z) * w


@njit(cache=True, parallel=True, error_model='numpy')
def op_softmod(V, G, I, D, a):
    # gin gout nv env geomM M center radius mode curveD ncurve weights members nmem masking
    gin = a[0]; gout = a[1]; nv = a[2]; env = V[a[3]]
    Gm = getm(V, a[4]); Gi = inv4(Gm)
    T = mm(mm(Gm, getm(V, a[5])), Gi)
    c = getv(V, a[6]); rad = V[a[7]]
    co = a[9]; nc = a[10]; wo = a[11]; mo = a[12]; nm = a[13]
    if gin != gout:
        for i in range(3 * nv):
            G[gout + i] = G[gin + i]
    cnt = nm if mo >= 0 else nv
    for jj in prange(cnt):
        i = np.int64(I[mo + jj]) if mo >= 0 else np.int64(jj)
        x = G[gin + 3 * i]; y = G[gin + 3 * i + 1]; z = G[gin + 3 * i + 2]
        wx = x * Gm[0, 0] + y * Gm[1, 0] + z * Gm[2, 0] + Gm[3, 0]
        wy = x * Gm[0, 1] + y * Gm[1, 1] + z * Gm[2, 1] + Gm[3, 1]
        wz = x * Gm[0, 2] + y * Gm[1, 2] + z * Gm[2, 2] + Gm[3, 2]
        d = math.sqrt((wx - c[0]) ** 2 + (wy - c[1]) ** 2 + (wz - c[2]) ** 2)
        if rad <= 0 or d >= rad:
            continue
        f = ramp_eval(D, co, nc, d / rad) if nc > 0 else 1.0 - d / rad
        w = env * f * (D[wo + i] if wo >= 0 else 1.0)
        if w == 0.0:
            continue
        nx = x * T[0, 0] + y * T[1, 0] + z * T[2, 0] + T[3, 0]
        ny = x * T[0, 1] + y * T[1, 1] + z * T[2, 1] + T[3, 1]
        nz = x * T[0, 2] + y * T[1, 2] + z * T[2, 2] + T[3, 2]
        G[gout + 3 * i] = x + (nx - x) * w
        G[gout + 3 * i + 1] = y + (ny - y) * w
        G[gout + 3 * i + 2] = z + (nz - z) * w


@njit(cache=True, error_model='numpy')
def bern(n, i, t):
    c = 1.0
    for k in range(1, i + 1):
        c = c * (n - k + 1) / k
    return c * (t ** i) * ((1 - t) ** (n - i))


@njit(cache=True, error_model='numpy')
def axis_weights(x, ndiv, local, linf):
    """Returns (start index, weights array len ndiv) for lattice axis coordinate x in [0,1]."""
    w = np.zeros(ndiv)
    if ndiv == 1:
        w[0] = 1.0
        return w
    if local == 0 or linf >= ndiv:
        for i in range(ndiv):
            w[i] = bern(ndiv - 1, i, x)
        return w
    # local: window of linf points with Bernstein inside the window
    cells = ndiv - 1
    f = x * cells
    if linf <= 2:
        c = int(math.floor(f))
        if c < 0:
            c = 0
        if c > cells - 1:
            c = cells - 1
        tt = f - c
        w[c] = 1 - tt
        w[c + 1] = tt
        return w
    start = int(math.floor(f - (linf - 1) / 2.0 + 0.5))
    if start < 0:
        start = 0
    if start > ndiv - linf:
        start = ndiv - linf
    tt = (f - start) / (linf - 1)
    for i in range(linf):
        w[start + i] = bern(linf - 1, i, tt)
    return w


@njit(cache=True, parallel=True, error_model='numpy')
def op_ffd(V, G, I, D, a):
    # gin gout nv env geomM baseM defM glat S T U local lS lT lU weights members nmem
    gin = a[0]; gout = a[1]; nv = a[2]; env = V[a[3]]
    Gm = getm(V, a[4]); Gi = inv4(Gm)
    Bi = inv4(getm(V, a[5]))
    Dm = getm(V, a[6])
    gl = a[7]; S = a[8]; T = a[9]; U = a[10]
    local = a[11]; lS = a[12]; lT = a[13]; lU = a[14]
    wo = a[15]; mo = a[16]; nm = a[17]
    fastpath = (local == 1 and lS <= 2 and lT <= 2 and lU <= 2) or (S <= 2 and T <= 2 and U <= 2)
    if gin != gout:
        for i in range(3 * nv):
            G[gout + i] = G[gin + i]
    cnt = nm if mo >= 0 else nv
    for jj in prange(cnt):
        i = np.int64(I[mo + jj]) if mo >= 0 else np.int64(jj)
        w = env * (D[wo + i] if wo >= 0 else 1.0)
        if w == 0.0:
            continue
        p0 = G[gin + 3 * i]; p1 = G[gin + 3 * i + 1]; p2 = G[gin + 3 * i + 2]
        wx = p0 * Gm[0, 0] + p1 * Gm[1, 0] + p2 * Gm[2, 0] + Gm[3, 0]
        wy = p0 * Gm[0, 1] + p1 * Gm[1, 1] + p2 * Gm[2, 1] + Gm[3, 1]
        wz = p0 * Gm[0, 2] + p1 * Gm[1, 2] + p2 * Gm[2, 2] + Gm[3, 2]
        s = wx * Bi[0, 0] + wy * Bi[1, 0] + wz * Bi[2, 0] + Bi[3, 0] + 0.5
        t = wx * Bi[0, 1] + wy * Bi[1, 1] + wz * Bi[2, 1] + Bi[3, 1] + 0.5
        u = wx * Bi[0, 2] + wy * Bi[1, 2] + wz * Bi[2, 2] + Bi[3, 2] + 0.5
        if fastpath:
            fs = s * (S - 1); ft = t * (T - 1); fu = u * (U - 1)
            i0 = min(max(int(math.floor(fs)), 0), max(S - 2, 0)); j0 = min(max(int(math.floor(ft)), 0), max(T - 2, 0)); k0 = min(max(int(math.floor(fu)), 0), max(U - 2, 0))
            a_ = fs - i0; b_ = ft - j0; c_ = fu - k0
            qx = 0.0; qy = 0.0; qz = 0.0
            for dk in range(2):
                wk = c_ if dk == 1 else 1.0 - c_
                kk = min(k0 + dk, U - 1)
                for dj in range(2):
                    wj = b_ if dj == 1 else 1.0 - b_
                    jj2 = min(j0 + dj, T - 1)
                    for di in range(2):
                        wi = a_ if di == 1 else 1.0 - a_
                        ii = min(i0 + di, S - 1)
                        bw = wi * wj * wk
                        idx = (kk * T + jj2) * S + ii
                        qx += bw * G[gl + 3 * idx]; qy += bw * G[gl + 3 * idx + 1]; qz += bw * G[gl + 3 * idx + 2]
            nwx = qx * Dm[0, 0] + qy * Dm[1, 0] + qz * Dm[2, 0] + Dm[3, 0]
            nwy = qx * Dm[0, 1] + qy * Dm[1, 1] + qz * Dm[2, 1] + Dm[3, 1]
            nwz = qx * Dm[0, 2] + qy * Dm[1, 2] + qz * Dm[2, 2] + Dm[3, 2]
            nlx = nwx * Gi[0, 0] + nwy * Gi[1, 0] + nwz * Gi[2, 0] + Gi[3, 0]
            nly = nwx * Gi[0, 1] + nwy * Gi[1, 1] + nwz * Gi[2, 1] + Gi[3, 1]
            nlz = nwx * Gi[0, 2] + nwy * Gi[1, 2] + nwz * Gi[2, 2] + Gi[3, 2]
            G[gout + 3 * i] = p0 + (nlx - p0) * w
            G[gout + 3 * i + 1] = p1 + (nly - p1) * w
            G[gout + 3 * i + 2] = p2 + (nlz - p2) * w
            continue
        p = np.array([p0, p1, p2])
        ws = axis_weights(s, S, local, lS); wt = axis_weights(t, T, local, lT); wu = axis_weights(u, U, local, lU)
        q = np.zeros(3)
        for k in range(U):
            if wu[k] == 0.0:
                continue
            for j in range(T):
                if wt[j] == 0.0:
                    continue
                for ii in range(S):
                    b = ws[ii] * wt[j] * wu[k]
                    if b == 0.0:
                        continue
                    idx = (k * T + j) * S + ii
                    q[0] += b * G[gl + 3 * idx]; q[1] += b * G[gl + 3 * idx + 1]; q[2] += b * G[gl + 3 * idx + 2]
        nw = xform_pt(q, Dm)
        nl = xform_pt(nw, Gi)
        G[gout + 3 * i] = p[0] + (nl[0] - p[0]) * w
        G[gout + 3 * i + 1] = p[1] + (nl[1] - p[1]) * w
        G[gout + 3 * i + 2] = p[2] + (nl[2] - p[2]) * w


@njit(cache=True, error_model='numpy')
def op_tweak(V, G, D, a):
    gin = a[0]; gout = a[1]; nv = a[2]; do = a[3]
    for i in range(3 * nv):
        G[gout + i] = G[gin + i] + D[do + i]


@njit(cache=True, error_model='numpy')
def op_cfme(G, I, a):
    gm = a[0]; gout = a[1]; n = a[2]; io = a[3]
    for j in range(n):
        vi = I[io + j]
        G[gout + 3 * j] = G[gm + 3 * vi]; G[gout + 3 * j + 1] = G[gm + 3 * vi + 1]; G[gout + 3 * j + 2] = G[gm + 3 * vi + 2]


@njit(cache=True, error_model='numpy')
def op_poci(V, G, D, a):
    g = a[0]; topo = a[1]
    u = V[a[2]]
    lo, hi = curve_domain(D, topo)
    if V[a[3]] > 0.5:
        u = lo + u * (hi - lo)
    r = curve_eval(D, topo, G, g, u, 1)
    setv(V, a[4], r[0])
    if a[5] >= 0:
        setv(V, a[5], r[1])


@njit(cache=True, error_model='numpy')
def op_arctable(V, G, D, a):
    g = a[0]; topo = a[1]; o = a[2]; nseg = a[3]
    lo, hi = curve_domain(D, topo)
    h = (hi - lo) / nseg
    V[o] = 0.0
    N = np.empty(8); left = np.empty(8); right = np.empty(8)
    for k in range(nseg):
        a0 = lo + k * h
        tot = 0.0
        for j in range(8):
            u = a0 + 0.5 * h + 0.5 * h * GL_X[j]
            tot += GL_W[j] * deriv_len(D, topo, G, g, u, N, left, right)
        V[o + k + 1] = V[o + k] + 0.5 * h * tot


@njit(cache=True, error_model='numpy')
def param_from_table(V, G, D, g, topo, o, nseg, frac):
    lo, hi = curve_domain(D, topo)
    h = (hi - lo) / nseg
    total = V[o + nseg]
    target = frac * total
    if target <= 0:
        return lo
    if target >= total:
        return hi
    lo_i = 0; hi_i = nseg
    while hi_i - lo_i > 1:
        mid = (lo_i + hi_i) // 2
        if V[o + mid] < target:
            lo_i = mid
        else:
            hi_i = mid
    sgi = lo_i
    seg = V[o + sgi + 1] - V[o + sgi]
    u = lo + (sgi + ((target - V[o + sgi]) / seg if seg > 0 else 0.0)) * h
    for _ in range(4):
        L = V[o + sgi] + arc_length(D, topo, G, g, lo + sgi * h, u, 1)
        d = curve_eval(D, topo, G, g, u, 1)
        sp = math.sqrt(d[1, 0] ** 2 + d[1, 1] ** 2 + d[1, 2] ** 2)
        if sp < 1e-12:
            break
        du = (L - target) / sp
        u -= du
        if abs(du) < 1e-10:
            break
    return u


@njit(cache=True, error_model='numpy')
def op_motionpath(V, G, D, a):
    g = a[0]; topo = a[1]
    u = V[a[2]]
    if V[a[3]] > 0.5:
        u = param_from_table(V, G, D, g, topo, a[5], a[6], u)
    r = curve_eval(D, topo, G, g, u, 0)
    setv(V, a[4], r[0])


@njit(cache=True, error_model='numpy')
def op_curveinfo(V, G, D, a):
    g = a[0]; topo = a[1]
    lo, hi = curve_domain(D, topo)
    ncv = int(D[topo + 2]); p = int(D[topo])
    V[a[2]] = arc_length(D, topo, G, g, lo, hi, max(4, (ncv - p) * 2))


@njit(cache=True, error_model='numpy')
def op_follicle(V, G, D, a):
    # gsurf topo u v outT outR mode
    P, Pu, Pv = surface_eval(D, a[1], G, a[0], V[a[2]], V[a[3]])
    WM = getm(V, a[7])
    P = xform_pt(P, WM)
    Pu = xform_vec(Pu, WM)
    Pv = xform_vec(Pv, WM)
    setv(V, a[4], P)
    n = np.cross(Pu, Pv)
    nn = math.sqrt(np.dot(n, n))
    if nn < 1e-300:
        return
    n = n / nn
    x = Pu / max(math.sqrt(np.dot(Pu, Pu)), 1e-300)
    mode = a[6]
    R = np.empty((3, 3))
    if mode == 0:
        # X = normal, Y = dPdu orthogonalised, Z = X x Y
        y = x - np.dot(x, n) * n
        y = y / max(math.sqrt(np.dot(y, y)), 1e-300)
        R[0] = n; R[1] = y; R[2] = np.cross(n, y)
    else:
        z = np.cross(x, n)
        R[0] = x; R[1] = n; R[2] = -z
    setv(V, a[5], rot3_euler(R, 0))


@njit(cache=True, error_model='numpy')
def op_locator(V, a):
    setv(V, a[2], xform_pt(getv(V, a[0]), getm(V, a[1])))


@njit(cache=True, error_model='numpy')
def op_clusterhandle(V, a):
    # handle matrix (local), parentWorld -> pre, weighted, post
    L = getm(V, a[0]); PW = getm(V, a[1])
    setm(V, a[2], inv4(PW))
    setm(V, a[3], L)
    setm(V, a[4], PW)


op_skin_s = njit(cache=True, error_model='numpy')(op_skin.py_func)
op_cluster_s = njit(cache=True, error_model='numpy')(op_cluster.py_func)
op_softmod_s = njit(cache=True, error_model='numpy')(op_softmod.py_func)
op_ffd_s = njit(cache=True, error_model='numpy')(op_ffd.py_func)
op_geoxform_s = njit(cache=True, error_model='numpy')(op_geoxform.py_func)
PAR_MIN = 3000

@njit(cache=True, error_model='numpy')
def op_bslive(V, G, a):
    # gin gout gtarget n weight env : out += w*env*(target - in)
    gin = a[0]; gout = a[1]; gt = a[2]; n = a[3]
    w = V[a[4]] * V[a[5]]
    if w == 0.0:
        return
    for i in range(3 * n):
        G[gout + i] += w * (G[gt + i] - G[gin + i])


# --------------------------------------------------------------------------- dispatcher
@njit(cache=True, error_model='numpy', nogil=True)
def run(P, V, G, D, I, start, end):
    pc = start
    while pc < end:
        op = P[pc]; n = P[pc + 1]
        a = P[pc + 2: pc + 2 + n]
        pc += 2 + n
        if op == 0:
            V[a[1]] = V[a[0]]
        elif op == 1:
            for k in range(a[2]):
                V[a[1] + k] = V[a[0] + k]
        elif op == 2:
            op_transform_fast(V, a)
        elif op == 3:
            op_multdiv(V, a)
        elif op == 4:
            op_pma(V, a)
        elif op == 5:
            op_reverse(V, a)
        elif op == 6:
            op_condition(V, a)
        elif op == 7:
            op_blendcolors(V, a)
        elif op == 8:
            op_blendtwo(V, a)
        elif op == 9:
            op_clamp(V, a)
        elif op == 10:
            op_setrange(V, a)
        elif op == 11:
            op_remap(V, D, a)
        elif op == 12:
            op_unitconv(V, a)
        elif op == 13:
            V[a[2]] = V[a[0]] + V[a[1]]
        elif op == 14:
            V[a[2]] = V[a[0]] * V[a[1]]
        elif op == 15:
            op_distance(V, a)
        elif op == 16:
            op_vecprod(V, a)
        elif op == 17:
            op_choice(V, a)
        elif op == 18:
            op_multmatrix_fast(V, a)
        elif op == 19:
            op_invmatrix_fast(V, a)
        elif op == 20:
            op_decompose(V, a)
        elif op == 21:
            op_compose(V, a)
        elif op == 22:
            op_pickmatrix(V, a)
        elif op == 23:
            op_blendmatrix(V, a)
        elif op == 24:
            op_aimmatrix(V, a)
        elif op == 25:
            op_quat2euler(V, a)
        elif op == 26:
            op_euler2quat(V, a)
        elif op == 27:
            op_blendweighted(V, a)
        elif op == 28:
            V[a[1]] = eval_curve(D, a[2], a[3], V[a[0]], a[4], a[5])
        elif op == 29:
            op_parentcon(V, a)
        elif op == 30:
            op_pointcon(V, D, a)
        elif op == 31:
            op_orientcon(V, a)
        elif op == 32:
            op_scalecon(V, a)
        elif op == 33:
            op_aimcon(V, a)
        elif op == 34:
            op_polecon(V, a)
        elif op == 35:
            op_ikrp(V, D, a)
        elif op == 36:
            op_ikspline(V, G, D, a)
        elif op == 37:
            op_geocopy(G, a)
        elif op == 38:
            if a[2] >= PAR_MIN:
                op_geoxform(V, G, a)
            else:
                op_geoxform_s(V, G, a)
        elif op == 39:
            if a[2] >= PAR_MIN:
                op_skin(V, G, I, D, a)
            else:
                op_skin_s(V, G, I, D, a)
        elif op == 40:
            op_blendshape(V, G, I, D, a)
        elif op == 41:
            if a[2] >= PAR_MIN:
                op_cluster(V, G, I, D, a)
            else:
                op_cluster_s(V, G, I, D, a)
        elif op == 42:
            if a[2] >= PAR_MIN:
                op_softmod(V, G, I, D, a)
            else:
                op_softmod_s(V, G, I, D, a)
        elif op == 43:
            if a[2] >= PAR_MIN:
                op_ffd(V, G, I, D, a)
            else:
                op_ffd_s(V, G, I, D, a)
        elif op == 44:
            op_tweak(V, G, D, a)
        elif op == 45:
            op_cfme(G, I, a)
        elif op == 46:
            op_poci(V, G, D, a)
        elif op == 47:
            op_motionpath(V, G, D, a)
        elif op == 48:
            op_curveinfo(V, G, D, a)
        elif op == 49:
            op_follicle(V, G, D, a)
        elif op == 50:
            op_locator(V, a)
        elif op == 51:
            op_wtaddmatrix(V, a)
        elif op == 52:
            op_clusterhandle(V, a)
        elif op == 53:
            op_pairblend(V, a)
        elif op == 54:
            op_arctable(V, G, D, a)
        elif op == 55:
            op_bslive(V, G, a)
        elif op == 56:
            # V2G vslot goff : one point written from values (add=a[2])
            if a[2] == 1:
                for k in range(3):
                    G[a[1] + k] += V[a[0] + k]
            else:
                for k in range(3):
                    G[a[1] + k] = V[a[0] + k]
