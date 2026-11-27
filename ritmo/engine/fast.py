"""Allocation-free affine kernels (tuples instead of arrays) for the hot ops."""
import math
from numba import njit

# affine = (a00,a01,a02, a10,a11,a12, a20,a21,a22, tx,ty,tz)  row-vector convention


@njit(cache=True, error_model='numpy', inline='always')
def aff_get(V, o):
    return (V[o], V[o + 1], V[o + 2], V[o + 4], V[o + 5], V[o + 6], V[o + 8], V[o + 9], V[o + 10],
            V[o + 12], V[o + 13], V[o + 14])


@njit(cache=True, error_model='numpy', inline='always')
def aff_set(V, o, A):
    V[o] = A[0]; V[o + 1] = A[1]; V[o + 2] = A[2]; V[o + 3] = 0.0
    V[o + 4] = A[3]; V[o + 5] = A[4]; V[o + 6] = A[5]; V[o + 7] = 0.0
    V[o + 8] = A[6]; V[o + 9] = A[7]; V[o + 10] = A[8]; V[o + 11] = 0.0
    V[o + 12] = A[9]; V[o + 13] = A[10]; V[o + 14] = A[11]; V[o + 15] = 1.0


@njit(cache=True, error_model='numpy', inline='always')
def aff_mul(A, B):
    return (A[0] * B[0] + A[1] * B[3] + A[2] * B[6], A[0] * B[1] + A[1] * B[4] + A[2] * B[7], A[0] * B[2] + A[1] * B[5] + A[2] * B[8],
            A[3] * B[0] + A[4] * B[3] + A[5] * B[6], A[3] * B[1] + A[4] * B[4] + A[5] * B[7], A[3] * B[2] + A[4] * B[5] + A[5] * B[8],
            A[6] * B[0] + A[7] * B[3] + A[8] * B[6], A[6] * B[1] + A[7] * B[4] + A[8] * B[7], A[6] * B[2] + A[7] * B[5] + A[8] * B[8],
            A[9] * B[0] + A[10] * B[3] + A[11] * B[6] + B[9], A[9] * B[1] + A[10] * B[4] + A[11] * B[7] + B[10],
            A[9] * B[2] + A[10] * B[5] + A[11] * B[8] + B[11])


@njit(cache=True, error_model='numpy', inline='always')
def aff_inv(A):
    a, b, c, d, e, f, g, h, i = A[0], A[1], A[2], A[3], A[4], A[5], A[6], A[7], A[8]
    co0 = e * i - f * h; co1 = -(d * i - f * g); co2 = d * h - e * g
    det = a * co0 + b * co1 + c * co2
    if det == 0.0:
        return (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0)
    r = 1.0 / det
    i00 = co0 * r; i01 = -(b * i - c * h) * r; i02 = (b * f - c * e) * r
    i10 = co1 * r; i11 = (a * i - c * g) * r; i12 = -(a * f - c * d) * r
    i20 = co2 * r; i21 = -(a * h - b * g) * r; i22 = (a * e - b * d) * r
    tx, ty, tz = A[9], A[10], A[11]
    return (i00, i01, i02, i10, i11, i12, i20, i21, i22,
            -(tx * i00 + ty * i10 + tz * i20), -(tx * i01 + ty * i11 + tz * i21), -(tx * i02 + ty * i12 + tz * i22))


@njit(cache=True, error_model='numpy', inline='always')
def m3mul(A, B):
    return (A[0] * B[0] + A[1] * B[3] + A[2] * B[6], A[0] * B[1] + A[1] * B[4] + A[2] * B[7], A[0] * B[2] + A[1] * B[5] + A[2] * B[8],
            A[3] * B[0] + A[4] * B[3] + A[5] * B[6], A[3] * B[1] + A[4] * B[4] + A[5] * B[7], A[3] * B[2] + A[4] * B[5] + A[5] * B[8],
            A[6] * B[0] + A[7] * B[3] + A[8] * B[6], A[6] * B[1] + A[7] * B[4] + A[8] * B[7], A[6] * B[2] + A[7] * B[5] + A[8] * B[8])


@njit(cache=True, error_model='numpy', inline='always')
def rx3(a):
    c = math.cos(a); s = math.sin(a)
    return (1.0, 0.0, 0.0, 0.0, c, s, 0.0, -s, c)


@njit(cache=True, error_model='numpy', inline='always')
def ry3(a):
    c = math.cos(a); s = math.sin(a)
    return (c, 0.0, -s, 0.0, 1.0, 0.0, s, 0.0, c)


@njit(cache=True, error_model='numpy', inline='always')
def rz3(a):
    c = math.cos(a); s = math.sin(a)
    return (c, s, 0.0, -s, c, 0.0, 0.0, 0.0, 1.0)


@njit(cache=True, error_model='numpy')
def euler3(x, y, z, ro):
    if x == 0.0 and y == 0.0 and z == 0.0:
        return (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)
    X = rx3(x); Y = ry3(y); Z = rz3(z)
    r = int(ro)
    if r == 0:
        return m3mul(m3mul(X, Y), Z)
    if r == 1:
        return m3mul(m3mul(Y, Z), X)
    if r == 2:
        return m3mul(m3mul(Z, X), Y)
    if r == 3:
        return m3mul(m3mul(X, Z), Y)
    if r == 4:
        return m3mul(m3mul(Y, X), Z)
    return m3mul(m3mul(Z, Y), X)


@njit(cache=True, error_model='numpy')
def op_transform_fast(V, a):
    mode = a[21]
    if mode != 2:
        o = a[0]; tx, ty, tz = V[o], V[o + 1], V[o + 2]
        o = a[1]; R = euler3(V[o], V[o + 1], V[o + 2], V[a[3]])
        o = a[2]; sx, sy, sz = V[o], V[o + 1], V[o + 2]
        o = a[4]; RA = euler3(V[o], V[o + 1], V[o + 2], 0)
        if a[17] == 1:
            o = a[18]; JO = euler3(V[o], V[o + 1], V[o + 2], 0)
            L = m3mul(m3mul(RA, R), JO)
            # scale rows
            L = (L[0] * sx, L[1] * sx, L[2] * sx, L[3] * sy, L[4] * sy, L[5] * sy, L[6] * sz, L[7] * sz, L[8] * sz)
            if V[a[19]] > 0.5:
                o = a[20]
                ix = V[o] if V[o] != 0 else 1.0; iy = V[o + 1] if V[o + 1] != 0 else 1.0; iz = V[o + 2] if V[o + 2] != 0 else 1.0
                L = (L[0] / ix, L[1] / iy, L[2] / iz, L[3] / ix, L[4] / iy, L[5] / iz, L[6] / ix, L[7] / iy, L[8] / iz)
            M = (L[0], L[1], L[2], L[3], L[4], L[5], L[6], L[7], L[8], tx, ty, tz)
        else:
            o = a[5]; h0, h1, h2 = V[o], V[o + 1], V[o + 2]
            # S * SH : rows  [sx, 0,0], [sy*xy, sy, 0], [sz*xz, sz*yz, sz]
            SSH = (sx, 0.0, 0.0, sy * h0, sy, 0.0, sz * h1, sz * h2, sz)
            RR = m3mul(RA, R)
            L = m3mul(SSH, RR)
            o = a[6]; rpx, rpy, rpz = V[o], V[o + 1], V[o + 2]
            o = a[7]; rtx, rty, rtz = V[o], V[o + 1], V[o + 2]
            o = a[8]; spx, spy, spz = V[o], V[o + 1], V[o + 2]
            o = a[9]; stx, sty, stz = V[o], V[o + 1], V[o + 2]
            # u = (-sp) S SH + sp + spt - rp
            ux = -(spx * SSH[0] + spy * SSH[3] + spz * SSH[6]) + spx + stx - rpx
            uy = -(spx * SSH[1] + spy * SSH[4] + spz * SSH[7]) + spy + sty - rpy
            uz = -(spx * SSH[2] + spy * SSH[5] + spz * SSH[8]) + spz + stz - rpz
            px = ux * RR[0] + uy * RR[3] + uz * RR[6] + rpx + rtx + tx
            py = ux * RR[1] + uy * RR[4] + uz * RR[7] + rpy + rty + ty
            pz = ux * RR[2] + uy * RR[5] + uz * RR[8] + rpz + rtz + tz
            M = (L[0], L[1], L[2], L[3], L[4], L[5], L[6], L[7], L[8], px, py, pz)
        aff_set(V, a[13], M)
        aff_set(V, a[14], aff_inv(M))
        if mode == 1:
            return
    else:
        M = aff_get(V, a[13])
    loc = aff_mul(M, aff_get(V, a[10]))
    if V[a[11]] > 0.5:
        W = aff_mul(loc, aff_get(V, a[12]))
    else:
        W = loc
    aff_set(V, a[15], W)
    aff_set(V, a[16], aff_inv(W))


@njit(cache=True, error_model='numpy')
def op_multmatrix_fast(V, a):
    n = a[1]
    if n == 0:
        aff_set(V, a[0], (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0))
        return
    M = aff_get(V, a[2])
    for i in range(1, n):
        M = aff_mul(M, aff_get(V, a[2 + i]))
    aff_set(V, a[0], M)


@njit(cache=True, error_model='numpy')
def op_invmatrix_fast(V, a):
    aff_set(V, a[1], aff_inv(aff_get(V, a[0])))
