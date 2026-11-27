"""NURBS curve / surface evaluation kernels (non-rational, Maya knot convention)."""
import math
import numpy as np
from numba import njit

# Curve topology record in D (float array) at offset o:
#   [degree, form, ncv, nknots_full, knots_full...]


@njit(cache=True, error_model='numpy')
def find_span(n, p, u, U):
    # n = ncv-1
    if u >= U[n + 1]:
        return n
    if u <= U[p]:
        return p
    lo = p; hi = n + 1
    mid = (lo + hi) // 2
    while u < U[mid] or u >= U[mid + 1]:
        if u < U[mid]:
            hi = mid
        else:
            lo = mid
        mid = (lo + hi) // 2
    return mid


@njit(cache=True, error_model='numpy')
def basis_ders(span, u, p, U, nd):
    """Basis functions and derivatives up to nd (Piegl & Tiller A2.3)."""
    ndu = np.zeros((p + 1, p + 1))
    left = np.zeros(p + 1); right = np.zeros(p + 1)
    ndu[0, 0] = 1.0
    for j in range(1, p + 1):
        left[j] = u - U[span + 1 - j]
        right[j] = U[span + j] - u
        saved = 0.0
        for r in range(j):
            ndu[j, r] = right[r + 1] + left[j - r]
            temp = ndu[r, j - 1] / ndu[j, r] if ndu[j, r] != 0 else 0.0
            ndu[r, j] = saved + right[r + 1] * temp
            saved = left[j - r] * temp
        ndu[j, j] = saved
    ders = np.zeros((nd + 1, p + 1))
    for j in range(p + 1):
        ders[0, j] = ndu[j, p]
    a = np.zeros((2, p + 1))
    for r in range(p + 1):
        s1 = 0; s2 = 1
        a[0, 0] = 1.0
        for k in range(1, nd + 1):
            d = 0.0
            rk = r - k; pk = p - k
            if r >= k:
                a[s2, 0] = a[s1, 0] / ndu[pk + 1, rk] if ndu[pk + 1, rk] != 0 else 0.0
                d = a[s2, 0] * ndu[rk, pk]
            j1 = 1 if rk >= -1 else -rk
            j2 = k - 1 if r - 1 <= pk else p - r
            for j in range(j1, j2 + 1):
                a[s2, j] = (a[s1, j] - a[s1, j - 1]) / ndu[pk + 1, rk + j] if ndu[pk + 1, rk + j] != 0 else 0.0
                d += a[s2, j] * ndu[rk + j, pk]
            if r <= pk:
                a[s2, k] = -a[s1, k - 1] / ndu[pk + 1, r] if ndu[pk + 1, r] != 0 else 0.0
                d += a[s2, k] * ndu[r, pk]
            ders[k, r] = d
            t = s1; s1 = s2; s2 = t
    r = p
    for k in range(1, nd + 1):
        for j in range(p + 1):
            ders[k, j] *= r
        r *= (p - k)
    return ders


@njit(cache=True, error_model='numpy')
def curve_eval(D, topo, G, goff, u, nd):
    """Returns (nd+1, 3) array: point and derivatives."""
    p = int(D[topo]); ncv = int(D[topo + 2]); nk = int(D[topo + 3])
    U = D[topo + 4: topo + 4 + nk]
    lo = U[p]; hi = U[ncv]
    if u < lo:
        u = lo
    if u > hi:
        u = hi
    span = find_span(ncv - 1, p, u, U)
    B = basis_ders(span, u, p, U, nd)
    out = np.zeros((nd + 1, 3))
    for k in range(nd + 1):
        for j in range(p + 1):
            ci = span - p + j
            b = B[k, j]
            out[k, 0] += b * G[goff + 3 * ci]
            out[k, 1] += b * G[goff + 3 * ci + 1]
            out[k, 2] += b * G[goff + 3 * ci + 2]
    return out


@njit(cache=True, error_model='numpy')
def curve_domain(D, topo):
    p = int(D[topo]); ncv = int(D[topo + 2])
    return D[topo + 4 + p], D[topo + 4 + ncv]


GL_X = np.array([-0.9602898564975363, -0.7966664774136267, -0.5255324099163290, -0.1834346424956498,
                 0.1834346424956498, 0.5255324099163290, 0.7966664774136267, 0.9602898564975363])
GL_W = np.array([0.1012285362903763, 0.2223810344533745, 0.3137066458778873, 0.3626837833783620,
                 0.3626837833783620, 0.3137066458778873, 0.2223810344533745, 0.1012285362903763])


@njit(cache=True, error_model='numpy')
def deriv_len(D, topo, G, goff, u, N, left, right):
    """|C'(u)| without allocations (scratch arrays N/left/right of size >= p)."""
    p = int(D[topo]); ncv = int(D[topo + 2])
    U0 = topo + 4
    lo = D[U0 + p]; hi = D[U0 + ncv]
    if u < lo:
        u = lo
    if u > hi:
        u = hi
    # span in the original knot vector
    n = ncv - 1
    if u >= D[U0 + n + 1]:
        span = n
    else:
        low = p; high = n + 1; span = (low + high) // 2
        while u < D[U0 + span] or u >= D[U0 + span + 1]:
            if u < D[U0 + span]:
                high = span
            else:
                low = span
            span = (low + high) // 2
    q = p - 1
    N[0] = 1.0
    for j in range(1, q + 1):
        left[j] = u - D[U0 + span + 1 - j]
        right[j] = D[U0 + span + j] - u
        saved = 0.0
        for r in range(j):
            den = right[r + 1] + left[j - r]
            temp = N[r] / den if den != 0 else 0.0
            N[r] = saved + right[r + 1] * temp
            saved = left[j - r] * temp
        N[j] = saved
    dx = 0.0; dy = 0.0; dz = 0.0
    for r in range(q + 1):
        i = span - p + r
        den = D[U0 + i + p + 1] - D[U0 + i + 1]
        if den == 0:
            continue
        f = N[r] * p / den
        a = goff + 3 * i
        dx += f * (G[a + 3] - G[a]); dy += f * (G[a + 4] - G[a + 1]); dz += f * (G[a + 5] - G[a + 2])
    return math.sqrt(dx * dx + dy * dy + dz * dz)


@njit(cache=True, error_model='numpy')
def arc_length(D, topo, G, goff, u0, u1, nseg):
    tot = 0.0
    h = (u1 - u0) / nseg
    for s in range(nseg):
        a = u0 + s * h
        b = a + h
        for k in range(8):
            u = 0.5 * (a + b) + 0.5 * (b - a) * GL_X[k]
            d = curve_eval(D, topo, G, goff, u, 1)
            tot += GL_W[k] * 0.5 * (b - a) * math.sqrt(d[1, 0] ** 2 + d[1, 1] ** 2 + d[1, 2] ** 2)
    return tot


@njit(cache=True, error_model='numpy')
def param_at_fraction(D, topo, G, goff, frac):
    lo, hi = curve_domain(D, topo)
    ncv = int(D[topo + 2]); p = int(D[topo])
    nseg = max(16, (ncv - p) * 8)
    # cumulative table
    h = (hi - lo) / nseg
    cum = np.zeros(nseg + 1)
    for s in range(nseg):
        cum[s + 1] = cum[s] + arc_length(D, topo, G, goff, lo + s * h, lo + (s + 1) * h, 1)
    target = frac * cum[nseg]
    if target <= 0:
        return lo
    if target >= cum[nseg]:
        return hi
    s = 0
    while s < nseg - 1 and cum[s + 1] < target:
        s += 1
    # Newton refine inside segment
    u = lo + (s + (target - cum[s]) / max(cum[s + 1] - cum[s], 1e-300)) * h
    for _ in range(6):
        L = cum[s] + arc_length(D, topo, G, goff, lo + s * h, u, 1)
        d = curve_eval(D, topo, G, goff, u, 1)
        sp = math.sqrt(d[1, 0] ** 2 + d[1, 1] ** 2 + d[1, 2] ** 2)
        if sp < 1e-12:
            break
        du = (L - target) / sp
        u -= du
        if abs(du) < 1e-12:
            break
    return u


# Surface topology record: [degU, degV, nu, nv, nkU, nkV, knotsU..., knotsV...]; CV order: u-major (u outer, v inner)

@njit(cache=True, error_model='numpy')
def surface_eval(D, topo, G, goff, u, v):
    """Returns point, dP/du, dP/dv."""
    pu = int(D[topo]); pv = int(D[topo + 1]); nu = int(D[topo + 2]); nv = int(D[topo + 3])
    nku = int(D[topo + 4]); nkv = int(D[topo + 5])
    U = D[topo + 6: topo + 6 + nku]
    Vk = D[topo + 6 + nku: topo + 6 + nku + nkv]
    u = min(max(u, U[pu]), U[nu]); v = min(max(v, Vk[pv]), Vk[nv])
    su = find_span(nu - 1, pu, u, U)
    sv = find_span(nv - 1, pv, v, Vk)
    Bu = basis_ders(su, u, pu, U, 1)
    Bv = basis_ders(sv, v, pv, Vk, 1)
    P = np.zeros(3); Pu = np.zeros(3); Pv = np.zeros(3)
    for i in range(pu + 1):
        for j in range(pv + 1):
            ci = (su - pu + i) * nv + (sv - pv + j)
            c0 = G[goff + 3 * ci]; c1 = G[goff + 3 * ci + 1]; c2 = G[goff + 3 * ci + 2]
            b = Bu[0, i] * Bv[0, j]; bu = Bu[1, i] * Bv[0, j]; bv = Bu[0, i] * Bv[1, j]
            P[0] += b * c0; P[1] += b * c1; P[2] += b * c2
            Pu[0] += bu * c0; Pu[1] += bu * c1; Pu[2] += bu * c2
            Pv[0] += bv * c0; Pv[1] += bv * c1; Pv[2] += bv * c2
    return P, Pu, Pv
