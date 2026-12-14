"""Web Tour: feed in the IFC model, the renders and the film, and get the clickable web house tour (folder + zip).

The heavy work is in web_tour_pack.py; this page only collects the files, lets you match the cutaway pictures to the plan and starts the build."""
import functools
import http.server
import json
import os
import re
import socketserver
import threading

from PySide6.QtCore import QPointF, QRectF, Qt, QUrl, Signal
from PySide6.QtGui import QBrush, QColor, QDesktopServices, QFont, QImage, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QSizePolicy, QTabWidget,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from tool_base import tools_dir

RED = "#C8102E"
IMG_FILTER = "Pictures (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff)"
VID_FILTER = "Videos (*.mp4 *.mov *.m4v *.webm *.avi *.mkv)"


def state_file():
    d = os.path.join(tools_dir(), "webtour")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "state.json")


def parse_chapters(text):
    """'0:00 Sunset' lines -> [[seconds, name], ...]. Accepts 1:05, 65, 0:01:05."""
    out = []
    for line in (text or "").splitlines():
        m = re.match(r"^\s*(?:(\d+):)?(\d+)(?::(\d+))?(?:\.\d+)?\s+(.+?)\s*$", line)
        if not m:
            continue
        a, b, c, name = m.groups()
        if c is not None:
            sec = int(a or 0) * 3600 + int(b) * 60 + int(c)
        elif a is not None:
            sec = int(a) * 60 + int(b)
        else:
            sec = int(b)
        out.append([sec, name])
    return out


class _TourHandler(http.server.SimpleHTTPRequestHandler):
    """Serves the tour folder. Knows the right types for .js and the film (Windows can map .js to text/plain) and answers Range requests, so the film can be skipped through."""
    extensions_map = dict(http.server.SimpleHTTPRequestHandler.extensions_map, **{
        ".js": "text/javascript", ".mjs": "text/javascript", ".json": "application/json", ".woff2": "font/woff2", ".mp4": "video/mp4",
        ".jpg": "image/jpeg", ".png": "image/png", ".html": "text/html; charset=utf-8", "": "application/octet-stream"})

    def log_message(self, *a, **k):
        pass

    def end_headers(self):
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
        rng = self.headers.get("Range")
        path = self.translate_path(self.path.split("?", 1)[0])
        m = re.match(r"bytes=(\d*)-(\d*)$", rng or "")
        if not m or not os.path.isfile(path):
            return super().do_GET()
        size = os.path.getsize(path)
        a, b = m.groups()
        start = int(a) if a else max(size - int(b or 0), 0)
        end = min(int(b), size - 1) if (a and b) else size - 1
        if start >= size or start > end:
            self.send_error(416)
            return
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        self.send_header("Content-Length", str(end - start + 1))
        self.end_headers()
        try:
            with open(path, "rb") as fh:
                fh.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = fh.read(min(65536, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass


class PickView(QWidget):
    """Shows a picture or the room outlines; a click reports the spot in picture pixels or model metres. Numbered markers show the matched points."""
    clicked = Signal(float, float)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(320, 260)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.img = None
        self.polys = []          # [(name, [(x, y)])] in model metres
        self.marks = []          # [(x, y)] in source coordinates
        self.pending = None
        self._t = None

    def set_image(self, path):
        self.img = QImage(path) if path else None
        self.polys = []
        self.marks = []
        self.update()

    def set_polys(self, polys):
        self.img = None
        self.polys = polys
        self.marks = []
        self.update()

    def _bounds(self):
        if self.img is not None and not self.img.isNull():
            return 0.0, 0.0, float(self.img.width()), float(self.img.height())
        xs = [p[0] for _n, poly in self.polys for p in poly]
        ys = [p[1] for _n, poly in self.polys for p in poly]
        if not xs:
            return 0.0, 0.0, 1.0, 1.0
        return min(xs), min(ys), max(xs), max(ys)

    def _tf(self):
        x0, y0, x1, y1 = self._bounds()
        w, h = max(x1 - x0, 1e-6), max(y1 - y0, 1e-6)
        pad = 10.0
        k = min((self.width() - 2 * pad) / w, (self.height() - 2 * pad) / h)
        ox = (self.width() - w * k) / 2.0
        oy = (self.height() - h * k) / 2.0
        flip = self.img is None          # the plan is drawn with north up
        return x0, y0, y1, k, ox, oy, flip

    def to_screen(self, x, y):
        x0, y0, y1, k, ox, oy, flip = self._tf()
        return QPointF(ox + (x - x0) * k, oy + ((y1 - y) if flip else (y - y0)) * k)

    def to_source(self, sx, sy):
        x0, y0, y1, k, ox, oy, flip = self._tf()
        x = x0 + (sx - ox) / k
        y = (y1 - (sy - oy) / k) if flip else (y0 + (sy - oy) / k)
        return x, y

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and (self.polys or self.img is not None):
            x, y = self.to_source(e.position().x(), e.position().y())
            self.clicked.emit(x, y)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#f4f2ee"))
        if self.img is not None and not self.img.isNull():
            a = self.to_screen(0, 0)
            b = self.to_screen(self.img.width(), self.img.height())
            p.drawImage(QRectF(a, b), self.img)
        for name, poly in self.polys:
            pg = QPolygonF([self.to_screen(x, y) for x, y in poly])
            p.setPen(QPen(QColor("#555"), 1))
            p.setBrush(QBrush(QColor(200, 16, 46, 28)))
            p.drawPolygon(pg)
            c = pg.boundingRect().center()
            p.setPen(QColor("#333"))
            f = QFont(p.font())
            f.setPointSize(8)
            p.setFont(f)
            p.drawText(QRectF(c.x() - 60, c.y() - 8, 120, 16), Qt.AlignmentFlag.AlignCenter, name)
        if not self.polys and self.img is None:
            p.setPen(QColor("#999"))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Nothing to show yet")
        for i, (x, y) in enumerate(self.marks):
            c = self.to_screen(x, y)
            p.setPen(QPen(QColor("white"), 2))
            p.setBrush(QBrush(QColor(RED)))
            p.drawEllipse(c, 9, 9)
            p.setPen(QColor("white"))
            p.drawText(QRectF(c.x() - 9, c.y() - 9, 18, 18), Qt.AlignmentFlag.AlignCenter, str(i + 1))
        p.end()


class WebTourPage(QWidget):
    progress = Signal(str, float)
    built = Signal(object)
    model_read = Signal(object, str)

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.data = None                 # what read_ifc returned
        self.ifc_path = ""
        self.renders = []                # [{"path","title"}]
        self.room_media = {}             # "ground|Kitchen" -> {"images": [..], "video": path}
        self.cut = {"ground": {"path": "", "pairs": []}, "first": {"path": "", "pairs": []}}
        self.logo = ""
        self.film_path = ""
        self.out_dir = ""
        self.result = None
        self._server = None
        self._busy = False
        self._reading = False
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        b = QPushButton("‹  Home")
        b.clicked.connect(lambda _c=False: self.win.main_tabs.setCurrentIndex(self.win.launcher_idx[0]))
        top.addWidget(b)
        top.addWidget(QLabel("<span style='font-size:18px;font-weight:700;'>Web Tour</span><br>Feed in the IFC model, renders and film. "
                             "Get the clickable web house tour, ready to upload."), 1)
        v.addLayout(top)
        self.tabs = QTabWidget()
        v.addWidget(self.tabs, 1)
        for title, make in (("1  Project", self._project_tab), ("2  Model", self._model_tab), ("3  Renders and film", self._media_tab),
                            ("4  Rooms", self._rooms_tab), ("5  Cutaways", self._cut_tab), ("6  Build", self._build_tab)):
            self.tabs.addTab(make(), title)
        self.progress.connect(self._on_progress)
        self.built.connect(self._on_built)
        self.model_read.connect(self._on_model)
        self._load_state()

    # ------------------------------------------------------------ small helpers
    def _row(self, layout, *widgets):
        r = QHBoxLayout()
        for w in widgets:
            r.addWidget(w)
        layout.addLayout(r)
        return r

    def _btn(self, text, fn, primary=False):
        b = QPushButton(text)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.clicked.connect(lambda _c=False: fn())
        if primary:
            b.setStyleSheet("QPushButton{background:%s;color:white;font-weight:700;padding:8px 16px;border-radius:4px;}" % RED)
        return b

    # ------------------------------------------------------------ 1 project
    def _project_tab(self):
        w = QWidget()
        f = QFormLayout(w)
        self.f_title = QLineEdit()
        self.f_title.setPlaceholderText("Fernwood 66")
        self.f_sub = QLineEdit()
        self.f_sub.setPlaceholderText("Fernwood Estate, Knysna · Proposed new house")
        self.f_firm = QLineEdit("MCP Architecture & Interiors")
        self.f_erf = QLineEdit()
        self.f_erf.setPlaceholderText("Erf 15339")
        self.f_erfm2 = QLineEdit()
        self.f_erfm2.setPlaceholderText("Stand size in m², for example 1133")
        self.f_cov = QLineEdit("50")
        self.f_far = QLineEdit("0.5")
        self.f_roof = QLineEdit()
        self.f_roof.setPlaceholderText("Optional, in m²")
        self.f_rev = QLineEdit()
        self.f_rev.setPlaceholderText("Preliminary design · Rev 3 drawings")
        self.f_src = QPlainTextEdit()
        self.f_src.setPlaceholderText("Where the numbers come from, and the small print (shown at the bottom of the Areas tab).")
        self.f_src.setFixedHeight(70)
        self.f_logo = QLabel("MCP mark (default)")
        lb = self._btn("Choose a logo...", self._pick_logo)
        lr = QHBoxLayout()
        lr.addWidget(self.f_logo, 1)
        lr.addWidget(lb)
        for lab, wd in (("Project name", self.f_title), ("Place and description", self.f_sub), ("Firm", self.f_firm), ("Erf / stand label", self.f_erf),
                        ("Stand size (m²)", self.f_erfm2), ("Coverage limit (%)", self.f_cov), ("Floor area ratio limit", self.f_far),
                        ("Roof area (m²)", self.f_roof), ("Revision line", self.f_rev), ("Notes and sources", self.f_src)):
            f.addRow(lab, wd)
        f.addRow("Logo", lr)
        for e in (self.f_title, self.f_sub, self.f_firm, self.f_erf, self.f_erfm2, self.f_cov, self.f_far, self.f_roof, self.f_rev):
            e.textChanged.connect(self._save_state)
        self.f_src.textChanged.connect(self._save_state)
        return w

    def _pick_logo(self):
        p, _ = QFileDialog.getOpenFileName(self, "Logo", "", IMG_FILTER)
        if p:
            self.logo = p
            self.f_logo.setText(os.path.basename(p))
            self._save_state()

    # ------------------------------------------------------------ 2 model
    def _model_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        self.l_ifc = QLabel("No model chosen yet.")
        self.l_ifc.setWordWrap(True)
        self._row(v, self._btn("Choose the IFC file...", self._pick_ifc, True), self.l_ifc)
        self.l_model = QLabel("Save the IFC from ArchiCAD with the colours and rooms (zones) included. The tour reads the walls, floors, roof, "
                              "windows, doors and the rooms from it.")
        self.l_model.setWordWrap(True)
        v.addWidget(self.l_model)
        self.t_rooms = QTreeWidget()
        self.t_rooms.setHeaderLabels(["Floor / room", "m²"])
        self.t_rooms.setColumnWidth(0, 360)
        v.addWidget(self.t_rooms, 1)
        return w

    def _pick_ifc(self):
        p, _ = QFileDialog.getOpenFileName(self, "IFC model", "", "IFC (*.ifc *.ifczip)")
        if p:
            self.ifc_path = p
            self._start_read(p)
            self._save_state()

    def _start_read(self, p):
        if self._reading:
            return
        self._reading = True
        self.l_ifc.setText(p)
        self.l_model.setText("Reading the model... a minute for a big house.")
        self.data = None
        self.t_rooms.clear()

        def work():
            try:
                import web_tour_pack as wt
                d = wt.run_isolated("read", ifc=p, progress=lambda a, b: self.progress.emit(a, b))
                self.model_read.emit(d, "")
            except Exception as ex:
                self.model_read.emit(None, "%s: %s" % (type(ex).__name__, ex))
        threading.Thread(target=work, daemon=True).start()

    def showEvent(self, e):
        super().showEvent(e)
        if self.ifc_path and self.data is None and not self._reading and os.path.isfile(self.ifc_path):
            self._start_read(self.ifc_path)

    def _on_model(self, d, err):
        self._reading = False
        if d is None:
            self.l_model.setText("Could not read that file: %s" % err)
            return
        self.data = d
        st = d["storeys"]
        self.l_model.setText("Read %d floor(s), %d rooms and %d coloured surfaces. Floors: %s." % (
            len(st), len(d["rooms"]), len(d["tris"]), ", ".join("%s (%.2f m)" % (s["name"], s["elev"]) for s in st)))
        if not d["rooms"]:
            self.l_model.setText(self.l_model.text() + "\n\nNO ROOMS in this file. In ArchiCAD, switch the Zone layer on and tick Zones in the IFC export, then save the IFC again. "
                                 "The 3D house still builds, but the room names, sizes and the Areas tab will be empty.")
        self._fill_rooms()
        self._fill_cut_polys()

    def _level_id(self, lay):
        return "ground" if lay == "g" else "first"

    def _fill_rooms(self):
        self.t_rooms.clear()
        if not self.data:
            return
        for lay, nm in (("g", "Ground floor"), ("1", "First floor")):
            rs = [r for r in self.data["rooms"] if r["level"] == lay]
            if not rs:
                continue
            top = QTreeWidgetItem([nm, ""])
            top.setFlags(top.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            self.t_rooms.addTopLevelItem(top)
            for r in sorted(rs, key=lambda x: -x["area"]):
                it = QTreeWidgetItem([r["name"], "%.1f" % r["area"]])
                it.setData(0, Qt.ItemDataRole.UserRole, self._level_id(lay) + "|" + r["name"])
                top.addChild(it)
            top.setExpanded(True)
        self._fill_room_media()

    # ------------------------------------------------------------ 3 renders and film
    def _media_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(QLabel("<b>Exterior renders</b> (in the order they appear in the gallery). Double-click a name to rename it."))
        self.l_renders = QListWidget()
        self.l_renders.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed)
        self.l_renders.itemChanged.connect(self._render_renamed)
        v.addWidget(self.l_renders, 1)
        self._row(v, self._btn("Add renders...", self._add_renders, True), self._btn("Move up", lambda: self._move_render(-1)),
                  self._btn("Move down", lambda: self._move_render(1)), self._btn("Remove", self._del_render))
        v.addWidget(QLabel("<b>Film</b> (the animation shown on the Film tab)"))
        self.l_film = QLabel("No film chosen.")
        self._row(v, self._btn("Choose the animation...", self._pick_film), self.l_film)
        self.f_chap = QPlainTextEdit()
        self.f_chap.setPlaceholderText("Chapters, one per line:\n0:00 Sunset\n0:07 The fynbos\n0:11 Arrival")
        self.f_chap.setFixedHeight(100)
        self.f_chap.textChanged.connect(self._save_state)
        v.addWidget(self.f_chap)
        return w

    def _add_renders(self):
        ps, _ = QFileDialog.getOpenFileNames(self, "Renders", "", IMG_FILTER)
        for p in ps:
            t = re.sub(r"[_\-]+", " ", os.path.splitext(os.path.basename(p))[0]).strip().capitalize()
            self.renders.append({"path": p, "title": t})
        self._fill_renders()
        self._save_state()

    def _fill_renders(self):
        self.l_renders.blockSignals(True)
        self.l_renders.clear()
        for r in self.renders:
            it = QListWidgetItem(r["title"])
            it.setToolTip(r["path"])
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsEditable)
            self.l_renders.addItem(it)
        self.l_renders.blockSignals(False)

    def _render_renamed(self, it):
        i = self.l_renders.row(it)
        if 0 <= i < len(self.renders):
            self.renders[i]["title"] = it.text().strip() or self.renders[i]["title"]
            self._save_state()

    def _move_render(self, d):
        i = self.l_renders.currentRow()
        j = i + d
        if i < 0 or not (0 <= j < len(self.renders)):
            return
        self.renders[i], self.renders[j] = self.renders[j], self.renders[i]
        self._fill_renders()
        self.l_renders.setCurrentRow(j)
        self._save_state()

    def _del_render(self):
        i = self.l_renders.currentRow()
        if 0 <= i < len(self.renders):
            del self.renders[i]
            self._fill_renders()
            self._save_state()

    def _pick_film(self):
        p, _ = QFileDialog.getOpenFileName(self, "Animation", "", VID_FILTER)
        if p:
            self.film_path = p
            self.l_film.setText(os.path.basename(p))
            self._save_state()

    # ------------------------------------------------------------ 4 rooms
    def _rooms_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(QLabel("Pick a room and add the render(s) of it, or a video clip. Clicking a room in the tour then shows them. "
                           "The list fills in after the model is read."))
        self.t_media = QTreeWidget()
        self.t_media.setHeaderLabels(["Room", "Pictures", "Clip"])
        self.t_media.setColumnWidth(0, 300)
        self.t_media.setColumnWidth(1, 90)
        v.addWidget(self.t_media, 1)
        self._row(v, self._btn("Add pictures to the room...", self._room_pics, True), self._btn("Set video clip...", self._room_clip),
                  self._btn("Clear the room", self._room_clear))
        return w

    def _fill_room_media(self):
        self.t_media.clear()
        if not self.data:
            return
        for lay, nm in (("g", "Ground floor"), ("1", "First floor")):
            rs = [r for r in self.data["rooms"] if r["level"] == lay]
            if not rs:
                continue
            top = QTreeWidgetItem([nm])
            top.setFlags(top.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            self.t_media.addTopLevelItem(top)
            for r in sorted(rs, key=lambda x: -x["area"]):
                key = self._level_id(lay) + "|" + r["name"]
                it = QTreeWidgetItem([r["name"]])
                it.setData(0, Qt.ItemDataRole.UserRole, key)
                top.addChild(it)
                self._room_item_text(it, key)
            top.setExpanded(True)

    def _room_item_text(self, it, key):
        m = self.room_media.get(key) or {}
        it.setText(1, str(len(m.get("images") or [])) if m.get("images") else "")
        it.setText(2, os.path.basename(m["video"]) if m.get("video") else "")

    def _cur_room(self):
        it = self.t_media.currentItem()
        k = it.data(0, Qt.ItemDataRole.UserRole) if it is not None else None
        return (it, k) if k else (None, None)

    def _room_pics(self):
        it, k = self._cur_room()
        if not k:
            QMessageBox.information(self, "Web Tour", "Pick a room in the list first.")
            return
        ps, _ = QFileDialog.getOpenFileNames(self, "Pictures of " + it.text(0), "", IMG_FILTER)
        if ps:
            self.room_media.setdefault(k, {}).setdefault("images", []).extend(ps)
            self._room_item_text(it, k)
            self._save_state()

    def _room_clip(self):
        it, k = self._cur_room()
        if not k:
            QMessageBox.information(self, "Web Tour", "Pick a room in the list first.")
            return
        p, _ = QFileDialog.getOpenFileName(self, "Clip of " + it.text(0), "", VID_FILTER)
        if p:
            self.room_media.setdefault(k, {})["video"] = p
            self._room_item_text(it, k)
            self._save_state()

    def _room_clear(self):
        it, k = self._cur_room()
        if k:
            self.room_media.pop(k, None)
            self._room_item_text(it, k)
            self._save_state()

    # ------------------------------------------------------------ 5 cutaways
    def _cut_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(QLabel("Optional. Choose the cutaway render of a floor, then match at least 4 corners: click a corner on the picture (left), "
                           "then the same corner on the plan (right). Spread the points out. Without a cutaway the floor tab shows the 3D model."))
        self.c_floor = QComboBox()
        self.c_floor.addItems(["Ground floor", "First floor"])
        self.c_floor.currentIndexChanged.connect(self._cut_floor)
        self._row(v, self.c_floor, self._btn("Choose the cutaway picture...", self._cut_pick, True), self._btn("Undo last point", self._cut_undo),
                  self._btn("Clear points", self._cut_clear))
        row = QHBoxLayout()
        self.pv_img = PickView()
        self.pv_plan = PickView()
        row.addWidget(self.pv_img, 1)
        row.addWidget(self.pv_plan, 1)
        v.addLayout(row, 1)
        self.l_cut = QLabel("")
        v.addWidget(self.l_cut)
        self._cut_a = None
        self.pv_img.clicked.connect(self._cut_click_img)
        self.pv_plan.clicked.connect(self._cut_click_plan)
        return w

    def _cut_id(self):
        return "ground" if self.c_floor.currentIndex() == 0 else "first"

    def _cut_floor(self):
        cid = self._cut_id()
        self.pv_img.set_image(self.cut[cid]["path"])
        self._fill_cut_polys()
        self.pv_img.marks = [b for _a, b in self.cut[cid]["pairs"]]
        self.pv_plan.marks = [a for a, _b in self.cut[cid]["pairs"]]
        self._cut_a = None
        self._cut_msg()

    def _fill_cut_polys(self):
        if not self.data:
            self.pv_plan.set_polys([])
            return
        lay = "g" if self._cut_id() == "ground" else "1"
        self.pv_plan.set_polys([(r["name"], r["poly"]) for r in self.data["rooms"] if r["level"] == lay])
        self.pv_plan.marks = [a for a, _b in self.cut[self._cut_id()]["pairs"]]
        self.pv_plan.update()

    def _cut_pick(self):
        p, _ = QFileDialog.getOpenFileName(self, "Cutaway picture", "", IMG_FILTER)
        if p:
            self.cut[self._cut_id()] = {"path": p, "pairs": []}
            self._cut_floor()
            self._save_state()

    def _cut_click_img(self, x, y):
        if not self.cut[self._cut_id()]["path"]:
            return
        self._cut_a = (x, y)
        self.pv_img.marks = [b for _a, b in self.cut[self._cut_id()]["pairs"]] + [(x, y)]
        self.pv_img.update()
        self._cut_msg()

    def _cut_click_plan(self, x, y):
        if self._cut_a is None:
            self.l_cut.setText("Click the corner on the picture (left) first.")
            return
        cid = self._cut_id()
        self.cut[cid]["pairs"].append(((x, y), self._cut_a))
        self._cut_a = None
        self.pv_img.marks = [b for _a, b in self.cut[cid]["pairs"]]
        self.pv_plan.marks = [a for a, _b in self.cut[cid]["pairs"]]
        self.pv_img.update()
        self.pv_plan.update()
        self._cut_msg()
        self._save_state()

    def _cut_undo(self):
        cid = self._cut_id()
        if self.cut[cid]["pairs"]:
            self.cut[cid]["pairs"].pop()
        self._cut_floor()
        self._save_state()

    def _cut_clear(self):
        self.cut[self._cut_id()]["pairs"] = []
        self._cut_floor()
        self._save_state()

    def _cut_msg(self):
        n = len(self.cut[self._cut_id()]["pairs"])
        self.l_cut.setText("%d point pair(s). %s" % (n, "Enough." if n >= 4 else "Need at least 4.") + ("  Now click the same corner on the plan." if self._cut_a else ""))

    # ------------------------------------------------------------ 6 build
    def _build_tab(self):
        w = QWidget()
        v = QVBoxLayout(w)
        self.l_out = QLabel("Output folder: not chosen (it goes in Documents\\MCP Web Tours\\<project>).")
        self._row(v, self._btn("Choose another output folder...", self._pick_out), self.l_out)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        v.addWidget(self.bar)
        self.l_state = QLabel("")
        self.l_state.setWordWrap(True)
        v.addWidget(self.l_state)
        self.b_build = self._btn("Build the web tour", self._build, True)
        self.b_open = self._btn("Open the folder", self._open_folder)
        self.b_prev = self._btn("Preview in the browser", self._preview)
        self.b_zip = self._btn("Show the zip", self._show_zip)
        self._row(v, self.b_build, self.b_prev, self.b_open, self.b_zip)
        for b in (self.b_open, self.b_prev, self.b_zip):
            b.setEnabled(False)
        v.addWidget(QLabel("The preview and the finished page load the 3D engine from the internet (jsDelivr), so the viewer needs to be online. "
                           "To publish: upload the folder (or unzip the zip) to any web host. Open it from the host's web address, not by double-clicking."))
        v.addStretch(1)
        return w

    def _pick_out(self):
        d = QFileDialog.getExistingDirectory(self, "Output folder")
        if d:
            self.out_dir = d
            self.l_out.setText("Output folder: " + d)
            self._save_state()

    def _default_out(self):
        name = re.sub(r"[^A-Za-z0-9 _.-]+", "", self.f_title.text().strip() or "House tour").strip() or "House tour"
        base = self.out_dir or os.path.join(os.path.expanduser("~"), "Documents", "MCP Web Tours")
        return os.path.join(base, name)

    def config(self):
        def num(e, d=0.0):
            try:
                return float(e.text().replace(",", ".").replace(" ", ""))
            except Exception:
                return d
        return {"title": self.f_title.text().strip() or "House tour", "subtitle": self.f_sub.text().strip(), "firm": self.f_firm.text().strip(),
                "erf_label": self.f_erf.text().strip(), "erf_area": num(self.f_erfm2), "cov_max": num(self.f_cov, 50.0) / 100.0,
                "far_max": num(self.f_far, 0.5), "roof_area": num(self.f_roof), "revision": self.f_rev.text().strip(),
                "sources": self.f_src.toPlainText().strip(), "logo": self.logo, "renders": list(self.renders),
                "room_media": self.room_media,
                "film": {"path": self.film_path, "chapters": parse_chapters(self.f_chap.toPlainText())} if self.film_path else None,
                "cutaways": {k: {"path": v["path"], "pairs": v["pairs"]} for k, v in self.cut.items() if v["path"] and len(v["pairs"]) >= 4}}

    def _build(self):
        if self._busy:
            return
        if not self.ifc_path or not os.path.isfile(self.ifc_path):
            QMessageBox.information(self, "Web Tour", "Choose the IFC model first (tab 2).")
            self.tabs.setCurrentIndex(1)
            return
        for k, v in self.cut.items():
            if v["path"] and 0 < len(v["pairs"]) < 4:
                QMessageBox.information(self, "Web Tour", "The %s cutaway has fewer than 4 matched points. Add more, or clear them." % k)
                self.tabs.setCurrentIndex(4)
                return
        cfg = self.config()
        out = self._default_out()
        if os.path.isdir(out) and os.listdir(out):
            if QMessageBox.question(self, "Web Tour", "The folder\n%s\nalready has a tour in it. Replace it?" % out) != QMessageBox.StandardButton.Yes:
                return
            import shutil
            shutil.rmtree(out, ignore_errors=True)
        self._busy = True
        self.b_build.setEnabled(False)
        self.bar.setValue(0)

        def work():
            try:
                import web_tour_pack as wt
                r = wt.run_isolated("build", cfg=cfg, ifc=self.ifc_path, out=out, progress=lambda a, b: self.progress.emit(a, b))
                r["error"] = ""
            except Exception as ex:
                import traceback
                traceback.print_exc()
                r = {"error": "%s: %s" % (type(ex).__name__, ex), "folder": out}
            self.built.emit(r)
        threading.Thread(target=work, daemon=True).start()

    def _on_progress(self, text, frac):
        self.bar.setValue(int(frac * 1000))
        self.l_state.setText(text + "...")

    def _on_built(self, r):
        self._busy = False
        self.b_build.setEnabled(True)
        if r.get("error"):
            self.l_state.setText("Could not build: " + r["error"])
            return
        self.result = r
        self.bar.setValue(1000)
        self.l_state.setText("Done. %d rooms, %d triangles.\nFolder: %s\nZip: %s" % (r["rooms"], r["tris"], r["folder"], r["zip"]))
        for b in (self.b_open, self.b_prev, self.b_zip):
            b.setEnabled(True)

    def _open_folder(self):
        if self.result:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.result["folder"]))

    def _show_zip(self):
        if self.result:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(self.result["zip"])))

    def _preview(self):
        if not self.result:
            return
        if self._server is not None:
            try:
                self._server.shutdown()
                self._server.server_close()
            except Exception:
                pass
        handler = functools.partial(_TourHandler, directory=self.result["folder"])
        socketserver.TCPServer.allow_reuse_address = True
        try:
            self._server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler)
        except Exception as ex:
            QMessageBox.warning(self, "Web Tour", "The preview could not start: %s" % ex)
            return
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        QDesktopServices.openUrl(QUrl("http://127.0.0.1:%d/index.html" % self._server.server_address[1]))

    # ------------------------------------------------------------ saved state
    def _save_state(self, *_a):
        if getattr(self, "_loading", False):
            return
        try:
            d = {"title": self.f_title.text(), "sub": self.f_sub.text(), "firm": self.f_firm.text(), "erf": self.f_erf.text(),
                 "erfm2": self.f_erfm2.text(), "cov": self.f_cov.text(), "far": self.f_far.text(), "roof": self.f_roof.text(),
                 "rev": self.f_rev.text(), "src": self.f_src.toPlainText(), "logo": self.logo, "ifc": self.ifc_path, "renders": self.renders,
                 "room_media": self.room_media, "film": self.film_path, "chap": self.f_chap.toPlainText(), "out": self.out_dir,
                 "cut": {k: {"path": v["path"], "pairs": [[list(a), list(b)] for a, b in v["pairs"]]} for k, v in self.cut.items()}}
            with open(state_file(), "w", encoding="utf8") as fh:
                json.dump(d, fh, indent=1)
        except Exception:
            pass

    def _load_state(self):
        self._loading = True
        try:
            with open(state_file(), encoding="utf8") as fh:
                d = json.load(fh)
        except Exception:
            self._loading = False
            return
        try:
            self.f_title.setText(d.get("title", ""))
            self.f_sub.setText(d.get("sub", ""))
            self.f_firm.setText(d.get("firm", "MCP Architecture & Interiors"))
            self.f_erf.setText(d.get("erf", ""))
            self.f_erfm2.setText(d.get("erfm2", ""))
            self.f_cov.setText(d.get("cov", "50"))
            self.f_far.setText(d.get("far", "0.5"))
            self.f_roof.setText(d.get("roof", ""))
            self.f_rev.setText(d.get("rev", ""))
            self.f_src.setPlainText(d.get("src", ""))
            self.logo = d.get("logo", "")
            if self.logo:
                self.f_logo.setText(os.path.basename(self.logo))
            self.renders = [r for r in d.get("renders", []) if isinstance(r, dict) and r.get("path")]
            self.room_media = d.get("room_media", {}) or {}
            self.film_path = d.get("film", "")
            if self.film_path:
                self.l_film.setText(os.path.basename(self.film_path))
            self.f_chap.setPlainText(d.get("chap", ""))
            self.out_dir = d.get("out", "")
            if self.out_dir:
                self.l_out.setText("Output folder: " + self.out_dir)
            for k in self.cut:
                c = (d.get("cut") or {}).get(k)
                if c:
                    self.cut[k] = {"path": c.get("path", ""), "pairs": [(tuple(a), tuple(b)) for a, b in c.get("pairs", [])]}
            self._fill_renders()
            self._cut_floor()
            self.ifc_path = d.get("ifc", "")
            if self.ifc_path and os.path.isfile(self.ifc_path):
                self.l_ifc.setText(self.ifc_path)
        except Exception:
            pass
        self._loading = False
