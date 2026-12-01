"""
MCP Architecture & Interiors - Detail Notes
Desktop app (same look and Python environment as the SANS Calc).

Open or drag in a DWG/DXF of a detail -> it reads the materials, writes the callout
notes (AI if an API key is saved, otherwise rules), places them with leaders and
saves <name>_noted.dwg + <name>_notes.txt into the "outputs" folder next to this file.
"""
import base64
import copy
import json
import os
import re
import shutil
import sys
import tempfile
import traceback
import urllib.error
import urllib.request
from pathlib import Path

from PySide6.QtCore import QSize, QEventLoop, QBuffer, QPointF, QRectF, QVariantAnimation, QEasingCurve, QByteArray, QIODevice, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QStyle, QStyledItemDelegate, QTreeWidget, QTreeWidgetItem, QAbstractItemView, QApplication, QButtonGroup, QComboBox, QGraphicsLineItem, QGraphicsPathItem, QGraphicsRectItem, QRubberBand, QInputDialog, QCheckBox, QFrame, QTabWidget, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFileDialog, QFormLayout, QGraphicsEllipseItem, QGraphicsScene,
                               QGraphicsSimpleTextItem, QGraphicsView, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QMainWindow, QMessageBox, QPushButton, QSplitter,
                               QListWidget, QListWidgetItem, QProgressBar, QScrollArea, QGridLayout, QTextEdit, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

import detail_catalog as cat
import detail_smart as smart
import detail_refs as refs
import detail_project as proj
from flow_layout import FlowLayout
import detail_icons as icons
import detail_to_dwg as core

HERE = Path(__file__).resolve().parent
# the installed program lives in a read-only folder: the notes and edits go to the user's own folder instead
OUT_DIR = (Path.home() / "MCP_XA_Energy" / "DetailNotes_outputs") if getattr(sys, "frozen", False) else (HERE / "outputs")
APP_NAME = "MCP Architecture & Interiors - Detail Notes"
CALC_SETTINGS = Path(os.environ.get("APPDATA") or Path.home()) / "MCP_LightVent" / "settings.json"
OWN_SETTINGS = Path(os.environ.get("APPDATA") or Path.home()) / "MCP_DetailNotes" / "settings.json"
RED = "#C8102E"

QSS = f"""
QWidget {{ background:#18181a; color:#e8e8ea; font-size:13px; }}
QFrame#panel {{ background:#1b1b1d; border:1px solid #2c2c30; border-radius:18px; }}
QFrame#section {{ background:#1b1b1d; border:1px solid #2c2c30; border-radius:12px; }}
QLabel {{ background:transparent; }}
QLabel#pill {{ background:{RED}; color:white; font-weight:700; border-radius:8px; padding:5px 14px; }}
QLabel#muted {{ color:#9a9aa2; }}
QLabel#brand {{ font-size:19px; font-weight:800; }}
QLabel#sub {{ color:#a8a8b0; font-size:11px; }}
QLabel#offline {{ background:#1d1d20; border:1px solid #34343a; border-radius:14px; padding:5px 16px; font-weight:700; }}
QLabel#status {{ color:#a8a8b0; }}
QPushButton {{ background:#232326; color:#e8e8ea; border:1px solid #38383d; padding:9px 18px; border-radius:9px; }}
QPushButton:hover {{ border:1px solid {RED}; background:#2a2a2e; }}
QPushButton:disabled {{ color:#6a6a72; border:1px solid #2c2c30; }}
QPushButton#primary {{ background:{RED}; border:1px solid {RED}; color:white; font-weight:700; }}
QPushButton#primary:hover {{ background:#e0243f; }}
QTabWidget::pane {{ border:0; }}
QTabBar::tab {{ background:transparent; color:#a8a8b0; padding:10px 22px; margin-right:6px; border-bottom:2px solid transparent; font-size:14px; }}
QTabBar::tab:selected {{ color:white; font-weight:700; background:#232326; border-radius:9px; border-bottom:2px solid {RED}; }}
QTableWidget {{ background:#1b1b1d; gridline-color:#2a2a2e; border:1px solid #2c2c30; border-radius:8px; selection-background-color:#5a0a18; }}
QHeaderView::section {{ background:#222226; color:#cfcfd4; padding:5px; border:0; border-right:2px solid #f2c200; }}
QLineEdit, QDoubleSpinBox {{ background:#151517; border:1px solid #34343a; padding:6px 8px; border-radius:7px; }}
QCheckBox::indicator {{ width:17px; height:17px; border:1px solid #4a4a52; border-radius:4px; background:#151517; }}
QCheckBox::indicator:checked {{ background:{RED}; border:1px solid {RED}; }}
QGraphicsView {{ border:1px solid #2c2c30; border-radius:8px; }}
QSplitter::handle {{ background:#232326; border-radius:3px; margin:2px 1px; }}
QSplitter::handle:hover {{ background:{RED}; }}
QPushButton[compact="true"] {{ padding:6px 12px; border-radius:8px; }}
QPushButton[rail="true"] {{ text-align:left; padding:10px 12px; border-radius:11px; background:#17171b; border:1px solid #2a2a30; color:#d6d6dc; }}
QPushButton[rail="true"]:hover {{ border-color:#4a4a52; }}
QPushButton[rail="true"][state="done"] {{ border-color:#1f6b49; color:#c9f5df; }}
QPushButton[rail="true"][state="cur"] {{ border-color:{RED}; background:#1d1517; color:#ffffff; }}
QFrame#railbar {{ background:#2a2a31; border:0; border-radius:3px; }}
QPushButton#chip {{ background:#202024; border:1px solid #34343a; border-radius:12px; padding:4px 12px; color:#cfcfd4; }}
QPushButton#chip:hover {{ border:1px solid {RED}; color:white; }}
QTreeWidget {{ background:#1b1b1d; border:1px solid #2c2c30; border-radius:10px; padding:4px; outline:0; }}
QTreeWidget::item {{ padding:6px 4px; border-radius:6px; }}
QTreeWidget::item:selected {{ background:#4a0f1c; color:white; }}
QTreeWidget::item:hover {{ background:#26262b; }}
QListWidget {{ background:#1b1b1d; border:1px solid #2c2c30; border-radius:10px; padding:4px; outline:0; }}
QPushButton:checked {{ background:#3a1018; border:1px solid {RED}; color:white; }}
QPushButton#canvasbtn {{ background:rgba(24,24,26,215); border:1px solid #3a3a40; padding:0; border-radius:8px; min-width:30px; max-width:30px; min-height:30px; max-height:30px; font-size:16px; font-weight:700; }}
QPushButton#canvasbtn:hover {{ border:1px solid {RED}; background:rgba(50,20,26,230); }}
QLabel#canvaschip {{ background:rgba(24,24,26,215); border:1px solid #3a3a40; border-radius:8px; padding:5px 10px; color:#cfcfd4; }}
QLabel#busychip {{ background:rgba(209,31,58,235); border-radius:8px; padding:5px 12px; color:white; font-weight:700; }}
QTableWidget {{ alternate-background-color:#1f1f22; }}
QTableWidget::item {{ padding:4px 6px; }}
QTableWidget::item:hover {{ background:#26262b; }}
QScrollBar:vertical {{ background:transparent; width:12px; margin:2px; }}
QScrollBar::handle:vertical {{ background:#3a3a40; border-radius:5px; min-height:30px; }}
QScrollBar::handle:vertical:hover {{ background:{RED}; }}
QScrollBar:horizontal {{ background:transparent; height:12px; margin:2px; }}
QScrollBar::handle:horizontal {{ background:#3a3a40; border-radius:5px; min-width:30px; }}
QScrollBar::handle:horizontal:hover {{ background:{RED}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width:0; height:0; }}
"""


# Light look: one pass over the dark style sheet / inline styles. The host program calls to_light() when the mode is light.
LIGHT = [False]
LIGHT_MAP = {
    "background:#1d1517; color:#ffffff": "background:#fbe3e6; color:#1c1f24",
    "background:#3a1018; border:1px solid " + RED + "; color:white": "background:#fbe3e6; border:1px solid " + RED + "; color:#1c1f24",
    "color:white; font-weight:700; background:#232326": "color:#1c1f24; font-weight:700; background:#ffffff",
    "background:#4a0f1c; color:white": "background:#f6c9cf; color:#1c1f24",
    "rgba(24,24,26,": "rgba(255,255,255,", "rgba(50,20,26,230)": "rgba(251,227,230,240)",
    "#18181a": "#f1f2f4", "#1b1b1d": "#ffffff", "#2c2c30": "#d9dde2", "#9a9aa2": "#5c636b", "#a8a8b0": "#59616b",
    "#1d1d20": "#f3f4f6", "#34343a": "#cfd4da", "#232326": "#eceef1", "#38383d": "#c3c9d0", "#2a2a2e": "#e1e4e8",
    "#6a6a72": "#98a0a9", "#e8e8ea": "#1c1f24", "#5a0a18": "#f6c9cf", "#222226": "#e9ebee", "#cfcfd4": "#3a4048",
    "#151517": "#ffffff", "#4a4a52": "#a9b0b8", "#2a2a31": "#dfe2e6", "#17171b": "#f6f7f8", "#2a2a30": "#d4d7dc",
    "#d6d6dc": "#2a2f36", "#c9f5df": "#14573a", "#26262b": "#e9ebee", "#3a3a40": "#c3c9d0", "#1f1f22": "#f6f7f8",
    "#202024": "#f3f4f6", "#a0a0aa": "#59616b", "#9aa0a6": "#59616b", "#f2f2f4": "#1c1f24", "#cfcfd6": "#3a4048",
    "#1f2125": "#ffffff", "#2a2a2a": "#d9dde2", "#4a0f1c": "#f6c9cf",
}
_LIGHT_RE = re.compile("|".join(re.escape(k) for k in sorted(LIGHT_MAP, key=len, reverse=True)))


def to_light(txt):
    """Dark -> light for a style sheet or label text (no-op when the text has no dark palette colours)."""
    return _LIGHT_RE.sub(lambda m: LIGHT_MAP[m.group(0)], txt) if isinstance(txt, str) else txt


def _col(hexs):
    """A QColor for the current mode (for colours painted in code)."""
    return QColor(to_light(hexs) if LIGHT[0] else hexs)


# ---------------------------------------------------------------- settings
def read_json(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return {}


def write_json(p, data):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(json.dumps(data, indent=2), encoding="utf-8")


def api_key():
    return (os.environ.get("ANTHROPIC_API_KEY") or read_json(CALC_SETTINGS).get("api_key", "")).strip()


def api_model():
    return (read_json(CALC_SETTINGS).get("model") or "").strip() or core.MODEL


def ai_request(prompt, image_b64, key, model):
    body = {"model": model, "max_tokens": 4000, "system": core.STYLE_GUIDE,
            "messages": [{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": image_b64}},
                {"type": "text", "text": prompt}]}]}
    try:
        import sys as _s
        _m = _s.modules.get("mot_xa_energy") or _s.modules.get("__main__")
        if _m.ai_effort("search", model):
            body["output_config"] = {"effort": _m.ai_effort("search", model)}
    except Exception:
        pass
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=json.dumps(body).encode(),
                                 headers={"x-api-key": key, "anthropic-version": "2023-06-01",
                                          "content-type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode("utf-8")).get("error", {}).get("message", "")
        except Exception:
            msg = ""
        raise RuntimeError(f"Claude said: {msg or e.reason} (code {e.code})")
    except urllib.error.URLError as e:
        raise RuntimeError(f"No internet connection ({e.reason})")
    return "".join(p.get("text", "") for p in data.get("content", []))


SMART_SYSTEM = (
    "You are a South African architectural technologist writing ONE construction-detail callout note in spec voice. "
    "The person types a few words for the element (e.g. 'concrete coping'). Expand them into the complete note: size and "
    "material where given or standard, then the detailing that goes with it in South African practice (falls and slopes, "
    "drips or throatings, DPC/DPM, laps, fixings, treatment, joints), and a SANS reference only where you are confident "
    "(SANS 10400 parts K walls, L roofs, J floors, H foundations, R stormwater, P drainage, N glazing, XA energy, "
    "SANS 10100-1 concrete, SANS 1783 and 10005 timber, SANS 952/248 DPM/DPC). Do not invent brand names or numbers: write "
    "'to Eng. design' or 'to manufacturer's spec' instead. Metric mm only, thousands with a space (1 200). "
    "At most 260 characters, one or two sentences, no leading number, no quotes, no explanation. Return only the note text.")


def ai_text(prompt, key, model):
    body = {"model": model, "max_tokens": 400, "system": SMART_SYSTEM,
            "messages": [{"role": "user", "content": prompt}]}
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=json.dumps(body).encode(),
                                 headers={"x-api-key": key, "anthropic-version": "2023-06-01",
                                          "content-type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode("utf-8")).get("error", {}).get("message", "")
        except Exception:
            msg = ""
        raise RuntimeError(f"Claude said: {msg or e.reason} (code {e.code})")
    except urllib.error.URLError as e:
        raise RuntimeError(f"No internet connection ({e.reason})")
    return " ".join("".join(p.get("text", "") for p in data.get("content", [])).split()).strip(' "')


class Worker(QThread):
    done = Signal(object)
    fail = Signal(str)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn())
        except Exception as ex:
            self.fail.emit(str(ex))


# ---------------------------------------------------------------- preview
from PySide6.QtWidgets import QPlainTextEdit as _QPTE


class NoteEdit(_QPTE):
    """text box typed directly on the drawing: Enter saves, Esc cancels, clicking away saves"""
    done = Signal(bool)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (e.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            self.done.emit(True)
            return
        if e.key() == Qt.Key.Key_Escape:
            self.done.emit(False)
            return
        super().keyPressEvent(e)

    def event(self, e):
        from PySide6.QtCore import QEvent
        if e.type() == QEvent.Type.ShortcutOverride and e.key() == Qt.Key.Key_Escape:
            e.accept()                      # the window's Esc shortcut must not take it: Esc cancels this edit
            return True
        return super().event(e)

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self.done.emit(True)


class View(QGraphicsView):
    _own_zoom = True                                 # Ctrl + wheel zooms this drawing, not the whole program
    """Detail preview. Drag = move the drawing, wheel = zoom, click a note = select it (Ctrl adds),
    Shift+drag = select every note in a box, Delete = remove the selected notes, F = fit, Esc = clear."""
    clicked = Signal(float, float, int)      # x, y (drawing units), 1 = left / 2 = right
    moved = Signal(float, float)
    note_clicked = Signal(int, bool)         # note id (-1 = empty space), add to selection
    box_selected = Signal(list, bool)
    note_opened = Signal(int)
    delete_req = Signal()
    note_moved = Signal(int, float, float)   # note id, new top-left x, y (drawing units)
    target_moved = Signal(int, float, float) # note id, new x, y of its leader dot
    note_menu = Signal(int, object)          # note id, global position: right-click on a note
    bar_action = Signal(str)                 # "spec" / "snap" / "delete" / "ptr:<style>" from the floating bar
    note_text = Signal(int, str)             # note id, new text typed on the drawing
    note_resized = Signal(int, float)        # note id, new x of the edge you dragged
    paper_toggle = Signal()

    def __init__(self):
        super().__init__()
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.SmartViewportUpdate)
        self.setOptimizationFlags(QGraphicsView.OptimizationFlag.DontAdjustForAntialiasing |
                                  QGraphicsView.OptimizationFlag.DontSavePainterState)
        self.setCacheMode(QGraphicsView.CacheModeFlag.CacheBackground)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setBackgroundBrush(QColor("#ffffff" if PAPER[0] else "#1a1a1a"))
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.scale(1, -1)  # DXF y is up
        self.tool = None
        self._grip = None
        self._dragw = None                    # (note id, left side?) while a note is being resized
        self.left_ids = set()                 # notes in the left-hand column: their grip is on the bottom-left corner
        self.status = {}                      # note id -> "ok" / "verify" / "todo"
        self.menu_ok = True
        self._edit = None
        self._build_bar()
        self.horizontalScrollBar().valueChanged.connect(lambda *_: self._place_bar())
        self.verticalScrollBar().valueChanged.connect(lambda *_: self._place_bar())
        self.snaps = None                    # numpy array of snap points
        self._pan = None
        self._mark = None
        self._rub = None
        self.boxes = {}                      # note id -> (x0, y0, x1, y1) of its text on the drawing
        self.targets = {}                    # note id -> (x, y) of its leader dot
        self.sel = set()
        self.hover = None
        self._ov = {}
        self._press = None
        self._last = None
        self._moved = False
        self._band = None
        self._band0 = None
        self._shift = False
        self._dragn = None                   # (note id, press point in the scene) while a note is being dragged
        self._ghost = None
        self._dragd = None                   # (note id) while a leader dot is being dragged
        self.last_free = False
        self._fit_scale = None
        self._zoom_goal = None
        self._zoom_anim = None
        self._aa_timer = QTimer(self)
        self._aa_timer.setSingleShot(True)
        self._aa_timer.timeout.connect(lambda: self.setRenderHint(QPainter.RenderHint.Antialiasing, True))
        self._build_controls()

    def set_tool(self, on):
        self.tool = on
        self.viewport().setCursor(Qt.CursorShape.CrossCursor if on else Qt.CursorShape.ArrowCursor)
        self.show_snap(0, 0, False)
        self.rubber(None)

    # ---- smooth, clamped zoom; no antialiasing while things move, so panning and zooming stay fluid
    def _fast(self):
        self.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        self._aa_timer.start(160)

    def zoom_by(self, factor):
        cur = abs(self.transform().m11())
        base = self._fit_scale or cur
        goal = (self._zoom_goal or cur) * factor
        goal = max(base * 0.25, min(base * 120, goal))
        self._zoom_goal = goal
        if self._zoom_anim is None:
            self._zoom_anim = QVariantAnimation(self)
            self._zoom_anim.setDuration(130)
            self._zoom_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._zoom_anim.valueChanged.connect(self._zoom_step)
            self._zoom_anim.finished.connect(self._zoom_done)
        self._zoom_anim.stop()
        self._zoom_anim.setStartValue(cur)
        self._zoom_anim.setEndValue(goal)
        self._fast()
        self._zoom_anim.start()

    def _zoom_step(self, v):
        cur = abs(self.transform().m11())
        if cur > 0 and v > 0:
            self.scale(v / cur, v / cur)
            self._update_chip()
            self._place_bar()

    def _zoom_done(self):
        self._zoom_goal = None
        self._update_chip()

    def wheelEvent(self, e):
        self.zoom_by(1.25 if e.angleDelta().y() > 0 else 1 / 1.25)

    # ---- small controls on the canvas: zoom, fit, busy badge
    def _build_controls(self):
        vp = self.viewport()
        self._chip = QLabel("100%", vp)
        self._chip.setObjectName("canvaschip")
        self._btns = []
        for txt, tip, fn in (("\u25d0", "Switch between the white page and the dark screen", lambda: self.paper_toggle.emit()),
                             ("+", "Zoom in", lambda: self.zoom_by(1.4)), ("\u2212", "Zoom out", lambda: self.zoom_by(1 / 1.4)),
                             ("\u2922", "Show the whole detail (F)", lambda: self.fit())):
            b = QPushButton(txt, vp)
            b.setObjectName("canvasbtn")
            b.setToolTip(tip)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(fn)
            self._btns.append(b)
        self._busy = QLabel("Updating\u2026", vp)
        self._busy.setObjectName("busychip")
        self._busy.hide()
        self._place_controls()

    def _place_controls(self):
        vp = self.viewport()
        x = vp.width() - 12
        for b in reversed(self._btns):
            x -= b.width() or 30
            b.move(x, 12)
            x -= 6
        self._chip.adjustSize()
        self._chip.move(max(8, x - self._chip.width()), 14)
        self._busy.adjustSize()
        self._busy.move(14, 14)

    def _update_chip(self):
        base = self._fit_scale or abs(self.transform().m11())
        self._chip.setText(f"{abs(self.transform().m11()) / base * 100:.0f}%" if base else "")
        self._place_controls()

    def set_busy(self, on):
        self._busy.setVisible(bool(on))
        self._busy.raise_()
        if on:
            self._place_controls()
            QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place_controls()
        self._place_bar()

    def drawForeground(self, painter, rect):
        sc = self.scene()
        if sc is not None and not sc.items():
            painter.save()
            painter.resetTransform()
            painter.setPen(QColor("#6a6a72"))
            f = painter.font()
            f.setPointSize(13)
            painter.setFont(f)
            painter.drawText(self.viewport().rect(), Qt.AlignmentFlag.AlignCenter,
                             "Drop a DWG or DXF of your detail here\nor use Open detail")
            painter.restore()

    # ---- notes on the drawing: highlight, hit test
    def set_boxes(self, boxes, targets):
        self.boxes, self.targets = dict(boxes), dict(targets)
        self._ov = {}
        self._grip = None
        sc = self.scene()
        if sc is None:
            return
        for iid, (x0, y0, x1, y1) in self.boxes.items():
            rp = QPainterPath()
            rad = min(x1 - x0, y1 - y0) * 0.06
            rp.addRoundedRect(QRectF(x0, y0, x1 - x0, y1 - y0), rad, rad)
            r = QGraphicsPathItem(rp)
            r.setZValue(9e6)
            ring = None
            if iid in self.targets:
                ring = QGraphicsEllipseItem(-9, -9, 18, 18)
                ring.setFlag(QGraphicsEllipseItem.GraphicsItemFlag.ItemIgnoresTransformations)
                ring.setPos(*self.targets[iid])
                ring.setZValue(9e6)
                sc.addItem(ring)
            sc.addItem(r)
            self._ov[iid] = (r, ring)
        self._style()
        self._update_grip()

    def set_selected(self, ids):
        self.sel = set(ids)
        self._style()
        self._place_bar()
        self._update_grip()

    # ---- resize grip on the corner of a selected note
    def _grip_corner(self):
        ids = [i for i in self.sel if i in self.boxes]
        if len(ids) != 1:
            return None
        iid = ids[0]
        x0, y0, x1, y1 = self.boxes[iid]
        left = iid in self.left_ids
        return iid, (x0 if left else x1), y0, left

    def _update_grip(self):
        sc = self.scene()
        if sc is None:
            return
        try:
            gone = self._grip is None or self._grip.scene() is not sc
        except RuntimeError:
            gone = True
        c = self._grip_corner()
        if gone:
            self._grip = QGraphicsRectItem(-7, -7, 14, 14)
            self._grip.setFlag(QGraphicsRectItem.GraphicsItemFlag.ItemIgnoresTransformations)
            self._grip.setBrush(QColor("#ffd600"))
            self._grip.setPen(QPen(QColor("#222"), 1))
            self._grip.setZValue(9.5e6)
            self._grip.setToolTip("Drag to make this note wider or narrower; the text re-flows to fit")
            sc.addItem(self._grip)
        if c is None or self._dragn is not None:
            self._grip.setVisible(False)
            return
        self._grip.setPos(c[1], c[2])
        self._grip.setVisible(True)

    def grip_at(self, sp):
        c = self._grip_corner()
        if c is None:
            return None
        tol = 13 / max(abs(self.transform().m11()), 1e-9)
        if abs(sp.x() - c[1]) <= tol and abs(sp.y() - c[2]) <= tol:
            return c[0], c[3]
        return None

    def set_status(self, st):
        self.status = dict(st)
        self._style()

    # ---- floating bar next to the selected note(s)
    def _build_bar(self):
        from PySide6.QtWidgets import QMenu
        self._bar = QFrame(self.viewport())
        self._bar.setObjectName("notebar")
        self._bar.setStyleSheet("#notebar{background:#26262b;border:1px solid #555;border-radius:8px;}"
                                "#notebar QPushButton{padding:3px 9px;border-radius:6px;}")
        lay = QHBoxLayout(self._bar)
        lay.setContentsMargins(5, 4, 5, 4)
        lay.setSpacing(4)
        for lab, key, tip in (("Spec", "spec", "Choose this note's specification"), ("In line", "snap", "Snap to the note column"),
                              ("Delete", "delete", "Remove the selected notes")):
            b = QPushButton(lab)
            b.setToolTip(tip)
            b.clicked.connect(lambda _c=False, k=key: self.bar_action.emit(k))
            lay.addWidget(b)
        pb = QPushButton("Pointer \u25be")
        pb.setToolTip("Leader end: dot, arrow, ring, tick, none")
        m = QMenu(pb)
        for lab, k in (("Dot", "dot"), ("Arrow", "arrow"), ("Ring", "ring"), ("Tick", "tick"), ("None", "none")):
            m.addAction(lab, lambda kk=k: self.bar_action.emit("ptr:" + kk))
        pb.setMenu(m)
        lay.addWidget(pb)
        self._bar.adjustSize()
        self._bar.hide()

    def _place_bar(self):
        try:
            ids = [i for i in self.sel if i in self.boxes]
            if not ids or self._dragn is not None or self._dragd is not None or self._edit is not None:
                self._bar.hide()
                return
            x0 = min(self.boxes[i][0] for i in ids)
            x1 = max(self.boxes[i][2] for i in ids)
            y1 = max(self.boxes[i][3] for i in ids)
            a = self.mapFromScene(x0, y1)
            b = self.mapFromScene(x1, y1)
            self._bar.adjustSize()
            x = max(4, min(a.x(), self.viewport().width() - self._bar.width() - 4))
            y = a.y() - self._bar.height() - 6
            if y < 4:                                  # no room above: put the bar beside the note instead
                x = max(4, a.x() - self._bar.width() - 8)
                y = max(4, a.y())
            self._bar.move(x, y)
            self._bar.show()
            self._bar.raise_()
        except RuntimeError:
            pass

    # ---- type the note text on the drawing
    def begin_edit(self, iid, text):
        bx = self.boxes.get(iid)
        if not bx:
            return
        self.end_edit(False)
        a, b = self.mapFromScene(bx[0], bx[3]), self.mapFromScene(bx[2], bx[1])
        w, h = max(300, abs(b.x() - a.x())), max(110, abs(b.y() - a.y()))
        ed = NoteEdit(self.viewport())
        ed.done.connect(self.end_edit)
        ed.setPlainText(text)
        ed.setStyleSheet("QPlainTextEdit{background:#202024;color:#fff;border:2px solid #ffd600;border-radius:8px;font-size:13px;padding:6px;}")
        ed.setGeometry(max(0, min(a.x(), self.viewport().width() - w)), max(0, a.y()), w, h)
        ed.setToolTip("Enter = save, Shift+Enter = new line, Esc = cancel")
        ed.show()
        ed.setFocus()
        ed.selectAll()
        self._edit = (iid, ed)
        self._bar.hide()

    def end_edit(self, save=False):
        if self._edit is None:
            return
        iid, ed = self._edit
        self._edit = None
        txt = " ".join(ed.toPlainText().split())
        ed.deleteLater()
        if save and txt:
            self.note_text.emit(iid, txt)
        self._place_bar()
        self.setFocus()

    def _style(self):
        for iid, (r, ring) in self._ov.items():
            try:
                on, hov = iid in self.sel, iid == self.hover
                if on:
                    r.setBrush(QColor(255, 214, 0, 70))
                    pen = QPen(QColor("#ffd600"), 2)
                elif hov:
                    r.setBrush(QColor(0, 229, 255, 35))
                    pen = QPen(QColor("#00e5ff"), 1.5)
                else:
                    r.setBrush(Qt.BrushStyle.NoBrush)
                    col = {"ok": "#43a047", "verify": "#ff5a6e", "todo": "#ffb300"}.get(self.status.get(iid))
                    pen = QPen(QColor(col), 1.5) if col else QPen(Qt.PenStyle.NoPen)
                pen.setCosmetic(True)
                r.setPen(pen)
                if ring is not None:
                    rp = QPen(QColor("#ffd600"), 3)
                    rp.setCosmetic(True)
                    ring.setPen(rp if on else QPen(Qt.PenStyle.NoPen))
            except RuntimeError:
                pass

    def dot_at(self, p):
        tol = 9 / max(abs(self.transform().m11()), 1e-9)
        best = None
        for iid, (tx, ty) in self.targets.items():
            d = max(abs(tx - p.x()), abs(ty - p.y()))
            if d <= tol and (best is None or d < best[0]):
                best = (d, iid)
        return best[1] if best else None

    def _show_ghost(self, a, b):
        try:
            gone = self._ghost is None or self._ghost.scene() is not self.scene()
        except RuntimeError:          # the scene was rebuilt and took the line with it
            gone = True
        if gone:
            self._ghost = QGraphicsLineItem()
            gp = QPen(QColor("#ffd600"), 1.5, Qt.PenStyle.DashLine)
            gp.setCosmetic(True)
            self._ghost.setPen(gp)
            self._ghost.setZValue(9e6)
            self.scene().addItem(self._ghost)
        self._ghost.setLine(a[0], a[1], b[0], b[1])
        self._ghost.setVisible(True)

    def _hide_ghost(self):
        try:
            if self._ghost is not None:
                self._ghost.setVisible(False)
        except RuntimeError:
            self._ghost = None

    def note_at(self, p):
        best = None
        for iid, (x0, y0, x1, y1) in self.boxes.items():
            if x0 <= p.x() <= x1 and y0 <= p.y() <= y1:
                a = (x1 - x0) * (y1 - y0)
                if best is None or a < best[0]:
                    best = (a, iid)
        if best:
            return best[1]
        tol = 10 / max(abs(self.transform().m11()), 1e-9)
        for iid, (tx, ty) in self.targets.items():
            if abs(tx - p.x()) <= tol and abs(ty - p.y()) <= tol:
                return iid
        return None

    def fit(self):
        sc = self.scene()
        if sc and not sc.itemsBoundingRect().isEmpty():
            r = sc.itemsBoundingRect()
            self.fitInView(r.adjusted(-r.width() * 0.03, -r.height() * 0.03, r.width() * 0.03, r.height() * 0.03),
                           Qt.AspectRatioMode.KeepAspectRatio)
            self._fit_scale = abs(self.transform().m11())
            self._update_chip()

    # ---- snapping to the drawing's own points
    def snap(self, sp):
        x, y = sp.x(), sp.y()
        if self.snaps is None or len(self.snaps) == 0:
            return x, y, False
        import numpy as np
        tol = 14 / max(abs(self.transform().m11()), 1e-9)
        d = np.hypot(self.snaps[:, 0] - x, self.snaps[:, 1] - y)
        i = int(d.argmin())
        if d[i] <= tol:
            return float(self.snaps[i, 0]), float(self.snaps[i, 1]), True
        return x, y, False

    def _pt(self, e):
        if self.tool in ("spec", "edit", "del"):      # picking a part needs the exact spot, not the nearest corner
            p = self.mapToScene(e.position().toPoint())
            return p.x(), p.y(), False
        return self.snap(self.mapToScene(e.position().toPoint()))

    def show_snap(self, x, y, on):
        sc = self.scene()
        if sc is None:
            return
        try:
            gone = self._mark is None or self._mark.scene() is not sc
        except RuntimeError:          # the scene was rebuilt and took the marker with it
            gone = True
        if gone:
            self._mark = QGraphicsEllipseItem(-5, -5, 10, 10)
            self._mark.setFlag(QGraphicsEllipseItem.GraphicsItemFlag.ItemIgnoresTransformations)
            self._mark.setPen(QPen(QColor("#00e5ff"), 2))
            self._mark.setZValue(1e7)
            sc.addItem(self._mark)
        self._mark.setPos(x, y)
        self._mark.setVisible(bool(on))

    def rubber(self, pts, closed=False):
        sc = self.scene()
        if sc is None:
            return
        try:
            gone = self._rub is None or self._rub.scene() is not sc
        except RuntimeError:
            gone = True
        if gone:
            self._rub = QGraphicsPathItem()
            pen = QPen(QColor("#00e5ff"), 1.5, Qt.PenStyle.DashLine)
            pen.setCosmetic(True)
            self._rub.setPen(pen)
            self._rub.setZValue(1e7)
            sc.addItem(self._rub)
        if not pts or len(pts) < 2:
            self._rub.setVisible(False)
            return
        path = QPainterPath()
        path.moveTo(*pts[0])
        for q in pts[1:]:
            path.lineTo(*q)
        if closed:
            path.closeSubpath()
        self._rub.setPath(path)
        self._rub.setVisible(True)

    # ---- mouse: drag pans, a click picks/draws, Shift+drag selects a box of notes, middle button also pans
    def mousePressEvent(self, e):
        self.setFocus()
        if e.button() == Qt.MouseButton.MiddleButton:
            self._pan = e.position()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if e.button() == Qt.MouseButton.LeftButton:
            self._press = e.position()
            self._last = e.position()
            self._moved = False
            self._shift = bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            sp = self.mapToScene(e.position().toPoint())
            gr = self.grip_at(sp)
            if gr is not None and not self._shift:
                self._dragw = gr                 # the corner grip: a drag changes the note's width
                self._bar.hide()
                return
            dot = self.dot_at(sp)
            if dot is not None and not self._shift:
                self._dragd = dot                # pressing on a leader dot: a drag moves where the note points
                return
            hit = self.note_at(sp)
            bx = self.boxes.get(hit) if hit is not None else None
            if bx and bx[0] <= sp.x() <= bx[2] and bx[1] <= sp.y() <= bx[3] and not self._shift:
                self._dragn = (hit, sp)          # pressing on a note's text: a drag moves that note
            return
        if e.button() == Qt.MouseButton.RightButton and self.menu_ok:
            hit = self.note_at(self.mapToScene(e.position().toPoint()))
            if hit is not None:
                self.note_menu.emit(hit, e.globalPosition().toPoint())
                return
        if e.button() == Qt.MouseButton.RightButton and self.tool:
            x, y, _ = self._pt(e)
            self.clicked.emit(x, y, 2)
            return
        super().mousePressEvent(e)

    def _scroll_by(self, d):
        self._fast()
        self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - int(d.x()))
        self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(d.y()))

    def mouseMoveEvent(self, e):
        if self._pan is not None:
            d = e.position() - self._pan
            self._pan = e.position()
            self._scroll_by(d)
            return
        if self._press is not None:
            if not self._moved and (e.position() - self._press).manhattanLength() > 5:
                self._moved = True
                self._bar.hide()
                if self._shift:
                    self._band0 = self._press.toPoint()
                    self._band = QRubberBand(QRubberBand.Shape.Rectangle, self.viewport())
                else:
                    self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            if self._moved and self._dragw is not None:
                iid, left = self._dragw
                p1 = self.mapToScene(e.position().toPoint())
                x0, y0, x1, y1 = self.boxes[iid]
                nx0, nx1 = (min(p1.x(), x1 - 1), x1) if left else (x0, max(p1.x(), x0 + 1))
                it = self._ov.get(iid)
                if it:
                    rp = QPainterPath()
                    rp.addRoundedRect(QRectF(nx0, y0, nx1 - nx0, y1 - y0), 0, 0)
                    it[0].setPath(rp)
                    it[0].setBrush(QColor(255, 214, 0, 70))
                if self._grip is not None:
                    self._grip.setPos(nx0 if left else nx1, y0)
                self.viewport().setCursor(Qt.CursorShape.SizeHorCursor)
                return
            if self._moved and self._dragd is not None:
                p1 = self.mapToScene(e.position().toPoint())
                x0, y0, x1, y1 = self.boxes[self._dragd]
                self._show_ghost((x0, (y0 + y1) / 2), (p1.x(), p1.y()))
                ov = self._ov.get(self._dragd)
                if ov and ov[1] is not None:
                    tx, ty = self.targets[self._dragd]
                    ov[1].setPen(QPen(QColor("#ffd600"), 3))
                    ov[1].setPos(p1.x(), p1.y())
                self.viewport().setCursor(Qt.CursorShape.SizeAllCursor)
                return
            if self._moved and self._dragn is not None:
                nid, p0 = self._dragn
                p1 = self.mapToScene(e.position().toPoint())
                it = self._ov.get(nid)
                if it:
                    dx, dy = p1.x() - p0.x(), p1.y() - p0.y()
                    it[0].setPos(dx, dy)
                    it[0].setBrush(QColor(255, 214, 0, 110))
                    x0, y0, x1, y1 = self.boxes[nid]
                    tgt = self.targets.get(nid)
                    if tgt:
                        self._show_ghost((x0 + dx, (y0 + y1) / 2 + dy), tgt)
                    self.viewport().setCursor(Qt.CursorShape.SizeAllCursor)
                return
            if self._moved:
                if self._band is not None:
                    from PySide6.QtCore import QRect
                    self._band.setGeometry(QRect(self._band0, e.position().toPoint()).normalized())
                    self._band.show()
                else:
                    self._scroll_by(e.position() - self._last)
                self._last = e.position()
            return
        sp = self.mapToScene(e.position().toPoint())
        h = self.note_at(sp)
        if h != self.hover:
            self.hover = h
            self._style()
        if self.tool:
            x, y, on = self._pt(e)
            self.show_snap(x, y, on and h is None)
            self.moved.emit(x, y)
        if self.grip_at(sp) is not None:
            self.viewport().setCursor(Qt.CursorShape.SizeHorCursor)
            return
        self.viewport().setCursor(Qt.CursorShape.SizeAllCursor if (h is not None or self.dot_at(sp) is not None) else
                                  (Qt.CursorShape.CrossCursor if self.tool else Qt.CursorShape.ArrowCursor))

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.MiddleButton and self._pan is not None:
            self._pan = None
            self.viewport().setCursor(Qt.CursorShape.CrossCursor if self.tool else Qt.CursorShape.ArrowCursor)
            return
        if e.button() == Qt.MouseButton.LeftButton and self._press is not None:
            add = bool(e.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier))
            if self._dragw is not None:
                iid, left = self._dragw
                self._dragw = None
                if self._moved:
                    p1 = self.mapToScene(e.position().toPoint())
                    self.note_resized.emit(iid, p1.x())
                self._press = None
                self._moved = False
                self.viewport().setCursor(Qt.CursorShape.CrossCursor if self.tool else Qt.CursorShape.ArrowCursor)
                return
            if self._dragd is not None and self._moved:
                p1 = self.mapToScene(e.position().toPoint())
                nid = self._dragd
                self._dragd = None
                self._hide_ghost()
                self.target_moved.emit(nid, p1.x(), p1.y())
                self._press = None
                self._moved = False
                self.viewport().setCursor(Qt.CursorShape.CrossCursor if self.tool else Qt.CursorShape.ArrowCursor)
                return
            self._dragd = None
            if self._dragn is not None and self._moved:
                nid, p0 = self._dragn
                p1 = self.mapToScene(e.position().toPoint())
                x0, y0, x1, y1 = self.boxes[nid]
                self._dragn = None
                self._hide_ghost()
                self.last_free = bool(e.modifiers() & Qt.KeyboardModifier.AltModifier)
                self.note_moved.emit(nid, x0 + p1.x() - p0.x(), y1 + p1.y() - p0.y())
                self._press = None
                self._moved = False
                self.viewport().setCursor(Qt.CursorShape.CrossCursor if self.tool else Qt.CursorShape.ArrowCursor)
                return
            self._dragn = None
            if self._band is not None:
                a = self.mapToScene(self._band0)
                b = self.mapToScene(e.position().toPoint())
                r = QRectF(a, b).normalized()
                ids = [i for i, (x0, y0, x1, y1) in self.boxes.items() if r.intersects(QRectF(x0, y0, x1 - x0, y1 - y0))]
                self._band.hide()
                self._band.deleteLater()
                self._band = None
                self.box_selected.emit(ids, bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier))
            elif not self._moved:
                sp = self.mapToScene(e.position().toPoint())
                hit = self.note_at(sp)
                if hit is not None:
                    self.note_clicked.emit(hit, add)
                elif self.tool:
                    x, y, _ = self._pt(e)
                    self.clicked.emit(x, y, 1)
                else:
                    self.note_clicked.emit(-1, add)
            self._press = None
            self._moved = False
            self.viewport().setCursor(Qt.CursorShape.CrossCursor if self.tool else Qt.CursorShape.ArrowCursor)
            return
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        self._dragw = None
        self._press = None
        self._dragn = None
        self._dragd = None
        if e.button() == Qt.MouseButton.LeftButton:
            hit = self.note_at(self.mapToScene(e.position().toPoint()))
            if hit is not None:
                self.note_opened.emit(hit)

    def leaveEvent(self, e):
        if self.hover is not None:
            self.hover = None
            self._style()
        super().leaveEvent(e)

    def keyPressEvent(self, e):
        k, m = e.key(), e.modifiers()
        if k in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_req.emit()
        elif k == Qt.Key.Key_Escape:
            self.note_clicked.emit(-1, False)
        elif k == Qt.Key.Key_F:
            self.fit()
        elif k == Qt.Key.Key_A and m & Qt.KeyboardModifier.ControlModifier:
            self.box_selected.emit(list(self.boxes), False)
        elif k in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.zoom_by(1.3)
        elif k == Qt.Key.Key_Minus:
            self.zoom_by(1 / 1.3)
        else:
            super().keyPressEvent(e)


def collect_snaps(doc):
    """end points / corners of everything in the detail, for snapping"""
    import numpy as np
    from ezdxf import path as ezpath
    pts = []
    for e in doc.modelspace():
        try:
            t = e.dxftype()
            if t == "LINE":
                pts += [(e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y)]
            elif t == "LWPOLYLINE":
                pts += [(p[0], p[1]) for p in e.get_points()]
            elif t == "HATCH":
                for pth in ezpath.from_hatch(e):
                    pts += [(v.x, v.y) for v in pth.control_vertices]
        except Exception:
            continue
        if len(pts) > 60000:
            break
    return np.array(pts, dtype=float) if pts else None


PAPER = [True]                                   # the detail on a white page (black lines, brown soil); the DXF itself is never changed by this


def build_scene(doc, paper=None):
    from ezdxf.addons.drawing import Frontend, RenderContext
    from ezdxf.addons.drawing.pyqt import PyQtBackend
    paper = PAPER[0] if paper is None else paper
    scene = QGraphicsScene()
    if paper:
        try:
            import detail_crop
            pd = detail_crop.paper_doc(doc)
            ctx = RenderContext(pd)
            ctx.set_current_layout(pd.modelspace())
            lp = ctx.current_layout_properties
            lp.set_colors("#ffffff")
            Frontend(ctx, PyQtBackend(scene)).draw_layout(pd.modelspace(), finalize=True, layout_properties=lp)
            return scene
        except Exception:
            scene = QGraphicsScene()
    Frontend(RenderContext(doc), PyQtBackend(scene)).draw_layout(doc.modelspace(), finalize=True)
    return scene


def marked_image_b64(scene, items):
    markers = []
    for it in items:
        e = QGraphicsEllipseItem(-11, -11, 22, 22)
        e.setFlag(QGraphicsEllipseItem.GraphicsItemFlag.ItemIgnoresTransformations)
        e.setBrush(QColor(RED))
        e.setPen(QColor("white"))
        e.setPos(*it["point"])
        e.setZValue(1e6)
        t = QGraphicsSimpleTextItem(str(it["id"]), e)
        f = t.font()
        f.setBold(True)
        f.setPointSize(9)
        t.setFont(f)
        t.setBrush(QColor("white"))
        r = t.boundingRect()
        t.setPos(-r.width() / 2, -r.height() / 2)
        scene.addItem(e)
        markers.append(e)
    v = View()
    v.setScene(scene)
    v.resize(1500, 1100)
    v.show()
    QApplication.processEvents()
    v.fit()
    QApplication.processEvents()
    img = v.grab().toImage()
    v.hide()
    for m in markers:
        scene.removeItem(m)
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return base64.b64encode(bytes(ba)).decode()


# ---------------------------------------------------------------- settings dialog
class SettingsDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(520)
        form = QFormLayout(self)
        self.key = QLineEdit(api_key())
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.setPlaceholderText("Anthropic API key (shared with the SANS Calc)")
        form.addRow("API key", self.key)
        row = QHBoxLayout()
        self.oda = QLineEdit(core.find_oda() or "")
        b = QPushButton("Browse...")
        b.clicked.connect(self.browse)
        row.addWidget(self.oda)
        row.addWidget(b)
        form.addRow("ODA File Converter", row)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def browse(self):
        p, _ = QFileDialog.getOpenFileName(self, "ODAFileConverter.exe", "", "Program (*.exe)")
        if p:
            self.oda.setText(p)

    def save(self):
        d = read_json(CALC_SETTINGS)
        if self.key.text().strip() != d.get("api_key", ""):
            d["api_key"] = self.key.text().strip()
            d.setdefault("provider", "Claude (Anthropic)")
            write_json(CALC_SETTINGS, d)
        o = read_json(OWN_SETTINGS)
        o["oda"] = self.oda.text().strip()
        write_json(OWN_SETTINGS, o)
        if o["oda"]:
            os.environ["ODA_CONVERTER"] = o["oda"]


# ---------------------------------------------------------------- main window
def load_custom():
    return [d for d in read_json(OWN_SETTINGS).get("custom_specs", []) if d.get("label") and d.get("note")]


def save_custom(entry):
    o = read_json(OWN_SETTINGS)
    lst = [d for d in o.get("custom_specs", []) if d.get("label") != entry["label"]]
    lst.append(entry)
    o["custom_specs"] = lst
    write_json(OWN_SETTINGS, o)


def approved_set():
    return set(read_json(OWN_SETTINGS).get("approved", []))


def approve_notes(texts, on=True):
    o = read_json(OWN_SETTINGS)
    cur = set(o.get("approved", []))
    for t in texts:
        n = refs.norm(t)
        if n:
            (cur.add if on else cur.discard)(n)
    o["approved"] = sorted(cur)
    write_json(OWN_SETTINGS, o)


def mapping_get(name):
    return read_json(OWN_SETTINGS).get("mapping", {}).get(refs.norm(name))


def mapping_set(name, note):
    o = read_json(OWN_SETTINGS)
    m = o.get("mapping", {})
    m[refs.norm(name)] = note
    o["mapping"] = m
    write_json(OWN_SETTINGS, o)


def layer_get(layer):
    k = refs.norm(layer)
    return read_json(OWN_SETTINGS).get("layer_map", {}).get(k) if k and k != "0" else None


def layer_set(layer, note):
    k = refs.norm(layer)
    if not k or k == "0":
        return
    o = read_json(OWN_SETTINGS)
    m = o.get("layer_map", {})
    m[k] = note
    o["layer_map"] = m
    write_json(OWN_SETTINGS, o)


def preset_all():
    return read_json(OWN_SETTINGS).get("presets", {})


def preset_save(name, d):
    o = read_json(OWN_SETTINGS)
    p = o.get("presets", {})
    p[name] = d
    o["presets"] = p
    write_json(OWN_SETTINGS, o)


def preset_delete(name):
    o = read_json(OWN_SETTINGS)
    o.get("presets", {}).pop(name, None)
    write_json(OWN_SETTINGS, o)


def ref_text(category):
    """-> (short, long) or None"""
    return refs.ref_for(category)


class OptionDelegate(QStyledItemDelegate):
    """One option = a bold title and a muted preview of its note, so you can choose without opening each one."""

    def sizeHint(self, option, index):
        return QSize(option.rect.width(), 58)

    def paint(self, painter, option, index):
        from PySide6.QtGui import QFontMetrics
        painter.save()
        r = option.rect.adjusted(4, 2, -4, -2)
        sel = bool(option.state & QStyle.StateFlag.State_Selected)
        hov = bool(option.state & QStyle.StateFlag.State_MouseOver)
        if sel:
            painter.setBrush(_col("#4a0f1c"))
            painter.setPen(QPen(QColor(RED), 1))
        elif hov:
            painter.setBrush(_col("#26262b"))
            painter.setPen(Qt.PenStyle.NoPen)
        else:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(r, 8, 8)
        f = painter.font()
        f.setBold(True)
        f.setPointSize(11)
        painter.setFont(f)
        painter.setPen(_col("#f2f2f4"))
        tag = index.data(Qt.ItemDataRole.UserRole + 1) or ""
        title = index.data(Qt.ItemDataRole.DisplayRole) or ""
        tr = r.adjusted(12, 6, -12, 0)
        painter.drawText(tr, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
                         QFontMetrics(f).elidedText(title, Qt.TextElideMode.ElideRight, tr.width() - (150 if tag else 0)))
        f.setBold(False)
        f.setPointSize(9)
        painter.setFont(f)
        if tag:
            painter.setPen(_col("#9aa0a6"))
            painter.drawText(tr, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop,
                             QFontMetrics(f).elidedText(tag, Qt.TextElideMode.ElideRight, 190))
        painter.setPen(_col("#9a9aa2"))
        note = index.data(Qt.ItemDataRole.UserRole) or ""
        br = r.adjusted(12, 28, -12, -4)
        painter.drawText(br, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
                         QFontMetrics(f).elidedText(note, Qt.TextElideMode.ElideRight, br.width()))
        painter.restore()


class SpecDialog(QDialog):
    """Pick a specification from the catalog for one part of the detail. The note can be edited before it is used."""

    def __init__(self, parent, title, cat_name, measured=None, current="", name="", typed=""):
        super().__init__(parent)
        self.name = name
        self._mk = getattr(parent, "make_icon", None)          # vector icons from the program (emoji when this runs on its own)
        self._light = bool(getattr(parent, "is_light", None) and parent.is_light())
        self.setWindowTitle("Choose specification")
        self.resize(980, 640)
        self.note = ""
        self.custom = load_custom()
        self.measured = measured
        v = QVBoxLayout(self)
        v.setSpacing(10)
        head = QLabel("<span style='font-size:15px'><b>%s</b></span>" % title +
                      (f"   <span style='color:#9aa0a6'>drawn thickness about <b style='color:#e8e8ea'>{measured} mm</b></span>" if measured else ""))
        v.addWidget(head)
        self.search = QLineEdit()
        self.search.setPlaceholderText("\U0001F50E  Type what it is  (e.g. concrete coping)  and the note is written for you")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumHeight(40)
        v.addWidget(self.search)
        chips = QHBoxLayout()
        chips.setSpacing(6)
        lab_ = QLabel("Try:")
        lab_.setObjectName("muted")
        chips.addWidget(lab_)
        for ex in icons.EXAMPLES:
            cb = QPushButton(ex)
            cb.setObjectName("chip")
            cb.setCursor(Qt.CursorShape.PointingHandCursor)
            cb.clicked.connect(lambda _=False, t=ex: self.search.setText(t))
            chips.addWidget(cb)
        chips.addStretch()
        v.addLayout(chips)
        row = QHBoxLayout()
        self.cats = QTreeWidget()
        self.cats.setHeaderHidden(True)
        self.cats.setIndentation(14)
        self.cats.setIconSize(QSize(18, 18))
        self.cats.setMaximumWidth(290)
        self.cats.setMinimumWidth(230)
        self.cats.setUniformRowHeights(True)
        self.cats.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.opts = QListWidget()
        self.opts.setItemDelegate(OptionDelegate(self.opts))
        self.opts.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.opts.setMouseTracking(True)
        self.opts.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        row.addWidget(self.cats)
        row.addWidget(self.opts, 1)
        v.addLayout(row, 1)
        nl_ = QLabel("Your note  <span style='color:#9aa0a6'>(change the wording if you like)</span>")
        nl_.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(nl_)
        self.text = QTextEdit()
        self.text.setMaximumHeight(84)
        self.text.setAcceptRichText(False)
        v.addWidget(self.text)
        self.ref_lbl = QLabel("")
        self.ref_lbl.setWordWrap(True)
        self.ref_lbl.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(self.ref_lbl)
        self.text.textChanged.connect(self._ref)
        # the less-used controls fold away
        self.more_btn = QPushButton("More options  \u25B8")
        self.more_btn.setObjectName("chip")
        self.more_btn.setCheckable(True)
        more = QWidget()
        mh = QHBoxLayout(more)
        mh.setContentsMargins(0, 0, 0, 0)
        self.remember = QCheckBox(f"Remember this note for \u201c{name}\u201d" if name else "Remember")
        self.remember.setChecked(bool(name) and name.upper() not in ("SOLID", "WOOD"))
        self.remember.setVisible(bool(name))
        mh.addWidget(self.remember)
        mh.addStretch()
        self.appr_btn = QPushButton("Approve this wording")
        self.appr_btn.setToolTip("Marks this exact wording as checked by you against the standard. It then shows a green tick everywhere.")
        self.appr_btn.clicked.connect(self.toggle_approve)
        mh.addWidget(self.appr_btn)
        bs = QPushButton("Save to My specs...")
        bs.clicked.connect(self.save_mine)
        mh.addWidget(bs)
        more.setVisible(False)
        self.more_btn.toggled.connect(lambda on: (more.setVisible(on), self.more_btn.setText("More options  " + ("\u25BE" if on else "\u25B8"))))
        br = QHBoxLayout()
        self.cnt = QLabel(f"{cat.count()} specifications")
        self.cnt.setObjectName("muted")
        br.addWidget(self.more_btn)
        br.addWidget(self.cnt)
        br.addStretch()
        self.ai_btn = QPushButton("Write it with AI")
        self.ai_btn.setToolTip("Asks Claude to write the full detailed note from the words you typed (needs the internet and your API key).")
        self.ai_btn.clicked.connect(self.ask_ai)
        self.ai_btn.setVisible(bool(api_key()))
        br.addWidget(self.ai_btn)
        bo = QPushButton("Use this note")
        bo.setObjectName("primary")
        bo.setDefault(True)
        bo.clicked.connect(self.use)
        bc = QPushButton("Cancel")
        bc.clicked.connect(self.reject)
        br.addWidget(bc)
        br.addWidget(bo)
        v.addWidget(more)
        v.addLayout(br)
        self._cur = current
        self.cat_name, self.title = cat_name, title
        self._fill_cats()
        self._select_cat(cat_name)
        self.cats.currentItemChanged.connect(lambda *_: self._fill_opts())
        self.opts.currentRowChanged.connect(self._pick)
        self.opts.itemDoubleClicked.connect(lambda *_: self.use())
        self.search.textChanged.connect(self._search)
        self._fill_opts(select=True)
        if current:
            self.text.setPlainText(current)
        if typed:
            self.search.setText(typed)
        self._ref()

    def category_now(self):
        return refs.category_of(self.text.toPlainText()) or self.cat_name

    def _ref(self):
        txt = self.text.toPlainText()
        if not txt.strip():
            self.ref_lbl.setText("")
            return
        r = ref_text(self.category_now())
        ok = refs.norm(txt) in approved_set()
        bits = []
        bits.append("<span style='color:#43a047'>&#10004; approved by you</span>" if ok else
                    "<span style='color:#ffb300'>not yet checked by you</span>")
        bits.append(f"reference: <b>{r[1]}</b> <span style='color:#9aa0a6'>(part level - confirm the clause)</span>"
                    if r else "<span style='color:#9aa0a6'>no reference for this group - check the standard yourself</span>")
        self.ref_lbl.setText("  |  ".join(bits))
        self.appr_btn.setText("Remove approval" if ok else "Approve this wording")

    def toggle_approve(self):
        txt = " ".join(self.text.toPlainText().split())
        if txt:
            approve_notes([txt], on=refs.norm(txt) not in approved_set())
            self._ref()

    def _all(self):
        d = {k: list(v) for k, v in cat.CATALOG.items()}
        if self.custom:
            d["My specs"] = [(c["label"], c["note"]) for c in self.custom]
        return d

    def _vico(self, item, name):
        if self._mk:
            item.setData(0, Qt.ItemDataRole.UserRole + 2, name)
            item.setIcon(0, self._mk(name, "#1c1f24" if self._light else "#eceef0", 18))

    def _fill_cats(self):
        self.cats.clear()
        self._cat_items = {}
        data = self._all()
        used = set()
        for ic, fam, groups in icons.FAMILIES:
            groups = [g for g in groups if g in data]
            if not groups:
                continue
            top = QTreeWidgetItem([fam if self._mk else f"{ic}  {fam}"])
            self._vico(top, icons.FAMILY_VICON.get(fam, "folder"))
            f = top.font(0)
            f.setBold(True)
            top.setFont(0, f)
            top.setData(0, Qt.ItemDataRole.UserRole, None)
            self.cats.addTopLevelItem(top)
            for g in groups:
                used.add(g)
                ch = QTreeWidgetItem([g if self._mk else f"{icons.ICONS.get(g, '')}  {g}"])
                self._vico(ch, icons.VICONS.get(g, "folder"))
                ch.setData(0, Qt.ItemDataRole.UserRole, g)
                ch.setToolTip(0, f"{len(data[g])} specifications")
                top.addChild(ch)
                self._cat_items[g] = ch
        for g in data:                              # anything not placed in a family
            if g not in used:
                ch = QTreeWidgetItem([g])
                ch.setData(0, Qt.ItemDataRole.UserRole, g)
                self.cats.addTopLevelItem(ch)
                self._cat_items[g] = ch

    def _select_cat(self, name):
        it = self._cat_items.get(name) or next(iter(self._cat_items.values()), None)
        if it is None:
            return
        self.cats.collapseAll()
        if it.parent() is not None:
            it.parent().setExpanded(True)
        self.cats.setCurrentItem(it)

    def _cur_cat(self):
        it = self.cats.currentItem()
        return it.data(0, Qt.ItemDataRole.UserRole) if it else None

    def _fill_opts(self, select=False):
        if self.search.text().strip():
            return
        k = self._cur_cat()
        if k is None and self.cats.currentItem() is not None:          # a family heading: open it, show its first group
            top = self.cats.currentItem()
            top.setExpanded(True)
            if top.childCount():
                self.cats.setCurrentItem(top.child(0))
            return
        opts = self._all().get(k, [])
        self._show(opts, [None] * len(opts))
        if select and opts:
            m_ = re.search(r"(\d+)\s*mm", self.name or "")
            self.opts.setCurrentRow(cat.match_index(opts, self.name, float(m_.group(1)) if m_ else self.measured))

    def _show(self, opts, cats):
        self.opts.blockSignals(True)
        self.opts.clear()
        self._notes = []
        for (lab, note), c in zip(opts, cats):
            it = QListWidgetItem(lab)
            it.setData(Qt.ItemDataRole.UserRole, note)
            it.setData(Qt.ItemDataRole.UserRole + 1, (c if self._mk else icons.ICONS.get(c, "") + "  " + c) if c else "")
            it.setToolTip(note)
            self.opts.addItem(it)
            self._notes.append(note)
        self.opts.blockSignals(False)

    def _search(self, txt):
        t = txt.strip().lower()
        if not t:
            self._fill_opts()
            return
        words = t.split()
        hits, cats = [], []
        for k, lst in self._all().items():
            for lab, note in lst:
                hay = (lab + " " + note + " " + k).lower()
                if all(w in hay for w in words):
                    hits.append((lab, note))
                    cats.append(k)
        note, rec = smart.smart_note(txt.strip())
        label = f"\u270E  Write it from what I typed:  {txt.strip()}" + (f"   [{rec}]" if rec else "")
        self._show([(label, note)] + hits, [None] + cats)
        self.cnt.setText(f"{len(hits)} catalog matches  -  the first line is the note written from your words")
        self.opts.setCurrentRow(0)

    def ask_ai(self):
        typed = self.search.text().strip() or self.title
        key = api_key()
        if not key:
            return
        ctx = [n for _l, n in cat.CATALOG.get(self.cat_name, [])[:3]]
        prompt = (f"Element typed: {typed}\nMaterial in the drawing: {self.title}\n"
                  + (f"Thickness measured from the drawing: about {self.measured} mm\n" if self.measured else "")
                  + "Examples of the house style:\n- " + "\n- ".join(ctx) + "\n\nWrite the note.")
        self.ai_btn.setEnabled(False)
        self.ai_btn.setText("Writing...")
        self._w = Worker(lambda: ai_text(prompt, key, api_model()))
        self._w.done.connect(self._ai_done)
        self._w.fail.connect(self._ai_fail)
        self._w.start()

    def _ai_done(self, txt):
        self.ai_btn.setEnabled(True)
        self.ai_btn.setText("Write it with AI")
        if txt:
            self.text.setPlainText(txt)

    def _ai_fail(self, msg):
        self.ai_btn.setEnabled(True)
        self.ai_btn.setText("Write it with AI")
        QMessageBox.warning(self, "AI", f"{msg}\n\nThe note written from your words is still available.")

    def _pick(self, r):
        if 0 <= r < len(self._notes):
            self.text.setPlainText(self._notes[r])

    def save_mine(self):
        txt = " ".join(self.text.toPlainText().split())
        if not txt:
            return
        lab, ok = QInputDialog.getText(self, "My specs", "Short name for this spec in the list:")
        if ok and lab.strip():
            e = {"label": lab.strip(), "note": txt}
            save_custom(e)
            self.custom = load_custom()
            self.search.clear()
            self._fill_cats()
            self._select_cat("My specs")

    def use(self):
        self.note = " ".join(self.text.toPlainText().split())
        self.cat_final = self.category_now()
        if self.note:
            self.accept()



class ProjectDialog(QDialog):
    """one page for a whole folder of details: counts, wording check, submission checklist, submission pack"""

    def __init__(self, win, data, name):
        super().__init__(win)
        self.win, self.data, self.name = win, data, name
        self.setWindowTitle("Project dashboard")
        self.resize(1180, 740)
        findings = win.project_findings()
        zone = None
        if win.xa_provider:
            try:
                d = win.xa_provider()
                zone = {"zone": d["zone"], "roof": d.get("roof"), "heavy": d.get("heavy"), "light": d.get("light")}
            except Exception:
                zone = None
        self.items = proj.checklist(data, zone, findings)
        root = QVBoxLayout(self)
        t = QLabel(f"<span style='font-size:20px;font-weight:700'>{name}</span><br>"
                   f"<span style='color:#a0a0aa'>{len(data)} details" + (f" · XA zone {zone['zone']}" if zone else "") + "</span>")
        root.addWidget(t)
        tt = proj.totals(data)
        tiles = QHBoxLayout()
        for n_, lab, col in ((tt["details"], "details", "#f2f2f4"), (tt["notes"], "notes written", "#f2f2f4"),
                             (tt["ok"], "checked by you", "#7ee2ae"), (tt["verify"], "to verify", "#ff9aa8"),
                             (tt["todo"], "no spec chosen", "#ffcf6b")):
            f = QFrame()
            f.setObjectName("pcard")
            f.setStyleSheet("#pcard{background:#17171b;border:1px solid #2a2a30;border-radius:12px;}QLabel{border:0;background:transparent;}")
            fl = QVBoxLayout(f)
            fl.setContentsMargins(14, 10, 14, 10)
            fl.addWidget(QLabel(f"<span style='font-size:28px;font-weight:700;color:{col}'>{n_}</span>"))
            fl.addWidget(QLabel(f"<span style='color:#a0a0aa'>{lab}</span>"))
            tiles.addWidget(f)
        root.addLayout(tiles)
        body = QHBoxLayout()
        left = QVBoxLayout()
        if findings:
            fb = QLabel("<b style='color:#ffcf6b'>Same material, different wording</b><br>" + "<br>".join(
                f"<b>{c}</b>: " + " | ".join(f"{w['txt'][:60]} <span style='color:#a0a0aa'>({', '.join(sorted(set(w['details'])))})</span>"
                                             for w in v.values()) for c, v in sorted(findings.items())[:6]))
            fb.setWordWrap(True)
            fb.setTextFormat(Qt.TextFormat.RichText)
            fb.setStyleSheet("QLabel{background:#221d10;border:1px solid #6b4d0e;border-radius:12px;padding:10px;}")
            left.addWidget(fb)
        grid = QWidget()
        gl = QGridLayout(grid)
        gl.setSpacing(10)
        for i, (d, v) in enumerate(sorted(data.items())):
            n = len(v["notes"])
            ok = sum(1 for *_x, s_ in v["notes"] if s_ == "ok")
            ver = sum(1 for *_x, s_ in v["notes"] if s_ == "verify")
            td = sum(1 for *_x, s_ in v["notes"] if s_ == "todo")
            f = QFrame()
            f.setObjectName("pcard")
            f.setStyleSheet("#pcard{background:#17171b;border:1px solid #2a2a30;border-radius:12px;}QLabel{border:0;background:transparent;}")
            fl = QVBoxLayout(f)
            fl.setContentsMargins(12, 10, 12, 10)
            fl.addWidget(QLabel(f"<b>{d}</b> <span style='color:#a0a0aa'>{n} note{'' if n == 1 else 's'}</span>"))
            bar = QProgressBar()
            bar.setRange(0, max(n, 1))
            bar.setValue(ok)
            bar.setTextVisible(False)
            bar.setFixedHeight(6)
            bar.setStyleSheet("QProgressBar{background:#2a2a31;border:0;border-radius:3px;}QProgressBar::chunk{background:#4cc38a;border-radius:3px;}")
            fl.addWidget(bar)
            fl.addWidget(QLabel(f"<span style='color:#7ee2ae'>{ok} checked</span>  <span style='color:#ff9aa8'>{ver} verify</span>  "
                                f"<span style='color:#ffcf6b'>{td} open</span>"))
            gl.addWidget(f, i // 2, i % 2)
        gl.setRowStretch(len(data) // 2 + 1, 1)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(grid)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        left.addWidget(sc, 1)
        body.addLayout(left, 3)
        right = QVBoxLayout()
        ck = QLabel(self.checklist_rich())
        ck.setWordWrap(True)
        ck.setTextFormat(Qt.TextFormat.RichText)
        ck.setAlignment(Qt.AlignmentFlag.AlignTop)
        ck.setStyleSheet("QLabel{background:#17171b;border:0;border-radius:12px;padding:14px;}")
        ks = QScrollArea()
        ks.setWidgetResizable(True)
        ks.setWidget(ck)
        ks.setFrameShape(QFrame.Shape.NoFrame)
        right.addWidget(ks, 1)
        nt = QLabel("The checklist only reads what the notes say. You still approve each note, and the engineer's design and the local authority's own requirements apply.")
        nt.setWordWrap(True)
        nt.setObjectName("muted")
        right.addWidget(nt)
        body.addLayout(right, 2)
        root.addLayout(body, 1)
        bb = QHBoxLayout()
        b1 = QPushButton("Project schedule (PDF)")
        b1.clicked.connect(self.open_schedule)
        b2 = QPushButton("Build submission pack")
        b2.setObjectName("primary")
        b2.clicked.connect(self.make_pack)
        b3 = QPushButton("Close")
        b3.clicked.connect(self.accept)
        bb.addWidget(b1)
        bb.addStretch()
        bb.addWidget(b2)
        bb.addWidget(b3)
        root.addLayout(bb)

    def checklist_rich(self):
        col = {"y": "#4cc38a", "w": "#ffb300", "n": "#ff6b7d"}
        sym = {"y": "✓", "w": "!", "n": "✕"}
        h = ["<div style='font-size:16px;font-weight:700'>Submission checklist</div><br>"]
        for s_, t, x in self.items:
            h.append(f"<div><span style='color:{col[s_]};font-weight:700'>{sym[s_]}</span> <b>{t}</b><br>"
                     f"<span style='color:#a0a0aa'>{x}</span></div><br>")
        return "".join(h)

    def _pdf(self, path, html):
        from PySide6.QtGui import QPageSize, QPdfWriter, QTextDocument
        from PySide6.QtCore import QMarginsF
        w = QPdfWriter(str(path))
        w.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        w.setPageMargins(QMarginsF(15, 15, 15, 15))
        doc = QTextDocument()
        doc.setHtml("<body style='font-family:Arial;font-size:10pt'>" + html + "</body>")
        doc.print_(w)

    def open_schedule(self):
        p = self.win.project_report(self.name, quiet=True)
        if p:
            self.win.say(f"Project schedule saved: {p}")

    def make_pack(self):
        sched = self.win.project_report(self.name, quiet=True)
        ckpdf = OUT_DIR / (self.name + "_submission_checklist.pdf")
        self._pdf(ckpdf, proj.checklist_html(self.items, self.name))
        pack, copied = proj.build_pack(self.name, OUT_DIR, self.data, sched, ckpdf)
        self.win.say(f"Submission pack ready: {pack} ({len(copied)} files).")
        QMessageBox.information(self, "Submission pack", f"{len(copied)} files copied to:\n{pack}\n\n"
                                "The notes are standard wording. Check each one before it goes to the council or NHBRC.")


class Win(QMainWindow):
    def __init__(self, embedded=False):
        super().__init__()
        self.embedded = embedded
        self.setWindowTitle(APP_NAME)
        self.resize(1400, 860)
        for n in ("mcp_logo.ico", "mcp_logo.png"):
            if (HERE / n).exists():
                self.setWindowIcon(QIcon(str(HERE / n)))
                break
        oda = read_json(OWN_SETTINGS).get("oda")
        if oda and os.path.exists(oda):
            os.environ["ODA_CONVERTER"] = oda
        self.src = None
        self.work_dxf = None
        self.items, self.texts, self.mmu = [], [], 1.0
        self.worker = None
        self.last_out = None
        self.first_apply = True
        self.report = []
        self.added = {}
        self.setAcceptDrops(True)

        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(26, 14, 26, 18)

        # header: centred logo + title, status pill top-right
        head = QVBoxLayout()
        head.setSpacing(2)
        row = QHBoxLayout()
        row.addStretch()
        self.pill_online = QLabel("Offline")
        self.pill_online.setObjectName("offline")
        row.addWidget(self.pill_online)
        head.addLayout(row)
        logo = QLabel()
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if (HERE / "mcp_logo.png").exists():
            from PySide6.QtGui import QPixmap
            logo.setPixmap(QPixmap(str(HERE / "mcp_logo.png")).scaledToHeight(64, Qt.TransformationMode.SmoothTransformation))
        head.addWidget(logo)
        from PySide6.QtGui import QFont
        t = QLabel("MCP ARCHITECTURE & INTERIORS")
        t.setObjectName("brand")
        f = t.font()
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 3)
        t.setFont(f)
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        head.addWidget(t)
        sub = QLabel("Detail Notes  \u00b7  Callouts, Brickwork & Colours")
        sub.setObjectName("sub")
        f2 = sub.font()
        f2.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.5)
        sub.setFont(f2)
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        head.addWidget(sub)
        hw = QWidget()
        hw.setLayout(head)
        outer.addWidget(hw)
        if embedded:      # inside the suite the tab already has the program's own header
            hw.hide()

        panel = QFrame()
        panel.setObjectName("panel")
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(26, 22, 26, 18)
        self.tabs = QTabWidget()
        pl.addWidget(self.tabs)
        outer.addWidget(panel, 1)

        def section(title):
            """red pill heading above a rounded box; returns the box's layout"""
            w = QWidget()
            v = QVBoxLayout(w)
            v.setContentsMargins(0, 0, 0, 6)
            v.setSpacing(0)
            pill = QLabel(title)
            pill.setObjectName("pill")
            pr = QHBoxLayout()
            pr.setContentsMargins(14, 0, 0, 0)
            pr.addWidget(pill)
            pr.addStretch()
            v.addLayout(pr)
            box = QFrame()
            box.setObjectName("section")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(16, 14, 16, 14)
            v.addWidget(box)
            return w, bl

        # ---- tab 1: Home
        home = QWidget()
        hl = QVBoxLayout(home)
        hl.setContentsMargins(0, 14, 0, 0)

        w1, l1 = section("Step 1   Your detail")
        d1 = QLabel("Drag a DWG or DXF of your detail anywhere into this window, or open one. "
                    "The notes are written and saved for you.")
        d1.setObjectName("muted")
        d1.setWordWrap(True)
        l1.addWidget(d1)
        self.lbl_file = QLabel("No detail opened yet.")
        l1.addWidget(self.lbl_file)
        r1 = QHBoxLayout()
        self.btn_open = QPushButton("Open DWG / DXF...")
        self.btn_open.setObjectName("primary")
        self.btn_open.clicked.connect(self.pick_file)
        self.btn_folder = QPushButton("Open outputs folder")
        self.btn_folder.clicked.connect(self.open_outputs)
        self.btn_set = QPushButton("Settings...")
        self.btn_set.clicked.connect(self.settings)
        for b_ in (self.btn_open, self.btn_folder, self.btn_set):
            r1.addWidget(b_)
        r1.addStretch()
        l1.addLayout(r1)
        hl.addWidget(w1)

        w2, l2 = section("Step 2   Look")
        d2 = QLabel("Fills follow the house colours, and brick walls are drawn as real bricks with mortar joints.")
        d2.setObjectName("muted")
        l2.addWidget(d2)
        r2 = QHBoxLayout()
        self.house_cols = QCheckBox("Match house colours")
        self.house_cols.setChecked(True)
        self.do_brick = QCheckBox("Draw brickwork as real bricks")
        self.do_brick.setChecked(True)
        self.brick_h = QDoubleSpinBox()
        self.brick_h.setRange(40, 150)
        self.brick_h.setValue(85)
        self.brick_h.setSuffix(" mm brick")
        self.joint = QDoubleSpinBox()
        self.joint.setRange(5, 20)
        self.joint.setValue(10)
        self.joint.setSuffix(" mm mortar")
        for w_ in (self.house_cols, self.do_brick, self.brick_h, self.joint):
            r2.addWidget(w_)
        r2.addStretch()
        l2.addLayout(r2)
        self.draw_missing = QCheckBox("Also draw missing elements to SA practice (purlins, brickforce, DPM, DPC...)")
        self.draw_missing.setChecked(False)
        l2.addWidget(self.draw_missing)
        hl.addWidget(w2)

        w3, l3 = section("Step 3   Notes")
        r3 = FlowLayout()
        self.scale = QDoubleSpinBox()
        self.scale.setRange(1, 500)
        self.scale.setValue(10)
        self.scale.setPrefix("Scale 1 : ")
        self.text_mm = QDoubleSpinBox()
        self.text_mm.setRange(1, 10)
        self.text_mm.setValue(3.0)
        self.text_mm.setSuffix(" mm text")
        self.note_w = QDoubleSpinBox()
        self.note_w.setRange(30, 250)
        self.note_w.setValue(65)
        self.note_w.setSuffix(" mm wide")
        self.clear_old = QCheckBox("Clear existing text && leaders first")
        self.number_notes = QCheckBox("Number the notes")
        self.number_notes.setChecked(True)
        self.number_notes.setToolTip("Put 1, 2, 3... in front of each callout, the same numbers as the saved notes list.")
        self.town_box = QLineEdit()
        self.town_box.setPlaceholderText("Town (sets the XA zone)")
        self.town_box.setMinimumWidth(170)
        self.town_box.setToolTip("Type the nearest town from SANS 10400-XA Annex C and press Enter. The insulation R-values on the notes follow its climate zone.")
        self.town_box.setVisible(False)
        self.town_box.returnPressed.connect(lambda: self.xa_pick_town(self.town_box.text()))
        self.zone_lbl = QLabel("")
        self.zone_lbl.setObjectName("muted")
        self.zone_lbl.setVisible(False)
        for w_ in (self.scale, self.text_mm, self.note_w, self.clear_old, self.number_notes, self.town_box, self.zone_lbl):
            r3.addWidget(w_)
        r3.addStretch()
        l3.addLayout(r3)
        d3 = QLabel("Everything updates by itself when you change a setting or edit a note.")
        d3.setObjectName("muted")
        l3.addWidget(d3)
        hl.addWidget(w3)

        w4, l4 = section("Step 4   Completeness check")
        self.lbl_report = QLabel("Open a detail to check it against SA practice.")
        self.lbl_report.setObjectName("muted")
        self.lbl_report.setWordWrap(True)
        self.lbl_report.setTextFormat(Qt.TextFormat.RichText)
        l4.addWidget(self.lbl_report)
        hl.addWidget(w4)
        hl.addStretch()
        self.tabs.addTab(home, "Setup")

        # ---- tab 2: preview + notes
        nt = QWidget()
        nl = QVBoxLayout(nt)
        nl.setContentsMargins(0, 14, 0, 0)
        top = FlowLayout()
        b_open = QPushButton("Open DWG / DXF...")
        b_open.setObjectName("primary")
        b_open.clicked.connect(self.pick_file)
        b_fold = QPushButton("Outputs folder")
        b_fold.clicked.connect(self.open_outputs)
        b_set = QPushButton("Settings...")
        b_set.clicked.connect(self.settings)
        for b_ in (b_open, b_fold, b_set):
            top.addWidget(b_)
        self.lbl_file2 = QLabel("Open a detail, then click a part of it to choose its specification.")
        self.lbl_file2.setObjectName("muted")
        top.addWidget(self.lbl_file2, 1)
        nl.addLayout(top)
        tbm = FlowLayout()                        # the two modes: auto, or by clicking
        tb = FlowLayout()                         # extra drawing tools (hidden until asked for)
        self.user = []
        self.uid = 0
        self.overrides = {}
        self.hgeo = {}
        self.edit_doc = None
        self.tool = None
        self.specs = {}
        self.pend = []
        self.roof_dir = None
        self.tool_group = QButtonGroup(self)
        self.tool_group.setExclusive(True)
        self.tool_btns = {}
        self.btn_auto = QPushButton("Auto note everything")
        self.btn_auto.setObjectName("primary")
        self.btn_auto.setToolTip("Writes a note for every part of the detail in one go. You can still change any note afterwards.")
        self.btn_auto.clicked.connect(self.auto_all)
        tbm.addWidget(self.btn_auto)
        tbm.addSpacing(14)
        tbm.addWidget(QLabel("or by hand:"))
        for key, label in (("spec", "Click a part and choose its spec"), ("pan", "Pan / zoom"), ("sheet", "Roof sheet"), ("purlin", "Purlin"), ("box", "Fill box"),
                           ("line", "Line"), ("note", "Note"), ("edit", "Edit fill"), ("del", "Delete"), ("crop", "Crop to a part")):
            b = QPushButton(label)
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=key: self.set_tool(k))
            self.tool_group.addButton(b)
            self.tool_btns[key] = b
            (tbm if key in ("spec", "pan") else tb).addWidget(b)
        self.tool_btns["spec"].setChecked(True)
        self.mat_combo = QComboBox()
        for k, (lab, _rgb, _n) in core.USER_MATS.items():
            self.mat_combo.addItem(lab, k)
        self.mat_combo.setToolTip("Material for the Fill box tool")
        tb.addWidget(self.mat_combo)
        self.btn_undo = QPushButton("Undo")
        self.btn_undo.clicked.connect(self.undo_user)
        self.btn_redo = QPushButton("Redo")
        self.btn_redo.clicked.connect(self.redo_user)
        self.undo_stack, self.redo_stack, self._prev, self._restoring = [], [], None, False
        self.tpl = None
        from PySide6.QtGui import QKeySequence, QShortcut
        for keys_, fn_ in (("Ctrl+Z", self.undo_user), ("Ctrl+Y", self.redo_user), ("Ctrl+Shift+Z", self.redo_user),
                           ("Esc", lambda: (self.tool_btns["pan"].setChecked(True), self.set_tool("pan")))):
            sc_ = QShortcut(QKeySequence(keys_), self)
            sc_.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc_.activated.connect(fn_)
        self.btn_clear_user = QPushButton("Clear mine")
        self.btn_clear_user.clicked.connect(self.clear_user)
        tb.addWidget(self.btn_clear_user)
        tb.addStretch()
        tbm.addStretch()
        tbm.addWidget(self.btn_undo)
        tbm.addWidget(self.btn_redo)
        self.btn_more = QPushButton("More tools")
        self.btn_more.setCheckable(True)
        self.btn_more.setToolTip("Draw your own roof sheets, purlins, fill boxes and lines, edit a fill, delete your own elements")
        tbm.addWidget(self.btn_more)
        self.btn_tpl = QPushButton("Templates")
        self.btn_tpl.setToolTip("Pick a common detail (parapet with coping, slab at the wall, window head...) and click its parts in turn: every note is written for you")
        self.btn_tpl.clicked.connect(self.template_menu)
        tbm.addWidget(self.btn_tpl)
        self.btn_tpl_stop = QPushButton("Stop template")
        self.btn_tpl_stop.setVisible(False)
        self.btn_tpl_stop.clicked.connect(self.stop_template)
        tbm.addWidget(self.btn_tpl_stop)
        self.chk_align = QCheckBox("Keep notes in line")
        self.chk_align.setChecked(True)
        self.chk_align.setToolTip("A note you move snaps to the straight column of the others. Hold Alt while dropping to place it freely.")
        tbm.addWidget(self.chk_align)
        self.ptr_combo = QComboBox()
        for lab_, key_ in (("Pointer: dot", "dot"), ("Pointer: arrow", "arrow"), ("Pointer: ring", "ring"),
                           ("Pointer: tick", "tick"), ("Pointer: none", "none")):
            self.ptr_combo.addItem(lab_, key_)
        self.ptr_combo.setToolTip("The end of the leader. With notes selected it changes those notes; with none selected it changes all of them.")
        self.ptr_combo.activated.connect(self.on_pointer_pick)
        tbm.addWidget(self.ptr_combo)
        self.btn_layout = QPushButton("Layout \u25be")
        self.btn_layout.setToolTip("Note column side, align and distribute selected notes, text font, style presets, remembered matches")
        self.btn_layout.clicked.connect(self.layout_menu)
        tbm.addWidget(self.btn_layout)
        self.btn_arrange = QPushButton("Reset note positions")
        self.btn_arrange.setToolTip("Drag any note on the drawing to move it. This puts them all back in a neat column.")
        self.btn_arrange.clicked.connect(self.auto_arrange)
        tbm.addWidget(self.btn_arrange)
        self.btn_fit = QPushButton("Fit")
        self.btn_fit.setToolTip("Show the whole detail (key F)")
        self.btn_fit.clicked.connect(lambda: self.view.fit())
        tbm.addWidget(self.btn_fit)
        self.btn_side = QPushButton("Hide the notes table")
        self.btn_side.setCheckable(True)
        self.btn_side.setToolTip("Gives the drawing the whole width. Show the table again when you want to edit the notes in it.")
        tbm.addWidget(self.btn_side)
        nl.addLayout(tbm)
        self.more = QWidget()
        self.more.setLayout(tb)
        tb.setContentsMargins(0, 0, 0, 0)
        self.more.setVisible(False)
        self.btn_more.toggled.connect(self.more.setVisible)
        nl.addWidget(self.more)
        self.tool_hint = QLabel("")
        self.tool_hint.setObjectName("muted")
        nl.addWidget(self.tool_hint)
        split = QSplitter()
        self.view = View()
        self.view.clicked.connect(self.on_click)
        self.view.moved.connect(self.on_move)
        self.view.note_clicked.connect(self.on_note_click)
        self.view.box_selected.connect(self.on_box_select)
        self.view.note_opened.connect(self.edit_on_drawing)
        self.view.paper_toggle.connect(self.paper_switch)
        self.view.note_menu.connect(self.note_context_menu)
        self.view.bar_action.connect(self.on_bar_action)
        self.view.note_text.connect(self.set_note_text)
        self.view.note_resized.connect(self.on_note_resized)
        self.view.delete_req.connect(self.remove_note)
        self.view.note_moved.connect(self.on_note_moved)
        self.view.target_moved.connect(self.on_target_moved)
        QTimer.singleShot(0, self._wrap_labels)
        QTimer.singleShot(0, self.update_rail)
        self.note_pos, self.note_tgt = {}, {}
        self.ptr_default, self.note_ptr = "dot", {}
        self.note_wd = {}                     # note key -> width in mm on paper, for notes you resized
        self.side, self.font = "right", "arial.ttf"
        self.note_boxes, self.note_targets = {}, {}
        self.xa_set_town, self.xa_towns = None, []
        self.xa_provider = None              # set by the suite: returns {'zone','roof','heavy','light'}
        self._syncing = False
        self.view.setScene(QGraphicsScene())
        split.addWidget(self.view)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["#", "Note (edit freely)", "Check", "Material", "Reference"])
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        h.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        for c_, w_ in ((2, 60), (3, 88), (4, 96)):          # keep the note text column the widest
            h.setSectionResizeMode(c_, QHeaderView.ResizeMode.Interactive)
            self.table.setColumnWidth(c_, w_)
        self.table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.table.setWordWrap(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.itemSelectionChanged.connect(self.on_table_sel)
        side = QWidget()
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(6)
        self.note_search = QLineEdit()
        self.note_search.setPlaceholderText("Search the notes, e.g. DPC or insulation")
        self.note_search.setClearButtonEnabled(True)
        self.note_search.textChanged.connect(self.apply_filter)
        sl.addWidget(self.note_search)
        fl = FlowLayout()
        self.filters = {}
        grp = QButtonGroup(self)
        for key, lab in (("all", "All"), ("ok", "Checked"), ("verify", "To verify"), ("todo", "Unfinished")):
            b = QPushButton(lab)
            b.setCheckable(True)
            b.setChecked(key == "all")
            b.clicked.connect(lambda _c=False, k=key: self.set_filter(k))
            grp.addButton(b)
            fl.addWidget(b)
            self.filters[key] = b
        self.filter_key = "all"
        sl.addLayout(fl)
        sl.addWidget(self.table, 1)
        split.addWidget(side)
        side.setMinimumWidth(380)
        self.btn_side.toggled.connect(lambda on: (side.setVisible(not on), self.btn_side.setText("Show the notes table" if on else "Hide the notes table")))
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setSizes([620, 700])
        split.setHandleWidth(8)
        split.setChildrenCollapsible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        nl.addWidget(split, 1)
        self.lbl_checks = QLabel("")
        self.lbl_checks.setObjectName("muted")
        self.lbl_checks.setWordWrap(True)
        self.lbl_checks.setTextFormat(Qt.TextFormat.RichText)
        nl.addWidget(self.lbl_checks)
        br = FlowLayout()
        self.btn_gen = QPushButton("Suggest notes for everything (optional)")
        self.btn_gen.clicked.connect(self.generate)
        self.btn_gen.setEnabled(False)
        self.btn_apply = QPushButton("Save now")
        self.btn_apply.setObjectName("primary")
        self.btn_apply.clicked.connect(lambda: self.apply_and_save())
        self.btn_apply.setEnabled(False)
        self.btn_choose = QPushButton("Choose spec for selected note")
        self.btn_choose.clicked.connect(lambda: self.row_spec(self.table.currentRow()))
        self.btn_remove = QPushButton("Remove selected notes")
        self.btn_remove.clicked.connect(self.remove_note)
        self.btn_next = QPushButton("Next problem \u2192")
        self.btn_next.setToolTip("Jump to the next note that still needs you: to verify first, then unfinished")
        self.btn_next.clicked.connect(self.next_problem)
        self.btn_approve = QPushButton("Mark selected as checked")
        self.btn_approve.setToolTip("You have checked these notes against SANS 10400 / the NHBRC manual: they get a green tick")
        self.btn_approve.clicked.connect(self.approve_selected)
        self.btn_proj = QPushButton("Project dashboard...")
        self.btn_proj.setToolTip("Totals, wording check and submission checklist for the folder you last ran in batch")
        self.btn_proj.clicked.connect(self.show_project)
        self.btn_batch = QPushButton("Batch: whole folder...")
        self.btn_batch.setToolTip("Write standard notes for every detail in a folder, and a notes schedule for each. Details you already worked on keep your notes.")
        self.btn_batch.clicked.connect(lambda: self.batch_folder())
        self.btn_sched = QPushButton("Notes schedule (PDF)...")
        self.btn_sched.clicked.connect(self.export_schedule)
        br.addWidget(self.btn_next)
        br.addWidget(self.btn_choose)
        br.addWidget(self.btn_remove)
        br.addWidget(self.btn_approve)
        br.addWidget(self.btn_sched)
        br.addWidget(self.btn_batch)
        br.addWidget(self.btn_proj)
        br.addStretch()
        self.btn_gen.setVisible(False)
        br.addWidget(self.btn_apply)
        nl.addLayout(br)
        for b_ in nt.findChildren(QPushButton):
            b_.setProperty("compact", True)
        # left workflow rail: where you are and what is next
        wrap = QWidget()
        wl = QHBoxLayout(wrap)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(12)
        self.rail = QWidget()
        self.rail.setFixedWidth(196)
        rl = QVBoxLayout(self.rail)
        rl.setContentsMargins(0, 14, 0, 0)
        rl.setSpacing(8)
        cap = QLabel("WORKFLOW")
        cap.setObjectName("muted")
        rl.addWidget(cap)
        self.rail_btns = []
        for fn in (self.pick_file, self.auto_all, self.next_problem, self.export_schedule):
            b = QPushButton("")
            b.setProperty("rail", True)
            b.setMinimumHeight(64)
            b.clicked.connect(lambda _c=False, f=fn: f())
            rl.addWidget(b)
            self.rail_btns.append(b)
        self.rail_prog = QLabel("")
        self.rail_prog.setObjectName("muted")
        rl.addSpacing(6)
        rl.addWidget(self.rail_prog)
        self.rail_bar = QFrame()
        self.rail_bar.setObjectName("railbar")
        self.rail_bar.setFixedHeight(6)
        rl.addWidget(self.rail_bar)
        rl.addStretch()
        wl.addWidget(self.rail)
        wl.addWidget(nt, 1)
        self.tabs.addTab(wrap, "Detail")
        self.tabs.tabBar().moveTab(1, 0)          # the workspace comes first, the settings second
        self.tabs.setCurrentIndex(0)

        # auto-update: any change redraws + saves after a short pause
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(500)
        self.timer.timeout.connect(self.auto_apply)
        for sp in (self.scale, self.text_mm, self.note_w, self.brick_h, self.joint):
            sp.valueChanged.connect(lambda *_: self.timer.start())
        for cb_ in (self.clear_old, self.number_notes, self.house_cols, self.do_brick, self.draw_missing):
            cb_.toggled.connect(lambda *_: self.timer.start())
        self.table.itemChanged.connect(lambda *_: (self.refresh_refs(), self.commit(), self.timer.start()))
        self.table.cellDoubleClicked.connect(lambda r, c: self.row_spec(r) if c != 1 else None)
        from PySide6.QtGui import QKeySequence as _QKS, QShortcut as _QSC
        _del = _QSC(_QKS("Delete"), self.table)
        _del.setContext(Qt.ShortcutContext.WidgetShortcut)
        _del.activated.connect(self.remove_note)
        self.status = QLabel("Drag a DWG or DXF of your detail into this window.")
        self.status.setObjectName("status")
        self.status.setWordWrap(True)
        outer.addWidget(self.status)
        self.stats = QLabel("")
        self.stats.setObjectName("muted")
        outer.addWidget(self.stats)
        self.refresh_pill()
        self.set_tool("spec")

    # ---- helpers
    def show_report(self, report, drawing=True):
        if not report:
            self.lbl_report.setText("Nothing to check for this detail type.")
            return
        bits = []
        for label, st in report:
            if st == "ok":
                bits.append(f'<span style="color:#7ddc8f">&#10004; {label}</span>')
            elif st == "added" and drawing:
                bits.append(f'<span style="color:#ff5a6e"><b>+ {label} &mdash; was missing, drawn</b></span>')
            elif st == "added":
                bits.append(f'<span style="color:#e6b450">&#9888; {label} &mdash; missing (tick "Draw missing elements")</span>')
            else:
                bits.append(f'<span style="color:#e6b450">&#9888; {label} &mdash; not in the detail, add by hand</span>')
        self.lbl_report.setText("<br>".join(bits))

    def refresh_pill(self):
        on = bool(api_key())
        self.pill_online.setText("AI on" if on else "Offline")
        self.pill_online.setStyleSheet(f"border:1px solid {RED};" if on else "")

    def say(self, msg):
        self.status.setText(msg)
        QApplication.processEvents()

    def settings(self):
        d = SettingsDialog(self)
        if d.exec():
            d.save()
            self.refresh_pill()

    def open_outputs(self):
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(OUT_DIR)))

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            if u.toLocalFile().lower().endswith((".dwg", ".dxf")):
                self.open_file(u.toLocalFile())
                break

    def pick_file(self):
        p, _ = QFileDialog.getOpenFileName(self, "Open detail", str(Path.home() / "Desktop"),
                                           "Drawings (*.dwg *.dxf)")
        if p:
            self.open_file(p)

    def need_oda(self):
        """DWG needs ODA File Converter. Offer ways forward; True if it is now available."""
        box = QMessageBox(self)
        box.setWindowTitle("DWG reader needed")
        box.setIcon(QMessageBox.Icon.Information)
        box.setText("To read .dwg files this app needs ODA File Converter, which is not installed yet.")
        box.setInformativeText(
            "Option 1: install it (opendesign.com - check their current licence terms), then choose "
            "\"I have it - find it\".\n\n"
            "Option 2: no install - in Archicad use File > Save As > DXF for the detail and drop that "
            ".dxf here. It works the same, and you get a .dxf back to open in Archicad and save as DWG.")
        b_web = box.addButton("Get ODA File Converter", QMessageBox.ButtonRole.ActionRole)
        b_find = box.addButton("I have it - find it...", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        c = box.clickedButton()
        if c is b_web:
            QDesktopServices.openUrl(QUrl("https://www.opendesign.com/guestfiles/oda_file_converter"))
            return False
        if c is b_find:
            p, _ = QFileDialog.getOpenFileName(self, "Find ODAFileConverter.exe",
                                               "C:\\Program Files", "ODAFileConverter.exe (*.exe)")
            if p and "odafileconverter" in p.lower():
                os.environ["ODA_CONVERTER"] = p
                o = read_json(OWN_SETTINGS)
                o["oda"] = p
                write_json(OWN_SETTINGS, o)
                return True
        return False

    # ---- open
    def open_file(self, path):
        try:
            self.src = Path(path)
            self.say("Reading drawing...")
            if self.src.suffix.lower() == ".dwg":
                if not core.find_oda() and not self.need_oda():
                    self.say("Ready.")
                    return
                self.say("Converting DWG...")
                self.work_dxf = core.oda_convert(self.src, "DXF")
                if not self.work_dxf:
                    raise RuntimeError("ODA File Converter could not convert this DWG. Save it as .dxf and open that.")
            else:
                self.work_dxf = self.src
            doc = core.load_doc(self.work_dxf)
            self.mmu = core.mm_per_unit(doc)
            self.items, self.texts, self.extents = core.extract_items(doc)
            if not self.items:
                raise RuntimeError("No hatches found - export the detail with its fills/hatches.")
            plan = core.completeness(doc, self.texts, self.items, self.mmu,
                                     self.brick_h.value(), self.joint.value(), True)
            self.added = {}
            nid = len(self.items) + 1
            for a in plan["adds"]:
                it = {"id": nid, "layer": core.ADD_LAYER, "pattern": a["label"], "color": 7,
                      "area": a["area"], "point": a["point"], "bbox": a["bbox"], "count": 1,
                      "poly": a["geom"], "synthetic": True, "key": a["key"], "note": a["note"]}
                self.items.append(it)
                self.added[a["key"]] = it
                nid += 1
            self.report = plan["report"]
            self.show_report(self.report, self.draw_missing.isChecked())
            self.user, self.uid = [], 0
            self.edit_doc, self.hgeo = doc, {}
            self.overrides = dict(read_json(self.edits_path()).get("overrides", {}))
            try:
                for el in read_json(self.edits_path()).get("elements", []):
                    el["pts"] = [tuple(p) for p in el["pts"]]
                    if el.get("dir"):
                        el["dir"] = tuple(el["dir"])
                    self.uid = max(self.uid, el["uid"])
                    self.user.append(el)
                    if el["type"] != "line":
                        self.items.append(core.user_item(el, self.mmu, nid))
                        nid += 1
            except Exception:
                pass
            self.specs = {}
            self.note_pos = {k: tuple(v) for k, v in (read_json(self.edits_path()).get("note_pos", {}) or {}).items()}
            self.note_tgt = {k: tuple(v) for k, v in (read_json(self.edits_path()).get("note_tgt", {}) or {}).items()}
            _e = read_json(self.edits_path())
            self.ptr_default = _e.get("pointer", "dot")
            self.note_ptr = dict(_e.get("note_ptr", {}) or {})
            self.note_wd = {k: float(v) for k, v in (_e.get("note_width", {}) or {}).items()}
            self.side, self.font = _e.get("side", "right"), _e.get("font", "arial.ttf")
            self.ptr_combo.setCurrentIndex(max(0, self.ptr_combo.findData(self.ptr_default)))
            self.table.setRowCount(0)
            for hid, sp in (read_json(self.edits_path()).get("specs", {}) or {}).items():
                try:
                    self.restore_spec(hid, sp)
                except Exception:
                    traceback.print_exc()
            self.roof_dir = core.roof_direction(doc)
            self.view.snaps = collect_snaps(doc)
            self.view.setScene(build_scene(doc))
            self.view.fit()
            self.first_apply = True
            self.btn_gen.setEnabled(True)
            self.btn_apply.setEnabled(True)
            self.lbl_file.setText(f"Opened: {self.src}")
            self.lbl_file2.setText(f"Opened: {self.src.name}   -   click a part of the detail to choose its specification")
            self.say(f"{self.src.name}: {len(self.items)} materials found. Click a part of the detail to choose its specification.")
            self.undo_stack, self.redo_stack, self.tpl = [], [], None
            self._prev = self.snap()
            self.timer.start()               # show the detail in house colours and real bricks straight away
        except Exception as ex:
            traceback.print_exc()
            QMessageBox.warning(self, "Could not open", str(ex))
            self.say("Ready.")

    # ---- your own detailing
    HINTS = {
        "spec": "Click a part to choose its spec. Drag a note anywhere, and drag its dot to change what it points at. Click a note to select (Ctrl adds), Shift+drag selects a box, Delete removes. Drag empty space to move the drawing, wheel zooms, F fits.",
        "pan": "Drag to move the drawing, wheel to zoom. Click a note to select it, Delete removes it.",
        "sheet": "Roof sheet: click the start, then the end of the roof line. The sheet profile snaps to the drawing and gets its own note.",
        "purlin": "Purlin: click where the 76 x 50 purlin goes (it follows the roof slope).",
        "box": "Fill box: pick a material in the list, click two opposite corners.",
        "line": "Line: click the points, right-click to finish.",
        "note": "Note: click the spot, then type the note text.",
        "edit": "Edit fill: click any fill in the drawing (e.g. the yellow box over the gutter) to recolour it as another material or delete it.",
        "del": "Delete: click one of your own elements to remove it.",
        "crop": "Crop: click two opposite corners around the part you want to keep. A new drawing with only that part is made (this one is not changed); then add notes to it as usual.",
    }

    def set_tool(self, key):
        self.tool = None if key == "pan" else key
        self.pend = []
        self.view.set_tool(self.tool)
        self.tool_hint.setText(self.HINTS[key])

    def on_move(self, x, y):
        t = self.tool
        if t in ("sheet", "line") and self.pend:
            self.view.rubber(self.pend + [(x, y)])
        elif t in ("box", "crop") and self.pend:
            (x0, y0) = self.pend[0]
            self.view.rubber([(x0, y0), (x, y0), (x, y), (x0, y)], closed=True)
        else:
            self.view.rubber(None)

    def on_click(self, x, y, btn):
        t = self.tool
        if not self.items:
            return
        if t == "spec":
            if btn == 1 or btn == 0 or btn is None:
                self.pick_spec(x, y)
            elif btn == 2 and self.tpl:
                self.tpl_next()
            return
        if btn == 2:
            if t == "line" and len(self.pend) >= 2:
                self.add_user({"type": "line", "pts": list(self.pend)})
            self.pend = []
            self.view.rubber(None)
            return
        if t == "sheet":
            self.pend.append((x, y))
            if len(self.pend) == 2:
                if self.pend[0] != self.pend[1]:
                    self.add_user({"type": "sheet", "pts": list(self.pend), "note": core.NOTE_SHEET})
                self.pend = []
                self.view.rubber(None)
        elif t == "purlin":
            d = None
            for el in reversed(self.user):
                if el["type"] == "sheet":
                    a, b = el["pts"]
                    L = ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5
                    d = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
                    break
            d = d or self.roof_dir or (1.0, 0.0)
            self.add_user({"type": "purlin", "pts": [(x, y)], "dir": d, "note": core.NOTE_PURLIN})
        elif t == "box":
            self.pend.append((x, y))
            if len(self.pend) == 2:
                mat = self.mat_combo.currentData()
                self.add_user({"type": "rect", "pts": list(self.pend), "mat": mat,
                               "note": core.USER_MATS[mat][2]})
                self.pend = []
                self.view.rubber(None)
        elif t == "crop":
            self.pend.append((x, y))
            if len(self.pend) == 2:
                (a, b), (c, d_) = self.pend
                self.pend = []
                self.view.rubber(None)
                self.crop_to(a, b, c, d_)
        elif t == "line":
            self.pend.append((x, y))
        elif t == "note":
            text, ok = QInputDialog.getText(self, "Add note", "Note text:")
            if ok and text.strip():
                self.add_user({"type": "note", "pts": [(x, y)], "note": text.strip()})
        elif t == "edit":
            self.edit_fill(x, y)
        elif t == "del":
            self.delete_near(x, y)

    def crop_to(self, x0, y0, x1, y1):
        """Only the part inside the box, as a new drawing that opens here. The drawing you cropped from is not touched."""
        import time
        import detail_crop
        if abs(x1 - x0) < 1e-6 or abs(y1 - y0) < 1e-6:
            self.say("The box has no size: click two opposite corners.")
            return
        try:
            doc = core.load_doc(self.work_dxf)
            new, kept = detail_crop.crop_doc(doc, x0, y0, x1, y1)
            if not kept:
                self.say("Nothing is inside that box.")
                return
            OUT_DIR.mkdir(parents=True, exist_ok=True)
            out = OUT_DIR / ("%s_crop_%s.dxf" % (self.src.stem.replace("_noted", ""), time.strftime("%H%M%S")))
            core.save_doc(new, out)
            self.open_file(str(out))
            self.say("Cropped: %s (%d things kept). The original is unchanged. Add the notes for this part now, e.g. 'Auto note everything'." % (out.name, kept))
        except Exception as ex:
            traceback.print_exc()
            QMessageBox.warning(self, "Crop", str(ex))

    def paper_switch(self):
        PAPER[0] = not PAPER[0]
        self.view.setBackgroundBrush(QColor("#ffffff" if PAPER[0] else "#1a1a1a"))
        if self.items:
            self.first_apply = False
            self.timer.start()

    def add_user(self, el, rec=True):
        self.uid += 1
        el["uid"] = self.uid
        self.user.append(el)
        nid = max([i["id"] for i in self.items] + [0]) + 1
        if el["type"] != "line":                     # plain lines carry no note
            self.items.append(core.user_item(el, self.mmu, nid))
        self.user_changed()

    def remove_user(self, uid):
        self.user = [e for e in self.user if e["uid"] != uid]
        self.items = [i for i in self.items if i.get("user") != uid]

    def edit_fill(self, x, y):
        """pick the smallest original fill under the click and recolour / delete it"""
        from shapely.geometry import Point
        if self.edit_doc is None:
            return
        pt, best = Point(x, y), None
        for h in self.edit_doc.modelspace().query("HATCH"):
            if h.dxf.layer.startswith("MOT_"):
                continue
            hid = str(h.dxf.handle)
            if hid not in self.hgeo:
                try:
                    self.hgeo[hid] = core.hatch_geometry(h)
                except Exception:
                    self.hgeo[hid] = None
            g = self.hgeo[hid]
            if g is not None and g.contains(pt) and (best is None or g.area < best[0].area):
                best = (g, h)
        if not best:
            self.say("No fill under that point.")
            return
        g, h = best
        ring = list(core._polys(g)[0].exterior.coords) if core._polys(g) else []
        self.view.rubber(ring, closed=True)
        hid = str(h.dxf.handle)
        cur = self.overrides.get(hid)
        choices = ["Keep as drawn"] + ["Make it: " + v[0] for v in core.USER_MATS.values()] + ["Delete this fill"]
        keys = [None] + list(core.USER_MATS.keys()) + ["delete"]
        name = core.clean_name(h.dxf.pattern_name) if not h.dxf.solid_fill else "solid fill"
        item, ok = QInputDialog.getItem(self, "Edit fill", f"{h.dxf.layer} / {name}\nWhat should this fill be?",
                                        choices, keys.index(cur) if cur in keys else 0, False)
        self.view.rubber(None)
        if not ok:
            return
        act = keys[choices.index(item)]
        if act is None:
            self.overrides.pop(hid, None)
        else:
            self.overrides[hid] = act
        self.commit()
        self.save_edits()
        self.timer.start()

    def delete_near(self, x, y):
        from shapely.geometry import LineString, Point
        tol = 12 / max(abs(self.view.transform().m11()), 1e-9)
        pt, best = Point(x, y), None
        for el in self.user:
            g = core.user_geometry(el, self.mmu)
            if g is None:
                g = LineString(el["pts"]) if len(el["pts"]) > 1 else Point(el["pts"][0])
            d = pt.distance(g)
            if d <= tol and (best is None or d < best[0]):
                best = (d, el["uid"])
        if best:
            self.remove_user(best[1])
            self.user_changed()

    # ---- undo / redo: every change to the notes, your elements and fills (Ctrl+Z / Ctrl+Y)
    def _rows_state(self):
        out = []
        for r in range(self.table.rowCount()):
            a = self.table.item(r, 0)
            if a is None:
                continue
            g = lambda c: (self.table.item(r, c).text() if self.table.item(r, c) is not None else "")
            out.append((int(a.text()), g(1), g(2), g(3)))
        return out

    def snap(self):
        st = {"rows": self._rows_state(), "specs": copy.deepcopy(self.specs), "user": copy.deepcopy(self.user),
              "overrides": copy.deepcopy(self.overrides), "uid": self.uid, "pos": dict(self.note_pos), "tgt": dict(self.note_tgt), "ptr": (self.ptr_default, dict(self.note_ptr), dict(self.note_wd)),
              "items": [(i, i.get("point")) for i in self.items]}
        st["sig"] = json.dumps([st["rows"], st["specs"], st["user"], st["overrides"], st["pos"], st["tgt"], st["ptr"]], sort_keys=True, default=str)
        return st

    def commit(self):
        """call after a change: the state before it becomes one undo step"""
        if self._restoring or not self.items:
            return
        st = self.snap()
        if self._prev is not None and st["sig"] != self._prev["sig"]:
            self.undo_stack.append(self._prev)
            self.undo_stack = self.undo_stack[-80:]
            self.redo_stack = []
        self._prev = st

    def _fill_rows(self, rows):
        self.table.blockSignals(True)
        self.table.setRowCount(len(rows))
        for r, (iid, txt, chk, mat) in enumerate(rows):
            a = QTableWidgetItem(str(iid))
            a.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.table.setItem(r, 0, a)
            self.table.setItem(r, 1, QTableWidgetItem(txt))
            c = QTableWidgetItem(chk)
            c.setForeground(QColor(RED))
            c.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.table.setItem(r, 2, c)
            m = QTableWidgetItem(mat)
            m.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.table.setItem(r, 3, m)
        self.table.blockSignals(False)
        self.table.resizeRowsToContents()
        self.table.setColumnWidth(0, 36)
        self.table.setColumnWidth(2, 60)
        self.table.setColumnWidth(3, 150)
        self.table.setColumnWidth(4, 130)
        self.refresh_refs()

    def restore(self, st):
        self._restoring = True
        try:
            self.specs = copy.deepcopy(st["specs"])
            self.user = copy.deepcopy(st["user"])
            self.overrides = copy.deepcopy(st["overrides"])
            self.note_pos = dict(st["pos"])
            self.note_tgt = dict(st["tgt"])
            self.ptr_default, self.note_ptr = st["ptr"][0], dict(st["ptr"][1])
            self.note_wd = dict(st["ptr"][2]) if len(st["ptr"]) > 2 else {}
            self.ptr_combo.setCurrentIndex(max(0, self.ptr_combo.findData(self.ptr_default)))
            self.uid = max(self.uid, st["uid"])
            self.items = []
            for i, pt in st["items"]:
                if pt is not None:
                    i["point"] = pt
                self.items.append(i)
            self._fill_rows(st["rows"])
            self.view.set_selected(set())
            self.btn_apply.setEnabled(True)
            self.save_edits()
            self.timer.start()
        finally:
            self._restoring = False
        self._prev = self.snap()

    def undo_user(self):
        if not self.undo_stack:
            self.say("Nothing to undo.")
            return
        self.redo_stack.append(self.snap())
        self.restore(self.undo_stack.pop())
        self.say("Undone.")

    def redo_user(self):
        if not self.redo_stack:
            self.say("Nothing to redo.")
            return
        self.undo_stack.append(self.snap())
        self.restore(self.redo_stack.pop())
        self.say("Redone.")

    # ---- reference / approval column and the checks under the list
    def note_category(self, note, it):
        c = refs.category_of(note)
        if c:
            return c
        if it is not None:
            sp = self.specs.get(it.get("picked") or "", {})
            if sp.get("cat"):
                return sp["cat"]
            return cat.guess_category(it["layer"], it["pattern"])
        return ""

    def xa_sync_ui(self):
        """show the town / zone the suite has, once it has told us how to reach it"""
        if not self.xa_provider:
            return
        try:
            from PySide6.QtWidgets import QCompleter
            d = self.xa_provider()
            if self.xa_towns and self.town_box.completer() is None:
                c = QCompleter(self.xa_towns, self.town_box)
                c.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
                c.setFilterMode(Qt.MatchFlag.MatchContains)
                c.activated.connect(self.xa_pick_town)
                self.town_box.setCompleter(c)
            self.town_box.setVisible(True)
            self.zone_lbl.setVisible(True)
            if d.get("town") and not self.town_box.hasFocus():
                self.town_box.setText(d["town"])
            self.zone_lbl.setText(f"Zone {d['zone']}:  roof R {d['roof']:g}  /  wall R {d['heavy']:g}" if d.get("roof") and d.get("heavy") else f"Zone {d['zone']}")
        except Exception:
            pass

    def xa_pick_town(self, t):
        if self.xa_set_town and self.xa_set_town(t):
            self.say(f"Town set: {t.strip()}. Insulation notes now use that climate zone.")
        elif t.strip():
            self.say(f"\u201c{t.strip()}\u201d is not in the SANS 10400-XA Annex C list: choose a listed town, or set the zone on the Energy tab.")
        self.xa_resync()

    _XA_NOTE = re.compile(r"min\. total R-value ([\d.]+) m\u00b2K/W for the (roof / ceiling|masonry wall|light-weight wall) "
                          r"\(SANS 10400-XA, climate zone (\w+)\)")

    # ---- light / dark look and vector icons (the host program supplies make_icon / is_light when embedded)
    _BTN_ICONS = (("Open DWG", "folder"), ("Open outputs", "folder"), ("Outputs", "folder"), ("Settings", "settings"),
                  ("Auto note", "play"), ("Undo", "refresh"), ("Redo", "copy"), ("More tools", "layers"),
                  ("Templates", "clipboard"), ("Stop template", "close"), ("Layout", "layers"), ("Reset note", "refresh"),
                  ("Fit", "search"), ("Pan", "compass"), ("Next problem", "search"), ("Choose spec", "edit"),
                  ("Remove selected", "trash"), ("Mark selected", "shield"), ("Notes schedule", "pdf"),
                  ("Batch", "layers"), ("Project dashboard", "clipboard"), ("Save now", "save"), ("Suggest notes", "star"),
                  ("Project schedule", "pdf"), ("Build submission", "pdf"), ("Spec", "edit"), ("In line", "ruler"),
                  ("Delete", "trash"), ("Write it with AI", "star"), ("Use this note", "add"), ("Approve", "shield"),
                  ("Save to My specs", "star"), ("Browse", "folder"), ("Click a part", "edit"))
    _STEP_ICONS = ("folder", "play", "search", "pdf")

    def update_theme(self):
        """Re-draw for the current mode: icons in the right colour, the canvas and tree repainted."""
        mk = getattr(self, "make_icon", None)
        if mk is None:
            return
        col = "#1c1f24" if (self.is_light() if getattr(self, "is_light", None) else False) else "#eceef0"
        step = 0
        for b in self.findChildren(QPushButton):
            if b.property("icoDone") is None:
                t = (b.text() or "").strip()
                name = None
                if b.property("rail"):
                    name = self._STEP_ICONS[min(step, len(self._STEP_ICONS) - 1)]
                    step += 1
                else:
                    for pre, nm in self._BTN_ICONS:
                        if t.startswith(pre):
                            name = nm
                            break
                b.setProperty("icoDone", name or "")
                if name:
                    b.setProperty("icoName", name)
            nm = b.property("icoName")
            if nm and b.objectName() != "canvasbtn":
                b.setIcon(mk(nm, "#ffffff" if b.objectName() in ("primary",) else col, 18))
                b.setIconSize(QSize(18, 18))
        for v in self.findChildren(QGraphicsView):
            v.viewport().update()
        self.update()

    def xa_resync(self):
        """insulation notes already on the detail take the R-values of the zone that is set now"""
        self.xa_sync_ui()
        if not self.xa_provider or not self.table.rowCount():
            return
        try:
            d = self.xa_provider()
        except Exception:
            return
        key = {"roof / ceiling": "roof", "masonry wall": "heavy", "light-weight wall": "light"}
        changed = 0
        self.table.blockSignals(True)
        for r in range(self.table.rowCount()):
            n = self.table.item(r, 1)
            if n is None:
                continue

            def sub(m):
                v = d.get(key[m.group(2)])
                if not v:
                    return m.group(0)
                return f"min. total R-value {v:g} m\u00b2K/W for the {m.group(2)} (SANS 10400-XA, climate zone {d['zone']})"
            new = self._XA_NOTE.sub(sub, n.text())
            if new != n.text():
                n.setText(new)
                changed += 1
        self.table.blockSignals(False)
        if changed:
            self.refresh_refs()
            self.commit()
            self.save_edits()
            self.timer.start()
            self.say(f"{changed} insulation note(s) updated to climate zone {d['zone']}.")

    def xa_fill(self, note, it):
        """When the suite knows the climate zone, put the real XA minimum R-value into insulation notes."""
        if not self.xa_provider or "R-value per SANS 10400-XA" not in note:
            return note
        try:
            d = self.xa_provider()
            txt = f"{it['layer']} {it['pattern']} {note}".lower() if it else note.lower()
            if re.search(r"ceiling|roof|rafter|truss|purlin", txt) or (self.roof_dir and not re.search(r"wall|cavity|brick|floor|slab", txt)):
                r, what = d["roof"], "roof / ceiling"
            elif re.search(r"light|frame|timber|steel", txt) and re.search(r"wall", txt):
                r, what = d["light"], "light-weight wall"
            elif re.search(r"wall|cavity|brick", txt):
                r, what = d["heavy"], "masonry wall"
            else:
                return note
            if not r:
                return note
            return note.replace("min. R-value per SANS 10400-XA",
                                f"min. total R-value {r:g} m\u00b2K/W for the {what} (SANS 10400-XA, climate zone {d['zone']})")
        except Exception:
            return note

    def refresh_refs(self):
        appr = approved_set()
        by_id = {i["id"]: i for i in self.items}
        self.table.blockSignals(True)
        for r in range(self.table.rowCount()):
            a, n = self.table.item(r, 0), self.table.item(r, 1)
            if a is None or n is None:
                continue
            note = n.text()
            ref = ref_text(self.note_category(note, by_id.get(int(a.text()))))
            ok = refs.norm(note) in appr and bool(note.strip())
            if ok:
                txt, col = "✔ " + (ref[0] if ref else "approved"), "#43a047"
            elif ref:
                txt, col = ref[0], "#ffb300"
            else:
                txt, col = "no reference", "#9aa0a6"
            c = QTableWidgetItem(txt)
            c.setFlags(Qt.ItemFlag.ItemIsEnabled)
            c.setForeground(QColor(col))
            c.setToolTip((("Approved by you.\n" if ok else "Not yet checked by you.\n") +
                          (ref[1] + "\n" + refs.CLAUSE_WARNING if ref else "No reference for this group: check the standard yourself.")))
            self.table.setItem(r, 4, c)
        self.table.blockSignals(False)
        try:
            self.update_stats()
        except Exception:
            pass

    def approve_selected(self):
        ids = self.sel_ids() or ({int(self.table.item(self.table.currentRow(), 0).text())}
                                 if self.table.currentRow() >= 0 else set())
        texts = []
        for r in range(self.table.rowCount()):
            a = self.table.item(r, 0)
            if a is not None and int(a.text()) in ids and self.table.item(r, 1) is not None:
                texts.append(self.table.item(r, 1).text())
        if not texts:
            self.say("Select the notes you have checked against the standard first.")
            return
        approve_notes(texts)
        self.refresh_refs()
        self.say(f"{len(texts)} note(s) marked as checked by you.")

    def refresh_checks(self):
        by_id = {i["id"]: i for i in self.items}
        rows = self._rows_state()
        have = {r[0] for r in rows}
        msgs = []
        for iid, note, chk, _m in rows:
            it = by_id.get(iid)
            if not note.strip() or it is None or it.get("synthetic") or it.get("user"):
                continue
            m = core.measured_mm(it, self.mmu)
            lead_ = re.match(r"\s*(\d+(?:\.\d+)?)\s*mm", note)       # only a size the note starts with is a thickness
            nums = [float(lead_.group(1))] if lead_ else []
            tol = max(12.0, 0.2 * m) if m else 0
            if m and nums and not any(abs(n - m) <= tol for n in nums):
                msgs.append(("warn", f"#{iid}: drawn about {m:g} mm but the note says {nums[0]:g} mm - check the note or the drawing"))
        seen = {}
        for iid, note, _c, _m in rows:
            k = refs.norm(note)
            if k and k in seen:
                msgs.append(("warn", f"#{seen[k]} and #{iid} have the same wording - one callout is enough"))
            seen.setdefault(k, iid)
        missing = []
        for it in sorted([i for i in self.items if not i.get("synthetic") and not i.get("user")], key=lambda i: -i["area"]):
            if it["id"] in have or max(it["bbox"]) * self.mmu < 30:
                continue
            nm = core.clean_name(it["pattern"]) or it["layer"]
            if nm not in missing:
                missing.append(nm)
        if missing:
            msgs.append(("info", f"{len(missing)} part(s) without a note yet: " + ", ".join(missing[:6]) + (" ..." if len(missing) > 6 else "")))
        appr = approved_set()
        n_un = sum(1 for _i, n, _c, _m in rows if n.strip() and refs.norm(n) not in appr)
        if rows:
            msgs.append(("info", f"{len(rows) - n_un} of {len(rows)} notes approved by you"))
        ver = [r[0] for r in rows if r[2] in ("VERIFY", "ADDED") and r[1].strip()]
        if ver:
            msgs.append(("warn", "VERIFY on #" + ", #".join(str(v) for v in ver) + " (size read from the drawing or part drawn by the tool)"))
        col = {"warn": "#ffb300", "info": "#9aa0a6"}
        parts = [f"<span style='color:{col[k]}'>{'&#9888;' if k == 'warn' else '&bull;'} {m}</span>" for k, m in msgs]
        msgs = sorted(msgs, key=lambda m: m[0] != "warn")          # warnings first
        parts = [f"<span style='color:{col[k]}'>{'&#9888;' if k == 'warn' else '&bull;'} {m}</span>" for k, m in msgs]
        self.lbl_checks.setToolTip("<br>".join(parts))
        if not parts:
            self.lbl_checks.setText("<span style='color:#43a047'>&#10004; No problems found.</span>")
        else:
            more = f" <span style='color:#9aa0a6'>(+{len(parts) - 2} more - hover)</span>" if len(parts) > 2 else ""
            self.lbl_checks.setText("&nbsp;&nbsp;".join(parts[:2]) + more)
        self.lbl_checks.setMaximumHeight(44)

    def export_schedule(self, path=None):
        if not self.items or not self.table.rowCount():
            self.say("Add some notes first.")
            return
        import datetime
        from PySide6.QtGui import QPageSize, QPdfWriter, QTextDocument
        from PySide6.QtCore import QMarginsF
        default = str(OUT_DIR / (self.src.stem + "_notes_schedule.pdf"))
        if not path:
            path, _ = QFileDialog.getSaveFileName(self, "Save notes schedule", default, "PDF (*.pdf)")
        if not path:
            return
        appr = approved_set()
        by_id = {i["id"]: i for i in self.items}
        rows_html = []
        for k, (iid, note, chk, mat) in enumerate([r for r in self._rows_state() if r[1].strip()], 1):
            ref = ref_text(self.note_category(note, by_id.get(iid)))
            ok = refs.norm(note) in appr
            st = ("checked" if ok else "NOT yet checked") + (f" - {ref[1]}" if ref else " - no reference")
            rows_html.append(f"<tr><td>{k}</td><td>{note}{'  <b>[VERIFY]</b>' if chk in ('VERIFY', 'ADDED') else ''}</td>"
                             f"<td>{mat}</td><td>{st}</td></tr>")
        html = (f"<h2>Notes schedule - {self.src.stem}</h2><p>{datetime.date.today():%d %B %Y}</p>"
                "<table border='1' cellspacing='0' cellpadding='4' width='100%'>"
                "<tr><th>No.</th><th>Note</th><th>Material</th><th>Reference / status</th></tr>"
                + "".join(rows_html) + "</table>"
                "<p><small>These notes support, and do not replace, the competent person's judgement and the engineer's design. "
                "References are at part level only: confirm the clause in the current edition of SANS 10400 and the "
                "NHBRC Home Building Manual before issuing. Items marked VERIFY were read from the drawing and must be confirmed.</small></p>")
        w = QPdfWriter(path)
        w.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        w.setPageMargins(QMarginsF(15, 15, 15, 15))
        d = QTextDocument()
        d.setHtml(html)
        d.print_(w)
        self.say(f"Notes schedule saved: {path}")

    # ---- batch: every detail in a folder
    def batch_folder(self, folder=None):
        from PySide6.QtWidgets import QProgressDialog
        folder = folder or QFileDialog.getExistingDirectory(self, "Folder with your details (DXF" + (" / DWG" if core.find_oda() else "") + ")")
        if not folder:
            return
        files = sorted(f for f in Path(folder).iterdir()
                       if f.suffix.lower() in (".dxf",) + ((".dwg",) if core.find_oda() else ())
                       and "_noted" not in f.stem)
        if not files:
            self.say("No DXF files found in that folder.")
            return
        prog = QProgressDialog("Writing notes...", "Stop", 0, len(files), self)
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        done, failed = [], []
        self.proj_rows = []
        self.proj_data = {}
        for n, f in enumerate(files):
            prog.setValue(n)
            prog.setLabelText(f"{f.name}  ({n + 1} of {len(files)})")
            QApplication.processEvents()
            if prog.wasCanceled():
                break
            try:
                self.open_file(str(f))
                QApplication.processEvents()
                if not self.items:
                    raise RuntimeError("no materials found")
                if not self.table.rowCount():       # nothing saved for this detail yet: write the standard notes
                    self.generate(use_ai=False)
                self.apply_and_save()
                QApplication.processEvents()
                self.export_schedule(str(OUT_DIR / (f.stem + "_notes_schedule.pdf")))
                self.collect_project_rows(f.stem)
                done.append(f.name)
            except Exception as ex:
                traceback.print_exc()
                failed.append(f"{f.name}: {ex}")
        prog.setValue(len(files))
        msg = f"Done: {len(done)} detail(s) noted, saved with a notes schedule in {OUT_DIR}."
        if failed:
            msg += "  Could not do: " + "; ".join(failed)
        self.say(msg)
        QMessageBox.information(self, "Batch finished", msg + "\n\nOpen each detail to check the notes: they are the standard wording and still need your approval.")
        if done:
            self.project_report(folder, quiet=True)
            self.project_folder = Path(folder).name
            self.show_project()

    def show_project(self):
        data = getattr(self, "proj_data", None)
        if not data:
            self.say("Run \u201cBatch: whole folder...\u201d first: the project dashboard is built from it.")
            return
        ProjectDialog(self, data, getattr(self, "project_folder", "Project")).exec()

    def collect_project_rows(self, detail):
        by_id = {i["id"]: i for i in self.items}
        st = self.note_status()
        if not hasattr(self, "proj_data"):
            self.proj_data = {}
        self.proj_data[detail] = {"notes": []}
        for r in range(self.table.rowCount()):
            it = by_id.get(int(self.table.item(r, 0).text()))
            txt = " ".join(self.table.item(r, 1).text().split())
            if it is None or not txt:
                continue
            c = cat.guess_category(it["layer"], it["pattern"]) or "Other"
            self.proj_rows.append((detail, c, core.clean_name(it["pattern"]) or it["layer"], txt))
            self.proj_data[detail]["notes"].append((c, core.clean_name(it["pattern"]) or it["layer"], txt, st.get(it["id"], "none")))

    @staticmethod
    def _wording_key(txt):
        t = re.sub(r"^\s*\d+(\.\d+)?\s*mm\s*", "", txt.lower())     # a different thickness is not a different wording
        return re.sub(r"[^a-z0-9]+", " ", t).strip()

    def project_findings(self):
        """-> {category: {wording: [details]}} for categories that are worded differently on different details"""
        groups = {}
        for d, c, nm, txt in self.proj_rows:
            if self.is_unfinished(txt) or refs.norm(nm) in ("", "solid"):
                continue                                   # unfinished notes are listed on their own
            groups.setdefault(f"{c}: {nm}", {}).setdefault(self._wording_key(txt), {"txt": txt, "details": []})["details"].append(d)
        return {c: v for c, v in groups.items() if len(v) > 1}

    @staticmethod
    def is_unfinished(txt):
        t = txt.lower()
        return "confirm specification" in t or "describe element" in t or "to be confirmed" in t or "thin solid fill" in t

    def project_unfinished(self):
        return [(d, nm, txt) for d, c, nm, txt in self.proj_rows if self.is_unfinished(txt)]

    def project_report(self, folder, quiet=False):
        """one schedule for the whole folder + the places where the same kind of element is worded differently"""
        import datetime
        from PySide6.QtGui import QPageSize, QPdfWriter, QTextDocument
        from PySide6.QtCore import QMarginsF
        if not getattr(self, "proj_rows", None):
            return None
        diff = self.project_findings()
        esc = lambda t: str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        h = [f"<h2>Project notes schedule</h2><p>{esc(Path(folder).name)} &nbsp; {datetime.date.today():%d %B %Y}</p>"]
        if diff:
            h.append("<h3>Check: same kind of element, different wording</h3>")
            for c, v in sorted(diff.items()):
                h.append(f"<p><b>{esc(c)}</b></p><ul>")
                for w in v.values():
                    h.append(f"<li>{esc(w['txt'])} <i>({esc(', '.join(sorted(set(w['details']))))})</i></li>")
                h.append("</ul>")
        else:
            h.append("<p><b>Consistency check:</b> the same kind of element is worded the same way on every detail.</p>")
        todo = self.project_unfinished()
        if todo:
            h.append("<h3>Still to finish (no specification chosen yet)</h3><ul>" +
                     "".join(f"<li>{esc(d)}: {esc(nm)}</li>" for d, nm, _t in todo) + "</ul>")
        cur = None
        for d, c, nm, txt in self.proj_rows:
            if d != cur:
                h.append(f"<h3>{esc(d)}</h3>")
                cur = d
            h.append(f"<p>{esc(txt)}</p>")
        path = str(OUT_DIR / (Path(folder).name + "_project_notes_schedule.pdf"))
        w = QPdfWriter(path)
        w.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        w.setPageMargins(QMarginsF(15, 15, 15, 15))
        doc = QTextDocument()
        doc.setHtml("<body style='font-family:Arial;font-size:9pt'>" + "".join(h) + "</body>")
        doc.print_(w)
        n = sum(len(v) for v in diff.values())
        msg = (f"Project check: {len(diff)} kind(s) of element are worded differently on different details. " if diff
               else "Project check: wording is consistent across all details. ") + f"Project schedule saved: {path}"
        self.say(msg)
        if (diff or todo) and not quiet:
            lines = [f"{c}: " + " | ".join(f"{w['txt'][:70]} ({', '.join(sorted(set(w['details'])))})" for w in v.values())
                     for c, v in sorted(diff.items())]
            txt = ""
            if lines:
                txt += "Same material, different wording on different details. Decide which is right and use it on all of them:\n\n" + "\n\n".join(lines[:12])
            if todo:
                txt += f"\n\n{len(todo)} part(s) still have no specification chosen (listed in the project schedule)."
            QMessageBox.information(self, "Project check", txt.strip())
        return path

    # ---- templates: click the parts in turn, each note is written for you
    def template_menu(self):
        from PySide6.QtWidgets import QMenu
        m = QMenu(self)
        for name, steps in refs.TEMPLATES:
            m.addAction(name, lambda n=name, st=steps: self.start_template(n, st))
        m.exec(self.btn_tpl.mapToGlobal(self.btn_tpl.rect().bottomLeft()))

    def start_template(self, name, steps):
        if not self.items:
            self.say("Open a detail first.")
            return
        self.tpl = {"name": name, "steps": list(steps), "i": 0}
        self.view.menu_ok = False
        self.btn_tpl_stop.setVisible(True)
        self.set_tool("spec")
        self.tpl_hint()

    def tpl_hint(self):
        t = self.tpl
        if not t:
            self.btn_tpl_stop.setVisible(False)
            self.tool_hint.setText(self.HINTS["spec"])
            return
        lab, _w = t["steps"][t["i"]]
        self.tool_hint.setText(f"Template: {t['name']}  -  step {t['i'] + 1} of {len(t['steps'])}: click {lab}.  "
                               "Right-click skips this step, Stop template ends it.")

    def tpl_next(self):
        if not self.tpl:
            return
        self.tpl["i"] += 1
        if self.tpl["i"] >= len(self.tpl["steps"]):
            self.say(f"Template '{self.tpl['name']}' finished. Check each note, then approve the ones you have verified.")
            self.tpl = None
            self.view.menu_ok = True
        self.tpl_hint()

    def stop_template(self):
        self.tpl = None
        self.view.menu_ok = True
        self.tpl_hint()

    def clear_user(self):
        if self.user and QMessageBox.question(self, "Clear", "Remove everything you drew by hand?") \
                == QMessageBox.StandardButton.Yes:
            for el in list(self.user):
                self.remove_user(el["uid"])
            self.user_changed()

    def sync_rows(self):
        """one table row per element you drew; rows of removed elements go"""
        ids = {i["id"] for i in self.items}
        self.table.blockSignals(True)
        have = set()
        for r in range(self.table.rowCount() - 1, -1, -1):
            iid = int(self.table.item(r, 0).text())
            if iid not in ids:
                self.table.removeRow(r)
            else:
                have.add(iid)
        for it in self.items:
            if it.get("user") and it["id"] not in have and self.table.columnCount():
                r = self.table.rowCount()
                self.table.insertRow(r)
                a = QTableWidgetItem(str(it["id"]))
                a.setFlags(Qt.ItemFlag.ItemIsEnabled)
                self.table.setItem(r, 0, a)
                self.table.setItem(r, 1, QTableWidgetItem(it["note"]))
                c = QTableWidgetItem("YOURS")
                c.setFlags(Qt.ItemFlag.ItemIsEnabled)
                self.table.setItem(r, 2, c)
                m = QTableWidgetItem(it["pattern"])
                m.setFlags(Qt.ItemFlag.ItemIsEnabled)
                self.table.setItem(r, 3, m)
        self.table.blockSignals(False)
        self.table.resizeRowsToContents()
        self.refresh_refs()

    def user_changed(self):
        if self.table.rowCount() > 0:
            self.sync_rows()
        self.commit()
        self.save_edits()
        self.timer.start()

    def edits_path(self):
        return OUT_DIR / (self.src.stem + "_edits.json")

    def save_edits(self):
        try:
            OUT_DIR.mkdir(parents=True, exist_ok=True)
            write_json(self.edits_path(), {"elements": self.user, "overrides": self.overrides, "specs": self.specs,
                                           "note_pos": {k: list(v) for k, v in self.note_pos.items()},
                                           "note_tgt": {k: list(v) for k, v in self.note_tgt.items()},
                                           "pointer": self.ptr_default, "note_ptr": self.note_ptr, "note_width": self.note_wd,
                                           "side": self.side, "font": self.font})
        except Exception:
            traceback.print_exc()

    # ---- catalog: choose the specification of a part of the detail
    def hatch_at(self, x, y):
        """smallest original fill under the point -> (hatch, geometry) or None"""
        from shapely.geometry import Point
        if self.edit_doc is None:
            return None
        pt, best = Point(x, y), None
        for h in self.edit_doc.modelspace().query("HATCH"):
            if h.dxf.layer.startswith("MOT_"):
                continue
            hid = str(h.dxf.handle)
            if hid not in self.hgeo:
                try:
                    self.hgeo[hid] = core.hatch_geometry(h)
                except Exception:
                    self.hgeo[hid] = None
            g = self.hgeo[hid]
            if g is not None and g.contains(pt) and (best is None or g.area < best[1].area):
                best = (h, g)
        return best

    def _piece(self, g, pt):
        polys = core._polys(g)
        return next((p for p in polys if p.contains(pt)), polys[0] if polys else g)

    def _new_item(self, h, piece, x, y, hid):
        pattern = "SOLID" if h.dxf.solid_fill else (h.dxf.pattern_name or "")
        x0, y0, x1, y1 = piece.bounds
        nid = max([i["id"] for i in self.items] + [0]) + 1
        it = {"id": nid, "layer": h.dxf.layer, "pattern": pattern, "color": 7, "area": piece.area, "point": (x, y),
              "bbox": (x1 - x0, y1 - y0), "count": 1, "poly": piece, "picked": hid}
        self.items.append(it)
        return it

    def pick_spec(self, x, y):
        from shapely.geometry import Point
        if not self.items:
            return
        pt = Point(x, y)
        for el in reversed(self.user):                       # your own elements first
            g = core.user_geometry(el, self.mmu)
            if g is not None and g.contains(pt):
                it = next((i for i in self.items if i.get("user") == el["uid"]), None)
                if it:
                    self.spec_for_item(it)
                    return
        hit = self.hatch_at(x, y)
        if not hit:
            self.say("No fill under that point. Click inside a coloured part of the detail.")
            return
        h, g = hit
        hid = str(h.dxf.handle)
        it = next((i for i in self.items if i.get("picked") == hid), None)
        new = it is None
        if new:
            it = self._new_item(h, self._piece(g, pt), x, y, hid)
        else:
            it["point"] = (x, y)                              # the dot goes where you clicked
        self.view.rubber(list(core._polys(g)[0].exterior.coords) if core._polys(g) else None, closed=True)
        ok = self.spec_for_item(it)
        self.view.rubber(None)
        if not ok and new:
            self.items = [i for i in self.items if i is not it]
        self.tpl_next()

    def _row_of(self, iid):
        for r in range(self.table.rowCount()):
            if int(self.table.item(r, 0).text()) == iid:
                return r
        return -1

    def spec_for_item(self, it):
        """Open the catalog for this part. True when a note was chosen."""
        r = self._row_of(it["id"])
        cur = self.table.item(r, 1).text() if r >= 0 else ""
        name = core.clean_name(it["pattern"]) or it["layer"]
        dlg = SpecDialog(self, f"{name}  ({it['layer']})", cat.guess_category(it["layer"], it["pattern"]),
                         core.measured_mm(it, self.mmu), cur, name,
                         typed=(self.tpl["steps"][self.tpl["i"]][1] if self.tpl and not cur else ""))
        if str(it["layer"]).upper().startswith("MOT_") or str(it["layer"]) == "0":
            dlg.remember_layer = None
        else:
            dlg.remember_layer = QCheckBox(f"Use this for everything on layer \u201c{it['layer']}\u201d (all details)")
            dlg.remember_layer.setToolTip("Next time any part on this layer gets this note automatically.")
            try:
                dlg.remember.parentWidget().layout().addWidget(dlg.remember_layer)
            except Exception:
                dlg.remember_layer = None
        if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.note:
            return False
        dlg.note = self.xa_fill(dlg.note, it)
        self.set_row_note(it, dlg.note)
        if it.get("picked"):
            self.specs[it["picked"]] = {"note": dlg.note, "x": it["point"][0], "y": it["point"][1], "cat": dlg.cat_final}
            if dlg.remember.isChecked() and name:
                mapping_set(name, dlg.note)
            if getattr(dlg, "remember_layer", None) is not None and dlg.remember_layer.isChecked():
                layer_set(it["layer"], dlg.note)
        elif it.get("user"):
            for el in self.user:
                if el["uid"] == it["user"]:
                    el["note"] = dlg.note
            it["note"] = dlg.note
        self.commit()
        self.save_edits()
        self.timer.start()
        return True

    def set_row_note(self, it, txt):
        r = self._row_of(it["id"])
        self.table.blockSignals(True)
        if r < 0:
            r = self.table.rowCount()
            self.table.insertRow(r)
            a = QTableWidgetItem(str(it["id"]))
            a.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.table.setItem(r, 0, a)
            c = QTableWidgetItem("YOURS" if it.get("user") else "")
            c.setForeground(QColor(RED))
            c.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.table.setItem(r, 2, c)
            m = QTableWidgetItem(core.clean_name(it["pattern"]) or it["layer"])
            m.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.table.setItem(r, 3, m)
        self.table.setItem(r, 1, QTableWidgetItem(txt))
        self.table.blockSignals(False)
        self.table.resizeRowsToContents()
        self.table.setColumnWidth(0, 36)
        self.table.setColumnWidth(2, 60)
        self.table.setColumnWidth(3, 150)
        self.table.setColumnWidth(4, 130)
        self.refresh_refs()
        self.btn_apply.setEnabled(True)

    def restore_spec(self, hid, sp):
        """Bring back a note chosen earlier for a part (the saved edits file keeps them by the part's handle)."""
        from shapely.geometry import Point
        h = self.edit_doc.entitydb.get(hid) if self.edit_doc is not None else None
        if h is None or h.dxftype() != "HATCH":
            return
        g = core.hatch_geometry(h)
        if g is None or g.is_empty:
            return
        self.hgeo[hid] = g
        x, y = float(sp.get("x", 0)), float(sp.get("y", 0))
        it = self._new_item(h, self._piece(g, Point(x, y)), x, y, hid)
        self.specs[hid] = {"note": sp["note"], "x": x, "y": y, "cat": sp.get("cat", "")}
        self.set_row_note(it, sp["note"])

    def row_spec(self, r):
        if r < 0 or r >= self.table.rowCount():
            self.say("Select a note in the list first.")
            return
        iid = int(self.table.item(r, 0).text())
        it = next((i for i in self.items if i["id"] == iid), None)
        if it:
            self.spec_for_item(it)

    # ---- selection: the list and the drawing always show the same notes
    def sel_ids(self):
        ids = set()
        for r in sorted({i.row() for i in self.table.selectedIndexes()}):
            it = self.table.item(r, 0)
            if it is not None:
                ids.add(int(it.text()))
        return ids

    def item_key(self, it):
        """a key for a note that stays the same when the detail is reopened"""
        if it.get("picked"):
            return "h:" + str(it["picked"])
        if it.get("user"):
            return "u:" + str(it["user"])
        if it.get("key"):
            return "k:" + str(it["key"])
        return "i:" + str(it["id"])

    def on_note_moved(self, iid, x, y):
        it = next((i for i in self.items if i["id"] == iid), None)
        if it is None:
            return
        cols = list(core.LAST_COLUMNS)
        if self.chk_align.isChecked() and cols and not self.view.last_free:
            colx = min(cols, key=lambda c: abs(c - x))
            w_ = (self.note_boxes[iid][2] - self.note_boxes[iid][0]) if iid in self.note_boxes else 0
            if abs(x - colx) <= 1.5 * w_:
                x = colx                      # close to the column: line up with the other notes
        self.note_pos[self.item_key(it)] = (x, y)
        self.commit()
        self.save_edits()
        self.timer.start()
        self.say("Note moved. Drag it again to adjust, or press \u201cAuto-arrange notes\u201d to put them back in a column.")

    def on_target_moved(self, iid, x, y):
        it = next((i for i in self.items if i["id"] == iid), None)
        if it is None:
            return
        self.note_tgt[self.item_key(it)] = (x, y)
        self.commit()
        self.save_edits()
        self.timer.start()
        self.say("Pointer moved. Drag the dot again to adjust it.")

    def layout_menu(self):
        from PySide6.QtGui import QActionGroup
        from PySide6.QtWidgets import QMenu
        m = QMenu(self)
        sm = m.addMenu("Note column")
        g = QActionGroup(sm)
        for lab, key in (("On the right", "right"), ("On the left", "left"), ("Both sides (nearest)", "both")):
            a = sm.addAction(lab)
            a.setCheckable(True)
            a.setChecked(self.side == key)
            g.addAction(a)
            a.triggered.connect(lambda _c=False, k=key: self.set_side(k))
        m.addSeparator()
        for lab, fn in (("Align selected: left edges", lambda: self.align_notes("left")),
                        ("Align selected: right edges", lambda: self.align_notes("right")),
                        ("Distribute selected evenly (top to bottom)", self.distribute_notes),
                        ("Snap selected to the column", lambda: self.align_notes("column"))):
            a = m.addAction(lab)
            a.triggered.connect(lambda _c=False, f=fn: f())
        m.addSeparator()
        fm = m.addMenu("Text font")
        fg = QActionGroup(fm)
        for lab, f in (("Arial", "arial.ttf"), ("Calibri", "calibri.ttf"), ("Romans (CAD)", "romans.shx"),
                       ("Simplex (CAD)", "simplex.shx"), ("Segoe UI", "segoeui.ttf")):
            a = fm.addAction(lab)
            a.setCheckable(True)
            a.setChecked(self.font == f)
            fg.addAction(a)
            a.triggered.connect(lambda _c=False, ff=f: self.set_font(ff))
        pm = m.addMenu("Style presets")
        a = pm.addAction("Save current look as preset...")
        a.triggered.connect(lambda _c=False: self.save_preset())
        pre = preset_all()
        if pre:
            pm.addSeparator()
        for nm in sorted(pre):
            a = pm.addAction("Use: " + nm)
            a.triggered.connect(lambda _c=False, n=nm: self.use_preset(n))
        if pre:
            dm = pm.addMenu("Delete preset")
            for nm in sorted(pre):
                a = dm.addAction(nm)
                a.triggered.connect(lambda _c=False, n=nm: (preset_delete(n), self.say(f"Preset \u201c{n}\u201d deleted.")))
        a = m.addAction("Remembered matches...")
        a.triggered.connect(lambda _c=False: self.manage_matches())
        m.exec(self.btn_layout.mapToGlobal(self.btn_layout.rect().bottomLeft()))

    def set_side(self, key):
        if key == self.side:
            return
        self.side = key
        self.note_pos = {}            # old positions belong to the other column
        self.commit()
        self.save_edits()
        self.timer.start()

    def set_font(self, f):
        self.font = f
        self.commit()
        self.save_edits()
        self.timer.start()

    def _sel_boxes(self):
        ids = [i for i in self.sel_ids() if i in self.note_boxes]
        return [(i, self.note_boxes[i]) for i in ids]

    def _store_pos(self, iid, x, ytop):
        it = next((i for i in self.items if i["id"] == iid), None)
        if it is not None:
            self.note_pos[self.item_key(it)] = (x, ytop)

    def align_notes(self, how):
        sel = self._sel_boxes()
        if how != "column" and len(sel) < 2:
            self.say("Select two or more notes first (click one, then Shift-click the others).")
            return
        if not sel:
            self.say("Select the notes to snap first.")
            return
        if how == "left":
            x = min(b[0] for _, b in sel)
            for i, b in sel:
                self._store_pos(i, x, b[3])
        elif how == "right":
            xr = max(b[2] for _, b in sel)
            for i, b in sel:
                self._store_pos(i, xr - (b[2] - b[0]), b[3])
        else:
            cols = list(core.LAST_COLUMNS)
            if not cols:
                return
            for i, b in sel:
                self._store_pos(i, min(cols, key=lambda c: abs(c - b[0])), b[3])
        self.commit()
        self.save_edits()
        self.timer.start()

    def distribute_notes(self):
        sel = sorted(self._sel_boxes(), key=lambda t: -t[1][3])
        if len(sel) < 3:
            self.say("Select three or more notes to spread them evenly.")
            return
        top = sel[0][1][3]
        bottom = sel[-1][1][1]
        total = sum(b[3] - b[1] for _, b in sel)
        gap = max(0.0, ((top - bottom) - total) / (len(sel) - 1))
        y = top
        for i, b in sel:
            self._store_pos(i, b[0], y)
            y -= (b[3] - b[1]) + gap
        self.commit()
        self.save_edits()
        self.timer.start()

    def preset_dict(self):
        return {"scale": self.scale.value(), "text": self.text_mm.value(), "width": self.note_w.value(),
                "number": self.number_notes.isChecked(), "pointer": self.ptr_default, "align": self.chk_align.isChecked(),
                "side": self.side, "font": self.font}

    def save_preset(self):
        name, ok = QInputDialog.getText(self, "Save style preset", "Name for this look (e.g. \u201cOffice 1:10\u201d):")
        name = (name or "").strip()
        if ok and name:
            preset_save(name, self.preset_dict())
            self.say(f"Preset \u201c{name}\u201d saved. Find it under Layout > Style presets.")

    def use_preset(self, name):
        d = preset_all().get(name)
        if not d:
            return
        for w_, k in ((self.scale, "scale"), (self.text_mm, "text"), (self.note_w, "width")):
            if k in d:
                w_.setValue(float(d[k]))
        self.number_notes.setChecked(bool(d.get("number", True)))
        self.chk_align.setChecked(bool(d.get("align", True)))
        self.ptr_default, self.note_ptr = d.get("pointer", "dot"), {}
        self.ptr_combo.setCurrentIndex(max(0, self.ptr_combo.findData(self.ptr_default)))
        if d.get("side", "right") != self.side:
            self.note_pos = {}
        self.side, self.font = d.get("side", "right"), d.get("font", "arial.ttf")
        self.commit()
        self.save_edits()
        self.timer.start()
        self.say(f"Preset \u201c{name}\u201d applied.")

    def manage_matches(self):
        o = read_json(OWN_SETTINGS)
        rows = [("Material", k, v) for k, v in o.get("mapping", {}).items()] + \
               [("Layer", k, v) for k, v in o.get("layer_map", {}).items()]
        dlg = QDialog(self)
        dlg.setWindowTitle("Remembered matches")
        dlg.resize(760, 420)
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel("When a material name or layer is listed here, its note is written automatically on every detail. "
                             "Select a row and press Forget to remove it."))
        tbl = QTableWidget(len(rows), 3)
        tbl.setHorizontalHeaderLabels(["Type", "Name", "Note"])
        tbl.horizontalHeader().setStretchLastSection(True)
        tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for r, (t, k, v) in enumerate(rows):
            for c, txt in enumerate((t, k, v)):
                tbl.setItem(r, c, QTableWidgetItem(txt))
        tbl.setColumnWidth(1, 200)
        lay.addWidget(tbl)
        bb = QHBoxLayout()
        fg = QPushButton("Forget selected")

        def forget():
            o2 = read_json(OWN_SETTINGS)
            for r in sorted({i.row() for i in tbl.selectedIndexes()}, reverse=True):
                t, k = tbl.item(r, 0).text(), tbl.item(r, 1).text()
                o2.get("mapping" if t == "Material" else "layer_map", {}).pop(k, None)
                tbl.removeRow(r)
            write_json(OWN_SETTINGS, o2)
        fg.clicked.connect(forget)
        cl = QPushButton("Close")
        cl.clicked.connect(dlg.accept)
        bb.addWidget(fg)
        bb.addStretch()
        bb.addWidget(cl)
        lay.addLayout(bb)
        dlg.exec()

    def _wrap_labels(self):
        """long one-line labels must wrap, or they force the whole program window wider than the screen"""
        for lb in self.findChildren(QLabel):
            try:
                pm = lb.pixmap()
                if pm is None or pm.isNull():
                    lb.setWordWrap(True)
            except Exception:
                pass

    def reset_width(self, iid):
        it = next((i for i in self.items if i["id"] == iid), None)
        if it is not None and self.item_key(it) in self.note_wd:
            self.note_wd.pop(self.item_key(it))
            self.commit()
            self.save_edits()
            self.apply_and_save()

    def on_note_resized(self, iid, edge_x):
        b = self.note_boxes.get(iid)
        it = next((i for i in self.items if i["id"] == iid), None)
        if not b or it is None:
            return
        left = iid in self.view.left_ids
        w_draw = (b[2] - edge_x) if left else (edge_x - b[0])
        w_mm = max(25.0, min(400.0, w_draw * self.mmu / max(self.scale.value(), 1e-9)))
        key = self.item_key(it)
        self.note_wd[key] = round(w_mm, 1)
        if left:                                     # a left-column note keeps its right edge at the column
            self.note_pos.pop(key, None)
        self.commit()
        self.save_edits()
        self.apply_and_save()

    def edit_on_drawing(self, iid):
        r = self._row_of(iid)
        if r < 0:
            return
        self.select_ids({iid})
        self.view.begin_edit(iid, self.table.item(r, 1).text())

    def set_note_text(self, iid, txt):
        r = self._row_of(iid)
        if r >= 0 and self.table.item(r, 1).text() != txt:
            self.table.item(r, 1).setText(txt)          # the normal change path saves, redraws and checks it

    def on_bar_action(self, act):
        ids = self.sel_ids()
        if not ids:
            return
        if act == "delete":
            self.remove_note()
        elif act == "snap":
            self.align_notes("column")
        elif act == "spec":
            self.row_spec(self._row_of(sorted(ids)[0]))
        elif act.startswith("ptr:"):
            self.ptr_combo.setCurrentIndex(max(0, self.ptr_combo.findData(act[4:])))
            self.on_pointer_pick(0)

    def note_context_menu(self, iid, pos):
        from PySide6.QtWidgets import QMenu
        if iid not in self.sel_ids():
            self.select_ids({iid})
        m = QMenu(self)
        m.addAction("Edit text here", lambda: self.edit_on_drawing(iid))
        m.addAction("Choose specification...", lambda: self.row_spec(self._row_of(iid)))
        pm = m.addMenu("Pointer")
        for lab, k in (("Dot", "dot"), ("Arrow", "arrow"), ("Ring", "ring"), ("Tick", "tick"), ("None", "none")):
            pm.addAction(lab, lambda kk=k: self.on_bar_action("ptr:" + kk))
        m.addAction("Snap to the column", lambda: self.align_notes("column"))
        m.addAction("Back to the standard width", lambda: self.reset_width(iid))
        m.addAction("Mark as checked by me", self.approve_selected)
        m.addSeparator()
        m.addAction("Delete", self.remove_note)
        m.exec(pos)

    def note_status(self):
        """note id -> ok (checked by you) / verify (red) / todo (no spec chosen yet), for the colours on the drawing"""
        st = {}
        for r in range(self.table.rowCount()):
            a, n, v, c = (self.table.item(r, k) for k in (0, 1, 2, 4))
            if a is None or n is None:
                continue
            iid = int(a.text())
            if self.is_unfinished(n.text()):
                st[iid] = "todo"
            elif v is not None and v.text() in ("VERIFY", "ADDED"):
                st[iid] = "verify"
            elif c is not None and c.text().startswith("\u2714"):
                st[iid] = "ok"
        return st

    def update_rail(self):
        """the four workflow cards: Open, Auto note, Review, Export"""
        if not hasattr(self, "rail_btns"):
            return
        st = self.note_status()
        tot = self.table.rowCount()
        ok = sum(1 for v in st.values() if v == "ok")
        bad = sum(1 for v in st.values() if v == "verify")
        todo = sum(1 for v in st.values() if v == "todo")
        opened = getattr(self, "src", None) is not None and bool(self.items)
        rev_done = tot > 0 and ok == tot
        if not opened:
            cur = 0
        elif tot == 0:
            cur = 1
        elif not rev_done:
            cur = 2
        else:
            cur = 3
        txt = [
            ("Open detail", (self.src.name if opened else "DWG or DXF")),
            ("Auto note", (f"{tot} notes written" if tot else "write all notes at once")),
            ("Review", ("everything checked" if rev_done else (f"{bad} to verify, {todo} unfinished" if tot else "check each note"))),
            ("Export", "notes schedule PDF"),
        ]
        done = [opened, tot > 0, rev_done, False]
        for i, (b, (t, sub)) in enumerate(zip(self.rail_btns, txt)):
            mark = "\u2713" if done[i] else str(i + 1)
            b.setText(f"{mark}   {t}\n      {sub}")
            b.setProperty("state", "done" if done[i] else ("cur" if i == cur else "todo"))
            b.style().unpolish(b)
            b.style().polish(b)
        pct = int(round(100 * ok / tot)) if tot else 0
        self.rail_prog.setText(f"{ok} of {tot} checked" if tot else "no notes yet")
        self.rail_bar.setStyleSheet(f"QFrame#railbar {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #4cc38a, "
                                    f"stop:{max(pct / 100, 0.001):.3f} #4cc38a, stop:{min(pct / 100 + 0.001, 1):.3f} #2a2a31, stop:1 #2a2a31); "
                                    f"border:0; border-radius:3px; }}")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "rail"):
            self.rail.setVisible(self.width() >= 1250)          # a narrow window keeps all its room for the drawing

    def set_filter(self, key):
        self.filter_key = key
        self.apply_filter()

    def apply_filter(self, *_a):
        """show only the notes that match the search text and the chosen status"""
        st = self.note_status()
        q = self.note_search.text().strip().lower()
        for r in range(self.table.rowCount()):
            a, n, m = self.table.item(r, 0), self.table.item(r, 1), self.table.item(r, 3)
            if a is None or n is None:
                continue
            s_ = st.get(int(a.text()), "none")
            ok = self.filter_key == "all" or s_ == self.filter_key
            if ok and q:
                ok = q in n.text().lower() or (m is not None and q in m.text().lower())
            self.table.setRowHidden(r, not ok)

    def next_problem(self):
        st = self.note_status()
        rows = [(r, st.get(int(self.table.item(r, 0).text()))) for r in range(self.table.rowCount()) if self.table.item(r, 0)]
        todo = [r for r, s_ in rows if s_ in ("verify", "todo")]
        if not todo:
            self.say("Nothing left to check: every note is either checked or has no flags.")
            return
        cur = max([i.row() for i in self.table.selectionModel().selectedRows()], default=-1)
        order = [r for r in todo if r > cur] + [r for r in todo if r <= cur]
        pri = [r for r in order if st.get(int(self.table.item(r, 0).text())) == "verify"] or order
        r = pri[0]
        iid = int(self.table.item(r, 0).text())
        self.filters["all"].setChecked(True)
        self.filter_key = "all"
        self.note_search.clear()
        self.select_ids({iid})
        b = self.note_boxes.get(iid)
        if b:
            self.view.centerOn((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
            self.view._place_bar()
        self.say(f"Note {r + 1}: {'check this product or wording' if st.get(iid) == 'verify' else 'choose its specification'}.")

    def update_stats(self):
        st = self.note_status()
        self.view.set_status(st)
        tot = self.table.rowCount()
        for key, lab in (("all", "All"), ("ok", "Checked"), ("verify", "To verify"), ("todo", "Unfinished")):
            n = tot if key == "all" else sum(1 for v in st.values() if v == key)
            self.filters[key].setText(f"{lab} {n}")
        for r in range(tot):                                   # a coloured number shows each note's status in the list
            a = self.table.item(r, 0)
            if a is not None:
                col = {"ok": "#43a047", "verify": "#ff5a6e", "todo": "#ffb300"}.get(st.get(int(a.text())))
                a.setForeground(QColor(col) if col else _col("#cfcfd6"))
        self.apply_filter()
        self.update_rail()
        pct = int(round(100 * sum(1 for v in st.values() if v == "ok") / tot)) if tot else 0
        txt = (f"{tot} notes ({pct}% checked)  |  {sum(1 for v in st.values() if v == 'ok')} checked  |  "
               f"{sum(1 for v in st.values() if v == 'verify')} to verify  |  {sum(1 for v in st.values() if v == 'todo')} unfinished")
        if self.xa_provider:
            try:
                d = self.xa_provider()
                txt += f"  |  {d['town'] + ', ' if d.get('town') else ''}XA zone {d['zone']}"
            except Exception:
                pass
        self.stats.setText(txt)

    def on_pointer_pick(self, _i):
        style = self.ptr_combo.currentData()
        ids = self.sel_ids()
        if ids:
            for it in self.items:
                if it["id"] in ids:
                    self.note_ptr[self.item_key(it)] = style
        else:
            self.ptr_default, self.note_ptr = style, {}
        self.commit()
        self.save_edits()
        self.timer.start()

    def auto_arrange(self):
        if self.note_pos or self.note_tgt:
            self.note_pos, self.note_tgt = {}, {}
            self.commit()
            self.save_edits()
            self.timer.start()

    def on_table_sel(self):
        if self._syncing:
            return
        ids = self.sel_ids()
        self.view.set_selected(ids)
        if len(ids) == 1 and next(iter(ids)) in self.note_boxes:
            x0, y0, x1, y1 = self.note_boxes[next(iter(ids))]
            self.view.ensureVisible(QRectF(x0, y0, x1 - x0, y1 - y0), 60, 60)

    def select_ids(self, ids):
        self._syncing = True
        try:
            self.table.clearSelection()
            sm = self.table.selectionModel()
            from PySide6.QtCore import QItemSelectionModel as _SM
            first = None
            for r in range(self.table.rowCount()):
                it = self.table.item(r, 0)
                if it is not None and int(it.text()) in ids:
                    sm.select(self.table.model().index(r, 0),
                              _SM.SelectionFlag.Select | _SM.SelectionFlag.Rows)
                    first = r if first is None else first
            if first is not None:
                self.table.scrollToItem(self.table.item(first, 1))
        finally:
            self._syncing = False
        self.view.set_selected(self.sel_ids())

    def on_note_click(self, iid, additive):
        cur = self.sel_ids()
        if iid < 0:
            ids = cur if additive else set()
        elif additive:
            ids = cur ^ {iid}
        else:
            ids = {iid}
        self.select_ids(ids)

    def on_box_select(self, ids, additive):
        self.select_ids((self.sel_ids() | set(ids)) if additive else set(ids))

    def remove_note(self):
        """Remove every selected note (list and drawing)."""
        rows = sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True)
        if not rows and 0 <= self.table.currentRow() < self.table.rowCount():
            rows = [self.table.currentRow()]
        if not rows:
            return
        self._syncing = True
        for r in rows:
            if r >= self.table.rowCount() or self.table.item(r, 0) is None:
                continue
            iid = int(self.table.item(r, 0).text())
            it = next((i for i in self.items if i["id"] == iid), None)
            if it and it.get("picked"):
                self.specs.pop(it["picked"], None)
                self.items = [i for i in self.items if i is not it]
                self.table.removeRow(r)
            elif it and it.get("user"):                # your own element keeps its row, its note is emptied
                self.table.blockSignals(True)
                self.table.setItem(r, 1, QTableWidgetItem(""))
                self.table.blockSignals(False)
                for el in self.user:
                    if el["uid"] == it["user"]:
                        el["note"] = ""
            else:                                     # a suggested note: its row goes
                self.table.removeRow(r)
        self._syncing = False
        self.view.set_selected(set())
        self.btn_apply.setEnabled(self.table.rowCount() > 0)
        self.commit()
        self.save_edits()
        self.timer.start()

    # ---- generate
    def generate(self, use_ai=True):
        if not self.items:
            return
        key = api_key() if use_ai else ""
        self.btn_gen.setEnabled(False)
        if key:
            self.say("Asking Claude to read the detail and write the notes...")
            orig = [i for i in self.items if not i.get("synthetic")]
            prompt = core.ai_prompt(orig, self.texts, self.mmu)
            img = marked_image_b64(self.view.scene(), orig)
            model = api_model()
            self.worker = Worker(lambda: core.parse_notes(ai_request(prompt, img, key, model)))
            self.worker.done.connect(self.notes_ready)
            self.worker.fail.connect(self.ai_failed)
            self.worker.start()
        else:
            if use_ai:
                self.say("No API key saved - using rule-based notes (Settings to add a key).")
            self.notes_ready(None)

    def ai_failed(self, msg):
        QMessageBox.warning(self, "AI step failed", f"{msg}\n\nUsing rule-based notes instead.")
        self.notes_ready(None)

    def notes_ready(self, ai):
        by_id = {i["id"]: i for i in self.items}
        rows = []
        if ai:
            rows = [(n["id"], n["note"], n["verify"]) for n in ai if n["id"] in by_id]
        orig = [i for i in self.items if not i.get("synthetic")]
        if not rows:
            seen = {}
            for it in sorted(orig, key=lambda i: -i["area"]):
                if max(it["bbox"]) * self.mmu < 15:
                    continue                       # specks under 15 mm
                remembered = mapping_get(core.clean_name(it["pattern"]) or "") if core.clean_name(it["pattern"]).upper() not in ("", "SOLID") else None
                if not remembered:
                    remembered = layer_get(it["layer"])  # or a note you chose for this layer
                if remembered:
                    txt, ver = remembered, False       # a note you chose before for this material name / layer
                else:
                    txt, ver = core.rule_note(it["layer"], it["pattern"], core.measured_mm(it, self.mmu))
                    txt = self.xa_fill(txt, it)
                if txt.strip().lower() in seen:    # one callout per identical note
                    continue
                seen[txt.strip().lower()] = True
                rows.append((it["id"], txt, ver))
        rows = [r for r in rows if not by_id[r[0]].get("picked")]
        for it in self.items:                       # parts whose specification you chose from the catalog stay as chosen
            if it.get("picked") and it["picked"] in self.specs:
                rows.append((it["id"], self.specs[it["picked"]]["note"], False))
        have_txt = {r[1].strip().lower() for r in rows}
        for it in self.items:                       # elements the tool adds itself
            if it.get("synthetic"):
                if it["note"].strip().lower() in have_txt:
                    continue                        # that note is already on the drawing: no second callout
                have_txt.add(it["note"].strip().lower())
                rows.append((it["id"], it["note"], False))
        # top-to-bottom like the drawing
        rows.sort(key=lambda r: -by_id[r[0]]["point"][1])
        self.table.blockSignals(True)
        self.table.setRowCount(len(rows))
        for r, (iid, txt, ver) in enumerate(rows):
            a = QTableWidgetItem(str(iid))
            a.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.table.setItem(r, 0, a)
            self.table.setItem(r, 1, QTableWidgetItem(txt))
            c = QTableWidgetItem(("YOURS" if by_id[iid].get("user") else "ADDED") if by_id[iid].get("synthetic") else ("VERIFY" if ver else ""))
            c.setForeground(QColor(RED))
            c.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.table.setItem(r, 2, c)
            it = by_id[iid]
            m = QTableWidgetItem(core.clean_name(it["pattern"]) or it["layer"])
            m.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.table.setItem(r, 3, m)
        self.table.blockSignals(False)
        self.table.resizeRowsToContents()
        self.table.setColumnWidth(0, 36)
        self.table.setColumnWidth(2, 60)
        self.table.setColumnWidth(3, 150)
        self.table.setColumnWidth(4, 130)
        self.btn_gen.setEnabled(True)
        self.btn_apply.setEnabled(True)
        self.tabs.setCurrentIndex(0)
        self.refresh_refs()
        self.commit()
        self.apply_and_save()

    # ---- apply
    def auto_apply(self):
        if self.view._press is not None or self.view._dragn is not None:
            self.timer.start()                 # never redraw under your hand while you are dragging
            return
        if self.items and self.btn_apply.isEnabled():
            self.apply_and_save()

    def auto_all(self):
        """Auto mode: write the notes for every part of the detail."""
        if not self.items:
            self.say("Open a detail first.")
            return
        self.generate()

    def apply_and_save(self):
        self.view.set_busy(True)
        try:
            self._apply_and_save()
        finally:
            self.view.set_busy(False)

    def _apply_and_save(self):
        try:
            import ezdxf
            from ezdxf import bbox as ezbbox
            by_id = {i["id"]: i for i in self.items}
            doc = core.load_doc(self.work_dxf)
            msp = doc.modelspace()
            if self.clear_old.isChecked():
                for e in list(msp):
                    if e.dxftype() in ("MTEXT", "TEXT", "LEADER", "MULTILEADER", "WIPEOUT"):
                        msp.delete_entity(e)
            if self.overrides:
                core.apply_overrides(doc, self.overrides, self.mmu)
            live = {i["key"]: True for i in self.items if i.get("user")}
            if self.draw_missing.isChecked():
                plan = core.completeness(doc, self.texts, [i for i in self.items if not i.get("synthetic")],
                                         self.mmu, self.brick_h.value(), self.joint.value(),
                                         self.do_brick.isChecked())
                core.draw_adds(doc, plan["adds"])
                for a in plan["adds"]:
                    it = self.added.get(a["key"])
                    if it:
                        it.update(point=a["point"], poly=a["geom"], bbox=a["bbox"])
                        live[a["key"]] = True
                self.report = plan["report"]
            self.show_report(self.report, self.draw_missing.isChecked())
            notes = []
            for r in range(self.table.rowCount()):
                iid = int(self.table.item(r, 0).text())
                txt = " ".join(self.table.item(r, 1).text().split())
                if by_id[iid].get("synthetic") and not live.get(by_id[iid]["key"]):
                    continue
                if by_id[iid].get("picked") and by_id[iid]["picked"] in self.specs:
                    self.specs[by_id[iid]["picked"]]["note"] = txt
                if by_id[iid].get("user"):                 # keep your edited wording
                    by_id[iid]["note"] = txt
                    for el in self.user:
                        if el["uid"] == by_id[iid]["user"]:
                            el["note"] = txt
                if txt:
                    notes.append({"id": iid, "note": txt, "item": by_id[iid],
                                  "verify": self.table.item(r, 2).text() in ("VERIFY", "ADDED")})
            if self.house_cols.isChecked() or self.do_brick.isChecked():
                core.restyle(doc, self.mmu, self.brick_h.value(), self.joint.value(),
                             colours=self.house_cols.isChecked(), coursing=self.do_brick.isChecked())
            if self.user:
                core.draw_user(doc, self.user, self.mmu)
            ext = ezbbox.extents(msp)
            extents = (ext.extmin.x, ext.extmin.y, ext.extmax.x, ext.extmax.y)
            ordered = core.place_notes(doc, notes, extents, self.mmu, self.scale.value(),
                                       self.text_mm.value(), self.note_w.value(), 12, self.number_notes.isChecked(),
                                       manual={i["id"]: self.note_pos[self.item_key(i)] for i in self.items
                                               if self.item_key(i) in self.note_pos},
                                       targets={i["id"]: self.note_tgt[self.item_key(i)] for i in self.items
                                                if self.item_key(i) in self.note_tgt},
                                       pointer=self.ptr_default, side=self.side, font=self.font,
                                       pointers={i["id"]: self.note_ptr[self.item_key(i)] for i in self.items
                                                 if self.item_key(i) in self.note_ptr},
                                       widths={i["id"]: self.note_wd[self.item_key(i)] for i in self.items
                                               if self.item_key(i) in self.note_wd})
            self.note_boxes = {n["id"]: n["box"] for n in ordered if "box" in n}
            cols = list(core.LAST_COLUMNS)
            mid = sum(cols) / len(cols) if len(cols) > 1 else None
            self.view.left_ids = {i for i, b in self.note_boxes.items()
                                  if (self.side == "left") or (mid is not None and (b[0] + b[2]) / 2 < mid)}
            self.note_targets = {n["id"]: n["target"] for n in ordered if "target" in n}
            OUT_DIR.mkdir(parents=True, exist_ok=True)
            self.save_edits()
            stem = self.src.stem + "_noted"
            dxf_out = OUT_DIR / (stem + ".dxf")
            core.save_doc(doc, dxf_out)
            final = dxf_out
            if self.src.suffix.lower() == ".dwg":
                dwg = core.oda_convert(dxf_out, "DWG")
                if dwg:
                    shutil.copy(dwg, OUT_DIR / (stem + ".dwg"))
                    final = OUT_DIR / (stem + ".dwg")
                    dxf_out.unlink(missing_ok=True)
            with open(OUT_DIR / (self.src.stem + "_notes.txt"), "w", encoding="utf-8") as f:
                for i, n in enumerate(ordered, 1):
                    f.write(f"{i}. {n['note']}" + ("   [VERIFY]" if n["verify"] else "") + "\n")
                f.write("\nCompleteness check (SA practice):\n")
                for label, st in self.report:
                    f.write(f"  {label}: " + {"ok": "in detail", "added": "was missing - drawn by the tool",
                                              "manual": "NOT in detail - add by hand"}[st] + "\n")
            keep = None if self.first_apply else (self.view.transform(),
                                                  self.view.mapToScene(self.view.viewport().rect().center()))
            sc_ = build_scene(doc)
            sc_.setItemIndexMethod(QGraphicsScene.ItemIndexMethod.BspTreeIndex)
            self.view.setScene(sc_)
            self.view.set_boxes(self.note_boxes, self.note_targets)
            self.view.set_selected(self.sel_ids())
            if keep:
                self.view.setTransform(keep[0])
                self.view.centerOn(keep[1])
            else:
                self.view.fit()
            self.first_apply = False
            self.last_out = final
            lead = ("leaders: no overlaps" if core.LAST_CONFLICTS[0] == 0
                    else f"leaders: {core.LAST_CONFLICTS[0]} spots still close, nudge by hand")
            warn = ""
            if self.src.suffix.lower() == ".dwg" and final.suffix.lower() == ".dxf":
                warn = "  - DWG could not be written, saved as DXF: open it in Archicad and Save As DWG"
            self.refresh_checks()
            self.say(f"Saved: {final}   ({lead}){warn}")
        except Exception as ex:
            traceback.print_exc()
            QMessageBox.warning(self, "Could not save", str(ex))


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(QSS)
    w = Win()
    w.show()
    if len(sys.argv) > 1 and Path(sys.argv[1]).exists():
        w.open_file(sys.argv[1])
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
