"""The ground of a survey as a 3D mesh: built from the contour heights and spot heights, shown in a turnable preview and saved as OBJ or DXF 3DFACEs."""
import math

import shapely.geometry
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

import sdp_parking as sp


CLASS_NAMES = {0: "TERRAIN_MESH", 1: "ROAD_SURFACE", 2: "BUILDING_PAD", 3: "CUT_BATTER", 4: "FILL_BATTER"}


def _smooth_level(arc, z, grade):
    """a road's own level along its centre line: the ground there, smoothed over about 14 m and kept to the road's steepest allowed fall"""
    import numpy as np
    z = np.array(z, float)
    ok = np.isfinite(z)
    if not ok.any():
        return None
    z = np.interp(arc, arc[ok], z[ok])
    k = 3
    pad = np.concatenate((np.full(k, z[0]), z, np.full(k, z[-1])))
    z = np.convolve(pad, np.ones(2 * k + 1) / (2 * k + 1), mode="valid")
    ds = np.diff(arc)
    for _ in range(2):
        for i in range(1, len(z)):
            z[i] = min(max(z[i], z[i - 1] - grade * ds[i - 1]), z[i - 1] + grade * ds[i - 1])
        for i in range(len(z) - 2, -1, -1):
            z[i] = min(max(z[i], z[i + 1] - grade * ds[i]), z[i + 1] + grade * ds[i])
    return z


def _chaikin(pts, n=2):
    """round the corners of a closed outline"""
    for _ in range(n):
        out = []
        for i, a in enumerate(pts):
            b = pts[(i + 1) % len(pts)]
            out += [(0.75 * a[0] + 0.25 * b[0], 0.75 * a[1] + 0.25 * b[1]), (0.25 * a[0] + 0.75 * b[0], 0.25 * a[1] + 0.75 * b[1])]
        pts = out
    return pts


def _smooth_outline(g, step):
    """a smooth outline for the stair-stepped union of grid cells: close small gaps, drop the stair teeth, round the corners"""
    g = g.buffer(step * 0.8, join_style=1).buffer(-step * 0.8, join_style=1).simplify(step * 0.55)
    return g


def _runs(mask, sign, closed=False, minlen=3):
    """runs of consecutive stations that need a wall: [(first, last, sign)]"""
    n = len(mask)
    out, i = [], 0
    while i < n:
        if mask[i]:
            j = i
            while j + 1 < n and mask[j + 1] and sign[j + 1] == sign[i]:
                j += 1
            if j - i + 1 >= minlen:
                out.append((i, j, int(sign[i])))
            i = j + 1
        else:
            i += 1
    return out


def _radius(C):
    """the horizontal radius of a centre line at each point (inf on straights)"""
    import numpy as np
    n = len(C)
    R = np.full(n, np.inf)
    for i in range(1, n - 1):
        a, b, c = C[i - 1], C[i], C[i + 1]
        ab, bc, ca = math.hypot(b[0] - a[0], b[1] - a[1]), math.hypot(c[0] - b[0], c[1] - b[1]), math.hypot(a[0] - c[0], a[1] - c[1])
        ar = abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) / 2.0
        if ar > 1e-6:
            R[i] = ab * bc * ca / (4.0 * ar)
    if n > 2:
        R[0], R[-1] = R[1], R[-2]
    return R


def design_profile(arc, zt, glim, mode="auto", h=None, zc=None, pins=()):
    """The level of a road along its centre line.
    zt: the ground to follow at each station (the mean across the road); glim: the steepest fall allowed on each step; mode 'auto' keeps as close to the ground as the grade limit allows
    (so cut and fill are least), 'contour' also holds the road at height h where it crosses that contour, 'ground' simply smooths the ground."""
    import numpy as np
    arc = np.asarray(arc, float)
    n = len(arc)
    ds = np.diff(arc)
    zt = np.asarray(zt, float)
    ok = np.isfinite(zt)
    if not ok.any():
        return None
    zt = np.interp(arc, arc[ok], zt[ok])
    if (mode == "ground" and not pins) or n < 3:
        return _smooth_level(arc, zt, float(np.max(glim)) if len(glim) else 0.125)
    lo, hi = float(zt.min()) - 1.0, float(zt.max()) + 1.0
    for _i, ph in pins:
        lo, hi = min(lo, ph - 1.0), max(hi, ph + 1.0)
    if h is not None:
        lo, hi = min(lo, h - 1.0), max(hi, h + 1.0)
    dz = max(0.05, (hi - lo) / 400.0)
    lv = lo + dz * np.arange(int((hi - lo) / dz) + 1)
    K = len(lv)
    pin = np.zeros(n)
    if mode == "contour" and h is not None:
        zz = np.asarray(zc if zc is not None else zt, float)
        zz = np.interp(arc, arc[np.isfinite(zz)], zz[np.isfinite(zz)]) if np.isfinite(zz).any() else zt
        cross = [i for i in range(n - 1) if (zz[i] - h) * (zz[i + 1] - h) <= 0]
        idx = [i if abs(zz[i] - h) <= abs(zz[i + 1] - h) else i + 1 for i in cross] or [int(np.argmin(np.abs(zz - h)))]
        pin[idx] = 1.0
    INF = 1e18
    cost = np.empty((n, K))
    back = np.zeros((n, K), dtype=np.int16)
    base = (lv[None, :] - zt[:, None]) ** 2
    if pin.any():
        base = base + pin[:, None] * 300.0 * (lv[None, :] - h) ** 2
    for pi, ph in pins:                                          # heights fixed by the designer at a point of the road
        base[min(max(int(pi), 0), n - 1)] += 5000.0 * (lv - ph) ** 2
    cost[0] = base[0]
    for i in range(1, n):
        m = max(1, int(glim[i - 1] * ds[i - 1] / dz))
        best = np.full(K, INF)
        arg = np.zeros(K, dtype=np.int16)
        prev = cost[i - 1]
        for off in range(-m, m + 1):
            sh = np.full(K, INF)
            if off >= 0:
                sh[off:] = prev[:K - off] if off else prev
            else:
                sh[:off] = prev[-off:]
            better = sh < best
            best = np.where(better, sh, best)
            arg = np.where(better, off, arg)
        cost[i] = base[i] + best
        back[i] = arg
    k = int(np.argmin(cost[-1]))
    z = np.empty(n)
    z[-1] = lv[k]
    for i in range(n - 1, 0, -1):
        k = k - int(back[i][k])
        k = min(max(k, 0), K - 1)
        z[i - 1] = lv[k]
    # round the corners where the grade changes (an average keeps every grade inside the limit)
    w = 2
    pad = np.concatenate((np.full(w, z[0]), z, np.full(w, z[-1])))
    z = np.convolve(pad, np.ones(2 * w + 1) / (2 * w + 1), mode="valid")
    for _ in range(2):
        for i in range(1, n):
            z[i] = min(max(z[i], z[i - 1] - glim[i - 1] * ds[i - 1]), z[i - 1] + glim[i - 1] * ds[i - 1])
        for i in range(n - 2, -1, -1):
            z[i] = min(max(z[i], z[i + 1] - glim[i] * ds[i]), z[i + 1] + glim[i] * ds[i])
    return z


def snap_points(under, pts, half, reach=15.0, gmax=0.125, ratio=2.0, inside=None, keep=0.25, rad=None, poly=None, curve_grade=0.10):
    """Move the bend points of a road onto contour lines so that the road follows the ground and the cut and fill is least.
    Every middle point may move to the nearest place on any contour line within `reach` metres (or stay); the best set of places is found for the whole road
    at once, counting the earthwork along each stretch (road at its straight-line level between the points), a penalty for climbing steeper than gmax,
    for sharp turns and for wandering far. The two ends stay where they are. Returns (new points, old earthwork, new earthwork) in m3 (rough)."""
    import numpy as np
    n = len(pts)
    S = under.contour_samples()
    if n < 3 or not len(S):
        return [tuple(p) for p in pts], 0.0, 0.0
    P = np.array(pts, float)
    K = 10
    cands = []
    for i in range(n):
        if i in (0, n - 1):
            cands.append(np.array([[P[i, 0], P[i, 1]]]))
            continue
        d = np.hypot(S[:, 0] - P[i, 0], S[:, 1] - P[i, 1])
        m = np.where(d <= reach)[0]
        cs = [(0.0, P[i, 0], P[i, 1])]
        if len(m):
            hz = np.round(S[m, 2], 2)
            for h in np.unique(hz):
                mm = m[hz == h]
                j = mm[np.argmin(d[mm])]
                if inside is None or inside((float(S[j, 0]), float(S[j, 1]))):
                    cs.append((float(d[j]), float(S[j, 0]), float(S[j, 1])))
        cs.sort()
        cands.append(np.array([[c[1], c[2]] for c in cs[:K]]))
    zc = [under.z_many(c) for c in cands]
    hw = float(half)

    def seg_cost(A, za, B, zb):
        L = math.hypot(B[0] - A[0], B[1] - A[1])
        if L < 0.5 or not (np.isfinite(za) and np.isfinite(zb)):
            return 1e6
        t = np.linspace(0, 1, 8)
        C = A[None, :] + (B - A)[None, :] * t[:, None]
        T = (B - A) / L
        Nn = np.array([-T[1], T[0]])
        lev = za + (zb - za) * t
        zz = under.z_many(np.vstack((C, C + Nn * hw, C - Nn * hw)))
        zc_, zl_, zr_ = zz[:8], zz[8:16], zz[16:]
        dc, dl, dr = zc_ - lev, zl_ - lev, zr_ - lev
        per = 2 * hw * np.abs(dc) + 0.5 * ratio * (dl ** 2 + dr ** 2)
        e = float(np.nansum(per) / 8.0 * L)
        g = abs(zb - za) / L
        if g > gmax:
            e += 800.0 * (g - gmax) * L
        return e

    # best set of places for the middle points (dynamic programming along the road)
    best = [np.zeros(len(cands[0]))]
    back = [None]
    for i in range(1, n):
        cur = np.full(len(cands[i]), np.inf)
        bk = np.zeros(len(cands[i]), int)
        for b, B in enumerate(cands[i]):
            dev = 0.0
            if 0 < i < n - 1:
                dev = keep * (math.hypot(B[0] - P[i, 0], B[1] - P[i, 1]) ** 2)
                v1, v2 = (B[0] - P[i - 1, 0], B[1] - P[i - 1, 1]), (P[i + 1, 0] - B[0], P[i + 1, 1] - B[1])
                th = abs(math.degrees(math.atan2(v1[0] * v2[1] - v1[1] * v2[0], v1[0] * v2[0] + v1[1] * v2[1])))
                o1, o2 = (P[i, 0] - P[i - 1, 0], P[i, 1] - P[i - 1, 1]), (P[i + 1, 0] - P[i, 0], P[i + 1, 1] - P[i, 1])
                th0 = abs(math.degrees(math.atan2(o1[0] * o2[1] - o1[1] * o2[0], o1[0] * o2[0] + o1[1] * o2[1])))
                lim = max(40.0, th0 + 10.0)
                if th > lim:
                    dev += 4.0 * (th - lim) ** 2
            for a, A in enumerate(cands[i - 1]):
                c = best[i - 1][a] + seg_cost(A, zc[i - 1][a], B, zc[i][b]) + dev
                if c < cur[b]:
                    cur[b], bk[b] = c, a
        # a sharp turn at the previous point is not wanted: judged against the original neighbours so the search stays simple
        best.append(cur)
        back.append(bk)
    if poly is not None and len(poly) >= 3:
        return _refine(under, poly, P, cands, half, gmax, ratio, keep, curve_grade, best, back, n)
    k = int(np.argmin(best[-1]))
    sel = [0] * n
    sel[-1] = k
    for i in range(n - 1, 0, -1):
        sel[i - 1] = int(back[i][sel[i]])
    new = [tuple(map(float, cands[i][sel[i]])) for i in range(n)]
    old_e = sum(seg_cost(P[i], zc[i][0], P[i + 1], zc[i + 1][0]) for i in range(n - 1))      # (index 0 of each candidate list is the original place)
    new_e = sum(seg_cost(np.array(new[i]), zc[i][sel[i]], np.array(new[i + 1]), zc[i + 1][sel[i + 1]]) for i in range(n - 1))
    return new, old_e, new_e


def _refine(under, poly, P, cands, half, gmax, ratio, keep, curve_grade, best, back, n):
    """judge the candidate places by the real earthwork of the designed road (its own level, ramps, cut and fill) and settle on the best, point by point"""
    import numpy as np
    xs, ys = [q[0] for q in poly], [q[1] for q in poly]
    ext = max(max(xs) - min(xs), max(ys) - min(ys))
    step = max(1.6, ext / 70.0)

    def pen(Q):
        e = 0.0
        for i in range(1, n - 1):
            e += keep * ((Q[i][0] - P[i, 0]) ** 2 + (Q[i][1] - P[i, 1]) ** 2)
            v1, v2 = (Q[i][0] - Q[i - 1][0], Q[i][1] - Q[i - 1][1]), (Q[i + 1][0] - Q[i][0], Q[i + 1][1] - Q[i][1])
            th = abs(math.degrees(math.atan2(v1[0] * v2[1] - v1[1] * v2[0], v1[0] * v2[0] + v1[1] * v2[1])))
            o1, o2 = (P[i, 0] - P[i - 1, 0], P[i, 1] - P[i - 1, 1]), (P[i + 1, 0] - P[i, 0], P[i + 1, 1] - P[i, 1])
            th0 = abs(math.degrees(math.atan2(o1[0] * o2[1] - o1[1] * o2[0], o1[0] * o2[0] + o1[1] * o2[1])))
            lim = max(40.0, th0 + 10.0)
            if th > lim:
                e += 4.0 * (th - lim) ** 2
        return e

    def work(Q):
        c = sp.spline([tuple(q) for q in Q], 2.0, True)
        r = build_design(under, poly, [(c, float(half))], [], ratio, gmax, step=step, walls=False, want_mesh=False, curve_grade=curve_grade)
        return r["cut"] + r["fill"] + pen(Q)
    cur = [tuple(map(float, q)) for q in P]
    j0 = work(cur)
    k = int(np.argmin(best[-1]))
    sel = [0] * n
    sel[-1] = k
    for i in range(n - 1, 0, -1):
        sel[i - 1] = int(back[i][sel[i]])
    dp = [tuple(map(float, cands[i][sel[i]])) for i in range(n)]
    jd = work(dp)
    if jd < j0:
        cur, jc = dp, jd
    else:
        jc = j0
    for _pass in range(2):
        changed = False
        for i in range(1, n - 1):
            bestc, bj = cur[i], jc
            for c in cands[i]:
                q = (float(c[0]), float(c[1]))
                if abs(q[0] - cur[i][0]) + abs(q[1] - cur[i][1]) < 0.05:
                    continue
                Q = list(cur)
                Q[i] = q
                j = work(Q)
                if j < bj - 0.002 * abs(bj):
                    bestc, bj = q, j
            if bestc != cur[i]:
                cur[i], jc, changed = bestc, bj, True
        if not changed:
            break
    return cur, j0, jc


def find_ramps(C, arc, z, min_grade=0.05, min_len=6.0):
    """the stretches of a road where it climbs or falls steadily: [{"pts": [...], "grade": signed fall as a fraction (negative = climbing), "len": m, "z0", "z1"}]"""
    import numpy as np
    n = len(arc)
    out, i = [], 0
    g = np.zeros(n - 1)
    for k in range(n - 1):
        d = arc[k + 1] - arc[k]
        g[k] = (z[k + 1] - z[k]) / d if d > 1e-9 else 0.0
    while i < n - 1:
        if abs(g[i]) >= min_grade:
            j = i
            while j + 1 < n - 1 and abs(g[j + 1]) >= min_grade and (g[j + 1] > 0) == (g[i] > 0):
                j += 1
            L = float(arc[j + 1] - arc[i])
            if L >= min_len:
                out.append({"pts": [tuple(map(float, q)) for q in C[i:j + 2]], "grade": float((z[j + 1] - z[i]) / L), "len": L, "z0": float(z[i]), "z1": float(z[j + 1]),
                            "max": float(np.max(np.abs(g[i:j + 1])))})
            i = j + 1
        else:
            i += 1
    return out


def build_design(under, poly, roads=(), pads=(), ratio=2.0, max_grade=0.125, step=None, margin=12.0, reach=14.0,
                 walls=False, wall_from=0.5, wall_t=0.35, wall_type=0, want_mesh=True, curve_grade=0.10, curve_radius=20.0, apron=2.0, road_polys=()):
    """The ground as designed: roads at their own smooth level, flat pads for the buildings, and cut and fill batters sloped back to the natural ground.
    Where the ground beside a road or pad is higher or lower by more than wall_from and walls is on, a retaining wall holds it instead (solid in a cut,
    70 degree Loffelstein in a fill) and there is no batter there.
    roads: [(centre line points, half width)] (half width may be a list); pads: [(footprint polygon, storeys)].
    Returns {"V", "F", "C" (class of each face: 0 ground, 1 road, 2 pad, 3 cut, 4 fill), "solids", "cut", "fill" (m3), "pads", "polys" (the cut and fill on the plan), "walls"}"""
    import numpy as np
    import shapely.geometry
    from shapely.geometry import LineString, Polygon
    res = {"V": [], "F": [], "C": [], "solids": [], "cut": 0.0, "fill": 0.0, "pads": [], "polys": [], "pad_at": [], "walls": [], "ramps": [], "profiles": []}
    if under is None or not under.has_ground() or len(poly) < 3:
        return res
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    x0, x1, y0, y1 = min(xs) - margin, max(xs) + margin, min(ys) - margin, max(ys) + margin
    if step is None:
        step = max(0.8, max(x1 - x0, y1 - y0) / 150.0)
    nx, ny = int((x1 - x0) / step) + 1, int((y1 - y0) / step) + 1
    gx, gy = x0 + np.arange(nx) * step, y0 + np.arange(ny) * step
    X, Y = np.meshgrid(gx, gy)
    Xr, Yr = X.ravel(), Y.ravel()
    Zn = under.z_many(np.column_stack([Xr, Yr]))
    Z, cls = Zn.copy(), np.zeros(len(Zn), int)
    flat = np.zeros(len(Zn), bool)
    wall_zone = np.zeros(len(Zn), bool)
    wlist = []

    def zn_at(pts):
        return under.z_many(np.asarray(pts, float).reshape(-1, 2))

    def add_walls(pts, d, kind_closed=False):
        """walls along a run of edge stations; d = natural ground minus the level just outside the edge (positive cut, negative fill)"""
        d = np.where(np.isfinite(d), d, 0.0)
        if len(d) >= 3:
            d = np.convolve(np.pad(d, 1, mode="edge"), np.ones(3) / 3.0, mode="valid")
        m = np.abs(d) >= wall_from
        sg = np.where(d > 0, 1, -1)
        out = np.zeros(len(d), bool)
        for i, j, sgn in _runs(m, sg):
            h = float(np.abs(d[i:j + 1]).max())
            ln_ = float(sum(math.hypot(pts[k + 1][0] - pts[k][0], pts[k + 1][1] - pts[k][1]) for k in range(i, j)))
            ty = "solid" if sgn > 0 else "loffelstein"
            if wall_type == 1:
                ty = "solid"
            elif wall_type == 2:
                ty = "loffelstein"
            wlist.append({"pts": [tuple(map(float, q)) for q in pts[i:j + 1]], "h": h, "kind": "cut" if sgn > 0 else "fill", "type": ty, "t": wall_t, "len": ln_})
            out[i:j + 1] = True
        return out

    def batter(dist, level, lim, nowall):
        near = (dist > 0) & (dist <= lim) & np.isfinite(Zn) & ~flat & ~nowall
        if not near.any():
            return
        lv = level[near]
        cut = Zn[near] > lv
        zb = np.where(cut, np.minimum(Zn[near], lv + dist[near] / ratio), np.maximum(Zn[near], lv - dist[near] / ratio))
        idx = np.where(near)[0]
        chg = np.abs(zb - Zn[near]) > 0.02
        take = chg & (np.abs(zb - Zn[idx]) >= np.abs(Z[idx] - Zn[idx]) - 1e-9)
        Z[idx[take]] = zb[take]
        cls[idx[take]] = np.where(cut[take], 3, 4)

    items, roadgeo = [], []
    N_ = len(Zn)
    for rt in roads:
        C, hw = rt[0], rt[1]
        opt = rt[2] if len(rt) > 2 and rt[2] else {}
        C = np.array(C, float)
        if len(C) < 2:
            continue
        arc = np.concatenate(([0.0], np.cumsum(np.hypot(*np.diff(C, axis=0).T))))
        half = np.full(len(C), float(hw)) if np.isscalar(hw) else np.array(hw, float)
        T = np.gradient(C, axis=0)
        Ln = np.hypot(T[:, 0], T[:, 1])
        Ln[Ln < 1e-9] = 1.0
        T = T / Ln[:, None]
        Nn = np.column_stack((-T[:, 1], T[:, 0]))
        zc_ = zn_at(C)
        zt_ = np.nanmean(np.vstack((zc_, zn_at(C + Nn * half[:, None]), zn_at(C - Nn * half[:, None]))), axis=0) if len(C) else zc_
        R_ = _radius(C)
        glim = np.where(0.5 * (R_[:-1] + R_[1:]) < curve_radius, min(curve_grade, max_grade), max_grade)
        pins_ = []
        for px, py, ph in (opt.get("pins") or []):
            pins_.append((int(np.argmin(np.hypot(C[:, 0] - px, C[:, 1] - py))), float(ph)))
        zl = design_profile(arc, zt_, glim, opt.get("mode", "auto"), opt.get("h"), zc_, pins_)
        if zl is None:
            continue
        res["profiles"].append({"arc": arc, "z": zl, "C": C, "pins": pins_})
        for pi_, ph_ in pins_:
            if abs(float(zl[pi_]) - ph_) > 0.15:
                res.setdefault("pin_errors", []).append((float(C[pi_, 0]), float(C[pi_, 1]), ph_, float(zl[pi_])))
        res["ramps"] += find_ramps(C, arc, zl)
        rmax = float(half.max()) + reach
        cand = np.where((Xr >= C[:, 0].min() - rmax) & (Xr <= C[:, 0].max() + rmax) & (Yr >= C[:, 1].min() - rmax) & (Yr <= C[:, 1].max() + rmax))[0]
        rel = np.full(N_, np.inf)
        level = np.full(N_, np.nan)
        inside = np.zeros(N_, bool)
        nowall = np.zeros(N_, bool)
        ln = LineString(C)
        Pc = shapely.points(Xr[cand], Yr[cand])
        dist = shapely.distance(ln, Pc)
        sloc = shapely.line_locate_point(ln, Pc)
        lev = np.interp(sloc, arc, zl)
        hh = np.interp(sloc, arc, half)
        rel[cand], level[cand], inside[cand] = dist - hh, lev, dist <= hh
        roadgeo.append((ln, float(half.max())))
        if walls:
            ws = {}
            for side in (1.0, -1.0):
                E = C + Nn * (side * (half + 0.4))[:, None]
                d = zn_at(E) - zl
                ws[side] = add_walls(C + Nn * (side * half)[:, None], d)
            kk = np.clip(np.searchsorted(arc, sloc), 0, len(arc) - 1)
            cx = Xr[cand] - C[kk, 0]
            cy = Yr[cand] - C[kk, 1]
            sd = np.where(cx * Nn[kk, 0] + cy * Nn[kk, 1] >= 0, 1.0, -1.0)
            nowall[cand] = np.where(sd > 0, ws[1.0][kk], ws[-1.0][kk])
        items.append((rel, level, inside, 1, nowall))
    platforms = []
    for fp, storeys in pads:
        pg = Polygon(fp)
        if not pg.is_valid or pg.area < 1:
            continue
        try:                                                       # a clean terrace around the building: its bounding rectangle and a walkway all round
            plat = pg.minimum_rotated_rectangle.buffer(apron, join_style=2) if apron > 0 else pg
        except Exception:
            plat = pg.buffer(apron, join_style=2)
        if plat.geom_type != "Polygon" or plat.area < 1:
            continue
        inside_ = shapely.contains_xy(plat, Xr, Yr)
        zin = Zn[inside_ & np.isfinite(Zn)]
        if len(zin) < 3:
            zin = zn_at(list(fp) + [pg.centroid.coords[0]])
            zin = zin[np.isfinite(zin)]
        if not len(zin):
            continue
        lv = float(np.mean(zin))
        grown = plat
        platforms.append(plat)
        res["pads"].append(lv)
        res["pad_at"].append((pg.centroid.x, pg.centroid.y, lv))
        res["solids"].append((list(fp), lv, lv + 3.0 * max(1, int(storeys or 1))))
        rmax = reach + 1.0
        bx = grown.bounds
        cand = np.where((Xr >= bx[0] - rmax) & (Xr <= bx[2] + rmax) & (Yr >= bx[1] - rmax) & (Yr <= bx[3] + rmax))[0]
        rel = np.full(N_, np.inf)
        inside = np.zeros(N_, bool)
        nowall = np.zeros(N_, bool)
        Pc = shapely.points(Xr[cand], Yr[cand])
        ins = shapely.contains(grown, Pc)
        dd = np.where(ins, 0.0, shapely.distance(grown, Pc))
        rel[cand] = np.where(ins, -1.0, dd)
        inside[cand] = ins
        if walls and grown.geom_type == "Polygon":
            ring = LineString(grown.exterior.coords)
            co = list(grown.exterior.coords)
            R, sarc, acc = [], [], 0.0
            for q0, q1 in zip(co[:-1], co[1:]):                       # a station at every corner and at least every 1.5 m
                sl_ = math.hypot(q1[0] - q0[0], q1[1] - q0[1])
                nseg = max(1, int(math.ceil(sl_ / 1.5)))
                for k_ in range(nseg):
                    R.append((q0[0] + (q1[0] - q0[0]) * k_ / nseg, q0[1] + (q1[1] - q0[1]) * k_ / nseg))
                    sarc.append(acc + sl_ * k_ / nseg)
                acc += sl_
            R, sarc = np.array(R), np.array(sarc)
            n = len(R)
            Tg = np.roll(R, -1, axis=0) - np.roll(R, 1, axis=0)
            Tl = np.hypot(Tg[:, 0], Tg[:, 1])
            Tl[Tl < 1e-9] = 1.0
            Nr = np.column_stack((-Tg[:, 1], Tg[:, 0])) / Tl[:, None]
            outp = R + Nr * 0.5
            isin = shapely.contains(grown, shapely.points(outp[:, 0], outp[:, 1]))
            Nr = np.where(isin[:, None], -Nr, Nr)
            d = zn_at(R + Nr * 0.5) - lv
            wz = add_walls(np.vstack((R, R[:1])), np.append(d, d[0]))[:-1]
            loc = shapely.line_locate_point(ring, Pc)
            kk = np.clip(np.searchsorted(sarc, loc), 0, n - 1)
            kk = np.where((kk > 0) & (np.abs(sarc[np.maximum(kk - 1, 0)] - loc) < np.abs(sarc[kk] - loc)), kk - 1, kk)
            nowall[cand] = wz[kk]
        items.append((rel, np.full(N_, lv), inside, 2, nowall))
    for rel, level, inside, kind, _nw in items:
        ok = inside & np.isfinite(Zn)
        Z[ok], cls[ok], flat[ok] = level[ok], kind, True
    for rel, level, inside, kind, nw in items:
        d = np.where(rel > 0, rel, 0.0)
        wall_zone |= nw
        batter(d, level, reach, nw)
    Zg, cg = Z.reshape(ny, nx), cls.reshape(ny, nx)
    okg = np.isfinite(Zg)
    res["walls"] = wlist
    dz = (Zg - Zn.reshape(ny, nx))
    dzf = dz[np.isfinite(dz)]
    res["fill"] = float(dzf[dzf > 0].sum() * step * step)
    res["cut"] = float(-dzf[dzf < 0].sum() * step * step)
    # the same earthwork as smooth shapes for the plan: batters beside the roads and pads, and the cut and fill inside each terrace (where the wall holds it)
    try:
        from shapely.ops import unary_union
        d_all = (Z - Zn)
        h = step / 2.0
        if road_polys:
            rp = unary_union([Polygon(q).buffer(0) for q in road_polys if len(q) >= 3])
        elif roadgeo:
            rp = unary_union([ln.buffer(hw_, cap_style=2) for ln, hw_ in roadgeo])
        else:
            rp = None
        PP = unary_union(platforms) if platforms else None
        flat_u = unary_union([g_ for g_ in (rp, PP) if g_ is not None]) if (rp is not None or PP is not None) else None
        parts = {}
        for kind, mask in (("cut", (d_all < -0.03)), ("fill", (d_all > 0.03))):
            mk = mask & np.isfinite(Zn)
            shp = None
            ib = np.where(mk & np.isin(cls, (3, 4)))[0]
            if len(ib):
                ub = shapely.union_all(shapely.box(Xr[ib] - h, Yr[ib] - h, Xr[ib] + h, Yr[ib] + h))
                if flat_u is not None:                              # reach right up to the road edge and the wall so there is no gap
                    ub = unary_union([ub, flat_u.intersection(ub.buffer(step * 1.3))])
                ub = _smooth_outline(ub, step)
                if flat_u is not None:
                    ub = ub.difference(flat_u)
                shp = ub
            ip = np.where(mk & (cls == 2))[0]
            if len(ip) and PP is not None:
                up = _smooth_outline(shapely.union_all(shapely.box(Xr[ip] - h, Yr[ip] - h, Xr[ip] + h, Yr[ip] + h)), step).buffer(step * 0.6).intersection(PP)
                parts[kind + "_in"] = up
            if shp is not None:
                parts[kind] = shp
        if "cut_in" in parts and "fill_in" in parts:
            parts["fill_in"] = parts["fill_in"].difference(parts["cut_in"])
        for kind in ("cut", "fill"):
            gs = [parts[k] for k in (kind, kind + "_in") if k in parts]
            if not gs:
                continue
            u_ = unary_union(gs)
            for g in (list(u_.geoms) if hasattr(u_, "geoms") else [u_]):
                if g.geom_type == "Polygon" and g.area >= 1.5:
                    res["polys"].append({"poly": _chaikin([tuple(map(float, c)) for c in list(g.exterior.coords)[:-1]], 1), "kind": kind, "h": float(np.abs(d_all[np.isfinite(d_all) & (cls > 1)]).max()) if (cls > 1).any() else 0.0})
    except Exception:
        pass
    if not want_mesh:
        return res
    try:
        big = Polygon(poly).buffer(margin)
        ring = list(big.exterior.coords) if big.geom_type == "Polygon" else list(poly)
    except Exception:
        ring = list(poly)
    vid, V, F, C_ = {}, [], [], []

    def vx(i, j):
        k = (i, j)
        if k not in vid:
            vid[k] = len(V)
            V.append((float(gx[i]), float(gy[j]), float(Zg[j, i])))
        return vid[k]
    for j in range(ny - 1):
        for i in range(nx - 1):
            if not (okg[j, i] and okg[j, i + 1] and okg[j + 1, i] and okg[j + 1, i + 1]):
                continue
            if not sp.pip(((gx[i] + gx[i + 1]) / 2, (gy[j] + gy[j + 1]) / 2), ring):
                continue
            cs = [cg[j, i], cg[j, i + 1], cg[j + 1, i + 1], cg[j + 1, i]]
            k = 1 if cs.count(1) >= 3 else 2 if cs.count(2) >= 3 else 3 if 3 in cs else 4 if 4 in cs else 0
            a_, b_, c_, d_ = vx(i, j), vx(i + 1, j), vx(i + 1, j + 1), vx(i, j + 1)
            F += [(a_, b_, c_), (a_, c_, d_)]
            C_ += [k, k]
    res.update(V=V, F=F, C=C_)
    return res


def build_mesh(under, poly, step=None, margin=12.0):
    """(vertices [(x, y, z)], faces [(a, b, c)]) of the natural ground over the stand and a margin around it, in world metres.
    Cells without a known height are left out, so the mesh never invents ground beyond the survey."""
    r = build_design(under, poly, step=step, margin=margin)
    return r["V"], r["F"]


def write_obj(path, V, F, C=None, solids=()):
    with open(path, "w", encoding="utf-8") as f:
        f.write("# terrain from the survey heights (metres, x east, y north, z up)\n")
        for x, y, z in V:
            f.write("v %.3f %.3f %.3f\n" % (x, y, z))
        if C is None:
            f.write("o terrain\n")
            for a, b, c in F:
                f.write("f %d %d %d\n" % (a + 1, b + 1, c + 1))
        else:
            for k in sorted(set(C)):
                f.write("o %s\n" % CLASS_NAMES[k])
                for (a, b, c), kk in zip(F, C):
                    if kk == k:
                        f.write("f %d %d %d\n" % (a + 1, b + 1, c + 1))
        n = len(V)
        for poly, z0, z1 in solids:
            f.write("o BUILDING\n")
            m = len(poly)
            for z in (z0, z1):
                for x, y in poly:
                    f.write("v %.3f %.3f %.3f\n" % (x, y, z))
            for i in range(m):
                j = (i + 1) % m
                f.write("f %d %d %d %d\n" % (n + i + 1, n + j + 1, n + m + j + 1, n + m + i + 1))
            f.write("f " + " ".join(str(n + m + i + 1) for i in range(m)) + "\n")
            n += 2 * m


def add_to_dxf(msp, V, F, layer="TERRAIN_MESH", C=None, solids=()):
    for t, (a, b, c) in enumerate(F):
        lay = CLASS_NAMES[C[t]] if C is not None else layer
        msp.add_3dface([V[a], V[b], V[c], V[c]], dxfattribs={"layer": lay})
    for poly, z0, z1 in solids:
        m = len(poly)
        for i in range(m):
            p, q = poly[i], poly[(i + 1) % m]
            msp.add_3dface([(p[0], p[1], z0), (q[0], q[1], z0), (q[0], q[1], z1), (p[0], p[1], z1)], dxfattribs={"layer": "BUILDING_3D"})
        if m in (3, 4):
            msp.add_3dface([(x, y, z1) for x, y in poly] + [(poly[-1][0], poly[-1][1], z1)] * (4 - m), dxfattribs={"layer": "BUILDING_3D"})
        else:
            cx, cy = sum(p[0] for p in poly) / m, sum(p[1] for p in poly) / m
            for i in range(m):
                p, q = poly[i], poly[(i + 1) % m]
                msp.add_3dface([(p[0], p[1], z1), (q[0], q[1], z1), (cx, cy, z1), (cx, cy, z1)], dxfattribs={"layer": "BUILDING_3D"})


class TerrainDialog(QDialog):
    """A turnable view of the terrain: drag to turn, wheel to zoom, shaded by slope and coloured by height."""

    def __init__(self, parent, V, F, lines=(), title="3D terrain", C=None, solids=(), note=""):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(900, 640)
        self.V, self.F, self.lines = V, F, list(lines)
        self.C, self.solids, self.note = (C if C is not None else [0] * len(F)), list(solids), note
        self.yaw, self.pitch, self.zoom, self.zx = -0.6, 0.9, 1.0, 2.0
        self._drag = None
        lay = QVBoxLayout(self)
        self.view = QWidget()
        self.view.setMinimumSize(600, 420)
        self.view.paintEvent = self._paint
        self.view.mousePressEvent = lambda e: setattr(self, "_drag", e.position())
        self.view.mouseMoveEvent = self._move
        self.view.wheelEvent = self._wheel
        lay.addWidget(self.view, 1)
        row = QHBoxLayout()
        self.info = QLabel("")
        row.addWidget(self.info, 1)
        b = QPushButton("Exaggerate height x2")
        b.clicked.connect(self._exag)
        row.addWidget(b)
        c = QPushButton("Close")
        c.clicked.connect(self.accept)
        row.addWidget(c)
        lay.addLayout(row)
        if V:
            zs = [v[2] for v in V]
            self.zmin, self.zmax = min(zs), max(zs)
            self.cx = sum(v[0] for v in V) / len(V)
            self.cy = sum(v[1] for v in V) / len(V)
            self.span = max(max(v[0] for v in V) - min(v[0] for v in V), max(v[1] for v in V) - min(v[1] for v in V), 1.0)
            self.info.setText("Ground %.1f m to %.1f m. %s Drag to turn, wheel to zoom." % (self.zmin, self.zmax, note))

    def _exag(self):
        self.zx = {2.0: 4.0, 4.0: 1.0}.get(self.zx, 2.0)
        self.view.update()

    def _move(self, e):
        if self._drag is not None:
            d = e.position() - self._drag
            self._drag = e.position()
            self.yaw += d.x() * 0.01
            self.pitch = min(1.55, max(0.1, self.pitch + d.y() * 0.01))
            self.view.update()

    def _wheel(self, e):
        self.zoom = min(8.0, max(0.2, self.zoom * (1.15 if e.angleDelta().y() > 0 else 1 / 1.15)))
        self.view.update()

    def _proj(self, p):
        x, y, z = p[0] - self.cx, p[1] - self.cy, (p[2] - self.zmin) * self.zx
        cy_, sy_, cp, sp_ = math.cos(self.yaw), math.sin(self.yaw), math.cos(self.pitch), math.sin(self.pitch)
        x1, y1 = x * cy_ - y * sy_, x * sy_ + y * cy_
        sc = min(self.view.width(), self.view.height()) / (self.span * 1.25) * self.zoom
        return (self.view.width() / 2 + x1 * sc, self.view.height() / 2 - (z * cp + y1 * sp_) * sc, y1 * cp - z * sp_)

    def _paint(self, _e):
        q = QPainter(self.view)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.fillRect(self.view.rect(), QColor(245, 245, 242))
        if not self.V:
            q.drawText(20, 30, "This drawing has no heights to build a ground from.")
            q.end()
            return
        P = [self._proj(v) for v in self.V]
        tris = sorted(self.F, key=lambda f: -(P[f[0]][2] + P[f[1]][2] + P[f[2]][2]))
        rng = max(self.zmax - self.zmin, 0.01)
        palette = {1: (88, 88, 92), 2: (205, 190, 150), 3: (226, 130, 30), 4: (40, 120, 205)}
        cmap = dict(zip(map(tuple, self.F), self.C))
        for a, b, c in tris:
            za = (self.V[a][2] + self.V[b][2] + self.V[c][2]) / 3
            t = (za - self.zmin) / rng
            (ax, ay, _), (bx, by, _), (cx, cy, _) = P[a], P[b], P[c]
            nz = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
            sh = 0.8 + 0.2 * min(1.0, abs(nz) / 400.0)
            k = cmap.get((a, b, c), 0)
            if k in palette:
                col = QColor(*[min(255, int(v * sh)) for v in palette[k]])
            else:
                col = QColor.fromRgbF(min(1, (0.55 + 0.4 * t) * sh), min(1, (0.75 - 0.15 * t) * sh), min(1, (0.45 + 0.05 * t) * sh))
            q.setPen(QPen(col, 0.6))
            q.setBrush(col)
            q.drawPolygon(QPolygonF([QPointF(ax, ay), QPointF(bx, by), QPointF(cx, cy)]))
        quads = []
        for poly, z0, z1 in self.solids:
            m = len(poly)
            for i in range(m):
                pq = poly[i], poly[(i + 1) % m]
                pts = [self._proj((pq[0][0], pq[0][1], z0)), self._proj((pq[1][0], pq[1][1], z0)), self._proj((pq[1][0], pq[1][1], z1)), self._proj((pq[0][0], pq[0][1], z1))]
                quads.append((sum(p[2] for p in pts) / 4.0, pts, (235, 235, 230)))
            quads.append((min(min(p[2] for p in qd[1]) for qd in quads[-m:]) - 0.01, [self._proj((x, y, z1)) for x, y in poly], (200, 60, 50)))
        for _d, pts, colr in sorted(quads, key=lambda t_: -t_[0]):
            q.setPen(QPen(QColor(90, 90, 90), 0.8))
            q.setBrush(QColor(*colr))
            q.drawPolygon(QPolygonF([QPointF(p[0], p[1]) for p in pts]))
        for pts, colr, w in self.lines:
            q.setPen(QPen(QColor(*colr), w))
            pp = [self._proj(p) for p in pts]
            for u, v in zip(pp, pp[1:]):
                q.drawLine(QPointF(u[0], u[1]), QPointF(v[0], v[1]))
        q.end()
