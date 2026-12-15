"""Web Tour package: turns an IFC model, renders and videos into a clickable web house tour.

The result is a folder (and a zip) with index.html, tour-data.js, model.js and media/. Open index.html from a web server
(or upload the folder to any web host); it needs no other software. This module has no screen code, so it can be tested alone."""
import base64
import json
import math
import os
import re
import shutil
import subprocess
import sys
import zipfile

SCALE_MAX = 500          # model units per metre in the packed int16 mesh (precision 2 mm)
VIEW_W, VIEW_H = 4000, 3000   # the cutaway picture is shown 4:3
OUT_WORDS = re.compile(r"balcon|patio|terrace|deck|stoep|veranda|pergola|braai|porch|loggia|pool", re.I)
COVERED_WORDS = re.compile(r"covered|patio|braai|pergola|veranda|stoep|porch|loggia", re.I)
GARAGE_WORDS = re.compile(r"garage|carport", re.I)

# ---------------------------------------------------------------- colours and materials

DEFAULT_COLOURS = {
    "IfcWall": "#e8e5de", "IfcWallStandardCase": "#e8e5de", "IfcSlab": "#bfbeb9", "IfcRoof": "#4a4d52", "IfcWindow": "#9fc2d6",
    "IfcDoor": "#7a5a3c", "IfcStair": "#cfcac0", "IfcStairFlight": "#cfcac0", "IfcColumn": "#d6d2c8", "IfcBeam": "#d6d2c8",
    "IfcRailing": "#2f3236", "IfcCurtainWall": "#9fc2d6", "IfcPlate": "#9fc2d6", "IfcCovering": "#d9d6cf",
    "IfcFooting": "#a9a69e", "IfcMember": "#2f3236", "IfcSite": "#8aa06a", "IfcGeographicElement": "#8aa06a",
    "IfcBuildingElementProxy": "#c9c5bb", "IfcFurniture": "#b69a78", "IfcSanitaryTerminal": "#f2f2f2",
}
SKIP_CLASSES = {"IfcSpace", "IfcOpeningElement", "IfcAnnotation", "IfcGrid", "IfcVirtualElement", "IfcPort"}


def _hex(r, g, b):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(c * 255)))) for c in (r, g, b))


def _rgb_of(mat):
    """(r, g, b, opacity, name) out of an ifcopenshell style object; tolerant to the several shapes the library has had."""
    try:
        d = mat.diffuse
        try:
            r, g, b = d.r(), d.g(), d.b()
        except Exception:
            r, g, b = d[0], d[1], d[2]
    except Exception:
        return None
    tr = 0.0
    try:
        t = mat.transparency
        tr = float(t) if t == t else 0.0
    except Exception:
        pass
    nm = ""
    try:
        nm = str(mat.original_name() or mat.name or "")
    except Exception:
        try:
            nm = str(mat.name)
        except Exception:
            pass
    return float(r), float(g), float(b), max(0.0, min(1.0, 1.0 - tr)), nm


def texture_for(name):
    """A surface pattern the tour knows, guessed from the material's name."""
    n = (name or "").lower()
    for pat, t in (("brick", "brick"), ("tile", "tiles"), ("slate", "stone"), ("stone", "stone"), ("granite", "stone"), ("concrete", "concrete"),
                   ("plaster", "plaster"), ("render", "plaster"), ("paint", "plaster"), ("timber", "boards"), ("wood", "boards"),
                   ("board", "boards"), ("deck", "boards"), ("grass", "grass"), ("lawn", "grass"), ("soil", "earth"), ("earth", "earth"),
                   ("asphalt", "asphalt"), ("paving", "herringbone"), ("herring", "herringbone")):
        if pat in n:
            return t
    return None


def is_metal(name):
    return bool(re.search(r"metal|steel|alum|zinc|iron|ral ?\d|corrugat|ribbed|chromadek", name or "", re.I))


# ---------------------------------------------------------------- reading the IFC

def _storey_of(el):
    """The building storey an element sits in (directly, or through its parent), else None."""
    import ifcopenshell.util.element as UE
    try:
        c = UE.get_container(el)
        if c is not None and c.is_a("IfcBuildingStorey"):
            return c
    except Exception:
        pass
    try:
        p = UE.get_aggregate(el)
        while p is not None:
            if p.is_a("IfcBuildingStorey"):
                return p
            p = UE.get_aggregate(p)
    except Exception:
        pass
    return None


def _footprint(v, f):
    """Floor outline of a room from its triangles: the union of the lowest faces (shapely polygon, metres)."""
    import numpy as np
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    lo = float(v[:, 2].min())
    polys = []
    for tri in f:
        p = v[tri]
        if p[:, 2].max() - lo < 0.05:
            pl = Polygon(p[:, :2])
            if pl.is_valid and pl.area > 1e-6:
                polys.append(pl)
    if not polys:                                   # no flat floor face: use the whole shadow of the room
        for tri in f:
            pl = Polygon(v[tri][:, :2])
            if pl.is_valid and pl.area > 1e-6:
                polys.append(pl)
    if not polys:
        return None
    u = unary_union(polys).buffer(0.001).buffer(-0.001)
    if u.geom_type == "MultiPolygon":
        u = max(u.geoms, key=lambda g: g.area)
    return u.simplify(0.02)


FLOOR_CLASSES = ("IfcWall", "IfcWallStandardCase", "IfcSlab", "IfcWindow", "IfcDoor", "IfcColumn", "IfcBeam", "IfcStair", "IfcStairFlight",
                 "IfcRailing", "IfcCovering", "IfcMember", "IfcBuildingElementProxy", "IfcCurtainWall", "IfcPlate", "IfcBuildingElementPart")


def choose_levels(storeys, elems, rooms_raw):
    """The floors of the house, bottom to top, as [{"layer","name","elev","lo","storey_ids"}].
    A storey is a floor when it holds rooms or a fair share of the building; roof, site and datum storeys are not floors, and storeys
    less than 1 m apart (a lower ground floor, a landing level) are joined to their bigger neighbour. Layers: b below the ground floor,
    g ground floor, 1 first floor, 2 second floor and above."""
    cnt = {s["id"]: 0 for s in storeys}
    for e in elems:
        if e[6] in cnt and e[1] in FLOOR_CLASSES:
            cnt[e[6]] += 1
    rooms = {s["id"]: 0 for s in storeys}
    for r in rooms_raw:
        st = _storey_of(r[0])
        if st is not None and st.id() in rooms:
            rooms[st.id()] += 1
    top = max(list(cnt.values()) + [1])
    cand = []
    for s in storeys:
        if re.search(r"roof|dak|site|datum|ref", s["name"] or "", re.I):
            continue
        if rooms[s["id"]] > 0 or cnt[s["id"]] >= max(15, 0.08 * top):
            cand.append(dict(s, n=cnt[s["id"]] + 10 * rooms[s["id"]], ids=[s["id"]], lo=s["elev"]))
    if not cand:
        cand = [dict(s, n=cnt[s["id"]], ids=[s["id"]], lo=s["elev"]) for s in sorted(storeys, key=lambda x: -cnt[x["id"]])[:2]]
        cand.sort(key=lambda x: x["elev"])
    groups = []
    for c in sorted(cand, key=lambda x: x["elev"]):
        if groups and c["elev"] - groups[-1]["elev_top"] < 1.0:
            g = groups[-1]
            g["ids"] += c["ids"]
            g["lo"] = min(g["lo"], c["lo"])
            g["elev_top"] = c["elev"]
            if c["n"] > g["n"]:
                g["name"], g["elev"], g["n"] = c["name"], c["elev"], c["n"]
        else:
            groups.append(dict(c, elev_top=c["elev"]))
    # the ground floor: named ground (not lower ground), else the level closest to 0 m from above
    gi = None
    for i, g in enumerate(groups):
        if re.search(r"ground|gelyk|grond", g["name"] or "", re.I) and not re.search(r"lower|basement|kelder", g["name"] or "", re.I):
            gi = i
            break
    if gi is None:
        gi = min((i for i, g in enumerate(groups) if g["elev"] >= -0.3), key=lambda i: groups[i]["elev"], default=0)
    out = []
    for i, g in enumerate(groups):
        k = i - gi
        lay = "b" if k < 0 else "g" if k == 0 else "1" if k == 1 else "2"
        if out and out[-1]["layer"] == lay:                    # several floors above the first share one layer
            out[-1]["storey_ids"] += g["ids"]
            continue
        out.append({"layer": lay, "name": (g["name"] or "").strip() or {"b": "Lower floor", "g": "Ground floor", "1": "First floor", "2": "Second floor"}[lay],
                    "elev": g["elev"], "lo": g["lo"] - (0.4 if i else 0.0) if i else -1e9, "storey_ids": list(g["ids"])})
    for i, lv in enumerate(out):
        lv["lo"] = -1e9 if i == 0 else lv["lo"] - 0.4
    return out


def read_ifc(path, progress=None):
    """Read an IFC file. Returns {"storeys": [{"name","elev"}], "tris": {key: [array (n,3,3)]}, "rooms": [..], "bounds": (x0,y0,x1,y1)}.
    key = (layer, colour, opacity, texture, metal, glass)."""
    import numpy as np
    import ifcopenshell
    import ifcopenshell.geom
    import ifcopenshell.util.element as UE
    ifc = ifcopenshell.open(path)
    sts = [s for s in ifc.by_type("IfcBuildingStorey")]
    storeys = sorted(({"id": s.id(), "name": s.Name or s.LongName or "Level", "elev": float(s.Elevation or 0.0)} for s in sts),
                     key=lambda s: s["elev"])
    try:
        import ifcopenshell.util.unit as UU
        uscale = float(UU.calculate_unit_scale(ifc))
    except Exception:
        uscale = 1.0
    for s in storeys:
        s["elev"] *= uscale
    settings = ifcopenshell.geom.settings()
    try:
        settings.set(settings.USE_WORLD_COORDS, True)
    except Exception:
        settings.set("use-world-coords", True)
    it = ifcopenshell.geom.iterator(settings, ifc, 2)
    tris = {}
    rooms_raw = []
    house_pts = []
    elems = []
    total = len(ifc.by_type("IfcProduct"))
    n = 0
    if it.initialize():
        while True:
            n += 1
            if progress and n % 25 == 0:
                progress("Reading the model", min(0.7, n / max(total, 1) * 0.7))
            sh = it.get()
            try:
                el = ifc.by_id(sh.id)
                cls = el.is_a()
                if cls not in SKIP_CLASSES:
                    g = sh.geometry
                    v = np.array(g.verts, dtype=float).reshape(-1, 3)
                    f = np.array(g.faces, dtype=int).reshape(-1, 3)
                    mats = list(g.materials)
                    mid = np.array(g.material_ids, dtype=int) if len(g.material_ids) else np.zeros(len(f), dtype=int)
                    st = _storey_of(el)
                    elems.append((el, cls, v, f, mats, mid, st.id() if st is not None else None))
                    if st is not None and cls not in ("IfcSite", "IfcGeographicElement"):
                        house_pts.append(v)
                else:
                    if cls == "IfcSpace":
                        g = sh.geometry
                        v = np.array(g.verts, dtype=float).reshape(-1, 3)
                        f = np.array(g.faces, dtype=int).reshape(-1, 3)
                        rooms_raw.append((ifc.by_id(sh.id), v, f))
            except Exception:
                pass
            if not it.next():
                break
    if not house_pts:
        house_pts = [e[2] for e in elems]
    hp = np.vstack(house_pts) if house_pts else np.zeros((1, 3))
    bounds = (float(hp[:, 0].min()), float(hp[:, 1].min()), float(hp[:, 0].max()), float(hp[:, 1].max()))
    levels = choose_levels(storeys, elems, rooms_raw)
    by_st = {}
    for lv in levels:
        for sid in lv["storey_ids"]:
            by_st[sid] = lv
    bounds_z = [(lv["lo"], lv["layer"]) for lv in levels]          # bottom to top
    used = levels

    def layer_at(z):
        lay = bounds_z[0][1]
        for lo, l in bounds_z:
            if z >= lo:
                lay = l
        return lay

    roof_storeys = {s["id"] for s in storeys if re.search(r"roof|dak", s["name"] or "", re.I)}

    def layer_for(el, cls, st_id, zc):
        pre = str(getattr(el, "PredefinedType", "") or "")
        if cls == "IfcRoof" or (cls == "IfcSlab" and pre == "ROOF") or (cls == "IfcCovering" and pre == "ROOFING"):
            return "r"
        if cls in ("IfcSite", "IfcGeographicElement"):
            return "x"
        if st_id in roof_storeys and cls not in ("IfcWall", "IfcWallStandardCase", "IfcWindow", "IfcDoor", "IfcColumn"):
            return "r"
        if st_id is None and cls in ("IfcBuildingElementProxy", "IfcSlab", "IfcFooting", "IfcCovering", "IfcRailing", "IfcMember"):
            return "s"
        return layer_at(zc)        # by height, not by which storey the drawing program filed it under

    for el, cls, v, f, mats, mid, st_id in elems:
        if not len(f):
            continue
        zc = (float(v[:, 2].min()) + float(v[:, 2].max())) / 2.0
        lay = layer_for(el, cls, st_id, zc)
        styles = [_rgb_of(m) for m in mats]
        for k in sorted(set(mid.tolist())):
            sel = f[mid == k] if len(mid) == len(f) else f
            if not len(sel):
                continue
            st = styles[k] if 0 <= k < len(styles) else None
            if st is None:
                col, op, nm = DEFAULT_COLOURS.get(cls, "#c9c5bb"), 1.0, ""
            else:
                col, op, nm = _hex(st[0], st[1], st[2]), st[3], st[4]
            glass = cls in ("IfcWindow", "IfcCurtainWall", "IfcPlate") and op < 0.95 or (op < 0.7)
            if glass:
                op = min(op, 0.45)
            key = (lay, col, round(op, 2), texture_for(nm) if not glass else None, bool(is_metal(nm) or cls == "IfcRoof"), bool(glass))
            tris.setdefault(key, []).append(v[sel])
    # a model without any ground still needs a ground to stand on: a thin lawn plate, a little larger than the house
    need = [l for l in ("s", "x") if not any(k[0] == l for k in tris)]
    if need and used:
        gz = float(used[0]["elev"]) - 0.06
        m_ = 6.0
        X0, Y0, X1, Y1 = bounds[0] - m_, bounds[1] - m_, bounds[2] + m_, bounds[3] + m_
        quad = np.array([[[X0, Y0, gz], [X1, Y0, gz], [X1, Y1, gz]], [[X0, Y0, gz], [X1, Y1, gz], [X0, Y1, gz]]], dtype=float)
        if "s" in need:
            tris[("s", "#9db07f", 1.0, "grass", False, False)] = [quad]
        if "x" in need:
            tris[("x", "#8c7b66", 1.0, "earth", False, False)] = [quad - np.array([0, 0, 0.5])]

    # rooms
    rooms = []
    for el, v, f in rooms_raw:
        try:
            st = _storey_of(el)
            if st is None:
                p = UE.get_aggregate(el)
                st = p if p is not None and p.is_a("IfcBuildingStorey") else None
            sid = st.id() if st is not None else None
            fp = _footprint(v, f)
            if fp is None or fp.area < 0.5:
                continue
            area = None
            try:
                for qn, q in UE.get_psets(el, qtos_only=True).items():
                    for kk in ("NetFloorArea", "GrossFloorArea"):
                        if q.get(kk):
                            area = float(q[kk]) * uscale * uscale
                            break
                    if area:
                        break
            except Exception:
                pass
            nm = (getattr(el, "LongName", None) or getattr(el, "Name", None) or "Room").strip() or "Room"
            rooms.append({"name": nm, "level": (by_st[sid]["layer"] if sid in by_st else layer_at(float(v[:, 2].min()) + 0.1)),
                          "poly": [(float(x), float(y)) for x, y in list(fp.exterior.coords)[:-1]], "area": float(area or fp.area)})
        except Exception:
            continue
    return {"storeys": used, "levels": levels, "tris": tris, "rooms": rooms, "bounds": bounds, "ground_z": used[0]["elev"] if used else 0.0}


# ---------------------------------------------------------------- the packed 3D model

def pack_model(data, max_range=120.0):
    """model.js text. Coordinates become (x - OX, z, -(y - OY)) in int16 at SCALE units per metre."""
    import numpy as np
    x0, y0, x1, y1 = data["bounds"]
    ox, oy = round((x0 + x1) / 2.0, 3), round((y0 + y1) / 2.0, 3)
    ext = 1.0
    for arrs in data["tris"].values():
        for a in arrs:
            ext = max(ext, float(np.abs(a[:, 0] - ox).max()), float(np.abs(a[:, 1] - oy).max()), float(np.abs(a[:, 2]).max()))
    ext = min(ext, max_range)
    scale = int(min(SCALE_MAX, math.floor(32000.0 / ext)))
    meshes = []
    for (lay, col, op, tex, metal, glass), arrs in sorted(data["tris"].items(), key=lambda kv: (kv[0][0], kv[0][1])):
        a = np.vstack([x.reshape(-1, 3) for x in arrs])
        w = np.empty_like(a)
        w[:, 0] = a[:, 0] - ox
        w[:, 1] = a[:, 2]
        w[:, 2] = -(a[:, 1] - oy)
        q = np.clip(np.rint(w * scale), -32767, 32767).astype("<i2")
        m = {"l": lay, "c": col, "o": op, "g": glass, "p": base64.b64encode(q.tobytes()).decode("ascii")}
        if tex:
            m["t"] = tex
        if metal:
            m["mt"] = True
        meshes.append(m)
    return "window.MODEL=" + json.dumps({"scale": scale, "origin": [ox, oy], "meshes": meshes}, separators=(",", ":")) + ";\n", (ox, oy)


# ---------------------------------------------------------------- pictures and videos

def find_ffmpeg():
    p = shutil.which("ffmpeg")
    if p:
        return p
    for c in (os.path.join(os.path.dirname(sys.executable), "ffmpeg.exe"), r"C:\ffmpeg\bin\ffmpeg.exe",
              os.path.expanduser(r"~\ffmpeg\bin\ffmpeg.exe")):
        if os.path.isfile(c):
            return c
    return None


def _slug(s):
    s = re.sub(r"[^A-Za-z0-9]+", "-", str(s or "")).strip("-").lower()
    return s or "item"


def process_image(src, out_dir, name, big=2000, thumb=320):
    """Write media/<name>.jpg and media/<name>-s.jpg. Returns (src, thumb) as web paths."""
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
    a = im.copy()
    a.thumbnail((big, big), Image.LANCZOS)
    a.save(os.path.join(out_dir, name + ".jpg"), quality=85, optimize=True)
    b = im.copy()
    b.thumbnail((thumb, thumb), Image.LANCZOS)
    b.save(os.path.join(out_dir, name + "-s.jpg"), quality=78)
    return "media/%s.jpg" % name, "media/%s-s.jpg" % name


def process_video(src, out_dir, name, small=False):
    """Copy (or shrink with ffmpeg when present) a video; also write a poster. Returns dict with src/poster/small."""
    res = {}
    ff = find_ffmpeg()
    dst = os.path.join(out_dir, name + ".mp4")
    if ff:
        try:
            subprocess.run([ff, "-y", "-loglevel", "error", "-i", src, "-vf", "scale='min(1920,iw)':-2", "-c:v", "libx264", "-preset", "veryfast",
                            "-crf", "26", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an" if False else "-c:a", "aac", dst], check=True, timeout=3600)
        except Exception:
            shutil.copyfile(src, dst)
    else:
        shutil.copyfile(src, dst)
    res["src"] = "media/%s.mp4" % name
    try:
        import cv2
        cap = cv2.VideoCapture(src)
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        cap.set(cv2.CAP_PROP_POS_FRAMES, min(max(n // 10, 0), max(n - 1, 0)))
        ok, fr = cap.read()
        res["duration"] = (n / float(cap.get(cv2.CAP_PROP_FPS) or 25.0)) if n else 0.0
        cap.release()
        if ok:
            h, w = fr.shape[:2]
            k = min(1.0, 1600.0 / max(w, 1))
            fr = cv2.resize(fr, (int(w * k), int(h * k)))
            cv2.imwrite(os.path.join(out_dir, name + ".jpg"), fr, [cv2.IMWRITE_JPEG_QUALITY, 82])
            res["poster"] = "media/%s.jpg" % name
    except Exception:
        pass
    if small and ff:
        sm = os.path.join(out_dir, name + "-m.mp4")
        try:
            subprocess.run([ff, "-y", "-loglevel", "error", "-i", src, "-vf", "scale=960:-2", "-c:v", "libx264", "-preset", "veryfast", "-crf", "30",
                            "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an", sm], check=True, timeout=3600)
            res["small"] = "media/%s-m.mp4" % name
        except Exception:
            pass
    return res


def fit_43(src, out_path):
    """Save the cutaway picture on a 4:3 canvas. Returns (offset_x, offset_y, canvas_w, canvas_h, original_w, original_h) in pixels."""
    from PIL import Image
    im = Image.open(src).convert("RGB")
    w, h = im.size
    cw = max(w, int(math.ceil(h * 4 / 3.0)))
    ch = int(round(cw * 3 / 4.0))
    ch = max(ch, h)
    cw = int(round(ch * 4 / 3.0)) if ch * 4 / 3.0 >= w else cw
    canvas = Image.new("RGB", (cw, ch), (255, 255, 255))
    ox, oy = (cw - w) // 2, (ch - h) // 2
    canvas.paste(im, (ox, oy))
    if cw > 2400:
        canvas = canvas.resize((2400, int(round(2400 * ch / cw))), Image.LANCZOS)
        k = 2400.0 / cw
        ox, oy, cw, ch = ox * k, oy * k, 2400, canvas.size[1]
        canvas.save(out_path, quality=86, optimize=True)
        return ox, oy, cw, ch, w * k, h * k
    canvas.save(out_path, quality=86, optimize=True)
    return ox, oy, cw, ch, w, h


def homography(pairs):
    """Map model metres to picture pixels. pairs = [((x, y) in model metres, (px, py) in picture pixels), ...] (4 or more)."""
    import numpy as np
    import cv2
    src = np.array([p[0] for p in pairs], dtype=np.float32)
    dst = np.array([p[1] for p in pairs], dtype=np.float32)
    if len(pairs) < 4:
        raise ValueError("Click at least 4 matching points.")
    H, _ = cv2.findHomography(src, dst, cv2.RANSAC if len(pairs) > 4 else 0, 6.0)
    if H is None:
        raise ValueError("Those points do not line up. Pick corners that are far apart.")
    return H


def apply_h(H, pts):
    import numpy as np
    a = np.array([[p[0], p[1], 1.0] for p in pts]).T
    b = H @ a
    return [(float(b[0, i] / b[2, i]), float(b[1, i] / b[2, i])) for i in range(len(pts))]


# ---------------------------------------------------------------- numbers

def areas_from_rooms(rooms, cfg, levels=None):
    """Floors, garage and facts for the Areas tab, taken from the room names and sizes. levels = [{"layer","name"}] bottom to top."""
    ids = {"b": "lower", "g": "ground", "1": "first", "2": "second"}
    levels = levels or [{"layer": "g", "name": "Ground floor"}, {"layer": "1", "name": "First floor"}]
    floors = {lv["layer"]: {"id": ids[lv["layer"]], "name": lv["name"], "inside": 0.0, "covered": 0.0, "open": 0.0} for lv in levels}
    garage = 0.0
    garages = 0
    beds = baths = wcs = balc = 0
    for r in rooms:
        f = floors.get(r["level"]) or floors[levels[-1]["layer"]]
        nm = r["name"]
        if re.search(r"\bpool\b", nm, re.I):
            continue
        if OUT_WORDS.search(nm):
            f["covered" if COVERED_WORDS.search(nm) and not re.search(r"open", nm, re.I) else "open"] += r["area"]
            if re.search(r"balcon", nm, re.I):
                balc += 1
        else:
            f["inside"] += r["area"]
            if GARAGE_WORDS.search(nm):
                garage += r["area"]
                garages += 1
        if re.search(r"bed(room)?\b|\bmaster\b|\bmain bed", nm, re.I) and not re.search(r"bath|en-?suite|dress", nm, re.I):
            beds += 1
        elif re.search(r"bath|en-?suite|shower", nm, re.I):
            baths += 1
        elif re.search(r"\bwc\b|toilet|guest t", nm, re.I):
            wcs += 1
    for f in floors.values():
        for k in ("inside", "covered", "open"):
            f[k] = round(f[k], 2)
    order = ["g", "1", "2", "b"]                       # the ground floor first: the coverage figure is taken from it
    fl = [floors[k] for k in order if k in floors]
    facts = []
    for v, t in ((beds, "Bedrooms"), (baths, "Bathrooms"), (wcs, "Guest toilets"), (garages, "Garages" if garages > 1 else "Garage"), (balc, "Balconies")):
        if v:
            facts.append([v, t])
    for line in cfg.get("extra_facts", []) or []:
        facts.append(line)
    return {"erf": float(cfg.get("erf_area") or 0) or 1.0, "covMax": float(cfg.get("cov_max") or 0.5), "farMax": float(cfg.get("far_max") or 0.5),
            "garage": round(garage, 2), "revision": cfg.get("revision") or "", "floors": fl, "facts": facts,
            "sources": cfg.get("sources") or "Floor areas are measured from the 3D model. Final figures are subject to approval."}


# ---------------------------------------------------------------- the package

def _assets():
    import web_tour_assets as A
    return A


def build_package(cfg, ifc_path, out_dir, progress=None, data=None):
    """cfg keys: title, subtitle, firm, erf_label, erf_area, cov_max, far_max, revision, sources, logo,
       renders [{path,title}], room_media {"ground|Kitchen": {"images":[paths], "video": path}}, film {path, chapters:[[sec,name]]},
       cutaways {"ground": {"path": png, "pairs": [((x,y),(px,py))...]}}, clips {"ground|Kitchen": path}.
    Returns {"folder","zip","rooms","tris"}."""
    def say(t, f):
        if progress:
            progress(t, f)
    A = _assets()
    os.makedirs(os.path.join(out_dir, "media"), exist_ok=True)
    media = os.path.join(out_dir, "media")
    if data is None:
        say("Reading the IFC model", 0.02)
        data = read_ifc(ifc_path, progress)
    say("Packing the 3D model", 0.75)
    model_js, (ox, oy) = pack_model(data)
    levels = []
    ids = {"b": "lower", "g": "ground", "1": "first", "2": "second"}
    for lv in data["levels"]:
        lay = lv["layer"]
        nm = (cfg.get("level_names") or {}).get(lay) or lv["name"]
        rs = [r for r in data["rooms"] if r["level"] == lay]
        rooms = []
        for r in sorted(rs, key=lambda x: -x["area"]):
            poly = [[round(x, 3), round(-y, 3)] for x, y in r["poly"]]
            key = ids[lay] + "|" + r["name"]
            rooms.append((key, {"id": _slug(r["name"]) + "-" + str(len(rooms)), "name": r["name"], "area": round(r["area"], 1), "poly": poly, "images": []}, r))
        levels.append({"id": ids[lay], "name": nm, "z": round(lv["elev"], 3), "rooms": rooms, "layer": lay})
    # room pictures and clips
    say("Preparing pictures", 0.8)
    rm_media = cfg.get("room_media") or {}
    for lv in levels:
        for key, rm, raw in lv["rooms"]:
            m = rm_media.get(key) or {}
            imgs = []
            for i, p in enumerate(m.get("images") or []):
                s, _t = process_image(p, media, "room-%s-%s-%d" % (lv["id"], _slug(raw["name"]), i + 1))
                imgs.append(s)
            if imgs:
                rm["images"] = imgs
            if m.get("video"):
                v = process_video(m["video"], media, "clip-%s-%s" % (lv["id"], _slug(raw["name"])))
                rm["clip"] = v.get("src")
                rm["video"] = v.get("src")
                if v.get("poster"):
                    rm["poster"] = v["poster"]
    # cutaway pictures
    for lv in levels:
        cu = (cfg.get("cutaways") or {}).get(lv["id"])
        if not cu or not cu.get("path") or not cu.get("pairs"):
            continue
        say("Fitting the %s cutaway" % lv["name"].lower(), 0.86)
        fn = "cut-%s.jpg" % lv["id"]
        ox_, oy_, cw, ch, w0, h0 = fit_43(cu["path"], os.path.join(media, fn))
        H = homography([((a[0], a[1]), (b[0] + ox_ * 0, b[1] + oy_ * 0)) for a, b in cu["pairs"]])
        for key, rm, raw in lv["rooms"]:
            pts = apply_h(H, raw["poly"])
            sp = [[round((x + ox_) / cw, 4), round((y + oy_) / ch, 4)] for x, y in pts]
            if all(-0.2 <= p[0] <= 1.2 and -0.2 <= p[1] <= 1.2 for p in sp):
                rm["spot"] = sp
                rm["hull"] = sp
        lv["plan"] = "media/" + fn
    final_levels = []
    for lv in levels:
        d = {"id": lv["id"], "name": lv["name"], "layer": lv["layer"], "z": lv["z"], "rooms": [rm for _k, rm, _r in lv["rooms"]]}
        if lv.get("plan"):
            d["plan"] = lv["plan"]
        final_levels.append(d)
    # renders gallery
    ext = []
    for i, r in enumerate(cfg.get("renders") or []):
        s, t = process_image(r["path"], media, "render-%02d-%s" % (i + 1, _slug(r.get("title") or "render")))
        e = {"title": r.get("title") or "Render %d" % (i + 1), "src": s, "thumb": t}
        ext.append(e)
    tour = {"title": cfg.get("title") or "House tour", "subtitle": cfg.get("subtitle") or "", "exterior": ext, "levels": final_levels}
    allrooms = [{"name": r["name"], "level": r["level"], "area": r["area"]} for r in data["rooms"]]
    ar = areas_from_rooms(allrooms, cfg, [{"layer": lv["layer"], "name": lv["name"]} for lv in levels])
    ar["roof"] = round(cfg.get("roof_area") or 0, 1) or None
    tour["areas"] = ar
    film = cfg.get("film")
    if film and film.get("path"):
        say("Preparing the film", 0.92)
        v = process_video(film["path"], media, "film", small=True)
        fm = {"src": v["src"], "chapters": film.get("chapters") or [[0, "Start"]]}
        if v.get("poster"):
            fm["poster"] = v["poster"]
        if v.get("small"):
            fm["small"] = v["small"]
        tour["film"] = fm
    say("Writing the web pages", 0.96)
    html = A.template_html()
    esc = lambda s: (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    firm = cfg.get("firm") or ""
    parts = firm.split(" ", 1)
    html = (html.replace("__TITLE__", esc(tour["title"])).replace("__SUB__", esc(tour["subtitle"])).replace("__FIRM__", esc(firm))
            .replace("__FIRM1__", esc(parts[0])).replace("__FIRM2__", esc(parts[1] if len(parts) > 1 else ""))
            .replace("__ERF__", esc(" · " + cfg["erf_label"]) if cfg.get("erf_label") else ""))
    with open(os.path.join(out_dir, "index.html"), "w", encoding="utf8") as fh:
        fh.write(html)
    with open(os.path.join(out_dir, "tour-data.js"), "w", encoding="utf8") as fh:
        fh.write("window.TOUR = " + json.dumps(tour, indent=1, ensure_ascii=False) + ";\n")
    with open(os.path.join(out_dir, "model.js"), "w", encoding="utf8") as fh:
        fh.write(model_js)
    for nm, raw in A.fonts().items():
        with open(os.path.join(media, nm), "wb") as fh:
            fh.write(raw)
    logo = cfg.get("logo")
    if logo and os.path.isfile(logo):
        from PIL import Image
        im = Image.open(logo).convert("RGBA")
        im.thumbnail((256, 256), Image.LANCZOS)
        im.save(os.path.join(media, "mcp-mark.png"))
    else:
        with open(os.path.join(media, "mcp-mark.png"), "wb") as fh:
            fh.write(A.logo())
    zpath = os.path.join(os.path.dirname(os.path.abspath(out_dir)), os.path.basename(os.path.abspath(out_dir)) + ".zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for root, _d, files in os.walk(out_dir):
            for f in files:
                full = os.path.join(root, f)
                z.write(full, os.path.relpath(full, out_dir))
    say("Done", 1.0)
    return {"folder": out_dir, "zip": zpath, "rooms": len(data["rooms"]), "tris": sum(len(a) for v in data["tris"].values() for a in v)}



# ---------------------------------------------------------------- a separate process, so the program never freezes

def worker_main(inpath, outpath):
    """Runs in its own process (mot_xa_energy.py --tour-worker in, out). Reads the request, does the job, writes the answer."""
    import pickle
    import traceback
    with open(inpath, "rb") as fh:
        req = pickle.load(fh)
    prog = req.get("progress_file")

    def say(t, f):
        try:
            with open(prog, "w", encoding="utf8") as fh:
                json.dump([t, f], fh)
        except Exception:
            pass
    try:
        if req["op"] == "read":
            res = {"ok": read_ifc(req["ifc"], say)}
        else:
            res = {"ok": build_package(req["cfg"], req["ifc"], req["out"], say)}
    except Exception as ex:
        res = {"error": "%s: %s" % (type(ex).__name__, ex), "trace": traceback.format_exc()[-800:]}
    with open(outpath, "wb") as fh:
        pickle.dump(res, fh)


def run_isolated(op, progress=None, timeout=1800, **kw):
    """Do read_ifc / build_package in a separate process and return its answer. Raises RuntimeError with a plain message."""
    import pickle
    import tempfile
    import time
    d = tempfile.mkdtemp(prefix="webtour_")
    inp, out, prog = os.path.join(d, "in.pkl"), os.path.join(d, "out.pkl"), os.path.join(d, "progress.json")
    kw["op"], kw["progress_file"] = op, prog
    with open(inp, "wb") as fh:
        pickle.dump(kw, fh)
    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "--tour-worker", inp, out]
    else:
        cmd = [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "mot_xa_energy.py"), "--tour-worker", inp, out]
    flags = {"creationflags": 0x08000000} if os.name == "nt" else {}
    errf = open(os.path.join(d, "err.txt"), "wb")
    pr = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=errf, **flags)
    t0 = time.time()
    last = None
    while pr.poll() is None:
        if time.time() - t0 > timeout:
            pr.kill()
            raise RuntimeError("This took too long and was stopped. The rest of the program is fine.")
        try:
            with open(prog, encoding="utf8") as fh:
                cur = json.load(fh)
            if cur != last and progress:
                progress(cur[0], cur[1])
            last = cur
        except Exception:
            pass
        time.sleep(0.3)
    errf.close()
    try:
        with open(out, "rb") as fh:
            res = pickle.load(fh)
    except Exception:
        tail = ""
        try:
            tail = open(os.path.join(d, "err.txt"), errors="replace").read()[-300:]
        except Exception:
            pass
        raise RuntimeError("The model reader stopped without an answer (code %s). %s" % (pr.returncode, tail))
    shutil.rmtree(d, ignore_errors=True)
    if "error" in res:
        raise RuntimeError(res["error"])
    return res["ok"]

if __name__ == "__main__":      # python web_tour_pack.py model.ifc out_folder "Title"
    if len(sys.argv) < 3:
        print("usage: web_tour_pack.py model.ifc out_folder [title]")
        sys.exit(1)
    print(build_package({"title": sys.argv[3] if len(sys.argv) > 3 else "House tour"}, sys.argv[1], sys.argv[2]))
