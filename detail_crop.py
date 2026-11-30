"""Crop a detail to one part of it, and the 'paper' look for the screen (white page, black lines, brown soil).
Both work on a COPY of the drawing: the file you saved, and the DXF that goes to Archicad, keep their colours and geometry."""
import io

PAPER_MAP = {(217, 217, 217): (153, 102, 51),       # soil, gravel, hardcore: brown on screen
             (230, 230, 230): (190, 190, 190)}      # plaster: light grey would vanish on white


def copy_doc(doc):
    import ezdxf
    s = io.StringIO()
    doc.write(s)
    s.seek(0)
    return ezdxf.read(s)


def paper_doc(doc):
    """The same drawing with a few fills recoloured so they read well on white. Display only."""
    d = copy_doc(doc)
    for e in d.modelspace().query("HATCH"):
        try:
            rgb = tuple(e.dxf.true_color and ((e.dxf.true_color >> 16) & 255, (e.dxf.true_color >> 8) & 255, e.dxf.true_color & 255) or ())
            if rgb in PAPER_MAP:
                e.set_solid_fill(rgb=PAPER_MAP[rgb])
        except Exception:
            pass
    return d


_LINEAR = ("LINE", "LWPOLYLINE", "POLYLINE", "ARC", "CIRCLE", "ELLIPSE", "SPLINE")


def _poly_parts(geom):
    t = geom.geom_type
    if t == "Polygon":
        return [geom]
    if t in ("MultiPolygon", "GeometryCollection"):
        return [g for g in geom.geoms if g.geom_type == "Polygon" and not g.is_empty]
    return []


def _line_parts(geom):
    t = geom.geom_type
    if t == "LineString":
        return [geom]
    if t in ("MultiLineString", "GeometryCollection"):
        return [g for g in geom.geoms if g.geom_type == "LineString" and not g.is_empty]
    return []


def crop_doc(doc, x0, y0, x1, y1):
    """A copy of the drawing that holds only what is inside the rectangle: fills and lines are cut at its edge, notes and other
    things are kept when their point is inside. Returns (new doc, number of things kept)."""
    from ezdxf import bbox, const, path as ezpath
    from shapely.geometry import LineString, box
    import detail_to_dwg as core
    xa, xb, ya, yb = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
    win = box(xa, ya, xb, yb)
    d = copy_doc(doc)
    msp = d.modelspace()
    kept = 0
    for e in list(msp):
        t = e.dxftype()
        try:
            bb = bbox.extents([e])
        except Exception:
            bb = None
        if bb is None or not bb.has_data:
            msp.delete_entity(e)
            continue
        if bb.extmax.x < xa or bb.extmin.x > xb or bb.extmax.y < ya or bb.extmin.y > yb:
            msp.delete_entity(e)
            continue
        inside = bb.extmin.x >= xa and bb.extmax.x <= xb and bb.extmin.y >= ya and bb.extmax.y <= yb
        if inside:
            kept += 1
            continue
        if t == "HATCH":
            g = core.hatch_geometry(e)
            polys = _poly_parts(g.intersection(win)) if g is not None else []
            if not polys:
                msp.delete_entity(e)
                continue
            e.paths.clear()
            for poly in polys:
                e.paths.add_polyline_path(list(poly.exterior.coords)[:-1], is_closed=True, flags=const.BOUNDARY_PATH_EXTERNAL)
                for hole in poly.interiors:
                    e.paths.add_polyline_path(list(hole.coords)[:-1], is_closed=True, flags=const.BOUNDARY_PATH_OUTERMOST)
            kept += 1
        elif t in _LINEAR:
            try:
                pts = [(v.x, v.y) for v in ezpath.make_path(e).flattening(0.5)]
            except Exception:
                pts = []
            parts = _line_parts(LineString(pts).intersection(win)) if len(pts) >= 2 else []
            attribs = {k: e.dxf.get(k) for k in ("layer", "color", "linetype", "lineweight", "true_color") if e.dxf.hasattr(k)}
            msp.delete_entity(e)
            for ln in parts:
                msp.add_lwpolyline(list(ln.coords), dxfattribs=attribs)
                kept += 1
        else:                                            # text, notes, blocks: kept whole when their point is inside
            try:
                p = e.dxf.insert if e.dxf.hasattr("insert") else bb.center
            except Exception:
                p = bb.center
            if xa <= p.x <= xb and ya <= p.y <= yb:
                kept += 1
            else:
                msp.delete_entity(e)
    return d, kept
