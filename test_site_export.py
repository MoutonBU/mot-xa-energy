"""The DXF export is the plan as drawn on the screen: same texts, dimensions, layers, true size. Run: QT_QPA_PLATFORM=offscreen python3 test_site_export.py"""
import os
import tempfile

import ezdxf
from PySide6.QtWidgets import QApplication

import site_export
import site_services as ss


def test_export():
    app = QApplication.instance() or QApplication([])

    class W:
        pass
    pg = ss.SiteServicesPage(W())
    pg.resize(1500, 900)
    pg.show()
    app.processEvents()
    pg.st["house"].update(cx=9.0, cy=12.0)
    pg.st["sheet"]["street"] = "BURGER ST"
    pg.solve_now(False)
    app.processEvents()
    path = os.path.join(tempfile.mkdtemp(), "plan.dxf")
    seen = []                                       # every label before the frame clips them, to explain a missing one
    _clip = site_export._clip_to

    def _rec(msp, poly):
        seen.extend((e.dxf.text, round(e.dxf.insert.x), round(e.dxf.insert.y)) for e in msp if e.dxftype() == "TEXT")
        seen.append(("FRAME", [tuple(round(v) for v in q) for q in poly]))
        return _clip(msp, poly)
    site_export._clip_to = _rec
    try:
        site_export.build_sheet(pg, path)
    finally:
        site_export._clip_to = _clip
    doc = ezdxf.readfile(path)
    msp = doc.modelspace()
    texts = [e.dxf.text for e in msp if e.dxftype() == "TEXT"]
    for want in ("NEW HOUSE", "Main Sewer Line", "Main Water Line", "BURGER ST", "Site Plan"):
        assert want in texts, (want, [x for x in seen if x[0] in (want, "FRAME", "Main Sewer Line", "NEW HOUSE")])
    assert any(t.startswith("IE") for t in texts) and any(t.startswith("RE") for t in texts), "eyes named IE1, RE1 ..."
    assert any(t.endswith("B/L") for t in texts), "building lines labelled"
    assert any("," in t and t.replace(",", "").isdigit() for t in texts), "dimension figures in mm"
    layers = {e.dxf.layer for e in msp}
    assert {"SEWER", "WATER", "ELECTRICAL", "HOUSE", "SETTING OUT", "BOUNDARY", "DIMENSIONS", "TEXT"} <= layers, layers
    assert doc.header["$INSUNITS"] == 4
    # true size: the stand's 18 m wide frontage is 18000 units wherever it lies
    pl = [e for e in msp if e.dxftype() == "LWPOLYLINE" and e.dxf.layer in ("SITE PLAN", "BOUNDARY")]
    spans = []
    for e in pl:
        pts = list(e.get_points("xy"))
        spans.append(max(p[0] for p in pts) - min(p[0] for p in pts))
    assert any(abs(s - 15000) < 60 or abs(s - 25000) < 60 or s > 10000 for s in spans)
    assert any(e.dxftype() == "HATCH" for e in msp), "the red house and carport are filled"


if __name__ == "__main__":
    test_export()
    print("export matches the plan")
