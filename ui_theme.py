"""Make the program cosy: the accent colour (the red), the warmth of the dark background and the colour of each tool, for the whole suite.

The original look (black, white and red of MCP Architecture & Interiors) is a LOCKED preset: it is always there, cannot be changed, and one button brings it back.
Everything else is a choice kept in the settings; applying it restarts the window seamlessly, so every page wears it.

The colours go in at one place: every style sheet of the program passes the text transform below (see mot_xa_energy._lt / _final_qss)."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QColorDialog, QComboBox, QDialog, QTabWidget, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSlider, QVBoxLayout, QWidget)

import app_shell as SH

ORIG_ACCENT = "#d8132b"
RED_FAMILY = (("#d8132b", 1.0), ("#ee1d36", 1.18), ("#ff4056", 1.35), ("#c4161c", 0.9), ("#e0243a", 1.15), ("#c4162a", 0.92))        # the program's reds: the brightness each has relative to the accent
DARK_SURFACES = ("#16171a", "#1f2125", "#1b1d21", "#121316", "#262a2f", "#2a2e34", "#30353b", "#1b1e22", "#34383e", "#3a3f46", "#131316", "#17171b", "#1f1f24", "#26262c", "#241619")

# a locked original and a few cosy ones. tint: the colour the dark greys lean towards (strength 0..0.35)
PRESETS = {
    "mcp": {"name": "MCP original  (black, white, red)", "accent": ORIG_ACCENT, "tint": "", "strength": 0.0, "locked": True},
    "cocoa": {"name": "Cocoa", "accent": "#d9822b", "tint": "#6a4226", "strength": 0.22},
    "espresso": {"name": "Espresso", "accent": "#c8a27a", "tint": "#4a3326", "strength": 0.3},
    "copper": {"name": "Copper", "accent": "#d2693a", "tint": "#6b3a26", "strength": 0.2},
    "terracotta": {"name": "Terracotta", "accent": "#e0745a", "tint": "#7a3e30", "strength": 0.22},
    "sand": {"name": "Desert sand", "accent": "#d8b25a", "tint": "#6e5a30", "strength": 0.2},
    "gold": {"name": "Gold", "accent": "#e6b422", "tint": "#5a4a1c", "strength": 0.18},
    "forest": {"name": "Forest", "accent": "#3fa66a", "tint": "#244d38", "strength": 0.22},
    "olive": {"name": "Olive", "accent": "#9aac3c", "tint": "#454d22", "strength": 0.22},
    "mint": {"name": "Mint", "accent": "#43c9a0", "tint": "#1f5a4a", "strength": 0.2},
    "teal": {"name": "Teal", "accent": "#2aa7b0", "tint": "#1d4f56", "strength": 0.22},
    "ocean": {"name": "Ocean", "accent": "#3f8fd9", "tint": "#21456b", "strength": 0.22},
    "sky": {"name": "Sky", "accent": "#5bb8ee", "tint": "#2a4e6e", "strength": 0.18},
    "midnight": {"name": "Midnight blue", "accent": "#6b86ff", "tint": "#1d2a6b", "strength": 0.3},
    "indigo": {"name": "Indigo", "accent": "#7a64e0", "tint": "#2e2a6b", "strength": 0.26},
    "plum": {"name": "Plum", "accent": "#a15fd0", "tint": "#4a2a66", "strength": 0.22},
    "lavender": {"name": "Lavender", "accent": "#b79cf0", "tint": "#463a6e", "strength": 0.2},
    "berry": {"name": "Berry", "accent": "#d03f8f", "tint": "#5e2048", "strength": 0.22},
    "rose": {"name": "Rose", "accent": "#e0527a", "tint": "#69283c", "strength": 0.2},
    "crimson": {"name": "Deep crimson", "accent": "#b3122d", "tint": "#5a1824", "strength": 0.2},
    "sunset": {"name": "Sunset", "accent": "#ff7a3d", "tint": "#6b2a2a", "strength": 0.22},
    "slate": {"name": "Slate", "accent": "#7f9bb5", "tint": "#34404c", "strength": 0.25},
    "graphite": {"name": "Graphite", "accent": "#8a93a3", "tint": "", "strength": 0.0},
    "carbon": {"name": "Carbon + white", "accent": "#e8e8ea", "tint": "", "strength": 0.0},
}
ICON_MODES = (("own", "Each tool its own colour"), ("accent", "All icons in the accent colour"), ("white", "All icons white / grey"))
ICON_WEIGHTS = (("fine", "Fine lines", 0.75), ("normal", "Normal", 1.0), ("bold", "Bold lines", 1.3))
SWAP_ICONS = ("mail", "board", "clipboard", "tag", "ruler", "calc", "lightvent", "bolt", "building", "land", "plan", "home", "settings", "search", "save", "folder", "edit",
              "trash", "add", "refresh", "export", "import", "pdf", "eye", "user", "star", "info", "globe", "image", "copy")
ICON_ALIAS = {}
ICON_WEIGHT = [1.0]
TOOL_NAMES = (("sans", "SANS (light, energy, coverage)"), ("register", "Drawing register"), ("orders", "Orders"), ("invoicing", "Invoicing"), ("detail", "Detail notes"),
              ("costing", "Costing"), ("site", "Site and areas"), ("rules", "Guidelines review"), ("lv", "Light && ventilation"), ("xa", "Energy (XA)"),
              ("cov", "Coverage && FAR"), ("mail", "Mail"), ("board", "Projects"))
TILE_KEY = {"Drawing register": "register", "Orders": "orders", "Invoicing": "invoicing", "Detail tool": "detail", "Costing": "costing", "SANS": "sans", "Site and areas": "site",
            "SDP Creator": "site", "Guidelines review": "rules", "Light & Ventilation": "lv", "Energy (XA)": "xa", "Coverage & FAR": "cov", "Mail": "mail", "Projects": "board"}
DEFAULT_TOOL_COL = dict(SH.TOOL_COL)                                  # the original tool colours, remembered before any change

ACTIVE = [None]                                                        # the resolved look, or None for the original
_MAP = {"dark": {}, "light": {}}


def _clamp(v):
    return max(0, min(255, int(round(v))))


def mix(c1, c2, t):
    a, b = QColor(c1), QColor(c2)
    return QColor(_clamp(a.red() * (1 - t) + b.red() * t), _clamp(a.green() * (1 - t) + b.green() * t), _clamp(a.blue() * (1 - t) + b.blue() * t)).name()


def shade(hex_, f):
    """The accent made brighter (f > 1) or deeper (f < 1), as the program's own reds are."""
    c = QColor(hex_)
    if f >= 1.0:
        return mix(c.name(), "#ffffff", min(0.5, (f - 1.0) * 0.9))
    return mix(c.name(), "#000000", (1.0 - f) * 1.2)


def resolve(S):
    """The look chosen in the settings as {accent, tint, strength, tools}, or None when it is the original."""
    cfg = S.get("ui_theme") or {}
    name = cfg.get("preset") or "mcp"
    base = PRESETS.get(name)
    if name == "custom" or base is None:
        base = {"accent": cfg.get("accent") or ORIG_ACCENT, "tint": cfg.get("tint") or "", "strength": float(cfg.get("strength") or 0.0)}
    out = {"preset": name, "accent": base["accent"], "tint": base.get("tint") or "", "strength": float(base.get("strength") or 0.0),
           "tools": {k: v for k, v in (cfg.get("tools") or {}).items() if k in DEFAULT_TOOL_COL and QColor(v).isValid()},
           "icon_mode": cfg.get("icon_mode") if cfg.get("icon_mode") in ("own", "accent", "white") else "own",
           "icon_weight": cfg.get("icon_weight") if cfg.get("icon_weight") in ("fine", "normal", "bold") else "normal",
           "icons": {k: v for k, v in (cfg.get("icons") or {}).items() if isinstance(k, str) and isinstance(v, str) and k != v}}
    plain_icons = out["icon_mode"] == "own" and out["icon_weight"] == "normal" and not out["icons"]
    if name == "mcp" and not out["tools"] and plain_icons:
        return None
    if out["accent"].lower() == ORIG_ACCENT and not out["tint"] and not out["tools"] and plain_icons:
        return None
    return out


def activate(S):
    """At start: set the look, the colour of each tool and the tables the transform uses."""
    cur = resolve(S)
    ACTIVE[0] = cur
    SH.TOOL_COL.clear()
    SH.TOOL_COL.update(DEFAULT_TOOL_COL)
    _MAP["dark"], _MAP["light"] = {}, {}
    ICON_ALIAS.clear()
    ICON_WEIGHT[0] = 1.0
    _CACHE.clear()
    if cur is None:
        return None
    ICON_ALIAS.update(cur["icons"])
    ICON_WEIGHT[0] = {k: w for k, _n, w in ICON_WEIGHTS}[cur["icon_weight"]]
    acc = cur["accent"]
    if acc.lower() != ORIG_ACCENT:
        SH.TOOL_COL["sans"] = acc
        for hx, f in RED_FAMILY:
            _MAP["dark"][hx] = _MAP["light"][hx] = shade(acc, f)
    if cur["tint"] and cur["strength"] > 0:
        for g in DARK_SURFACES:
            _MAP["dark"][g] = mix(g, cur["tint"], cur["strength"])
    if cur["icon_mode"] == "accent":
        for k in list(SH.TOOL_COL):
            SH.TOOL_COL[k] = shade(acc, 1.12)
    elif cur["icon_mode"] == "white":
        for k in list(SH.TOOL_COL):
            SH.TOOL_COL[k] = "#dfe2e6"
    SH.TOOL_COL.update(cur["tools"])
    SH.CUSTOM[0] = shell_palette
    return cur


_HEX = __import__("re").compile(r"#([0-9a-fA-F]{6})\b")
_CACHE = {}


def _tint_neutral(hx):
    """A dark grey of the program leans towards the chosen warmth; anything coloured, white-ish or light is left alone."""
    cur = ACTIVE[0]
    c = QColor(hx)
    if c.saturation() > 60 or c.lightness() > 90:
        return hx
    return mix(hx, cur["tint"], cur["strength"] * (1.0 - c.lightness() / 140.0 * 0.5))


def paint(hx, is_light=False):
    """One colour that the program paints itself (not through a style sheet) in the chosen look."""
    if ACTIVE[0] is None or is_light:
        return hx
    cur = ACTIVE[0]
    key = (hx.lower(), id(cur))
    r = _CACHE.get(key)
    if r is None:
        r = _MAP["dark"].get(hx.lower())
        if r is None and cur["tint"] and cur["strength"] > 0:
            r = _tint_neutral(hx)
        _CACHE[key] = r = r or hx
    return r


def transform(txt, is_light, raw=False):
    """A style sheet (or text with colours in it) in the chosen colours. The original look passes through untouched.
    raw: the greys only, the reds stay (the per-tool colour rules are cut out by their red and recoloured for each tool)."""
    if ACTIVE[0] is None or not isinstance(txt, str) or "#" not in txt:
        return txt
    reds = {hx for hx, _f in RED_FAMILY}
    mp = _MAP["light" if is_light else "dark"]
    cur = ACTIVE[0]
    tint = bool(cur["tint"] and cur["strength"] > 0 and not is_light)

    def one(m):
        hx = m.group(0).lower()
        if hx in mp:
            if raw and hx in reds:
                return m.group(0)
            return mp[hx]
        if tint:
            return paint(hx)
        return m.group(0)
    return _HEX.sub(one, txt)


def tile_colors(tile_col):
    """The start screen's squares: each one in its own colour, as chosen."""
    if ACTIVE[0] is None:
        return tile_col
    out = dict(tile_col)
    for title, key in TILE_KEY.items():
        if title in out and key in SH.TOOL_COL and SH.TOOL_COL[key] != DEFAULT_TOOL_COL.get(key) or title in out and ACTIVE[0]["icon_mode"] != "own" and key in SH.TOOL_COL:
            out[title] = SH.TOOL_COL[key] if title != "SANS" else shade(SH.TOOL_COL[key], 1.3)
    return out


def shell_palette(p, is_light):
    """The left bar and the ribbon: the same accent and warmth."""
    cur = ACTIVE[0]
    if cur is None:
        return p
    if cur["accent"].lower() != ORIG_ACCENT:
        p["accent"] = shade(cur["accent"], 0.92) if is_light else shade(cur["accent"], 1.15)
        p["sel"] = mix(p["rail"], cur["accent"], 0.14 if is_light else 0.18)
        p["hot"] = mix(p["ribbon"], cur["accent"], 0.16 if is_light else 0.22)
        p["hotline"] = mix(p["ribbon"], cur["accent"], 0.45 if is_light else 0.55)
    if cur["tint"] and cur["strength"] > 0 and not is_light:
        for k in ("rail", "ribbon", "line", "hover", "card"):
            p[k] = mix(p[k], cur["tint"], cur["strength"])
    return p


def _rgb(hx):
    """A colour written as rgb(): the program's own style-sheet filter leaves it alone, so a swatch always shows exactly the colour it stands for."""
    c = QColor(hx)
    return "rgb(%d,%d,%d)" % (c.red(), c.green(), c.blue())


class _Swatch(QPushButton):
    def __init__(self, color, text="", w=34):
        super().__init__(text)
        self.setFixedHeight(30)
        self.setMinimumWidth(w)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.set_color(color)

    def set_color(self, color):
        self.col = color
        c = QColor(color)
        fg = "#111111" if c.lightness() > 140 else "#ffffff"
        self.setStyleSheet("QPushButton{background:%s;color:%s;border:1px solid rgb(136,136,136);border-radius:6px;padding:0 10px;font-weight:600;}" % (_rgb(c.name()), _rgb(fg)))


class ThemeDialog(QDialog):
    """Make it yours: a ready-made look, your own colours, and how the icons look. The original MCP look is locked and always one click away."""

    def __init__(self, parent, S, apply_fn):
        super().__init__(parent)
        self.S, self.apply_fn = S, apply_fn
        self.setWindowTitle("Make it yours")
        self.resize(780, 780)
        cur = resolve(S) or {"preset": "mcp", "accent": ORIG_ACCENT, "tint": "", "strength": 0.0, "tools": {}, "icon_mode": "own", "icon_weight": "normal", "icons": {}}
        self.cfg = {"preset": cur["preset"] if cur["preset"] in PRESETS or cur["preset"] == "custom" else "custom", "accent": cur["accent"], "tint": cur["tint"],
                    "strength": cur["strength"], "tools": dict(cur["tools"]), "icon_mode": cur["icon_mode"], "icon_weight": cur["icon_weight"], "icons": dict(cur["icons"])}
        v = QVBoxLayout(self)
        t = QLabel("The original black, white and red of MCP Architecture &amp; Interiors is always kept: it is locked and cannot be changed. "
                   "<b>Back to MCP original</b> brings it back at any time.")
        t.setWordWrap(True)
        v.addWidget(t)
        self.preview = QFrame()
        self.preview.setFixedHeight(84)
        pv = QHBoxLayout(self.preview)
        self.pv_rail = QLabel("  \u2503  Mail")
        self.pv_btn = QLabel("Primary button")
        self.pv_btn.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pv_txt = QLabel("Your project, in your colours")
        pv.addWidget(self.pv_rail)
        pv.addWidget(self.pv_txt, 1)
        pv.addWidget(self.pv_btn)
        v.addWidget(self.preview)
        tabs = QTabWidget()
        v.addWidget(tabs, 1)

        # -- tab 1: ready-made looks
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        host = QWidget()
        gl = QGridLayout(host)
        self.preset_btns = {}
        for i, (key, p) in enumerate(PRESETS.items()):
            b = _Swatch(p["accent"], ("\U0001F512  " if p.get("locked") else "") + p["name"], 150)
            b.clicked.connect(lambda _=False, k=key: self.pick_preset(k))
            gl.addWidget(b, i // 3, i % 3)
            self.preset_btns[key] = b
        sc.setWidget(host)
        tabs.addTab(sc, "Ready-made looks")

        # -- tab 2: your own colours
        w2 = QWidget()
        f = QGridLayout(w2)
        f.setAlignment(Qt.AlignmentFlag.AlignTop)
        f.addWidget(QLabel("Accent colour (the red of buttons, bars and selections)"), 0, 0)
        self.acc_b = _Swatch(self.cfg["accent"], "Change...", 110)
        self.acc_b.clicked.connect(lambda: self.pick("accent", self.acc_b))
        f.addWidget(self.acc_b, 0, 1)
        f.addWidget(QLabel("Background warmth: the colour the dark greys lean towards"), 1, 0)
        self.tint_b = _Swatch(self.cfg["tint"] or "#444444", "Change...", 110)
        self.tint_b.clicked.connect(lambda: self.pick("tint", self.tint_b))
        f.addWidget(self.tint_b, 1, 1)
        f.addWidget(QLabel("How much of it"), 2, 0)
        self.sl = QSlider(Qt.Orientation.Horizontal)
        self.sl.setRange(0, 35)
        self.sl.setValue(int(round(self.cfg["strength"] * 100)))
        self.sl.valueChanged.connect(self._strength)
        f.addWidget(self.sl, 2, 1)
        tabs.addTab(w2, "Your own colours")

        # -- tab 3: icons
        w3 = QWidget()
        iv = QVBoxLayout(w3)
        top = QGridLayout()
        top.addWidget(QLabel("Icon colours"), 0, 0)
        self.mode_cb = QComboBox()
        for k, n in ICON_MODES:
            self.mode_cb.addItem(n, k)
        self.mode_cb.currentIndexChanged.connect(self._icon_opts)
        top.addWidget(self.mode_cb, 0, 1)
        top.addWidget(QLabel("Icon line weight"), 1, 0)
        self.wt_cb = QComboBox()
        for k, n, _w in ICON_WEIGHTS:
            self.wt_cb.addItem(n, k)
        self.wt_cb.currentIndexChanged.connect(self._icon_opts)
        top.addWidget(self.wt_cb, 1, 1)
        iv.addLayout(top)
        g3 = QGroupBox("Colour of each tool (its icon and its square on the start screen)")
        g3l = QVBoxLayout(g3)
        sc3 = QScrollArea()
        sc3.setWidgetResizable(True)
        sc3.setFrameShape(QFrame.Shape.NoFrame)
        host3 = QWidget()
        tl = QGridLayout(host3)
        self.tool_b = {}
        for i, (k, nm) in enumerate(TOOL_NAMES):
            tl.addWidget(QLabel(nm.replace("&&", "&")), i, 0)
            b = _Swatch(self.cfg["tools"].get(k) or DEFAULT_TOOL_COL[k], "Change...", 100)
            b.clicked.connect(lambda _=False, k=k: self.pick_tool(k))
            tl.addWidget(b, i, 1)
            r = QPushButton("original")
            r.setFlat(True)
            r.clicked.connect(lambda _=False, k=k: self.tool_reset(k))
            tl.addWidget(r, i, 2)
            self.tool_b[k] = b
        sc3.setWidget(host3)
        g3l.addWidget(sc3)
        iv.addWidget(g3, 1)
        g4 = QGroupBox("Change an icon: pick another picture for a button")
        g4l = QVBoxLayout(g4)
        sc4 = QScrollArea()
        sc4.setWidgetResizable(True)
        sc4.setFrameShape(QFrame.Shape.NoFrame)
        host4 = QWidget()
        sl4 = QGridLayout(host4)
        self.swap_cb = {}
        lib = self._library()
        for i, nm in enumerate(SWAP_ICONS):
            if nm not in lib:
                continue
            row, col = divmod(i, 2)
            lab = QLabel()
            lab.setPixmap(self._pix(nm))
            sl4.addWidget(lab, row, col * 3)
            cb = QComboBox()
            for k in lib:
                cb.addItem(self._icon(k), k)
            cb.setCurrentIndex(lib.index(self.cfg["icons"].get(nm, nm)) if self.cfg["icons"].get(nm, nm) in lib else lib.index(nm))
            cb.currentIndexChanged.connect(lambda _i, nm=nm, cb=cb, lab=lab: self._swap(nm, cb, lab))
            sl4.addWidget(cb, row, col * 3 + 1)
            sl4.addItem(__import__("PySide6.QtWidgets", fromlist=["QSpacerItem"]).QSpacerItem(14, 1), row, col * 3 + 2)
            self.swap_cb[nm] = (cb, lab)
        sc4.setWidget(host4)
        g4l.addWidget(sc4)
        iv.addWidget(g4, 1)
        tabs.addTab(w3, "Icons")

        row = QHBoxLayout()
        self.reset_b = QPushButton("Back to MCP original")
        self.reset_b.clicked.connect(lambda: self.pick_preset("mcp", clear_tools=True))
        no, ok = QPushButton("Cancel"), QPushButton("Apply  (the window restarts at once)")
        ok.setDefault(True)
        ok.setStyleSheet("font-weight:700;padding:8px 16px;")
        no.clicked.connect(self.reject)
        ok.clicked.connect(self.accept)
        row.addWidget(self.reset_b)
        row.addStretch(1)
        row.addWidget(no)
        row.addWidget(ok)
        v.addLayout(row)
        self._sync()

    # -- icons
    @staticmethod
    def _mot():
        import sys
        return sys.modules.get("mot_xa_energy") or sys.modules.get("__main__")

    def _library(self):
        try:
            return list(self._mot().ICON_SVG.keys())
        except Exception:
            return list(SWAP_ICONS)

    def _pix(self, name, size=22):
        try:
            return self._mot().icon_pixmap(name, "#eceef0", size)
        except Exception:
            from PySide6.QtGui import QPixmap
            return QPixmap()

    def _icon(self, name):
        from PySide6.QtGui import QIcon
        return QIcon(self._pix(name, 20))

    def _swap(self, name, cb, lab):
        if self._syncing:
            return
        new = cb.currentText()
        if new == name:
            self.cfg["icons"].pop(name, None)
        else:
            self.cfg["icons"][name] = new
        lab.setPixmap(self._pix(new))
        self._sync()

    def _icon_opts(self, _i=0):
        if self._syncing:
            return
        self.cfg["icon_mode"] = self.mode_cb.currentData()
        self.cfg["icon_weight"] = self.wt_cb.currentData()
        self._sync()

    # -- state
    def current(self):
        """The choices as they will be saved."""
        c = dict(self.cfg)
        c["tools"] = {k: v for k, v in self.cfg["tools"].items() if v.lower() != DEFAULT_TOOL_COL[k].lower()}
        return c

    def pick_preset(self, key, clear_tools=False):
        p = PRESETS[key]
        self.cfg.update(preset=key, accent=p["accent"], tint=p.get("tint") or "", strength=float(p.get("strength") or 0.0))
        if clear_tools:
            self.cfg.update(tools={}, icon_mode="own", icon_weight="normal", icons={})
        self._sync()

    def _custom(self):
        if self.cfg["preset"] != "custom":
            self.cfg["preset"] = "custom"                              # a changed colour is your own look: the ready-made one stays as it was

    def pick(self, field, btn):
        c = QColorDialog.getColor(QColor(self.cfg[field] or "#888888"), self, "Choose a colour")
        if c.isValid():
            self._custom()
            self.cfg[field] = c.name()
            if field == "tint" and self.cfg["strength"] <= 0:
                self.cfg["strength"] = 0.2
            self._sync()

    def _strength(self, val):
        if self._syncing:
            return
        self._custom()
        self.cfg["strength"] = val / 100.0
        self._sync(slider=False)

    def pick_tool(self, key):
        c = QColorDialog.getColor(QColor(self.cfg["tools"].get(key) or DEFAULT_TOOL_COL[key]), self, "Colour for this tool")
        if c.isValid():
            self.cfg["tools"][key] = c.name()
            self._sync()

    def tool_reset(self, key):
        self.cfg["tools"].pop(key, None)
        self._sync()

    _syncing = False

    def _sync(self, slider=True):
        self._syncing = True
        try:
            for k, b in self.preset_btns.items():
                b.set_color(PRESETS[k]["accent"])
                if self.cfg["preset"] == k:
                    b.setStyleSheet(b.styleSheet() + "QPushButton{border:3px solid rgb(255,255,255);}")
            self.acc_b.set_color(self.cfg["accent"])
            self.tint_b.set_color(self.cfg["tint"] or "#444444")
            if slider:
                self.sl.setValue(int(round(self.cfg["strength"] * 100)))
            for k, b in self.tool_b.items():
                b.set_color(self.cfg["tools"].get(k) or DEFAULT_TOOL_COL[k])
            self.mode_cb.setCurrentIndex(max(0, self.mode_cb.findData(self.cfg["icon_mode"])))
            self.wt_cb.setCurrentIndex(max(0, self.wt_cb.findData(self.cfg["icon_weight"])))
            lib = self._library()
            for nm, (cb, lab) in self.swap_cb.items():
                tgt = self.cfg["icons"].get(nm, nm)
                if tgt in lib and cb.currentText() != tgt:
                    cb.setCurrentIndex(lib.index(tgt))
                    lab.setPixmap(self._pix(tgt))
            locked = self.cfg["preset"] == "mcp" and not self.cfg["tools"] and self.cfg["icon_mode"] == "own" and self.cfg["icon_weight"] == "normal" and not self.cfg["icons"]
            self.reset_b.setEnabled(not locked)
            bg = mix("#16171a", self.cfg["tint"], self.cfg["strength"]) if self.cfg["tint"] else "#16171a"
            panel = mix("#1f2125", self.cfg["tint"], self.cfg["strength"]) if self.cfg["tint"] else "#1f2125"
            self.preview.setStyleSheet("QFrame{background:%s;border-radius:10px;}" % _rgb(bg))
            self.pv_rail.setStyleSheet("background:%s;color:rgb(236,238,240);border-left:3px solid %s;padding:8px;border-radius:6px;" % (_rgb(panel), _rgb(self.cfg["accent"])))
            self.pv_btn.setStyleSheet("background:%s;color:rgb(255,255,255);font-weight:700;padding:8px 18px;border-radius:8px;" % _rgb(self.cfg["accent"]))
            self.pv_txt.setStyleSheet("background:transparent;color:rgb(236,238,240);")
        finally:
            self._syncing = False

    def save(self):
        """Keep the choice in the settings. True when it is a change."""
        c = self.current()
        before = self.S.get("ui_theme") or {}
        plain = c["icon_mode"] == "own" and c["icon_weight"] == "normal" and not c["icons"]
        if c["preset"] == "mcp" and not c["tools"] and plain:
            self.S.pop("ui_theme", None)
        else:
            self.S["ui_theme"] = {k: c[k] for k in ("preset", "accent", "tint", "strength", "tools", "icon_mode", "icon_weight", "icons")}
        return (self.S.get("ui_theme") or {}) != before
