"""The council sheet of the SDP Creator: one drawing sheet (A3, A2 or A1, landscape) with the plan at a true scale, the legend,
the site data, the parking requirement with the rule it comes from, the accessible bays, the checks and a title block with the owner's
signature line. The detailed schedules follow on the next pages (the report the tool always made).

The plan is drawn with the same code as the screen (vector, not a picture), at a scale from the usual list, the one asked for when it fits."""
import math
import os
import time

SCALES = [100, 200, 250, 500, 1000, 1250, 2000, 2500, 5000]
PAPER = {"A1": (841.0, 594.0), "A2": (594.0, 420.0), "A3": (420.0, 297.0)}
DPI = 120.0
SIDE_MM = {"A1": 150.0, "A2": 125.0, "A3": 112.0}


def mm(v):
    return v * DPI / 25.4


def pick_scale(want, w_m, h_m, frame_w_mm, frame_h_mm, pad_mm=10.0):
    """the scale asked for when the plan fits the frame at it, otherwise the next larger one that fits (1:n)"""
    for sc in sorted(SCALES):
        if sc >= want and w_m * 1000.0 / sc <= frame_w_mm - 2 * pad_mm and h_m * 1000.0 / sc <= frame_h_mm - 2 * pad_mm:
            return sc
    return SCALES[-1]


def _want_scale(txt):
    if "fit" in str(txt).lower():
        return SCALES[0]
    try:
        return int(float(str(txt).split(":")[1].split()[0]))
    except Exception:
        return 500


def _plan_extent(pg):
    """the part of the world the sheet shows: the stand, the buildings, the roads and the parking (metres)"""
    pts = list(pg.verts())
    try:
        import site_lines as sl
        for b in pg.buildings():
            pts += sl.bpoly(b)
    except Exception:
        pass
    try:
        for q in pg.road_quads_all():
            pts += [tuple(x) for x in q]
    except Exception:
        pass
    for b in getattr(pg, "bays", []) or []:
        pts.append((b["x"], b["y"]))
    if not pts:
        return 0.0, 0.0, 10.0, 10.0
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def data(pg):
    """everything the side panel prints, worked out once"""
    import sdp_parking as sp
    s = pg.site()
    an = pg.sdp()
    t = an["total"]
    try:
        import site_lines as sl
        res = sl.SitePage.result(pg)
        cov = res["cov_area"]
    except Exception:
        cov = 0.0
    area = an["area"] or 0.0
    bc = pg.bay_counts()
    n_bays = sum(ok + bad for ok, bad in bc.values())
    n_acc = sum(ok + bad for k, (ok, bad) in bc.items() if k == "Accessible")
    roads_m2 = road_area(pg)
    return {"site": s, "an": an, "area": area, "cov": cov, "cov_pct": 100.0 * cov / area if area else 0.0, "far": an.get("far", 0.0), "units": t["units"],
            "blocks": t["blocks"], "floor": t["floor"], "density": (t["units"] / (area / 10000.0)) if area else 0.0,
            "need": an["bays_needed"], "counted": an["bays"], "all_bays": n_bays, "acc_need": sp.accessible_required(n_bays) if n_bays else 0, "acc": n_acc,
            "bays": bc, "roads_m2": roads_m2 if roads_m2 > 0 else float(s.get("roads") or 0.0), "std": standard_text(pg)}


def road_area(pg):
    """the internal roads measured from the plan (m2); 0 when there are none"""
    try:
        from shapely.geometry import Polygon
        from shapely.ops import unary_union
        ps = [Polygon(q).buffer(0) for q in pg.road_quads_all() if len(q) >= 3]
        ps = [p for p in ps if not p.is_empty]
        return float(unary_union(ps).area) if ps else 0.0
    except Exception:
        return 0.0


def standard_text(pg):
    """the parking rule in words, with where it comes from"""
    s = pg.site()
    per = float(s.get("bays_per_unit") or 0.0)
    vis = int(float(s.get("visitor_per") or 0))
    txt = "%s bay%s per unit" % (("%.2f" % per).rstrip("0").rstrip("."), "" if per == 1 else "s")
    if vis:
        txt += " + 1 visitor bay per %d units (%s per unit)" % (vis, ("%.2f" % (1.0 / vis)).rstrip("0").rstrip("."))
    src = str(s.get("parking_std") or "").strip()
    try:
        import sdp_creator as sc
        ref = (sc.STANDARDS.get(src) or {}).get("source")
    except Exception:
        ref = None
    if ref:
        txt += " - " + ref
    elif src and not src.startswith("My rules"):
        txt += " - " + src
    return txt


def council_pdf(pg, path, paper=None):
    """write the sheet (page 1) and the schedules (next pages) to path"""
    from PySide6.QtCore import QMarginsF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QPageLayout, QPageSize, QPainter, QPdfWriter, QPen
    s = pg.site()
    paper = paper or s.get("paper") or "A1"
    if paper not in PAPER:
        paper = "A1"
    W_mm, H_mm = PAPER[paper]
    sheet = path + ".sheet.pdf"
    w = QPdfWriter(sheet)
    size = {"A1": QPageSize.PageSizeId.A1, "A2": QPageSize.PageSizeId.A2, "A3": QPageSize.PageSizeId.A3}[paper]
    w.setPageLayout(QPageLayout(QPageSize(size), QPageLayout.Orientation.Landscape, QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Millimeter))
    w.setResolution(int(DPI))
    w.setTitle("Site Development Plan")
    p = QPainter(w)
    try:
        draw_sheet(p, pg, paper)
    finally:
        p.end()
    sched = path + ".sched.pdf"
    try:
        import tool_base as tb
        d, w2 = tb.write_pdf(sched, pg.report_html(schedules_only=True), "Site Development Plan - schedules", landscape=True, resources={})
        tb.print_doc(d, w2)
    except Exception:
        sched = None
    _merge(path, sheet, sched)
    return paper


def _merge(path, sheet, sched):
    try:
        import pymupdf as fz
    except ImportError:
        import fitz as fz
    out = fz.open(sheet)
    if sched and os.path.exists(sched):
        with fz.open(sched) as d2:
            out.insert_pdf(d2)
    out.save(path)
    out.close()
    for f in (sheet, sched):
        try:
            if f:
                os.remove(f)
        except OSError:
            pass


def sheet_png(pg, path, paper=None, width_px=2400):
    """a picture of the sheet (for a quick look or an email)"""
    from PySide6.QtGui import QColor, QImage, QPainter
    paper = paper or pg.site().get("paper") or "A1"
    W_mm, H_mm = PAPER.get(paper, PAPER["A1"])
    img = QImage(int(mm(W_mm)), int(mm(H_mm)), QImage.Format.Format_RGB32)
    img.fill(QColor("#ffffff"))
    p = QPainter(img)
    try:
        draw_sheet(p, pg, paper)
    finally:
        p.end()
    img.scaledToWidth(width_px).save(path)


def draw_sheet(p, pg, paper):
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    W_mm, H_mm = PAPER[paper]
    side = SIDE_MM[paper]
    big = 1.0 if paper == "A3" else (1.25 if paper == "A2" else 1.5)
    M = 10.0
    ink = QColor("#111111")
    grey = QColor("#666666")
    p.fillRect(QRectF(0, 0, mm(W_mm), mm(H_mm)), QColor("#ffffff"))
    p.setPen(QPen(ink, mm(0.5)))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(QRectF(mm(M), mm(M), mm(W_mm - 2 * M), mm(H_mm - 2 * M)))
    xs = W_mm - M - side                                    # the side panel
    p.drawLine(QPointF(mm(xs), mm(M)), QPointF(mm(xs), mm(H_mm - M)))
    # ---- the plan at a true scale
    fx, fy, fw, fh = M + 2, M + 2, xs - M - 4, H_mm - 2 * M - 4
    x0, y0, x1, y1 = _plan_extent(pg)
    want = _want_scale(pg.site().get("scale"))
    sc = pick_scale(want, x1 - x0, y1 - y0, fw, fh)
    spx = mm(1000.0 / sc)                                   # pixels per metre
    v = (spx, (x0 + x1) / 2.0, (y0 + y1) / 2.0)
    p.save()
    p.translate(mm(fx), mm(fy))
    p.setClipRect(QRectF(0, 0, mm(fw), mm(fh)))
    pg.plan.draw(p, int(mm(fw)), int(mm(fh)), v=v, snapshot=True)
    p.restore()
    p.setPen(QPen(ink, mm(0.25)))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(QRectF(mm(fx), mm(fy), mm(fw), mm(fh)))
    _scale_bar(p, sc, mm(fx + fw - 95 * big), mm(fy + fh - 8), big)
    if sc != want and want != SCALES[0]:
        f = QFont("Arial")
        f.setPixelSize(int(mm(2.2 * big)))
        p.setFont(f)
        p.setPen(grey)
        p.drawText(QRectF(mm(fx + 6), mm(fy + fh - 20), mm(140), mm(6)), Qt.AlignmentFlag.AlignLeft,
                   "Drawn at 1:%d (1:%d does not fit this sheet)" % (sc, want))
    # ---- the side panel, top to bottom
    d = data(pg)
    y = M + 4.0
    px, pw = xs + 4.0, side - 8.0

    def font(sz, bold=False):
        f = QFont("Arial")
        f.setPixelSize(max(1, int(mm(sz * big))))
        f.setBold(bold)
        p.setFont(f)

    def head(txt):
        nonlocal y
        y += 2.0
        p.fillRect(QRectF(mm(px), mm(y), mm(pw), mm(5.6 * big)), QColor("#2b2b2b"))
        p.fillRect(QRectF(mm(px + pw - 2), mm(y), mm(2), mm(5.6 * big)), QColor("#C8102E"))
        font(2.6, True)
        p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(mm(px + 2), mm(y), mm(pw - 4), mm(5.6 * big)), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, txt)
        y += 5.6 * big + 1.5

    def row(k, val, ok=None, bold=False):
        nonlocal y
        h = 4.2 * big
        font(2.2, bold)
        p.setPen(ink)
        p.drawText(QRectF(mm(px + 1), mm(y), mm(pw * 0.58), mm(h)), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, k)
        if ok is not None:
            p.setPen(QColor("#1f8a4c") if ok else QColor("#C8102E"))
        p.drawText(QRectF(mm(px + pw * 0.58), mm(y), mm(pw * 0.42 - 1), mm(h)), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, val)
        p.setPen(QPen(QColor("#d0d0d0"), mm(0.15)))
        p.drawLine(QPointF(mm(px), mm(y + h)), QPointF(mm(px + pw), mm(y + h)))
        y += h

    def para(txt, sz=2.0, col=None):
        nonlocal y
        font(sz)
        p.setPen(col or grey)
        r = p.boundingRect(QRectF(mm(px + 1), mm(y), mm(pw - 2), mm(80)), int(Qt.TextFlag.TextWordWrap), txt)
        p.drawText(QRectF(mm(px + 1), mm(y), mm(pw - 2), r.height()), int(Qt.TextFlag.TextWordWrap), txt)
        y += r.height() / mm(1.0) + 1.0

    s = d["site"]
    an = d["an"]
    head("SITE DATA")
    row("Stand area", "{:,.1f} m²".format(d["area"]))
    row("Zoning", (pg.zoning.text().strip() if hasattr(pg, "zoning") else "") or "-")
    mc = pg.max_cov.value() if hasattr(pg, "max_cov") else 0.0
    mf = pg.max_far.value() if hasattr(pg, "max_far") else 0.0
    row("Coverage (footprints {:,.1f} m²)".format(d["cov"]), "%.1f %%%s" % (d["cov_pct"], (" (max %.0f %%)" % mc) if mc else ""),
        ok=(d["cov_pct"] <= mc + 1e-6) if mc else None)
    row("Floor area ratio (GFA {:,.0f} m²)".format(d["floor"]), "%.2f%s" % (d["far"], (" (max %.2f)" % mf) if mf else ""), ok=(d["far"] <= mf + 1e-6) if mf else None)
    row("Units / blocks", "%d / %d" % (d["units"], d["blocks"]))
    md = float(s.get("max_density") or 0.0)
    row("Density", "%.1f units/ha%s" % (d["density"], (" (max %.0f)" % md) if md else ""), ok=(d["density"] <= md + 1e-6) if md else None)
    if d["roads_m2"]:
        row("Internal roads", "{:,.0f} m²".format(d["roads_m2"]))
    head("PARKING")
    para("Requirement: " + d["std"], 2.0, ink)
    if d["units"]:
        row("Bays required", "%d" % d["need"], bold=True)
    row("Bays provided (counted)", "%d" % d["counted"], ok=(d["counted"] >= d["need"]) if d["units"] else None, bold=True)
    for k, (ok_, bad_) in sorted(d["bays"].items()):
        row("   %s%s" % (k, " (not counted)" if k == "Tandem" else ""), "%d" % (ok_ + bad_))
    if d["all_bays"]:
        row("Accessible bays (%.1f m wide)" % pg.rules_now()["ada_w"], "%d of %d required" % (d["acc"], d["acc_need"]), ok=d["acc"] >= d["acc_need"])
    r = pg.rules_now()
    para("Bays %.1f x %.1f m, %.1f m manoeuvring space; parallel bays %.1f x %.1f m; %.1f m clear of buildings." % (r["w"], r["l"], r["aisle"], r["w"], r["par_l"], r["bld"]))
    # ---- checks
    checks = list(an.get("checks") or [])
    try:
        checks += pg.extra_checks()
    except Exception:
        pass
    if checks:
        head("CHECKS")
        for n, val, lim, ok in checks:
            row(n, ("✓ " if ok else "✗ ") + str(val), ok=ok)
    # ---- legend
    head("LEGEND")
    _legend(p, pg, px, y, pw, big)
    y += _legend_h(pg, big) + 1.0
    # ---- title block, at the bottom of the panel
    tb_h = 62.0 * big if paper != "A3" else 66.0
    ty = H_mm - M - tb_h
    _title_block(p, pg, px - 4.0, ty, side, tb_h, sc, paper, big)


def _scale_bar(p, sc, x, y, big):
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QPen
    step = 5.0 if sc <= 200 else (10.0 if sc <= 500 else (20.0 if sc <= 1250 else 50.0))
    seg = mm(step * 1000.0 / sc)
    p.setPen(QPen(QColor("#111111"), mm(0.25)))
    for i in range(4):
        p.fillRect(QRectF(x + i * seg, y, seg, mm(1.2)), QColor("#111111") if i % 2 == 0 else QColor("#ffffff"))
        p.drawRect(QRectF(x + i * seg, y, seg, mm(1.2)))
    f = QFont("Arial")
    f.setPixelSize(int(mm(2.0 * big)))
    p.setFont(f)
    for i in range(5):
        p.drawText(QRectF(x + i * seg - mm(8), y - mm(4.2), mm(16), mm(3.5)), Qt.AlignmentFlag.AlignHCenter, "%g" % (i * step))
    p.drawText(QRectF(x + 4 * seg + mm(2), y - mm(1.2), mm(40), mm(3.5)), Qt.AlignmentFlag.AlignLeft, "m      SCALE 1:%d" % sc)


def _legend_items(pg):
    from PySide6.QtGui import QColor
    import sdp_creator as sc
    out = [("line", QColor("#111111"), "Stand boundary"), ("dash", QColor("#e0243a"), "Building line"), ("fill", QColor(120, 170, 220), "Building / block")]
    if getattr(pg, "roads", None):
        out.append(("fill", QColor(120, 120, 120), "Internal road"))
    types = sorted({b.get("type", "Open") for b in (getattr(pg, "bays", []) or [])})
    for t in types:
        out.append(("fill", QColor(*sc.BAY_COL.get(t, (46, 158, 91))), "Parking bay - %s" % t.lower()))
    if getattr(pg, "excl", None):
        out.append(("hatch", QColor("#888888"), "Kept clear (servitude, slope, trees)"))
    return out


def _legend_h(pg, big):
    return len(_legend_items(pg)) * 4.2 * big


def _legend(p, pg, x, y, w, big):
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QBrush, QColor, QFont, QPen
    f = QFont("Arial")
    f.setPixelSize(int(mm(2.2 * big)))
    p.setFont(f)
    for i, (kind, col, txt) in enumerate(_legend_items(pg)):
        yy = y + i * 4.2 * big
        r = QRectF(mm(x + 1), mm(yy + 0.8 * big), mm(8), mm(2.6 * big))
        if kind == "line":
            p.setPen(QPen(col, mm(0.5)))
            p.drawLine(QPointF(r.left(), r.center().y()), QPointF(r.right(), r.center().y()))
        elif kind == "dash":
            pen = QPen(col, mm(0.35))
            pen.setStyle(Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawLine(QPointF(r.left(), r.center().y()), QPointF(r.right(), r.center().y()))
        elif kind == "hatch":
            p.setPen(QPen(col, mm(0.2)))
            p.setBrush(QBrush(col, Qt.BrushStyle.BDiagPattern))
            p.drawRect(r)
        else:
            p.setPen(QPen(col.darker(130), mm(0.2)))
            p.setBrush(col)
            p.drawRect(r)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QColor("#111111"))
        p.drawText(QRectF(mm(x + 11), mm(yy), mm(w - 12), mm(4.2 * big)), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, txt)


def _title_block(p, pg, x, y, w, h, sc, paper, big):
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QPen
    s = pg.site()
    rd = getattr(pg.win, "rd", {}) or {}
    try:
        import mot_xa_energy as M_
        S = M_.SETTINGS
    except Exception:
        S = {}
    firm = rd.get("company") or S.get("sig_company") or "MCP Architecture & Interiors"
    who = rd.get("prepared_by") or S.get("sig_name") or ""
    reg = S.get("me_reg_no") or ""
    ink = QColor("#111111")
    p.setPen(QPen(ink, mm(0.35)))
    p.setBrush(QColor("#ffffff"))
    p.drawRect(QRectF(mm(x), mm(y), mm(w), mm(h)))
    p.fillRect(QRectF(mm(x), mm(y), mm(w), mm(9 * big)), QColor("#2b2b2b"))
    p.fillRect(QRectF(mm(x + w - 3), mm(y), mm(3), mm(9 * big)), QColor("#C8102E"))

    def t(txt, yy, sz, bold=False, col=ink, xx=0.0, ww=None, align=Qt.AlignmentFlag.AlignLeft):
        f = QFont("Arial")
        f.setPixelSize(max(1, int(mm(sz * big))))
        f.setBold(bold)
        p.setFont(f)
        p.setPen(col)
        p.drawText(QRectF(mm(x + 3 + xx), mm(yy), mm((ww or (w - 6))), mm(sz * big * 1.6)), int(align | Qt.AlignmentFlag.AlignVCenter), txt)

    t("SITE DEVELOPMENT PLAN", y + 1.6 * big, 3.4, True, QColor("#ffffff"))
    name = s.get("project") or rd.get("project") or "Site Development Plan"
    erf = pg.erf.text().strip() if hasattr(pg, "erf") else ""
    yy = y + 10.5 * big
    t(name, yy, 3.6, True)
    yy += 6.0 * big
    t(" | ".join(x_ for x_ in (("Erf " + erf) if erf else "", s.get("township") or "") if x_) or "-", yy, 2.4)
    yy += 4.6 * big
    t("Owner / applicant: %s" % (s.get("owner") or "-"), yy, 2.2)
    yy += 4.2 * big
    p.setPen(QPen(QColor("#bbbbbb"), mm(0.2)))
    p.drawLine(QPointF(mm(x), mm(yy + 1)), QPointF(mm(x + w), mm(yy + 1)))
    yy += 2.4
    half = (w - 6) / 2.0
    t("Drawing no.  %s" % (s.get("drawing") or "SDP-01"), yy, 2.2, ww=half)
    t("Scale  1:%d @ %s" % (sc, paper), yy, 2.2, xx=half, ww=half)
    yy += 4.2 * big
    t("Date  %s" % (s.get("date") or time.strftime("%Y-%m-%d")), yy, 2.2, ww=half)
    t("Rev  %s" % (s.get("rev") or "-"), yy, 2.2, xx=half, ww=half)
    yy += 5.4 * big
    t(firm, yy, 2.4, True)
    yy += 4.2 * big
    if who or reg:
        t(" ".join(x_ for x_ in (who, ("Reg. no. " + reg) if reg else "") if x_), yy, 2.1)
        yy += 4.4 * big
    yy += 2.0
    t("Owner's signature: ________________________   Date: ____________", yy, 2.1)
    yy += 5.0 * big
    t("All dimensions in metres. Areas and bays measured from this plan; check on site.", yy, 1.8, col=QColor("#666666"))
