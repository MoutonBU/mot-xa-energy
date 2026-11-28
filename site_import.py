"""Importing a surveyed site (DXF / DWG / PDF) and building footprints (IFC model, PDF, DXF / DWG) for the Building lines tool.

An Underlay is a drawing laid under the plan. Its own points are kept in 'raw' metres; the plan sees them as
world = raw * k + (ox, oy). For a PDF, raw is in metres on the paper and k is the drawing scale (1:500 -> 500), so setting or
calibrating the scale only changes k."""
import math
import os

from PySide6.QtCore import QPointF
from PySide6.QtGui import QImage, QPainterPath

PT_M = 0.0254 / 72.0            # one PDF point in metres on the paper


def poly_area(p):
    n = len(p)
    return 0.5 * sum(p[i][0] * p[(i + 1) % n][1] - p[(i + 1) % n][0] * p[i][1] for i in range(n)) if n >= 3 else 0.0


def clean(poly, tol=1e-6):
    out = []
    for q in poly:
        if not out or math.hypot(q[0] - out[-1][0], q[1] - out[-1][1]) > tol:
            out.append((float(q[0]), float(q[1])))
    if len(out) > 1 and math.hypot(out[0][0] - out[-1][0], out[0][1] - out[-1][1]) <= tol:
        out.pop()
    return out


def point_in_poly(pt, poly):
    x, y = pt
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi, xj, yj = poly[i][0], poly[i][1], poly[j][0], poly[j][1]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi:
            inside = not inside
        j = i
    return inside


class Underlay:
    def __init__(self, kind, path, role="site"):
        self.kind, self.file, self.role = kind, path, role
        self.k, self.ox, self.oy = 1.0, 0.0, 0.0
        self.rot = 0.0               # radians, anticlockwise
        self.opacity = 0.75 if role == "site" else 0.6
        self.polys = []              # raw polylines (DXF)
        self.cands = []              # raw closed shapes that could be a stand or a building
        self.image = None            # PDF page as a picture
        self.raw_w = self.raw_h = 0.0
        self.unit = "m"              # DXF units chosen at load
        self.scale_n = 500           # PDF scale chosen at load
        self.page = 0
        self._qpath = None
        self._snap = None
        self.poly_layer = []         # the drawing layer of each polyline (DXF)
        self.poly_z = []             # the height of each polyline: its own elevation or the number written beside it (None = unknown)
        self.texts = []              # numbers written in the drawing: (x, y, value) in raw metres (heights)
        self.spots = []              # spot heights: (x, y, z) in raw metres
        self.off = set()             # layers switched off (not drawn, not snapped to)
        self.snap_lines = True       # snap to the drawing's lines
        self.snap_contours = False   # ... and to the contour lines (off: they pull the points about)
        self.show_heights = False    # draw the height numbers
        self._gmodel = None
        self.ground_lines = []       # contour lines read from a vector PDF: ([points in raw metres], height)

    # ---- layers
    def is_contour(self, i):
        z = self.poly_z[i] if i < len(self.poly_z) else None
        return z is not None

    def layer_table(self):
        """[(layer, polylines, contours)] busiest first"""
        t = {}
        for i, ly in enumerate(self.poly_layer):
            a = t.setdefault(ly, [0, 0])
            a[0] += 1
            a[1] += 1 if self.is_contour(i) else 0
        return sorted(((k, v[0], v[1]) for k, v in t.items()), key=lambda r: -r[1])

    def has_contours(self):
        return any(z is not None for z in self.poly_z) or bool(self.ground_lines)

    def shown(self, i):
        return not self.poly_layer or self.poly_layer[i] not in self.off

    def set_layers_off(self, names):
        self.off = set(names)
        self._qpath = None
        self._snap = None

    def set_contours_shown(self, on):
        """show or hide every contour line at once (by the layers that carry them)"""
        names = {self.poly_layer[i] for i in range(len(self.poly_layer)) if self.is_contour(i)}
        self.off = (self.off - names) if on else (self.off | names)
        self._qpath = None
        self._snap = None

    def contours_shown(self):
        names = {self.poly_layer[i] for i in range(len(self.poly_layer)) if self.is_contour(i)}
        return not names or not names <= self.off

    # ---- the ground (heights from the contours, their numbers and the spot heights)
    def ground_samples(self):
        out = [(x, y, z) for x, y, z in self.spots]
        for pl, z in self.ground_lines:
            last = None
            for q in pl:
                if last is None or math.hypot(q[0] - last[0], q[1] - last[1]) * self.k >= 2.5:       # (raw paper metres: a point every 2.5 m on the ground)
                    out.append((q[0], q[1], z))
                    last = q
        for i, pl in enumerate(self.polys):
            z = self.poly_z[i] if i < len(self.poly_z) else None
            if z is None:
                continue
            last = None
            for q in pl:
                if last is None or math.hypot(q[0] - last[0], q[1] - last[1]) >= 2.5:
                    out.append((q[0], q[1], z))
                    last = q
        return out

    def ground(self):
        """a height model of the ground, or None when the drawing has no heights"""
        if self._gmodel is None:
            self._gmodel = False
            try:
                import numpy as np
                from matplotlib import tri as _mt                       # (part of matplotlib, which pyplot already brings into the installer)
                LinearTriInterpolator, Triangulation = _mt.LinearTriInterpolator, _mt.Triangulation
                g = self.ground_samples()
                zs = {round(q[2], 3) for q in g}
                if len(g) >= 6 and len(zs) >= 2:
                    a = np.array(g, float)
                    _, ix = np.unique(np.round(a[:, :2], 3), axis=0, return_index=True)       # one height per place
                    a = a[np.sort(ix)]
                    tri = Triangulation(a[:, 0], a[:, 1])
                    li = LinearTriInterpolator(tri, a[:, 2])
                    self._gmodel = (lambda x, y, _li=li: _li(np.asarray(x, float), np.asarray(y, float)).filled(np.nan), None, a[:, :2])
            except Exception:
                self._gmodel = False
        return self._gmodel or None

    def contour_samples(self, spacing=1.5):
        """points along the contour lines, in world metres: an array of (x, y, height), one every `spacing` metres"""
        import numpy as np
        key = (round(self.ox, 2), round(self.oy, 2), round(self.rot, 4), round(self.k, 5), len(self.polys), len(self.ground_lines), spacing)
        if getattr(self, "_cs_key", None) == key:
            return self._cs_val
        out = []
        lines = [(pl, z) for pl, z in self.ground_lines]
        lines += [(pl, self.poly_z[i]) for i, pl in enumerate(self.polys) if i < len(self.poly_z) and self.poly_z[i] is not None]
        for pl, z in lines:
            for a, b in zip(pl, pl[1:]):
                L = math.hypot(b[0] - a[0], b[1] - a[1]) * self.k
                n = max(1, int(L / spacing))
                for t in range(n):
                    f = t / float(n)
                    out.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, z))
        if not out:
            res = np.zeros((0, 3))
        else:
            a = np.array(out, float)
            c, sn = math.cos(self.rot), math.sin(self.rot)
            x, y = a[:, 0] * self.k, a[:, 1] * self.k
            res = np.column_stack((x * c - y * sn + self.ox, x * sn + y * c + self.oy, a[:, 2]))
        self._cs_key, self._cs_val = key, res
        return res

    def contour_heights(self):
        """the heights of the contour lines in the drawing, lowest first"""
        zs = {round(float(z), 3) for _p, z in self.ground_lines}
        zs |= {round(float(z), 3) for z in self.poly_z if z is not None}
        return sorted(zs)

    def has_ground(self):
        return self.ground() is not None

    def z_at(self, w):
        """the ground height at a world point (None where the drawing has no heights close by)"""
        g = self.ground()
        if g is None:
            return None
        r = self.to_raw(w)
        try:
            z = float(g[0](r[0], r[1]))
        except Exception:
            return None
        if z != z:
            return None
        return z

    def z_many(self, pts):
        """heights (numpy array, nan where unknown) at many world points at once"""
        import numpy as np
        g = self.ground()
        a = np.array(pts, float).reshape(-1, 2)
        if g is None or not len(a):
            return np.full(len(a), np.nan)
        c, sn = math.cos(self.rot), math.sin(self.rot)
        x, y = a[:, 0] - self.ox, a[:, 1] - self.oy
        rx, ry = (x * c + y * sn) / self.k, (-x * sn + y * c) / self.k
        return np.asarray(g[0](rx, ry), float)

    def grade_between(self, a, b):
        """the fall between two world points as a fraction (rise over run); None when the heights are not known there"""
        za, zb = self.z_at(a), self.z_at(b)
        d = math.hypot(b[0] - a[0], b[1] - a[1])
        if za is None or zb is None or d < 0.05:
            return None
        return (zb - za) / d

    # ---- geometry
    def to_world(self, p):
        c, sn = math.cos(self.rot), math.sin(self.rot)
        x, y = p[0] * self.k, p[1] * self.k
        return (x * c - y * sn + self.ox, x * sn + y * c + self.oy)

    def to_raw(self, p):
        c, sn = math.cos(self.rot), math.sin(self.rot)
        x, y = p[0] - self.ox, p[1] - self.oy
        return ((x * c + y * sn) / self.k, (-x * sn + y * c) / self.k)

    def qt(self):
        """QTransform from raw drawing coordinates to world metres."""
        from PySide6.QtGui import QTransform
        c, sn = self.k * math.cos(self.rot), self.k * math.sin(self.rot)
        return QTransform(c, sn, -sn, c, self.ox, self.oy)

    def rotate_about(self, a, cx, cy):
        """Turn the whole drawing by a radians about the world point (cx, cy)."""
        c, sn = math.cos(a), math.sin(a)
        x, y = self.ox - cx, self.oy - cy
        self.ox, self.oy = cx + x * c - y * sn, cy + x * sn + y * c
        self.rot += a
        self._snap = None

    def raw_bounds(self):
        if self.image is not None:
            return 0.0, 0.0, self.raw_w, self.raw_h
        xs = [p[0] for pl in self.polys for p in pl]
        ys = [p[1] for pl in self.polys for p in pl]
        if not xs:
            return 0.0, 0.0, 1.0, 1.0
        return min(xs), min(ys), max(xs), max(ys)

    def world_bounds(self):
        x0, y0, x1, y1 = self.raw_bounds()
        ps = [self.to_world(q) for q in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
        return min(p[0] for p in ps), min(p[1] for p in ps), max(p[0] for p in ps), max(p[1] for p in ps)

    def centre_world(self):
        a = self.world_bounds()
        return (a[0] + a[2]) / 2, (a[1] + a[3]) / 2

    def move_centre_to(self, cx, cy):
        c = self.centre_world()
        self.ox += cx - c[0]
        self.oy += cy - c[1]

    def set_k(self, newk):
        """Change the scale about the middle of the drawing."""
        c = self.centre_world()
        self.k = newk
        self.move_centre_to(*c)

    def calibrate(self, p1, p2, real):
        d = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
        if d <= 1e-9 or real <= 0:
            return
        f = real / d
        self.k *= f
        self.ox = p1[0] - (p1[0] - self.ox) * f
        self.oy = p1[1] - (p1[1] - self.oy) * f

    def path(self):
        if self._qpath is None:
            qp = QPainterPath()
            for i_, pl in enumerate(self.polys):
                if len(pl) < 2 or not self.shown(i_):
                    continue
                qp.moveTo(pl[0][0], pl[0][1])
                for q in pl[1:]:
                    qp.lineTo(q[0], q[1])
            self._qpath = qp
        return self._qpath

    def snap_points(self):
        """World points to snap to: corners of the shapes (PDF) or every vertex (DXF)."""
        try:
            import numpy as np
        except Exception:
            return None
        if self._snap is None:
            if self.polys:
                if not self.snap_lines:
                    src = []
                else:
                    src = [p for i_, pl in enumerate(self.polys) if self.shown(i_) and (self.snap_contours or not self.is_contour(i_)) for p in pl]
            else:
                src = [p for c in self.cands for p in c]
            self._snap = np.array(src, float) if src else np.zeros((0, 2))
        if not len(self._snap):
            return self._snap
        c, sn = math.cos(self.rot), math.sin(self.rot)
        a = self._snap * self.k
        return np.column_stack((a[:, 0] * c - a[:, 1] * sn + self.ox, a[:, 0] * sn + a[:, 1] * c + self.oy))

    def candidates(self, min_area=4.0):
        out = []
        for c in self.cands:
            w = [self.to_world(p) for p in c]
            a = abs(poly_area(w))
            if a >= min_area:
                out.append((a, w))
        out.sort(key=lambda t: -t[0])
        return out

    # ---- saving
    def state(self):
        return {"kind": self.kind, "path": self.file, "k": self.k, "ox": self.ox, "oy": self.oy, "rot": self.rot, "opacity": self.opacity,
                "unit": self.unit, "scale_n": self.scale_n, "page": self.page,
                "off": sorted(self.off), "snap_lines": self.snap_lines, "snap_contours": self.snap_contours, "show_heights": self.show_heights}

    def restore_view(self, st):
        """the layer switches that were saved with the plan"""
        self.off = set(st.get("off") or [])
        self.snap_lines = bool(st.get("snap_lines", True))
        self.snap_contours = bool(st.get("snap_contours", False))
        self.show_heights = bool(st.get("show_heights", False))
        self._qpath = None
        self._snap = None


# ---------------------------------------------------------------- DXF / DWG
def dwg_to_dxf(path):
    import detail_to_dwg as dd
    out = dd.oda_convert(path, "DXF")
    if not out:
        raise RuntimeError("A DWG file can only be read with the free ODA File Converter, and it was not found. "
                           "Install it from opendesign.com, or save the survey as DXF from your CAD program and load that.")
    return str(out)


def dxf_guess_unit(path):
    """'m', 'mm' or 'cm' from the file's own unit setting or the size of the drawing."""
    try:
        doc = _read_dxf(path)
        u = doc.header.get("$INSUNITS", 0)
        if u == 6:
            return "m"
        if u == 4:
            return "mm"
        if u == 5:
            return "cm"
        from ezdxf import bbox
        ex = bbox.extents(doc.modelspace())
        size = max(ex.size.x, ex.size.y)
        return "mm" if size > 3000 else "m"
    except Exception:
        return "m"


def _read_dxf(path):
    import ezdxf
    if path.lower().endswith(".dwg"):
        path = dwg_to_dxf(path)
    try:
        return ezdxf.readfile(path)
    except Exception:
        doc, _ = ezdxf.recover.readfile(path)
        return doc


def _height_number(txt):
    """a height written in the drawing ('12.5', '+12,50', '112.50 m'), or None for any other text"""
    import re
    m = re.fullmatch(r"\s*[+-]?\d{1,4}(?:[.,]\d{1,3})?\s*(?:m|M)?\s*", txt or "")
    if not m:
        return None
    v = float(re.sub(r"[^0-9.,+-]", "", txt).replace(",", "."))
    return v if -100.0 <= v <= 4000.0 else None


def _keep_contour_layers(players, pz, texts, spots):
    """lines with an elevation are contours only on a layer that is mostly such lines (walls, banks and kerbs may carry a height too: they are not the ground)"""
    st = {}
    for ly, z in zip(players, pz):
        a = st.setdefault(ly, [0, 0, set()])
        a[0] += 1
        if z is not None:
            a[1] += 1
            a[2].add(round(z, 3))
    ok = {ly for ly, (n, nz, zs) in st.items() if nz and ((nz >= 0.6 * n and len(zs) >= 3 and nz >= 20) or any(w in ly.upper() for w in ("CONT", "KONTUUR", "ELEV")))}
    for i, ly in enumerate(players):
        if ly not in ok:
            pz[i] = None
    zs_ = [z for z in pz if z is not None]
    if zs_:
        texts[:] = [t for t in texts if min(zs_) - 3.0 <= t[2] <= max(zs_) + 3.0]      # keep the numbers that read like heights here (for showing them)


def _label_contours(polys, players, pz, texts, spots, reach=4.0):
    """a contour drawn flat gets the height written beside it: each number goes to the nearest flat line within `reach` metres.
    A number that is not beside any line is a spot height at that place."""
    import numpy as np
    pts, own = [], []
    for i, pl in enumerate(polys):
        if pz[i] is not None or len(pl) < 2:
            continue
        for a, b in zip(pl, pl[1:]):
            n = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) / 1.5))
            for k in range(n + 1):
                t = k / float(n)
                pts.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
                own.append(i)
        if len(pts) > 600000:
            break
    got = {}
    gotxy = {}
    loose = []
    if pts and texts:
        P_ = np.array(pts, float)
        own_ = np.array(own)

        class _Tree:
            def query(self, q):
                d = np.hypot(P_[:, 0] - q[0], P_[:, 1] - q[1])
                k = int(d.argmin())
                return float(d[k]), k

            def query_ball_point(self, q, r):
                d = np.hypot(P_[:, 0] - q[0], P_[:, 1] - q[1])
                return [int(j) for j in np.nonzero(d <= r)[0]]
        tree = _Tree()
        votes = {}
        near = []
        for x, y, v in texts:
            d, k = tree.query((x, y))
            if d <= reach:
                votes[players[own[k]]] = votes.get(players[own[k]], 0) + 1
                near.append((x, y, v, d))
            else:
                loose.append((x, y, v))
        for x, y, v, d in near:                                  # where two lines are equally close, the layer that has the most numbers wins
            cand = {own[j] for j in tree.query_ball_point((x, y), d + 0.3)}
            i = max(cand, key=lambda c: (votes.get(players[c], 0), -c))
            got.setdefault(i, []).append(v)
            gotxy.setdefault(i, []).append((x, y, v))
    else:
        loose = list(texts)
    per_layer = {}
    for i, vs in got.items():
        per_layer[players[i]] = per_layer.get(players[i], 0) + len(vs)
    name_ok = lambda n: any(w in n.upper() for w in ("CONT", "ELEV", "HEIGHT", "HOOGTE", "KONTUUR", "LEVEL", "SPOT"))
    good = {n for n, c in per_layer.items() if c >= 3 or name_ok(n)}      # a layer that carries numbers beside its lines is a contour layer
    for i, vs in got.items():
        if players[i] in good:
            vs.sort()
            pz[i] = vs[len(vs) // 2]
    zs = [z for z in pz if z is not None]
    lo, hi = (min(zs) - 5.0, max(zs) + 5.0) if zs else (-1e9, 1e9)
    keep = [t for i, ts_ in gotxy.items() if players[i] in good for t in ts_]
    for x, y, v in loose:
        if lo <= v <= hi and (zs or name_ok("SPOT")):
            spots.append((x, y, v))
            keep.append((x, y, v))
    texts[:] = keep                                              # only the numbers that are heights are kept (dimensions and the like are dropped)


def load_dxf(path, unit="m", underlay=None):
    from ezdxf import path as dpath
    doc = _read_dxf(path)
    f = {"m": 1.0, "mm": 0.001, "cm": 0.01}.get(unit, 1.0)
    tol = 0.03 / f
    polys, cands, players, pz, texts, spots = [], [], [], [], [], []
    cur = {"layer": "0"}

    def add(pts, closed, zs=None):
        pts = [(p[0] * f, p[1] * f) for p in pts]
        if len(pts) < 2:
            return
        polys.append(pts)
        players.append(cur["layer"])
        z = None
        if zs:
            lo, hi = min(zs), max(zs)
            if abs(hi - lo) < 1e-6 and abs(hi) > 1e-6:
                z = hi * f                                      # a contour drawn at its height
        pz.append(z)
        c = clean(pts)
        if len(c) >= 3 and (closed or math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-4):
            cands.append(c)

    def walk(ents, depth=0):
        for e in ents:
            t = e.dxftype()
            try:
                cur["layer"] = str(e.dxf.layer) if e.dxf.hasattr("layer") else "0"
                if t == "INSERT":
                    if depth < 4:
                        walk(e.virtual_entities(), depth + 1)
                    continue
                if t in ("TEXT", "MTEXT"):
                    txt = (e.dxf.text if t == "TEXT" else e.plain_text()).strip()
                    v = _height_number(txt)
                    if v is not None:
                        ins = e.dxf.insert
                        texts.append((ins.x * f, ins.y * f, v))
                    continue
                if t == "POINT":
                    lc = e.dxf.location
                    if abs(lc.z) > 1e-6:
                        spots.append((lc.x * f, lc.y * f, lc.z * f))
                    continue
                if t not in ("LINE", "LWPOLYLINE", "POLYLINE", "ARC", "CIRCLE", "ELLIPSE", "SPLINE"):
                    continue
                if t == "POLYLINE" and not e.is_2d_polyline and not e.is_3d_polyline:
                    continue
                p = dpath.make_path(e)
                closed = bool(getattr(e, "closed", False) or getattr(e, "is_closed", False) or t == "CIRCLE")
                subs = p.sub_paths() if p.has_sub_paths else [p]
                for sp in subs:
                    vs = list(sp.flattening(tol))
                    add([(v.x, v.y) for v in vs], closed, [v.z for v in vs])
            except Exception:
                continue
    walk(doc.modelspace())
    if not polys:
        raise RuntimeError("No lines were found in this drawing.")
    mnx = min(p[0] for pl in polys for p in pl)
    mny = min(p[1] for pl in polys for p in pl)
    polys = [[(x - mnx, y - mny) for x, y in pl] for pl in polys]
    cands = [[(x - mnx, y - mny) for x, y in c] for c in cands]
    texts = [(x - mnx, y - mny, v) for x, y, v in texts]
    spots = [(x - mnx, y - mny, z) for x, y, z in spots]
    try:
        if sum(1 for z in pz if z is not None) >= 5:
            _keep_contour_layers(players, pz, texts, spots)          # the lines carry their own heights (elevation): use them as they are
        else:
            _label_contours(polys, players, pz, texts, spots)        # flat lines with the heights written beside them
    except Exception:
        pass
    u = underlay or Underlay("dxf", path)
    u.kind, u.file, u.polys, u.cands, u.image, u.unit = "dxf", path, polys, cands, None, unit
    u.poly_layer, u.poly_z, u.texts, u.spots = players, pz, texts, spots
    u.off = set()
    u._qpath = None
    u._snap = None
    u._gmodel = None
    return u


# ---------------------------------------------------------------- PDF
def pdf_pages(path):
    import fitz
    with fitz.open(path) as d:
        return len(d)


def _pdf_contours(pg, h_pt):
    """contour lines and their heights from a vector PDF: the lines of the colour that the 'number m' labels sit on, each with the label beside it.
    Returns ([(points in paper metres, height)], [(x, y, height)])"""
    import re
    import numpy as np
    words = []
    for w in pg.get_text("words"):
        m = re.fullmatch(r"(\d{1,3}(?:[.,]\d{1,2})?)\s*m", w[4])
        if m:
            v = float(m.group(1).replace(",", "."))
            if 0.0 <= v <= 4000.0:
                words.append(((w[0] + w[2]) / 2, (w[1] + w[3]) / 2, v))
    if len(words) < 8:
        return [], []
    lines, key_of = [], []
    for d in pg.get_drawings():
        pts = []
        for it in d.get("items", []):
            if it[0] == "l":
                a, b = it[1], it[2]
            elif it[0] == "c":
                a, b = it[1], it[4]
            else:
                continue
            if not pts or abs(pts[-1][0] - a.x) + abs(pts[-1][1] - a.y) > 0.01:
                pts.append((a.x, a.y))
            pts.append((b.x, b.y))
        if len(pts) >= 3:
            lines.append(pts)
            key_of.append((tuple(round(c, 2) for c in (d.get("color") or ())), round(d.get("width") or 0, 2)))
    if not lines:
        return [], []
    P, own = [], []
    for i, pl in enumerate(lines):
        for a, b in zip(pl, pl[1:]):
            n = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) / 2.0))
            for k in range(n + 1):
                t = k / float(n)
                P.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
                own.append(i)
    P, own = np.array(P, float), np.array(own)
    got = {}
    for x, y, v in words:
        d = np.hypot(P[:, 0] - x, P[:, 1] - y)
        k = int(d.argmin())
        if d[k] <= 14.0:
            got.setdefault(int(own[k]), []).append((v, x, y))
    votes = {}
    for i, vs in got.items():
        votes[key_of[i]] = votes.get(key_of[i], 0) + len(vs)
    good = {k for k, c in votes.items() if c >= 8 and k[0]}
    out, texts = [], []
    for i, vs in got.items():
        if key_of[i] in good:
            hs = sorted(v for v, _x, _y in vs)
            out.append(([(x * PT_M, (h_pt - y) * PT_M) for x, y in lines[i]], hs[len(hs) // 2], vs))
    if len(out) >= 5:                                      # a label that belongs to something else (a dimension, a level note) sits far from the other heights
        zs = sorted(z for _p, z, _v in out)
        med, q1, q3 = zs[len(zs) // 2], zs[len(zs) // 4], zs[(3 * len(zs)) // 4]
        lim = max(25.0, 3.0 * (q3 - q1))
        out = [o for o in out if abs(o[1] - med) <= lim]
    res = []
    for pl, z, vs in out:
        res.append((pl, z))
        texts += [(x * PT_M, (h_pt - y) * PT_M, v) for v, x, y in vs if abs(v - z) < 3.0]
    return res, texts


def load_pdf(path, scale_n=500, page=0, underlay=None, dpi=150):
    import fitz
    doc = fitz.open(path)
    pg = doc[min(max(0, page), len(doc) - 1)]
    w_pt, h_pt = pg.rect.width, pg.rect.height
    while w_pt * dpi / 72 > 6500 or h_pt * dpi / 72 > 6500:
        dpi = int(dpi * 0.7)
    pix = pg.get_pixmap(matrix=fitz.Matrix(dpi / 72.0, dpi / 72.0), alpha=False)
    img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
    cands = []
    try:
        if not pg.rotation:
            for d in pg.get_drawings():
                pts, closed = [], bool(d.get("closePath"))
                for it in d.get("items", []):
                    op = it[0]
                    if op == "re":
                        r = it[1]
                        cands.append(clean([(r.x0 * PT_M, (h_pt - r.y0) * PT_M), (r.x1 * PT_M, (h_pt - r.y0) * PT_M),
                                            (r.x1 * PT_M, (h_pt - r.y1) * PT_M), (r.x0 * PT_M, (h_pt - r.y1) * PT_M)]))
                        continue
                    if op == "qu":
                        q = it[1]
                        cands.append(clean([(p.x * PT_M, (h_pt - p.y) * PT_M) for p in (q.ul, q.ur, q.lr, q.ll)]))
                        continue
                    a, b = (it[1], it[-1]) if op in ("l", "c") else (None, None)
                    if a is None:
                        continue
                    if not pts or math.hypot(pts[-1][0] - a.x, pts[-1][1] - a.y) > 0.05:
                        if len(pts) >= 4 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 0.05:
                            cands.append(clean([(x * PT_M, (h_pt - y) * PT_M) for x, y in pts]))
                        pts = [(a.x, a.y)]
                    pts.append((b.x, b.y))
                if len(pts) >= 4 and (closed or math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 0.05):
                    cands.append(clean([(x * PT_M, (h_pt - y) * PT_M) for x, y in pts]))
    except Exception:
        pass
    cands = [c for c in cands if len(c) >= 3 and len(c) <= 400]
    glines, gtexts = [], []
    try:
        if not pg.rotation:
            glines, gtexts = _pdf_contours(pg, h_pt)
    except Exception:
        glines, gtexts = [], []
    u = underlay or Underlay("pdf", path)
    u.ground_lines, u.texts, u.spots, u._gmodel = glines, gtexts, [], None
    u.kind, u.file, u.page, u.polys, u.image = "pdf", path, page, [], img
    u.raw_w, u.raw_h = w_pt * PT_M, h_pt * PT_M
    u.cands = cands
    u.scale_n = scale_n
    u.k = float(scale_n)
    u._qpath = None
    u._snap = None
    return u


def load_underlay(path, role, unit=None, scale_n=None, page=0, underlay=None):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".dxf", ".dwg"):
        return load_dxf(path, unit or dxf_guess_unit(path), underlay)
    if ext == ".pdf":
        return load_pdf(path, scale_n or 500, page, underlay)
    raise RuntimeError("Use a DWG, DXF or PDF file.")


# ---------------------------------------------------------------- IFC footprint
def ifc_footprint(path, include_slabs=True, include_roof=True, progress=None):
    """The outline seen from above: walls, columns, stairs, and (optionally) slabs such as patios and balconies and roofs.
    Returns a list of polygons in metres (model coordinates), largest first. progress(i, n) returns False to cancel."""
    import ifcopenshell
    import ifcopenshell.geom
    import ifcopenshell.util.unit as UU
    import numpy as np
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    ifc = ifcopenshell.open(path)
    sc = float(UU.calculate_unit_scale(ifc))
    st = ifcopenshell.geom.settings()
    st.set(st.USE_WORLD_COORDS, True)
    classes = ["IfcWall", "IfcWallStandardCase", "IfcColumn", "IfcStair", "IfcCurtainWall"]
    if include_slabs:
        classes += ["IfcSlab"]
    if include_roof:
        classes += ["IfcRoof"]
    els = []
    for c in classes:
        try:
            els += list(ifc.by_type(c))
        except Exception:
            pass
    polys = []
    for i, el in enumerate(els):
        if progress and i % 8 == 0 and progress(i, len(els)) is False:
            raise RuntimeError("Cancelled")
        try:
            g = ifcopenshell.geom.create_shape(st, el).geometry
            v = np.array(g.verts, float).reshape(-1, 3)  # already metres
            f = np.array(g.faces, int).reshape(-1, 3)
        except Exception:
            continue
        for a, b, c in f:
            pa, pb, pc = v[a][:2], v[b][:2], v[c][:2]
            ar = abs((pb[0] - pa[0]) * (pc[1] - pa[1]) - (pc[0] - pa[0]) * (pb[1] - pa[1]))
            if ar > 1e-6:
                polys.append(Polygon([tuple(pa), tuple(pb), tuple(pc)]))
    if not polys:
        raise RuntimeError("No walls, slabs or roofs with a shape were found in this IFC model.")
    u = unary_union(polys).buffer(0.03).buffer(-0.03).simplify(0.03)
    parts = list(u.geoms) if hasattr(u, "geoms") else [u]
    out = []
    for p in parts:
        if p.is_empty or p.area < 1.0:
            continue
        out.append((p.area, clean(list(p.exterior.coords))))
    out.sort(key=lambda t: -t[0])
    return [c for _, c in out]


def ifc_mesh(path, max_tris=9000):
    """The building as triangles for a small 3D picture: walls, slabs, roofs, columns, stairs. Returns [(x,y,z)*3, ...] in metres, centred on the model.
    Uses every core of the computer through the IFC reader's own iterator; the plain one-by-one way is the fallback."""
    import ifcopenshell
    import ifcopenshell.geom
    import numpy as np
    ifc = ifcopenshell.open(path)
    st = ifcopenshell.geom.settings()
    st.set(st.USE_WORLD_COORDS, True)
    els = []
    for c in ("IfcWall", "IfcWallStandardCase", "IfcColumn", "IfcStair", "IfcCurtainWall", "IfcSlab", "IfcRoof"):
        try:
            els += list(ifc.by_type(c))
        except Exception:
            pass
    V, F, off = [], [], 0

    def add(g):
        nonlocal off
        v = np.array(g.verts, float).reshape(-1, 3)
        f = np.array(g.faces, int).reshape(-1, 3)
        V.append(v)
        F.append(f + off)
        off += len(v)

    try:
        it = ifcopenshell.geom.iterator(st, ifc, max(1, (os.cpu_count() or 2) - 1), include=els)
        if it.initialize():
            while True:
                try:
                    add(it.get().geometry)
                except Exception:
                    pass
                if not it.next():
                    break
    except Exception:
        V, F, off = [], [], 0
    if not V:
        for el in els:
            try:
                add(ifcopenshell.geom.create_shape(st, el).geometry)
            except Exception:
                continue
    if not V:
        return []
    V = np.vstack(V)
    F = np.vstack(F)
    if len(F) > max_tris:
        P = V[F]
        ar = np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1)
        F = F[np.argsort(-ar)[:max_tris]]                   # the biggest faces are what shows at this size
    V = V - np.array([(V[:, 0].min() + V[:, 0].max()) / 2.0, (V[:, 1].min() + V[:, 1].max()) / 2.0, V[:, 2].min()])
    return [tuple(map(tuple, V[t])) for t in F]
