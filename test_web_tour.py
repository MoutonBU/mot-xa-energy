"""Web Tour package: reads a small IFC house, packs it, writes the tour and checks the files."""
import json, os, re, tempfile, zipfile, base64
import numpy as np
import ifcopenshell
import ifcopenshell.api
import web_tour_pack as wt


def make_house(path):
    f = ifcopenshell.api.run("project.create_file")
    proj = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcProject", name="Test")
    ifcopenshell.api.run("unit.assign_unit", f, length={"is_metric": True, "raw": "METERS"})
    ctx = ifcopenshell.api.run("context.add_context", f, context_type="Model")
    body = ifcopenshell.api.run("context.add_context", f, context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=ctx)
    site = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcSite", name="Site")
    bld = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcBuilding", name="House")
    ifcopenshell.api.run("aggregate.assign_object", f, products=[site], relating_object=proj)
    ifcopenshell.api.run("aggregate.assign_object", f, products=[bld], relating_object=site)
    sts = []
    for i, (nm, el) in enumerate((("Ground floor", 0.0), ("First floor", 3.0))):
        s = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name=nm)
        s.Elevation = el
        ifcopenshell.api.run("aggregate.assign_object", f, products=[s], relating_object=bld)
        sts.append(s)
    for nm, el in (("Foundation", -0.5), ("Roof level", 6.0)):          # storeys with no rooms must not count as a floor
        s = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name=nm)
        s.Elevation = el
        ifcopenshell.api.run("aggregate.assign_object", f, products=[s], relating_object=bld)
        sts.append(s)
    style = ifcopenshell.api.run("style.add_style", f, name="Brick red")
    ifcopenshell.api.run("style.add_surface_style", f, style=style, ifc_class="IfcSurfaceStyleShading",
                         attributes={"SurfaceColour": {"Name": None, "Red": 0.7, "Green": 0.3, "Blue": 0.2}, "Transparency": 0.0})
    glass = ifcopenshell.api.run("style.add_style", f, name="Glass")
    ifcopenshell.api.run("style.add_surface_style", f, style=glass, ifc_class="IfcSurfaceStyleShading",
                         attributes={"SurfaceColour": {"Name": None, "Red": 0.6, "Green": 0.8, "Blue": 0.9}, "Transparency": 0.6})

    def box(cls, st, x, y, z, w, d, h, name, sty=None, **kw):
        el = ifcopenshell.api.run("root.create_entity", f, ifc_class=cls, name=name, **kw)
        ifcopenshell.api.run("spatial.assign_container", f, products=[el], relating_structure=st)
        m = np.eye(4)
        m[:3, 3] = (x, y, z)
        ifcopenshell.api.run("geometry.edit_object_placement", f, product=el, matrix=m)
        rep = ifcopenshell.api.run("geometry.add_wall_representation", f, context=body, length=w, height=h, thickness=d)
        ifcopenshell.api.run("geometry.assign_representation", f, product=el, representation=rep)
        if sty:
            ifcopenshell.api.run("style.assign_representation_styles", f, shape_representation=rep, styles=[sty])
        return el

    for k, st in enumerate(sts[:2]):
        z = st.Elevation
        box("IfcWall", st, 0, 0, z, 10, 0.2, 3.0, "S wall %d" % k, style)
        box("IfcWall", st, 0, 6, z, 10, 0.2, 3.0, "N wall %d" % k, style)
        box("IfcWindow", st, 4, 0, z + 1, 1.2, 0.1, 1.2, "Window %d" % k, glass)
    spaces = [("Kitchen", 0, 0, 5, 6, 0), ("Lounge", 5, 0, 5, 6, 0), ("Main bedroom", 0, 0, 5, 6, 1), ("Main covered balcony", 5, 0, 5, 3, 1)]
    for nm, x, y, w, d, lv in spaces:
        sp = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcSpace", name=nm)
        ifcopenshell.api.run("aggregate.assign_object", f, products=[sp], relating_object=sts[lv])
        m = np.eye(4)
        m[:3, 3] = (x, y, sts[lv].Elevation)
        ifcopenshell.api.run("geometry.edit_object_placement", f, product=sp, matrix=m)
        pts = [(0.0, 0.0), (float(w), 0.0), (float(w), float(d)), (0.0, float(d))]
        rep = ifcopenshell.api.run("geometry.add_slab_representation", f, context=body, depth=2.6, polyline=pts)
        ifcopenshell.api.run("geometry.assign_representation", f, product=sp, representation=rep)
    box("IfcWall", sts[2], 0, 0, -0.5, 10, 0.3, 0.5, "Footing wall", style)
    roof = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcRoof", name="Roof")
    ifcopenshell.api.run("spatial.assign_container", f, products=[roof], relating_structure=sts[3])
    m = np.eye(4)
    m[:3, 3] = (0, 0, 6.0)
    ifcopenshell.api.run("geometry.edit_object_placement", f, product=roof, matrix=m)
    rep = ifcopenshell.api.run("geometry.add_slab_representation", f, context=body, depth=0.2, polyline=[(0.0, 0.0), (10.0, 0.0), (10.0, 6.0), (0.0, 6.0)])
    ifcopenshell.api.run("geometry.assign_representation", f, product=roof, representation=rep)
    f.write(path)


def png(path, w=800, h=500, col=(120, 160, 200)):
    from PIL import Image
    Image.new("RGB", (w, h), col).save(path)


tmp = tempfile.mkdtemp()
ifc = os.path.join(tmp, "house.ifc")
make_house(ifc)

d = wt.read_ifc(ifc)
assert [s["name"] for s in d["storeys"]] == ["Ground floor", "First floor"], d["storeys"]
names = sorted(r["name"] for r in d["rooms"])
assert names == ["Kitchen", "Lounge", "Main bedroom", "Main covered balcony"], names
k = [r for r in d["rooms"] if r["name"] == "Kitchen"][0]
assert abs(k["area"] - 30.0) < 0.5 and k["level"] == "g", k
lv = {l: [k for k in d["tris"] if k[0] == l] for l in "g1r"}
g_z = [float(a.reshape(-1, 3)[:, 2].max()) for k in lv["g"] for a in d["tris"][k]]
assert g_z and max(g_z) < 3.2 and all(float(a.reshape(-1, 3)[:, 2].min()) >= 2.9 for k in lv["1"] for a in d["tris"][k] if k[5] is False), "floors mixed up"
layers = {key[0] for key in d["tris"]}
assert {"g", "1", "r"} <= layers, layers
assert any(key[1] in ("#b34c33", "#b24c33") for key in d["tris"]), [key[1] for key in d["tris"]]
assert any(key[5] for key in d["tris"]), "glass not found"

js, (ox, oy) = wt.pack_model(d)
m = json.loads(js[len("window.MODEL="):-2])
assert m["scale"] == 500 and len(m["meshes"]) >= 4
a = np.frombuffer(base64.b64decode(m["meshes"][0]["p"]), dtype="<i2")
assert len(a) % 9 == 0 and abs(int(a.max())) < 32768

# areas
ar = wt.areas_from_rooms([{"name": r["name"], "level": r["level"], "area": r["area"]} for r in d["rooms"]], {"erf_area": 600})
assert abs(ar["floors"][0]["inside"] - 60.0) < 1.0 and abs(ar["floors"][1]["covered"] - 15.0) < 1.0 and ar["facts"][0] == [1, "Bedrooms"], ar

# homography: four clicked corners of the 10 x 6 m house in a 1000 x 600 picture
H = wt.homography([((0, 0), (0, 600)), ((10, 0), (1000, 600)), ((10, 6), (1000, 0)), ((0, 6), (0, 0))])
p = wt.apply_h(H, [(5, 3)])[0]
assert abs(p[0] - 500) < 1 and abs(p[1] - 300) < 1

# the whole package
png(os.path.join(tmp, "r1.png"))
png(os.path.join(tmp, "cut.png"), 1000, 600)
cfg = {"title": "Test House", "subtitle": "Somewhere", "firm": "ACME Architects", "erf_label": "Erf 1", "erf_area": 600,
       "renders": [{"path": os.path.join(tmp, "r1.png"), "title": "Front"}],
       "room_media": {"ground|Kitchen": {"images": [os.path.join(tmp, "r1.png")]}},
       "cutaways": {"ground": {"path": os.path.join(tmp, "cut.png"),
                               "pairs": [((0, 0), (0, 600)), ((10, 0), (1000, 600)), ((10, 6), (1000, 0)), ((0, 6), (0, 0))]}}}
out = os.path.join(tmp, "tour")
r = wt.build_package(cfg, ifc, out)
for fn in ("index.html", "tour-data.js", "model.js", "media/jost-400.woff2", "media/mcp-mark.png", "media/render-01-front.jpg", "media/cut-ground.jpg"):
    assert os.path.isfile(os.path.join(out, fn)), fn
html = open(os.path.join(out, "index.html"), encoding="utf8").read()
assert "Test House" in html and "ACME" in html and "__TITLE__" not in html and "__FIRM" not in html and "__SUB__" not in html
assert "Fernwood" not in html and "Erf 15339" not in html and "MCP Architecture" not in html
td = json.loads(open(os.path.join(out, "tour-data.js"), encoding="utf8").read()[len("window.TOUR = "):].rsplit(";", 1)[0])
g = td["levels"][0]
assert g["id"] == "ground" and g["plan"] == "media/cut-ground.jpg" and len(g["rooms"]) == 2
kit = [x for x in g["rooms"] if x["name"] == "Kitchen"][0]
assert kit["images"] and 0 <= kit["spot"][0][0] <= 1 and len(kit["spot"]) >= 4
assert td["exterior"][0]["title"] == "Front"
with zipfile.ZipFile(r["zip"]) as z:
    assert "index.html" in z.namelist() and "model.js" in z.namelist()

# the screen: fill it in, read the model, match the cutaway, build
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import time
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication([])
import web_tour_tool as wtt
wtt.state_file = lambda: os.path.join(tmp, "state.json")
assert wtt.parse_chapters("0:00 Sunset\n1:05 The fynbos\nbad line\n0:01:05.5 Long") == [[0, "Sunset"], [65, "The fynbos"], [65, "Long"]]


class W:
    class main_tabs:
        @staticmethod
        def setCurrentIndex(i):
            pass
    launcher_idx = (0,)


pg = wtt.WebTourPage(W())
pg.f_title.setText("Page House")
pg.f_firm.setText("Page Architects")
pg.f_erfm2.setText("750")
pg.renders = [{"path": os.path.join(tmp, "r1.png"), "title": "Aerial"}]
pg._fill_renders()
pg.ifc_path = ifc
pg._start_read(ifc)
t0 = time.time()
while pg.data is None and time.time() - t0 < 120:
    app.processEvents(); time.sleep(0.05)
assert pg.data and len(pg.data["rooms"]) == 4 and pg.t_rooms.topLevelItemCount() == 2 and pg.t_media.topLevelItemCount() == 2
pg.room_media["ground|Lounge"] = {"images": [os.path.join(tmp, "r1.png")]}
pg.cut["ground"] = {"path": os.path.join(tmp, "cut.png"), "pairs": []}
pg.c_floor.setCurrentIndex(0)
pg._cut_floor()
pv = pg.pv_plan
pv.resize(500, 400)
x, y = pv.to_source(*[getattr(pv.to_screen(3.0, 2.0), a)() for a in ("x", "y")])
assert abs(x - 3.0) < 1e-6 and abs(y - 2.0) < 1e-6
for (mx, my), (px, py) in (((0, 0), (0, 600)), ((10, 0), (1000, 600)), ((10, 6), (1000, 0)), ((0, 6), (0, 0))):
    pg._cut_click_img(px, py)
    pg._cut_click_plan(mx, my)
assert len(pg.cut["ground"]["pairs"]) == 4
cfg = pg.config()
assert cfg["title"] == "Page House" and cfg["erf_area"] == 750 and abs(cfg["cov_max"] - 0.5) < 1e-9 and "ground" in cfg["cutaways"]
pg.out_dir = os.path.join(tmp, "made")
pg._build()
t0 = time.time()
while pg._busy and time.time() - t0 < 180:
    app.processEvents(); time.sleep(0.05)
assert pg.result and not pg.result.get("error"), pg.l_state.text()
td2 = open(os.path.join(tmp, "made", "Page House", "tour-data.js"), encoding="utf8").read()
assert "Page House" in td2 and "room-ground-lounge-1" in td2 and "cut-ground.jpg" in td2
pg._save_state()
pg2 = wtt.WebTourPage(W())
assert pg2.f_title.text() == "Page House" and len(pg2.renders) == 1 and len(pg2.cut["ground"]["pairs"]) == 4
print("web tour ok")
