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
       "MOTIONPATH", "CURVEINFO", "FOLLICLE", "LOCATOR", "WTADDMATRIX", "CLUSTERHANDLE", "PAIRBLEND", "ARCTABLE", "BSLIVE", "V2G", "WIRE", "SHRINKWRAP", "GEOTABLE", "GEOGRID", "SPMV", "TENSION", "TEXDEFORM", "DELTAMUSH", "WRAP", "NONLINEAR", "UVPIN", "UVPINMESH", "FOLLICLEMESH", "CLUSTERAI", "NEARNORMAL", "POSETABLE"]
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
                t = 0.5 - 0.5 * math.cos(math.pi * t)     # Maya ramp "Smooth" (measured on softMod falloff)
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
        P = inv4(pinv)
        if det3(P[:3, :3]) < 0:
            # mirrored parent (negative scale, e.g. the right side of a mirrored rig): Maya keeps the aim and up
            # axes and lets the third follow the mirror: the target orientation's Z is flipped, taken into the parent
            # with its full inverse (scale / shear) and made orthonormal X first
            R3m = R3.copy()
            R3m[2] = -R3m[2]
            M = R3m @ pinv[:3, :3]
            x = M[0] / max(math.sqrt(np.dot(M[0], M[0])), 1e-300)
            y = M[1] - np.dot(M[1], x) * x
            y = y / max(math.sqrt(np.dot(y, y)), 1e-300)
            local = np.empty((3, 3))
            local[0] = x; local[1] = y; local[2] = np.cross(x, y)
        else:
            local = R3 @ rot_part(P).T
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
    # cpim crp crt cjo cro restT restR outT outR n [tw w offT offR rp]
    n = a[9]
    tot = 0.0
    for i in range(n):
        tot += V[a[10 + 5 * i + 1]]
    if n == 0 or tot < 1e-12:
        setv(V, a[7], getv(V, a[5])); setv(V, a[8], getv(V, a[6]))
        return
    pos = np.zeros(3)
    q0 = np.zeros(4)
    acc = np.zeros(4)
    rs = np.zeros((2, 4, 4))
    for i in range(n):
        b = 10 + 5 * i
        w = V[a[b + 1]] / tot
        oT = getv(V, a[b + 2]); oR = getv(V, a[b + 3]); rp = getv(V, a[b + 4])
        # target frame = its rotate pivot in world space (rp . worldMatrix), with the target's rotation
        tw = mm(tmat(rp[0], rp[1], rp[2]), getm(V, a[b]))
        r = mm(mm(euler_mat(oR[0], oR[1], oR[2], 0), tmat(oT[0], oT[1], oT[2])), tw)
        if i < 2:
            rs[i] = r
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
        # Maya blends two targets with a true slerp
        acc = qslerp2(quat_gs(rs[0]), quat_gs(rs[1]), V[a[16]] / tot)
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
    # cpim offset restS outS compensate inverseScale n [tw w]
    n = a[6]
    tot = 0.0
    for i in range(n):
        tot += V[a[7 + 2 * i + 1]]
    if n == 0 or tot < 1e-12:
        setv(V, a[3], getv(V, a[2]))
        return
    s = np.zeros(3)
    for i in range(n):
        M = getm(V, a[7 + 2 * i]); w = V[a[7 + 2 * i + 1]] / tot
        t_, r_, sc, sh_, R_ = decompose_shear(M, 0)
        s += sc * w
    P = getm(V, a[0])
    t_, r_, ps, sh_, R_ = decompose_shear(P, 0)
    off = getv(V, a[1])
    out = s * ps * off
    if V[a[4]] > 0.5:          # constraintScaleCompensate: undo the joint's segment scale compensation
        out = out * getv(V, a[5])
    setv(V, a[3], out)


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
    if wut == 4 and len(a) > 15 + 2 * n and a[15 + 2 * n] == 1:      # normalConstraint: least rotation in the parent
        pr = norm_rows3(pw[:3, :3])
        rot = rot_between(av, aw @ pr.T)[:3, :3] @ pr
    elif wut == 4:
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
def op_posetable(V, D, a):
    """Maya poseInterpolator from its table sampled in Maya: args rotSlot(3, radians) tableOff n start step nout
    [outSlot]*nout. Trilinear over the driver's rotate (degrees, each axis wrapped to -180..180)."""
    n = a[2]; st = a[3]; sp = a[4]; no = a[5]
    idx = np.zeros(3, np.int64); fr = np.zeros(3)
    for k in range(3):
        ang = math.degrees(V[a[0] + k])
        ang = (ang + 180.0) % 360.0 - 180.0
        u = (ang - st) / sp
        i0 = int(math.floor(u))
        if i0 < 0:
            i0 = 0
        if i0 > n - 2:
            i0 = n - 2
        idx[k] = i0; fr[k] = min(max(u - i0, 0.0), 1.0)
    base = a[1]
    for o in range(no):
        acc = 0.0
        for dx in range(2):
            wx = fr[0] if dx else 1.0 - fr[0]
            for dy in range(2):
                wy = fr[1] if dy else 1.0 - fr[1]
                for dz in range(2):
                    wz = fr[2] if dz else 1.0 - fr[2]
                    off = (((idx[0] + dx) * n + (idx[1] + dy)) * n + (idx[2] + dz)) * no + o
                    acc += wx * wy * wz * D[base + off]
        V[a[6 + o]] = acc


@njit(cache=True, error_model='numpy')
def op_follicle(V, G, D, a):
    # gsurf topo u v outT outR mode
    # Maya follicle parameterU / V are normalized (0..1 over the surface's range, e.g. 0..8 for 8 spans)
    topo = a[1]
    pu = int(D[topo]); pv = int(D[topo + 1]); nu = int(D[topo + 2]); nv = int(D[topo + 3])
    nku = int(D[topo + 4])
    u0 = D[topo + 6 + pu]; u1 = D[topo + 6 + nu]
    v0 = D[topo + 6 + nku + pv]; v1 = D[topo + 6 + nku + nv]
    P, Pu, Pv = surface_eval(D, topo, G, a[0], u0 + V[a[2]] * (u1 - u0), v0 + V[a[3]] * (v1 - v0))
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
        # Maya follicle frame: X = dP/du (outTangent), Z = surface normal (outNormal), Y = Z x X
        xx = x - np.dot(x, n) * n
        xx = xx / max(math.sqrt(np.dot(xx, xx)), 1e-300)
        R[0] = xx; R[1] = np.cross(n, xx); R[2] = n
    else:
        z = np.cross(x, n)
        R[0] = x; R[1] = n; R[2] = -z
    setv(V, a[5], rot3_euler(R, 0))


@njit(cache=True, error_model='numpy')
def op_uvpin(V, G, D, a):
    # gsurf topo uv(2) normalized normalAxis tangentAxis outMatrix outTranslate
    # Maya uvPin on a NURBS surface: tangent axis along dP/du, normal axis along du x dv, the third axis completes a
    # right-handed frame. Axis enums: 0 X, 1 Y, 2 Z, 3 -X, 4 -Y, 5 -Z.
    topo = a[1]
    u = V[a[2]]; v = V[a[2] + 1]
    if a[3]:
        pu = int(D[topo]); pv = int(D[topo + 1]); nu = int(D[topo + 2]); nv = int(D[topo + 3])
        nku = int(D[topo + 4])
        u0 = D[topo + 6 + pu]; u1 = D[topo + 6 + nu]
        v0 = D[topo + 6 + nku + pv]; v1 = D[topo + 6 + nku + nv]
        u = u0 + u * (u1 - u0); v = v0 + v * (v1 - v0)
    P, Pu, Pv = surface_eval(D, topo, G, a[0], u, v)
    n = np.cross(Pu, Pv)
    nn = math.sqrt(np.dot(n, n))
    n = n / nn if nn > 1e-300 else np.array([0.0, 1.0, 0.0])
    t = Pu - np.dot(Pu, n) * n
    tn = math.sqrt(np.dot(t, t))
    t = t / tn if tn > 1e-300 else np.array([1.0, 0.0, 0.0])
    na = int(a[4]); ta = int(a[5])
    R = np.zeros((3, 3))
    ni = na % 3; ti = ta % 3
    R[ni] = -n if na >= 3 else n
    R[ti] = -t if ta >= 3 else t
    oi = 3 - ni - ti
    if ni != ti:
        R[oi] = np.cross(R[(oi + 1) % 3], R[(oi + 2) % 3])
    M = np.identity(4)
    M[:3, :3] = R; M[3, :3] = P
    setm(V, a[6], M)
    if a[7] >= 0:
        setv(V, a[7], P)


@njit(cache=True, error_model='numpy')
def _pin_frame(V, P, n, t, na, ta, om_, ot):
    R = np.zeros((3, 3))
    ni = na % 3; ti = ta % 3
    R[ni] = -n if na >= 3 else n
    R[ti] = -t if ta >= 3 else t
    oi = 3 - ni - ti
    if ni != ti:
        R[oi] = np.cross(R[(oi + 1) % 3], R[(oi + 2) % 3])
    M = np.identity(4)
    M[:3, :3] = R; M[3, :3] = P
    setm(V, om_, M)
    if ot >= 0:
        setv(V, ot, P)


@njit(cache=True, error_model='numpy')
def mesh_pin_pn(G, I, D, g, io, do):
    """Point and smooth normal of a pin on a mesh triangle. I: [v0 v1 v2, e0 e1, per corner: nfaces, (count, verts...)*],
    D: [b0 b1 b2, ...]. Vertex normals: plain average of the incident face normals (Maya)."""
    P = np.zeros(3); N = np.zeros(3)
    k = io + 5
    for c in range(3):
        vi = I[io + c]
        for j in range(3):
            P[j] += D[do + c] * G[g + 3 * vi + j]
        nf = I[k]; k += 1
        vn = np.zeros(3)
        for f in range(nf):
            cnt = I[k]; k += 1
            fn = np.zeros(3)
            for q in range(cnt):
                a0 = I[k + q]; a1 = I[k + (q + 1) % cnt]
                x0 = G[g + 3 * a0]; y0 = G[g + 3 * a0 + 1]; z0 = G[g + 3 * a0 + 2]
                x1 = G[g + 3 * a1]; y1 = G[g + 3 * a1 + 1]; z1 = G[g + 3 * a1 + 2]
                fn[0] += (y0 - y1) * (z0 + z1); fn[1] += (z0 - z1) * (x0 + x1); fn[2] += (x0 - x1) * (y0 + y1)
            k += cnt
            l = math.sqrt(np.dot(fn, fn))
            if l > 1e-300:
                vn += fn / l
        l = math.sqrt(np.dot(vn, vn))
        if l > 1e-300:
            vn = vn / l
        N += D[do + c] * vn
    l = math.sqrt(np.dot(N, N))
    N = N / l if l > 1e-300 else np.array([0.0, 1.0, 0.0])
    return P, N


@njit(cache=True, error_model='numpy')
def _ortho_dir(G, g, e0, e1, N):
    T = np.zeros(3)
    for j in range(3):
        T[j] = G[g + 3 * e1 + j] - G[g + 3 * e0 + j]
    T = T - np.dot(T, N) * N
    l = math.sqrt(np.dot(T, T))
    return T / l if l > 1e-300 else np.array([1.0, 0.0, 0.0])


@njit(cache=True, error_model='numpy')
def op_uvpinmesh(V, G, I, D, a):
    # gmesh, I: [v0 v1 v2, e0 e1, per corner: nfaces, (count, verts...)*], D: [b0 b1 b2, u0 v0 u1 v1 u2 v2], nAxis, tAxis, outM, outT
    g = a[0]; io = a[1]; do = a[2]
    P, N = mesh_pin_pn(G, I, D, g, io, do)
    # Maya: tangent along the polygon's first edge (vertex 0 -> vertex 1), made perpendicular to the normal
    T = _ortho_dir(G, g, I[io + 3], I[io + 4], N)
    _pin_frame(V, P, N, T, int(a[3]), int(a[4]), a[5], a[6])


@njit(cache=True, error_model='numpy')
def mesh_pin_frame(G, I, D, g, io, do):
    """Frame of a follicle pinned on a mesh triangle, rows X Y Z (Maya follicle: X = dP/du, Z = normal, Y = Z x X).
    D[do+3] = 1: dP/du from the corner UVs at D[do+4:do+10]; 0: X along the edge e0 -> e1 (calibrated offset applied
    by the caller)."""
    P, N = mesh_pin_pn(G, I, D, g, io, do)
    X = np.zeros(3)
    ok = False
    if D[do + 3] > 0.5:
        u0 = D[do + 4]; v0 = D[do + 5]; u1 = D[do + 6]; v1 = D[do + 7]; u2 = D[do + 8]; v2 = D[do + 9]
        du1 = u1 - u0; dv1 = v1 - v0; du2 = u2 - u0; dv2 = v2 - v0
        det = du1 * dv2 - du2 * dv1
        if abs(det) > 1e-300:
            i0 = I[io]; i1 = I[io + 1]; i2 = I[io + 2]
            for j in range(3):
                e1 = G[g + 3 * i1 + j] - G[g + 3 * i0 + j]
                e2 = G[g + 3 * i2 + j] - G[g + 3 * i0 + j]
                X[j] = (dv2 * e1 - dv1 * e2) / det
            X = X - np.dot(X, N) * N
            l = math.sqrt(np.dot(X, X))
            if l > 1e-300:
                X = X / l
                ok = True
    if not ok:
        X = _ortho_dir(G, g, I[io + 3], I[io + 4], N)
    R = np.empty((3, 3))
    R[0] = X; R[1] = np.cross(N, X); R[2] = N
    return P, R


@njit(cache=True, error_model='numpy')
def op_folliclemesh(V, G, I, D, a):
    # gmesh io do outT outR inputWorldMatrix ; io < 0: not bound yet (the runtime binds it on the rest pose)
    g = a[0]; io = a[1]; do = a[2]
    if io < 0:
        return
    P, R = mesh_pin_frame(G, I, D, g, io, do)
    if D[do + 3] < 0.5:
        L = np.empty((3, 3))
        for r in range(3):
            for c in range(3):
                L[r, c] = D[do + 4 + 3 * r + c]
        R = L @ R
    WM = getm(V, a[5])
    P = xform_pt(P, WM)
    M = np.identity(4)
    M[:3, :3] = R
    M = mm(M, WM)
    R2 = M[:3, :3].copy()
    for r in range(3):
        l = math.sqrt(np.dot(R2[r], R2[r]))
        if l > 1e-300:
            R2[r] = R2[r] / l
    setv(V, a[3], P)
    setv(V, a[4], rot3_euler(R2, 0))


@njit(cache=True, error_model='numpy')
def op_locator(V, a):
    setv(V, a[2], xform_pt(getv(V, a[0]), getm(V, a[1])))


@njit(cache=True, parallel=True, error_model='numpy')
def op_cluster_ai(V, G, I, D, a):
    """Maya cluster with angleInterpolation (checked against Maya 2024): every point goes through the bind
    (geomMatrix, bindPreMatrix) into the handle's parent space; there the handle's local transform is applied by
    weight: rotation slerped from identity (shortest way), scale blended, both around the handle's rotate pivot,
    translation scaled; then back out.
    gin gout nv env geomM bindPre handleLocal handleParentWorld pivot weights(D or -1) members(I or -1) nmem
    [falloffCenter falloffRadius curveD ncurve masking]: softMod (same motion, weight times its falloff by the
    world distance of the point to the centre; masking 0 ignores the painted weights)"""
    gin = a[0]; gout = a[1]; nv = a[2]; env = V[a[3]]
    Gm = getm(V, a[4]); Gi = inv4(Gm)
    # Maya 2024 (measured with a handle parented under groups): the bind, then the handle's local transform by
    # weight, then the handle's parent world matrix on every point (weight 0 points too)
    # A softMod does the same only on the points inside its falloff (the others are left alone).
    L = getm(V, a[6]); PW = getm(V, a[7])
    pre = mm(Gm, getm(V, a[5]))
    post = mm(PW, Gi)
    c = getv(V, a[8])
    A = L[:3, :3]
    S = np.zeros(3)
    R = np.eye(4)
    for r in range(3):
        S[r] = math.sqrt(A[r, 0] ** 2 + A[r, 1] ** 2 + A[r, 2] ** 2)
        for k in range(3):
            R[r, k] = A[r, k] / S[r] if S[r] > 0 else 0.0
    q = mat_quat(R)
    q0 = np.array([0.0, 0.0, 0.0, 1.0])
    tl = np.zeros(3)
    for k in range(3):
        tl[k] = L[3, k] - c[k] + c[0] * A[0, k] + c[1] * A[1, k] + c[2] * A[2, k]
    wo = a[9]; mo = a[10]; nm = a[11]
    soft = len(a) > 12
    fc = np.zeros(3); rad = 0.0; co = 0; nc = 0
    if soft:
        fc = getv(V, a[12]); rad = V[a[13]]; co = a[14]; nc = a[15]
        if a[16] == 0:
            wo = -1
    if gin != gout:
        for i in range(3 * nv):
            G[gout + i] = G[gin + i]
    cnt = nm if mo >= 0 else nv
    for jj in prange(cnt):
        i = np.int64(I[mo + jj]) if mo >= 0 else np.int64(jj)
        w = env * (D[wo + i] if wo >= 0 else 1.0)
        p0 = G[gin + 3 * i]; p1 = G[gin + 3 * i + 1]; p2 = G[gin + 3 * i + 2]
        if soft:
            dd = 0.0
            for k in range(3):
                wk = p0 * Gm[0, k] + p1 * Gm[1, k] + p2 * Gm[2, k] + Gm[3, k]
                dd += (wk - fc[k]) ** 2
            dd = math.sqrt(dd)
            if rad <= 0 or dd >= rad:
                continue
            w = w * (ramp_eval(D, co, nc, dd / rad) if nc > 0 else 1.0 - dd / rad)
            if w == 0.0:
                continue
        x = np.empty(3)
        for k in range(3):
            x[k] = p0 * pre[0, k] + p1 * pre[1, k] + p2 * pre[2, k] + pre[3, k]
        y = x.copy()
        if w != 0.0:
            Rk = quat_mat(qslerp2(q0, q, w))
            d = np.empty(3)
            for k in range(3):
                d[k] = (x[k] - c[k]) * (1.0 + (S[k] - 1.0) * w)
            for k in range(3):
                y[k] = d[0] * Rk[0, k] + d[1] * Rk[1, k] + d[2] * Rk[2, k] + c[k] + w * tl[k]
        for k in range(3):
            G[gout + 3 * i + k] = y[0] * post[0, k] + y[1] * post[1, k] + y[2] * post[2, k] + post[3, k]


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


@njit(cache=True, error_model='numpy')
def _closest_u(D, topo, G, g, p, lo, hi, us, C):
    """Closest parameter on a curve to p: best sample, then Newton on the squared distance."""
    best = 0
    bd = 1e300
    for k in range(us.shape[0]):
        dx = C[k, 0] - p[0]; dy = C[k, 1] - p[1]; dz = C[k, 2] - p[2]
        dd = dx * dx + dy * dy + dz * dz
        if dd < bd:
            bd = dd; best = k
    u = us[best]
    for _ in range(12):
        r = curve_eval(D, topo, G, g, u, 2)
        dx = r[0, 0] - p[0]; dy = r[0, 1] - p[1]; dz = r[0, 2] - p[2]
        gr = dx * r[1, 0] + dy * r[1, 1] + dz * r[1, 2]
        h = r[1, 0] * r[1, 0] + r[1, 1] * r[1, 1] + r[1, 2] * r[1, 2] + dx * r[2, 0] + dy * r[2, 1] + dz * r[2, 2]
        if abs(h) < 1e-14:
            break
        nu = u - gr / h
        if nu < lo:
            nu = lo
        if nu > hi:
            nu = hi
        if abs(nu - u) < 1e-12:
            u = nu
            break
        u = nu
    return u


@njit(cache=True, error_model='numpy')
def op_wire(V, G, I, D, a):
    # gin gout nv env geomM weights members nmem nwires [gbase gdef topoB topoD dropoff scale]
    gin = a[0]; gout = a[1]; nv = a[2]; env = V[a[3]]
    Gm = getm(V, a[4]); Gi = inv4(Gm)
    wo = a[5]; mo = a[6]; nm = a[7]; nw = a[8]
    for i in range(3 * nv):
        G[gout + i] = G[gin + i]
    if env == 0.0:
        return
    for k in range(nw):
        b = 9 + 6 * k
        gb = a[b]; gd = a[b + 1]; tb = a[b + 2]; td = a[b + 3]
        drop = V[a[b + 4]]; sc = V[a[b + 5]]
        lo, hi = curve_domain(D, tb)
        lo2, hi2 = curve_domain(D, td)
        ns = 24 * max(int(D[tb + 2]), 4)
        us = np.empty(ns)
        C = np.empty((ns, 3))
        for j in range(ns):
            us[j] = lo + (hi - lo) * j / (ns - 1)
            C[j] = curve_eval(D, tb, G, gb, us[j], 0)[0]
        cnt = nm if mo >= 0 else nv
        for jj in range(cnt):
            i = np.int64(I[mo + jj]) if mo >= 0 else np.int64(jj)
            w = env * (D[wo + i] if wo >= 0 else 1.0)
            if w == 0.0:
                continue
            # wires read the input points (crossingEffect 0): several wires add their deltas
            p0 = G[gin + 3 * i]; p1 = G[gin + 3 * i + 1]; p2 = G[gin + 3 * i + 2]
            p = np.array([p0 * Gm[0, 0] + p1 * Gm[1, 0] + p2 * Gm[2, 0] + Gm[3, 0],
                          p0 * Gm[0, 1] + p1 * Gm[1, 1] + p2 * Gm[2, 1] + Gm[3, 1],
                          p0 * Gm[0, 2] + p1 * Gm[1, 2] + p2 * Gm[2, 2] + Gm[3, 2]])
            u = _closest_u(D, tb, G, gb, p, lo, hi, us, C)
            B = curve_eval(D, tb, G, gb, u, 0)[0]
            ud = lo2 + (u - lo) * (hi2 - lo2) / (hi - lo) if hi > lo else u
            Dp = curve_eval(D, td, G, gd, ud, 0)[0]
            dist = math.sqrt((p[0] - B[0]) ** 2 + (p[1] - B[1]) ** 2 + (p[2] - B[2]) ** 2)
            f = 0.0
            if drop > 0.0 and dist < drop:
                x = dist / drop
                f = (1.0 - x * x) * (1.0 - x * x)
            if f == 0.0:
                continue
            d = (Dp - B) + (sc - 1.0) * (p - B)
            d = d * (w * f)
            G[gout + 3 * i] += d[0] * Gi[0, 0] + d[1] * Gi[1, 0] + d[2] * Gi[2, 0]
            G[gout + 3 * i + 1] += d[0] * Gi[0, 1] + d[1] * Gi[1, 1] + d[2] * Gi[2, 1]
            G[gout + 3 * i + 2] += d[0] * Gi[0, 2] + d[1] * Gi[1, 2] + d[2] * Gi[2, 2]


@njit(cache=True, error_model='numpy')
def _closest_on_tri(p, a, b, c):
    """Closest point on triangle abc to p and its barycentric weights (Ericson, Real-Time Collision Detection)."""
    ab = b - a; ac = c - a; ap = p - a
    d1 = np.dot(ab, ap); d2 = np.dot(ac, ap)
    if d1 <= 0.0 and d2 <= 0.0:
        return a, 1.0, 0.0, 0.0
    bp = p - b
    d3 = np.dot(ab, bp); d4 = np.dot(ac, bp)
    if d3 >= 0.0 and d4 <= d3:
        return b, 0.0, 1.0, 0.0
    vc = d1 * d4 - d3 * d2
    if vc <= 0.0 and d1 >= 0.0 and d3 <= 0.0:
        v = d1 / (d1 - d3)
        return a + v * ab, 1.0 - v, v, 0.0
    cp = p - c
    d5 = np.dot(ab, cp); d6 = np.dot(ac, cp)
    if d6 >= 0.0 and d5 <= d6:
        return c, 0.0, 0.0, 1.0
    vb = d5 * d2 - d1 * d6
    if vb <= 0.0 and d2 >= 0.0 and d6 <= 0.0:
        w = d2 / (d2 - d6)
        return a + w * ac, 1.0 - w, 0.0, w
    va = d3 * d6 - d5 * d4
    if va <= 0.0 and (d4 - d3) >= 0.0 and (d5 - d6) >= 0.0:
        w = (d4 - d3) / ((d4 - d3) + (d5 - d6))
        return b + w * (c - b), 0.0, 1.0 - w, w
    den = 1.0 / (va + vb + vc)
    v = vb * den
    w = vc * den
    return a + ab * v + ac * w, 1.0 - v - w, v, w


@njit(cache=True, error_model='numpy')
def op_nearnormal(V, G, I, a):
    """Normal constraint target: the constrained object's world position plus the normal of the polygon closest to it
    (measured in Maya 2024: the flat polygon normal, not the smoothed one). gmesh n tris(I) ntris cpim ct crp crt outM
    triFace(I) meshWorldMatrix"""
    g = a[0]; to = a[2]; nt = a[3]
    pw = xform_pt(getv(V, a[5]) + getv(V, a[6]) + getv(V, a[7]), inv4(getm(V, a[4])))
    Mi = inv4(getm(V, a[10]))                # Maya looks for the closest polygon in the mesh's object space
    p = xform_pt(pw, Mi)
    best = 1e300; bt = 0
    for t in range(nt):
        i0 = g + 3 * I[to + 3 * t]; i1 = g + 3 * I[to + 3 * t + 1]; i2 = g + 3 * I[to + 3 * t + 2]
        r = _cp_tri(p[0], p[1], p[2], G[i0], G[i0 + 1], G[i0 + 2], G[i1], G[i1 + 1], G[i1 + 2], G[i2], G[i2 + 1], G[i2 + 2])
        d = (r[0] - p[0]) ** 2 + (r[1] - p[1]) ** 2 + (r[2] - p[2]) ** 2
        if d < best:
            best = d; bt = t
    fo = a[9]
    n = np.zeros(3)
    for t in range(nt):                      # the polygon's normal: the area-weighted sum of its triangles
        if I[fo + t] != I[fo + bt]:
            continue
        i0 = g + 3 * I[to + 3 * t]; i1 = g + 3 * I[to + 3 * t + 1]; i2 = g + 3 * I[to + 3 * t + 2]
        n += np.cross(np.array([G[i1] - G[i0], G[i1 + 1] - G[i0 + 1], G[i1 + 2] - G[i0 + 2]]),
                      np.array([G[i2] - G[i0], G[i2 + 1] - G[i0 + 1], G[i2 + 2] - G[i0 + 2]]))
    l = math.sqrt(np.dot(n, n))              # unit in object space, then to world (Maya keeps that length: it
    n = np.array([n[0] * Mi[k, 0] + n[1] * Mi[k, 1] + n[2] * Mi[k, 2] for k in range(3)])     # weighs the targets)
    M = np.eye(4)
    for k in range(3):
        M[3, k] = pw[k] + (n[k] / l if l > 0 else 0.0)
    setm(V, a[8], M)


@njit(cache=True, error_model='numpy')
def _cp_tri(px, py, pz, ax, ay, az, bx, by, bz, cx, cy, cz):
    """Closest point on triangle (Ericson), scalar version. Returns (qx, qy, qz, u, v, w) barycentrics."""
    abx = bx - ax; aby = by - ay; abz = bz - az
    acx = cx - ax; acy = cy - ay; acz = cz - az
    apx = px - ax; apy = py - ay; apz = pz - az
    d1 = abx * apx + aby * apy + abz * apz; d2 = acx * apx + acy * apy + acz * apz
    if d1 <= 0.0 and d2 <= 0.0:
        return ax, ay, az, 1.0, 0.0, 0.0
    bpx = px - bx; bpy = py - by; bpz = pz - bz
    d3 = abx * bpx + aby * bpy + abz * bpz; d4 = acx * bpx + acy * bpy + acz * bpz
    if d3 >= 0.0 and d4 <= d3:
        return bx, by, bz, 0.0, 1.0, 0.0
    vc = d1 * d4 - d3 * d2
    if vc <= 0.0 and d1 >= 0.0 and d3 <= 0.0:
        v = d1 / (d1 - d3)
        return ax + v * abx, ay + v * aby, az + v * abz, 1.0 - v, v, 0.0
    cpx = px - cx; cpy = py - cy; cpz = pz - cz
    d5 = abx * cpx + aby * cpy + abz * cpz; d6 = acx * cpx + acy * cpy + acz * cpz
    if d6 >= 0.0 and d5 <= d6:
        return cx, cy, cz, 0.0, 0.0, 1.0
    vb = d5 * d2 - d1 * d6
    if vb <= 0.0 and d2 >= 0.0 and d6 <= 0.0:
        w = d2 / (d2 - d6)
        return ax + w * acx, ay + w * acy, az + w * acz, 1.0 - w, 0.0, w
    va = d3 * d6 - d5 * d4
    if va <= 0.0 and (d4 - d3) >= 0.0 and (d5 - d6) >= 0.0:
        w = (d4 - d3) / ((d4 - d3) + (d5 - d6))
        return bx + w * (cx - bx), by + w * (cy - by), bz + w * (cz - bz), 0.0, 1.0 - w, w
    den = 1.0 / (va + vb + vc)
    v = vb * den; w = vc * den
    return ax + abx * v + acx * w, ay + aby * v + acy * w, az + abz * v + acz * w, 1.0 - v - w, v, w


# --------------------------------------------------------------------------- Maya nonLinear deformers
# kinds: 0 bend, 1 twist, 2 squash, 3 flare, 4 sine, 5 wave. Everything happens in the handle's space
# (deformer .matrix = handle worldMatrix). Fitted against Maya 2024 to 1e-6.
NL_KINDS = {"deformBend": 0, "deformTwist": 1, "deformSquash": 2, "deformFlare": 3, "deformSine": 4, "deformWave": 5}
NL_PARAMS = {0: ("curvature", "lowBound", "highBound"),
             1: ("startAngle", "endAngle", "lowBound", "highBound"),
             2: ("factor", "expand", "maxExpandPos", "startSmoothness", "endSmoothness", "lowBound", "highBound"),
             3: ("startFlareX", "startFlareZ", "endFlareX", "endFlareZ", "curve", "lowBound", "highBound"),
             4: ("amplitude", "wavelength", "offset", "dropoff", "lowBound", "highBound"),
             5: ("amplitude", "wavelength", "offset", "dropoff", "dropoffPosition", "minRadius", "maxRadius")}
NL_DEFAULTS = {"curvature": 0.0, "lowBound": -1.0, "highBound": 1.0, "startAngle": 0.0, "endAngle": 0.0, "factor": 0.0,
               "expand": 1.0, "maxExpandPos": 0.5, "startSmoothness": 0.0, "endSmoothness": 0.0, "startFlareX": 1.0,
               "startFlareZ": 1.0, "endFlareX": 1.0, "endFlareZ": 1.0, "curve": 0.0, "amplitude": 0.0, "wavelength": 2.0,
               "offset": 0.0, "dropoff": 0.0, "dropoffPosition": 0.0, "minRadius": 0.0, "maxRadius": 1.0}


@njit(cache=True, error_model='numpy')
def _nl_table(T, s, u):
    """Squash profile between circle (smoothness 0) and cosine (1): Maya's curve sampled 11 x 101, indexed by
    asin(u) so the circle's steep end is sampled finely."""
    s = min(max(s, 0.0), 1.0) * 10.0; u = math.asin(min(max(u, 0.0), 1.0)) / (0.5 * math.pi) * 100.0
    i = min(int(s), 9); j = min(int(u), 99)
    fs = s - i; fu = u - j
    a = T[i * 101 + j] * (1 - fu) + T[i * 101 + j + 1] * fu
    b = T[(i + 1) * 101 + j] * (1 - fu) + T[(i + 1) * 101 + j + 1] * fu
    return a * (1 - fs) + b * fs


@njit(cache=True, error_model='numpy')
def nl_point(kind, x, y, z, p, T):
    """One point in handle space -> deformed point. p: the kind's parameters (NL_PARAMS order, angles in radians)."""
    if kind == 0:                                     # bend: arc in the XY plane
        c = p[0]
        if abs(c) < 1e-12:
            return x, y, z
        yc = min(max(y, p[1]), p[2])
        th = c * yc; r = 1.0 / c; ct = math.cos(th); st = math.sin(th)
        dy = y - yc
        return r - (r - x) * ct + dy * st, (r - x) * st + dy * ct, z
    if kind == 1:                                     # twist around Y, angle linear between the bounds
        lo = p[2]; hi = p[3]
        yc = min(max(y, lo), hi)
        t = (yc - lo) / (hi - lo) if hi > lo else 0.0
        a = p[0] + (p[1] - p[0]) * t
        ca = math.cos(a); sa = math.sin(a)
        return x * ca - z * sa, y, x * sa + z * ca
    if kind == 2:                                     # squash / stretch along Y, bulge around it
        f = p[0]; e = p[1]; mp = min(max(p[2], 1e-4), 1 - 1e-4); lo = p[5]; hi = p[6]
        sy = 1.0 + f if f >= 0 else 1.0 / (1.0 - f)
        yc = min(max(y, lo), hi)
        ny = yc * sy + (y - yc)
        if y < lo or y > hi or hi <= lo:
            return x, ny, z
        t = (yc - lo) / (hi - lo)
        w = t ** (math.log(0.5) / math.log(mp)) if t > 0 else 0.0
        u = abs(w - 0.5) / 0.5
        b = _nl_table(T, p[3] if w < 0.5 else p[4], u)
        rs = 1.0 / (1.0 + e * 2.0 * (math.sqrt(sy) - 1.0) * b)
        return x * rs, ny, z * rs
    if kind == 3:                                     # flare: X / Z scale from start to end, plus a bulge
        lo = p[5]; hi = p[6]
        yc = min(max(y, lo), hi)
        t = (yc - lo) / (hi - lo) if hi > lo else 0.0
        bulge = 1.0 + p[4] * math.sin(math.pi * t)
        return x * (p[0] + (p[2] - p[0]) * t) * bulge, y, z * (p[1] + (p[3] - p[1]) * t) * bulge
    if kind == 4:                                     # sine along Y, displacing X
        A = p[0]; lam = p[1]; off = p[2]; d = p[3]; lo = p[4]; hi = p[5]
        if lam == 0:
            return x, y, z
        yc = min(max(y, lo), hi)
        m = max(abs(lo), abs(hi))
        a = abs(yc) / m if m > 0 else 0.0
        wd = 1.0 - d * a if d >= 0 else 1.0 + d * (1.0 - a)
        return x + A * wd * math.sin(2 * math.pi * (yc + off) / lam), y, z
    # wave: ripples in XZ moving Y
    A = p[0]; lam = p[1]; off = p[2]; d = p[3]; dp = min(max(p[4], 0.0), 1.0); r0 = p[5]; r1 = p[6]
    if lam == 0 or r1 <= r0:
        return x, y, z
    r = min(max(math.sqrt(x * x + z * z), r0), r1) - r0
    u = r / (r1 - r0)
    if d >= 0:
        span = dp if u < dp else 1.0 - dp
        wd = 1.0 - d * (abs(u - dp) / span if span > 0 else 0.0)
    else:
        wd = -d * u
    return x, y + A * wd * math.cos(2 * math.pi * (r + off) / lam), z


@njit(cache=True, error_model='numpy')
def nl_points(kind, P, p, T):
    """nl_point over an (n, 3) array of handle-space points."""
    out = np.empty_like(P)
    for i in range(P.shape[0]):
        x, y, z = nl_point(kind, P[i, 0], P[i, 1], P[i, 2], p, T)
        out[i, 0] = x; out[i, 1] = y; out[i, 2] = z
    return out


_SQUASH_T = None


def squash_table():
    """Maya's squash side profile (11 smoothness rows x 101 samples), flattened."""
    global _SQUASH_T
    if _SQUASH_T is None:
        import os
        _SQUASH_T = np.load(os.path.join(os.path.dirname(__file__), "data", "squash_profile.npy")).reshape(-1).astype(np.float64)
    return _SQUASH_T


@njit(cache=True, error_model='numpy')
def op_nonlinear(V, G, I, D, a):
    # gin gout nv env geomM handleM weights members nmem kind table(D) nparam [param slots]
    gin = a[0]; gout = a[1]; nv = a[2]; env = V[a[3]]
    Gm = getm(V, a[4]); Gi = inv4(Gm)
    H = getm(V, a[5]); Hi = inv4(H)
    A = mm(Gm, Hi); B = mm(H, Gi)                      # object -> handle, handle -> object
    wo = a[6]; mo = a[7]; nm = a[8]; kind = a[9]; to = a[10]; npar = a[11]
    p = np.zeros(8)
    for k in range(npar):
        p[k] = V[a[12 + k]]
    T = D[to:to + 1111] if to >= 0 else np.zeros(1111)
    for i in range(3 * nv):
        G[gout + i] = G[gin + i]
    if env == 0.0:
        return
    cnt = nm if mo >= 0 else nv
    for j in range(cnt):
        i = I[mo + j] if mo >= 0 else j
        w = env * (D[wo + i] if wo >= 0 else 1.0)
        if w == 0.0:
            continue
        x = G[gin + 3 * i]; y = G[gin + 3 * i + 1]; z = G[gin + 3 * i + 2]
        hx = x * A[0, 0] + y * A[1, 0] + z * A[2, 0] + A[3, 0]
        hy = x * A[0, 1] + y * A[1, 1] + z * A[2, 1] + A[3, 1]
        hz = x * A[0, 2] + y * A[1, 2] + z * A[2, 2] + A[3, 2]
        nx, ny, nz = nl_point(kind, hx, hy, hz, p, T)
        ox = nx * B[0, 0] + ny * B[1, 0] + nz * B[2, 0] + B[3, 0]
        oy = nx * B[0, 1] + ny * B[1, 1] + nz * B[2, 1] + B[3, 1]
        oz = nx * B[0, 2] + ny * B[1, 2] + nz * B[2, 2] + B[3, 2]
        G[gout + 3 * i] = x + (ox - x) * w
        G[gout + 3 * i + 1] = y + (oy - y) * w
        G[gout + 3 * i + 2] = z + (oz - z) * w


@njit(cache=True, error_model='numpy')
def op_wrap(V, G, I, D, a):
    # gin gout nv env geomM weights members nmem gdriver ids(I: 3 per point) coef(D: u v a b c per point)
    gin = a[0]; gout = a[1]; nv = a[2]; env = V[a[3]]
    Gm = getm(V, a[4]); Gi = inv4(Gm)
    wo = a[5]; mo = a[6]; nm = a[7]; gd = a[8]; io = a[9]; co = a[10]
    for i in range(3 * nv):
        G[gout + i] = G[gin + i]
    if env == 0.0:
        return
    cnt = nm if mo >= 0 else nv
    for j in range(cnt):
        i = I[mo + j] if mo >= 0 else j
        w = env * (D[wo + i] if wo >= 0 else 1.0)
        if w == 0.0:
            continue
        i0 = I[io + 3 * i]; i1 = I[io + 3 * i + 1]; i2 = I[io + 3 * i + 2]
        p0x = G[gd + 3 * i0]; p0y = G[gd + 3 * i0 + 1]; p0z = G[gd + 3 * i0 + 2]
        e1x = G[gd + 3 * i1] - p0x; e1y = G[gd + 3 * i1 + 1] - p0y; e1z = G[gd + 3 * i1 + 2] - p0z
        e2x = G[gd + 3 * i2] - p0x; e2y = G[gd + 3 * i2 + 1] - p0y; e2z = G[gd + 3 * i2 + 2] - p0z
        nx = e1y * e2z - e1z * e2y; ny = e1z * e2x - e1x * e2z; nz = e1x * e2y - e1y * e2x
        ln = math.sqrt(nx * nx + ny * ny + nz * nz); l1 = math.sqrt(e1x * e1x + e1y * e1y + e1z * e1z)
        if ln < 1e-20 or l1 < 1e-20:
            continue
        nx /= ln; ny /= ln; nz /= ln
        xx = e1x / l1; xy = e1y / l1; xz = e1z / l1
        yx = ny * xz - nz * xy; yy = nz * xx - nx * xz; yz = nx * xy - ny * xx
        u = D[co + 5 * i]; v = D[co + 5 * i + 1]; oa = D[co + 5 * i + 2]; ob = D[co + 5 * i + 3]; oc = D[co + 5 * i + 4]
        wx = p0x + u * e1x + v * e2x + oa * xx + ob * yx + oc * nx
        wy = p0y + u * e1y + v * e2y + oa * xy + ob * yy + oc * ny
        wz = p0z + u * e1z + v * e2z + oa * xz + ob * yz + oc * nz
        # back to the wrapped geometry's own space
        lx = wx * Gi[0, 0] + wy * Gi[1, 0] + wz * Gi[2, 0] + Gi[3, 0]
        ly = wx * Gi[0, 1] + wy * Gi[1, 1] + wz * Gi[2, 1] + Gi[3, 1]
        lz = wx * Gi[0, 2] + wy * Gi[1, 2] + wz * Gi[2, 2] + Gi[3, 2]
        G[gout + 3 * i] += w * (lx - G[gin + 3 * i])
        G[gout + 3 * i + 1] += w * (ly - G[gin + 3 * i + 1])
        G[gout + 3 * i + 2] += w * (lz - G[gin + 3 * i + 2])


@njit(cache=True, error_model='numpy')
def op_shrinkwrap(V, G, I, D, a):
    # gin gout nv env geomM weights members nmem gtarget ntv tris(I) ntris offset inflation
    # mode(0 inner,1 center,2 axes,3 vertex normals,4 closest) reverse bidirectional closestIfNoHit
    # intris(I) nintris storedNormals(D) bindPoints(D) shapePreservation
    gin = a[0]; gout = a[1]; nv = a[2]; env = V[a[3]]
    Gm = getm(V, a[4]); Gi = inv4(Gm)
    wo = a[5]; mo = a[6]; nm = a[7]
    gt = a[8]; ntv = a[9]; to = a[10]; nt = a[11]
    off = V[a[12]] + V[a[13]]
    mode = a[14]; rev = a[15]; bidir = a[16]; cin = a[17]; ito = a[18]; nit = a[19]
    vno = a[20]; bpo = a[21]; keep = a[22]
    for i in range(3 * nv):
        G[gout + i] = G[gin + i]
    if env == 0.0 or nt == 0:
        return
    # target: points, vertex normals, per-triangle bounding spheres (for culling)
    T = np.empty((ntv, 3))
    for i in range(ntv):
        T[i, 0] = G[gt + 3 * i]; T[i, 1] = G[gt + 3 * i + 1]; T[i, 2] = G[gt + 3 * i + 2]
    N = np.zeros((ntv, 3))
    CEN = np.empty((nt, 3)); RAD = np.empty(nt)
    for t in range(nt):
        i0 = I[to + 3 * t]; i1 = I[to + 3 * t + 1]; i2 = I[to + 3 * t + 2]
        ux = T[i1, 0] - T[i0, 0]; uy = T[i1, 1] - T[i0, 1]; uz = T[i1, 2] - T[i0, 2]
        vx = T[i2, 0] - T[i0, 0]; vy = T[i2, 1] - T[i0, 1]; vz = T[i2, 2] - T[i0, 2]
        fx = uy * vz - uz * vy; fy = uz * vx - ux * vz; fz = ux * vy - uy * vx
        for k in (i0, i1, i2):
            N[k, 0] += fx; N[k, 1] += fy; N[k, 2] += fz
        for k in range(3):
            CEN[t, k] = (T[i0, k] + T[i1, k] + T[i2, k]) / 3.0
        r2 = 0.0
        for k in (i0, i1, i2):
            d2 = (T[k, 0] - CEN[t, 0]) ** 2 + (T[k, 1] - CEN[t, 1]) ** 2 + (T[k, 2] - CEN[t, 2]) ** 2
            if d2 > r2:
                r2 = d2
        RAD[t] = math.sqrt(r2)
    for i in range(ntv):
        ln = math.sqrt(N[i, 0] ** 2 + N[i, 1] ** 2 + N[i, 2] ** 2)
        if ln > 0:
            N[i, 0] /= ln; N[i, 1] /= ln; N[i, 2] /= ln
    # wrapped geometry in world space (+ its vertex normals for the vertex-normal projection)
    PW = np.empty((nv, 3))
    for i in range(nv):
        for k in range(3):
            PW[i, k] = G[gin + 3 * i] * Gm[0, k] + G[gin + 3 * i + 1] * Gm[1, k] + G[gin + 3 * i + 2] * Gm[2, k] + Gm[3, k]
    VN = np.zeros((nv, 3))
    if mode == 3 and nit > 0:
        for t in range(nit):
            i0 = I[ito + 3 * t]; i1 = I[ito + 3 * t + 1]; i2 = I[ito + 3 * t + 2]
            fn = np.cross(PW[i1] - PW[i0], PW[i2] - PW[i0])
            VN[i0] += fn; VN[i1] += fn; VN[i2] += fn
        for i in range(nv):
            ln = math.sqrt(np.dot(VN[i], VN[i]))
            if ln > 0:
                VN[i] /= ln
        if vno >= 0 and bpo >= 0:
            done = np.zeros(nv, np.int64)
            for t in range(nit):
                ia = I[ito + 3 * t]; ib = I[ito + 3 * t + 1]; ic = I[ito + 3 * t + 2]
                for corner in range(3):
                    i = ia if corner == 0 else (ib if corner == 1 else ic)
                    if done[i]:
                        continue
                    done[i] = 1
                    P0 = np.array([D[bpo + 3 * ia], D[bpo + 3 * ia + 1], D[bpo + 3 * ia + 2]])
                    P1 = np.array([D[bpo + 3 * ib], D[bpo + 3 * ib + 1], D[bpo + 3 * ib + 2]])
                    P2 = np.array([D[bpo + 3 * ic], D[bpo + 3 * ic + 1], D[bpo + 3 * ic + 2]])
                    x0 = P1 - P0; n0 = np.cross(P1 - P0, P2 - P0)
                    x1 = PW[ib] - PW[ia]; n1 = np.cross(PW[ib] - PW[ia], PW[ic] - PW[ia])
                    l0 = math.sqrt(np.dot(x0, x0)); m0 = math.sqrt(np.dot(n0, n0))
                    l1 = math.sqrt(np.dot(x1, x1)); m1 = math.sqrt(np.dot(n1, n1))
                    if l0 < 1e-14 or m0 < 1e-14 or l1 < 1e-14 or m1 < 1e-14:
                        continue
                    x0 /= l0; n0 /= m0; y0 = np.cross(n0, x0)
                    x1 /= l1; n1 /= m1; y1 = np.cross(n1, x1)
                    sn = np.array([D[vno + 3 * i], D[vno + 3 * i + 1], D[vno + 3 * i + 2]])
                    VN[i] = np.dot(sn, x0) * x1 + np.dot(sn, y0) * y1 + np.dot(sn, n0) * n1
                    ln = math.sqrt(np.dot(VN[i], VN[i]))
                    if ln > 0:
                        VN[i] /= ln
    SRC = np.zeros((nv, 3)); DST = np.zeros((nv, 3)); WT = np.zeros(nv)
    cnt = nm if mo >= 0 else nv
    for jj in range(cnt):
        i = np.int64(I[mo + jj]) if mo >= 0 else np.int64(jj)
        w = env * (D[wo + i] if wo >= 0 else 1.0)
        if w == 0.0:
            continue
        px = PW[i, 0]; py = PW[i, 1]; pz = PW[i, 2]
        qx = px; qy = py; qz = pz
        nx = 0.0; ny = 0.0; nz = 0.0
        found = False
        if mode == 3 and nit > 0:
            dx = VN[i, 0]; dy = VN[i, 1]; dz = VN[i, 2]
            if rev == 1:
                dx = -dx; dy = -dy; dz = -dz
            best = 1e300
            for t in range(nt):
                # cull: triangle sphere vs ray line
                ox = CEN[t, 0] - px; oy = CEN[t, 1] - py; oz = CEN[t, 2] - pz
                proj = ox * dx + oy * dy + oz * dz
                if bidir == 0 and proj < -RAD[t]:
                    continue
                if ox * ox + oy * oy + oz * oz - proj * proj > RAD[t] * RAD[t]:
                    continue
                i0 = I[to + 3 * t]; i1 = I[to + 3 * t + 1]; i2 = I[to + 3 * t + 2]
                e1x = T[i1, 0] - T[i0, 0]; e1y = T[i1, 1] - T[i0, 1]; e1z = T[i1, 2] - T[i0, 2]
                e2x = T[i2, 0] - T[i0, 0]; e2y = T[i2, 1] - T[i0, 1]; e2z = T[i2, 2] - T[i0, 2]
                hx = dy * e2z - dz * e2y; hy = dz * e2x - dx * e2z; hz = dx * e2y - dy * e2x
                det = e1x * hx + e1y * hy + e1z * hz
                if abs(det) < 1e-14:
                    continue
                inv = 1.0 / det
                sx = px - T[i0, 0]; sy = py - T[i0, 1]; sz = pz - T[i0, 2]
                u = inv * (sx * hx + sy * hy + sz * hz)
                if u < 0.0 or u > 1.0:
                    continue
                qqx = sy * e1z - sz * e1y; qqy = sz * e1x - sx * e1z; qqz = sx * e1y - sy * e1x
                v = inv * (dx * qqx + dy * qqy + dz * qqz)
                if v < 0.0 or u + v > 1.0:
                    continue
                tt = inv * (e2x * qqx + e2y * qqy + e2z * qqz)
                if bidir == 0 and tt < 0.0:
                    continue
                if abs(tt) < best:
                    best = abs(tt)
                    qx = px + dx * tt; qy = py + dy * tt; qz = pz + dz * tt
                    b0 = 1.0 - u - v
                    nx = b0 * N[i0, 0] + u * N[i1, 0] + v * N[i2, 0]
                    ny = b0 * N[i0, 1] + u * N[i1, 1] + v * N[i2, 1]
                    nz = b0 * N[i0, 2] + u * N[i1, 2] + v * N[i2, 2]
                    found = True
            if not found and cin == 0:
                continue
        if not found:
            bd = 1e300
            for t in range(nt):
                dc = math.sqrt((CEN[t, 0] - px) ** 2 + (CEN[t, 1] - py) ** 2 + (CEN[t, 2] - pz) ** 2) - RAD[t]
                if dc > 0.0 and dc * dc > bd:
                    continue
                i0 = I[to + 3 * t]; i1 = I[to + 3 * t + 1]; i2 = I[to + 3 * t + 2]
                cx, cy, cz, u0, u1, u2 = _cp_tri(px, py, pz, T[i0, 0], T[i0, 1], T[i0, 2], T[i1, 0], T[i1, 1], T[i1, 2],
                                                 T[i2, 0], T[i2, 1], T[i2, 2])
                dd = (cx - px) ** 2 + (cy - py) ** 2 + (cz - pz) ** 2
                if dd < bd:
                    bd = dd; qx = cx; qy = cy; qz = cz
                    nx = u0 * N[i0, 0] + u1 * N[i1, 0] + u2 * N[i2, 0]
                    ny = u0 * N[i0, 1] + u1 * N[i1, 1] + u2 * N[i2, 1]
                    nz = u0 * N[i0, 2] + u1 * N[i1, 2] + u2 * N[i2, 2]
        ln = math.sqrt(nx * nx + ny * ny + nz * nz)
        if ln > 0:
            qx += nx * off / ln; qy += ny * off / ln; qz += nz * off / ln
        rx = px + (qx - px) * w; ry = py + (qy - py) * w; rz = pz + (qz - pz) * w
        SRC[i, 0] = px; SRC[i, 1] = py; SRC[i, 2] = pz
        DST[i, 0] = rx; DST[i, 1] = ry; DST[i, 2] = rz; WT[i] = 1.0
        G[gout + 3 * i] = rx * Gi[0, 0] + ry * Gi[1, 0] + rz * Gi[2, 0] + Gi[3, 0]
        G[gout + 3 * i + 1] = rx * Gi[0, 1] + ry * Gi[1, 1] + rz * Gi[2, 1] + Gi[3, 1]
        G[gout + 3 * i + 2] = rx * Gi[0, 2] + ry * Gi[1, 2] + rz * Gi[2, 2] + Gi[3, 2]
    if keep == 1:
        # shape preservation: the wrapped shape is moved rigidly to its best fit on the projected points
        sw = WT.sum()
        if sw > 2:
            cs = np.zeros(3); cd = np.zeros(3)
            for i in range(nv):
                cs += SRC[i] * WT[i]; cd += DST[i] * WT[i]
            cs /= sw; cd /= sw
            H = np.zeros((3, 3))
            for i in range(nv):
                if WT[i] > 0:
                    H += np.outer(SRC[i] - cs, DST[i] - cd)
            U, S_, Vt = np.linalg.svd(H)
            R = U @ Vt
            if np.linalg.det(R) < 0:
                U[:, 2] = -U[:, 2]
                R = U @ Vt
            for i in range(nv):
                if WT[i] == 0:
                    continue
                r = (SRC[i] - cs) @ R + cd
                G[gout + 3 * i] = r[0] * Gi[0, 0] + r[1] * Gi[1, 0] + r[2] * Gi[2, 0] + Gi[3, 0]
                G[gout + 3 * i + 1] = r[0] * Gi[0, 1] + r[1] * Gi[1, 1] + r[2] * Gi[2, 1] + Gi[3, 1]
                G[gout + 3 * i + 2] = r[0] * Gi[0, 2] + r[1] * Gi[1, 2] + r[2] * Gi[2, 2] + Gi[3, 2]


@njit(cache=True, error_model='numpy')
def op_geotable(V, G, D, a):
    # gbase gout nv ndrivers [vslot lo hi nsamp doff]: out = base + sum_k lerp(table_k, value_k)
    gb = a[0]; go = a[1]; nv = a[2]; nd = a[3]
    for i in range(3 * nv):
        G[go + i] = G[gb + i]
    for k in range(nd):
        b = 4 + 5 * k
        x = V[a[b]]; lo = D[a[b + 1]]; hi = D[a[b + 2]]; ns = a[b + 3]; o = a[b + 4]
        t = (x - lo) / (hi - lo) * (ns - 1) if hi > lo else 0.0
        if t < 0.0:
            t = 0.0
        if t > ns - 1:
            t = float(ns - 1)
        i0 = int(math.floor(t))
        if i0 >= ns - 1:
            i0 = ns - 2
        f = t - i0
        r0 = o + i0 * 3 * nv; r1 = r0 + 3 * nv
        for i in range(3 * nv):
            G[go + i] += D[r0 + i] * (1.0 - f) + D[r1 + i] * f


@njit(cache=True, error_model='numpy')
def op_geogrid(V, G, D, a):
    # gbase gout nv v1 lo1 hi1 v2 lo2 hi2 n doff : out = base + bilinear(grid[i, j])
    gb = a[0]; go = a[1]; nv = a[2]; ns = a[9]; o = a[10]
    t1 = (V[a[3]] - D[a[4]]) / (D[a[5]] - D[a[4]]) * (ns - 1)
    t2 = (V[a[6]] - D[a[7]]) / (D[a[8]] - D[a[7]]) * (ns - 1)
    t1 = min(max(t1, 0.0), ns - 1.0); t2 = min(max(t2, 0.0), ns - 1.0)
    i0 = min(int(math.floor(t1)), ns - 2); j0 = min(int(math.floor(t2)), ns - 2)
    f = t1 - i0; g = t2 - j0
    st = 3 * nv
    r00 = o + (i0 * ns + j0) * st; r01 = r00 + st; r10 = o + ((i0 + 1) * ns + j0) * st; r11 = r10 + st
    w00 = (1 - f) * (1 - g); w01 = (1 - f) * g; w10 = f * (1 - g); w11 = f * g
    for i in range(st):
        G[go + i] = G[gb + i] + D[r00 + i] * w00 + D[r01 + i] * w01 + D[r10 + i] * w10 + D[r11 + i] * w11


@njit(cache=True, error_model='numpy')
def op_spmv(G, I, D, a):
    # gin gout nrows rowptr(I) cols(I) vals(D): out[r] = sum vals * in[col] (3D points)
    gi = a[0]; go = a[1]; nr = a[2]; rp = a[3]; co = a[4]; vo = a[5]
    for r in range(nr):
        x = 0.0; y = 0.0; z = 0.0
        for k in range(I[rp + r], I[rp + r + 1]):
            c = I[co + k]; w = D[vo + k]
            x += w * G[gi + 3 * c]; y += w * G[gi + 3 * c + 1]; z += w * G[gi + 3 * c + 2]
        G[go + 3 * r] = x; G[go + 3 * r + 1] = y; G[go + 3 * r + 2] = z


@njit(cache=True, error_model='numpy')
def op_tension(V, G, I, D, a):
    """Maya tension: relaxes the mesh so edges get back their rest length (stretch / squash constraints),
    smoothingIterations x smoothingStep, border vertices pinned."""
    gi = a[0]; go = a[1]; nv = a[2]; rp = a[3]; co = a[4]; ro = a[5]; iters = a[6]
    step = V[a[7]]; stretch = V[a[8]]; squash = V[a[9]]; env = V[a[10]]; pin = a[11]
    P = np.empty((nv, 3)); Q = np.empty((nv, 3))
    for i in range(nv):
        P[i, 0] = G[gi + 3 * i]; P[i, 1] = G[gi + 3 * i + 1]; P[i, 2] = G[gi + 3 * i + 2]
    if env != 0.0:
        for it in range(iters):
            for i in range(nv):
                k0 = I[rp + i]; k1 = I[rp + i + 1]
                Q[i, 0] = P[i, 0]; Q[i, 1] = P[i, 1]; Q[i, 2] = P[i, 2]
                if k1 <= k0 or (pin >= 0 and I[pin + i] != 0):
                    continue
                dx = 0.0; dy = 0.0; dz = 0.0
                for k in range(k0, k1):
                    j = I[co + k]
                    ex = P[j, 0] - P[i, 0]; ey = P[j, 1] - P[i, 1]; ez = P[j, 2] - P[i, 2]
                    l = (ex * ex + ey * ey + ez * ez) ** 0.5
                    if l < 1e-12:
                        continue
                    r = D[ro + k]
                    f = (l - r) / l
                    f = f * (stretch if l > r else squash)
                    dx += f * ex; dy += f * ey; dz += f * ez
                inv = step / (k1 - k0)
                Q[i, 0] += dx * inv; Q[i, 1] += dy * inv; Q[i, 2] += dz * inv
            for i in range(nv):
                P[i, 0] = Q[i, 0]; P[i, 1] = Q[i, 1]; P[i, 2] = Q[i, 2]
    for i in range(nv):
        for c in range(3):
            x0 = G[gi + 3 * i + c]
            G[go + 3 * i + c] = x0 + env * (P[i, c] - x0)


@njit(cache=True, error_model='numpy')
def op_texdeform(V, G, I, D, a):
    """Maya textureDeformer with a constant texture value: along the vertex normal (direction 0) or a
    vector (strength * texture + offset)."""
    gi = a[0]; go = a[1]; nv = a[2]; env = V[a[3]]; strength = V[a[4]]; offset = V[a[5]]
    direction = int(V[a[6]]); tx = a[7]; vs = a[8]; vo = a[9]; to = a[10]; nt = a[11]
    wo = a[12]; mo = a[13]; nmem = a[14]
    lum = (V[tx] + V[tx + 1] + V[tx + 2]) / 3.0
    W = np.zeros(nv)                    # weight per vertex: members only (deformer set), painted weights
    if mo >= 0:
        for jj in range(nmem):
            W[I[mo + jj]] = 1.0
    else:
        W[:] = 1.0
    if wo >= 0:
        for i in range(nv):
            W[i] *= D[wo + i]
    if direction == 0:
        N = np.zeros((nv, 3))
        pvo = to + nt + 1                   # polygons: offsets[nt+1] then vertex lists (Newell face normals)
        for f in range(nt):
            s0 = I[to + f]; s1 = I[to + f + 1]
            nx = 0.0; ny = 0.0; nz = 0.0
            for k in range(s0, s1):
                va = I[pvo + k]; vb = I[pvo + (k + 1 if k + 1 < s1 else s0)]
                xa = G[gi + 3 * va]; ya = G[gi + 3 * va + 1]; za = G[gi + 3 * va + 2]
                xb = G[gi + 3 * vb]; yb = G[gi + 3 * vb + 1]; zb = G[gi + 3 * vb + 2]
                nx += (ya - yb) * (za + zb); ny += (za - zb) * (xa + xb); nz += (xa - xb) * (ya + yb)
            fl = (nx * nx + ny * ny + nz * nz) ** 0.5
            if fl > 1e-20:
                nx /= fl; ny /= fl; nz /= fl
            for k in range(s0, s1):
                v = I[pvo + k]
                N[v, 0] += nx; N[v, 1] += ny; N[v, 2] += nz
        d = (strength * lum + offset) * env
        for i in range(nv):
            l = (N[i, 0] ** 2 + N[i, 1] ** 2 + N[i, 2] ** 2) ** 0.5
            s = d * W[i] / l if l > 1e-12 else 0.0
            for c in range(3):
                G[go + 3 * i + c] = G[gi + 3 * i + c] + N[i, c] * s
    else:
        for i in range(nv):
            for c in range(3):
                G[go + 3 * i + c] = G[gi + 3 * i + c] + env * W[i] * (V[vs + c] * V[tx + c] + V[vo + c])


@njit(cache=True, parallel=True, error_model='numpy')
def dm_smooth(P, rp, co, iters, step, pin, dw=0.0):
    """Delta mush smoothing: Laplacian with neighbour weights 1 / length^distanceWeight, iters x step
    (border vertices pinned when pin[i])."""
    nv = P.shape[0]
    S = P.copy(); T = np.empty_like(P)
    for it in range(iters):
        for i in prange(nv):
            k0 = rp[i]; k1 = rp[i + 1]
            if k1 <= k0 or pin[i]:
                T[i] = S[i]
                continue
            mx = 0.0; my = 0.0; mz = 0.0; ws = 0.0
            for k in range(k0, k1):
                j = co[k]
                w = 1.0
                if dw != 0.0:
                    ex = S[j, 0] - S[i, 0]; ey = S[j, 1] - S[i, 1]; ez = S[j, 2] - S[i, 2]
                    l = (ex * ex + ey * ey + ez * ez) ** 0.5
                    w = (l + 1e-12) ** (-dw)
                mx += w * S[j, 0]; my += w * S[j, 1]; mz += w * S[j, 2]; ws += w
            inv = 1.0 / ws
            T[i, 0] = S[i, 0] + step * (mx * inv - S[i, 0])
            T[i, 1] = S[i, 1] + step * (my * inv - S[i, 1])
            T[i, 2] = S[i, 2] + step * (mz * inv - S[i, 2])
        S, T = T, S
    return S


@njit(cache=True, parallel=True, error_model='numpy')
def dm_frames(S, rp, co):
    """Per-vertex tangent frame of the smoothed mesh: rows tangent, bitangent, normal (normal from the
    one-ring fan, tangent towards the first neighbour)."""
    nv = S.shape[0]
    F = np.zeros((nv, 3, 3))
    for i in prange(nv):
        k0 = rp[i]; k1 = rp[i + 1]
        if k1 - k0 < 2:
            F[i, 0, 0] = 1.0; F[i, 1, 1] = 1.0; F[i, 2, 2] = 1.0
            continue
        nx = 0.0; ny = 0.0; nz = 0.0
        for k in range(k0, k1):
            a = co[k]; b = co[k + 1] if k + 1 < k1 else co[k0]
            ax = S[a, 0] - S[i, 0]; ay = S[a, 1] - S[i, 1]; az = S[a, 2] - S[i, 2]
            bx = S[b, 0] - S[i, 0]; by = S[b, 1] - S[i, 1]; bz = S[b, 2] - S[i, 2]
            cx = ay * bz - az * by; cy = az * bx - ax * bz; cz = ax * by - ay * bx
            cl = (cx * cx + cy * cy + cz * cz) ** 0.5
            if cl > 1e-20:
                nx += cx / cl; ny += cy / cl; nz += cz / cl
        ln = (nx * nx + ny * ny + nz * nz) ** 0.5
        if ln < 1e-20:
            F[i, 0, 0] = 1.0; F[i, 1, 1] = 1.0; F[i, 2, 2] = 1.0
            continue
        nx /= ln; ny /= ln; nz /= ln
        j = co[k0]
        tx = S[j, 0] - S[i, 0]; ty = S[j, 1] - S[i, 1]; tz = S[j, 2] - S[i, 2]
        d = tx * nx + ty * ny + tz * nz
        tx -= d * nx; ty -= d * ny; tz -= d * nz
        lt = (tx * tx + ty * ty + tz * tz) ** 0.5
        if lt < 1e-20:
            F[i, 0, 0] = 1.0; F[i, 1, 1] = 1.0; F[i, 2, 2] = 1.0
            continue
        tx /= lt; ty /= lt; tz /= lt
        F[i, 0, 0] = tx; F[i, 0, 1] = ty; F[i, 0, 2] = tz
        F[i, 1, 0] = ny * tz - nz * ty; F[i, 1, 1] = nz * tx - nx * tz; F[i, 1, 2] = nx * ty - ny * tx
        F[i, 2, 0] = nx; F[i, 2, 1] = ny; F[i, 2, 2] = nz
    return F


@njit(cache=True, parallel=True, error_model='numpy')
def op_deltamush(V, G, I, D, a):
    """Maya deltaMush: smooth the deformed mesh, then add back the rest-pose detail (stored in the smoothed
    rest frames) in the deformed frames. weights / envelope blend with the input."""
    gi = a[0]; go = a[1]; nv = a[2]; rpo = a[3]; coo = a[4]; ncol = a[5]; do = a[6]; iters = a[7]
    step = V[a[8]]; env = V[a[9]]; disp = V[a[10]]; pino = a[11]; wo = a[12]; mo = a[13]; nmem = a[14]
    dw = V[a[15]]
    P = np.empty((nv, 3))
    for i in range(nv):
        P[i, 0] = G[gi + 3 * i]; P[i, 1] = G[gi + 3 * i + 1]; P[i, 2] = G[gi + 3 * i + 2]
    rp = I[rpo: rpo + nv + 1]; co = I[coo: coo + ncol]
    pin = np.zeros(nv, np.bool_)
    if pino >= 0:
        for i in range(nv):
            pin[i] = I[pino + i] != 0
    W = np.zeros(nv)
    if mo >= 0:
        for jj in range(nmem):
            W[I[mo + jj]] = 1.0
    else:
        W[:] = 1.0
    if wo >= 0:
        for i in range(nv):
            W[i] *= D[wo + i]
    S = dm_smooth(P, rp, co, iters, step, pin, dw)
    F = dm_frames(S, rp, co)
    for i in prange(nv):
        w = W[i] * env
        for c in range(3):
            q = S[i, c] + disp * (D[do + 3 * i] * F[i, 0, c] + D[do + 3 * i + 1] * F[i, 1, c] + D[do + 3 * i + 2] * F[i, 2, c])
            G[go + 3 * i + c] = P[i, c] + w * (q - P[i, c])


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
        elif op == 57:
            op_wire(V, G, I, D, a)
        elif op == 58:
            op_shrinkwrap(V, G, I, D, a)
        elif op == 59:
            op_geotable(V, G, D, a)
        elif op == 60:
            op_geogrid(V, G, D, a)
        elif op == 61:
            op_spmv(G, I, D, a)
        elif op == 62:
            op_tension(V, G, I, D, a)
        elif op == 63:
            op_texdeform(V, G, I, D, a)
        elif op == 64:
            op_deltamush(V, G, I, D, a)
        elif op == 65:
            op_wrap(V, G, I, D, a)
        elif op == 66:
            op_nonlinear(V, G, I, D, a)
        elif op == 67:
            op_uvpin(V, G, D, a)
        elif op == 68:
            op_uvpinmesh(V, G, I, D, a)
        elif op == 69:
            op_folliclemesh(V, G, I, D, a)
        elif op == 70:
            op_cluster_ai(V, G, I, D, a)
        elif op == 71:
            op_nearnormal(V, G, I, a)
        elif op == 72:
            op_posetable(V, D, a)
        elif op == 56:
            # V2G vslot goff : one point written from values (add=a[2])
            if a[2] == 1:
                for k in range(3):
                    G[a[1] + k] += V[a[0] + k]
            else:
                for k in range(3):
                    G[a[1] + k] = V[a[0] + k]
