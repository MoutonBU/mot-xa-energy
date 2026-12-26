"""Small interface helpers: toasts with Undo, empty-state hints, drag-and-drop, the progress strip and the "What's new" window."""
import os
import re

import math
import sys

from PySide6.QtCore import QElapsedTimer, QEasingCurve, QEvent, QObject, QPoint, QPointF, QRectF, QSize, QTimer, Qt, QUrl, QVariantAnimation
from PySide6.QtGui import QImage, QPixmap, QTransform, QBrush, QColor, QDesktopServices, QIcon, QCursor, QPalette, QPainter, QPen, QRadialGradient, QPainterPath, QLinearGradient, QFont
from PySide6.QtWidgets import (QAbstractButton, QApplication, QGraphicsDropShadowEffect, QGraphicsOpacityEffect, QTabWidget, QToolTip, QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QTextBrowser, QVBoxLayout, QWidget)

GREEN, AMBER, GREY, RED = "#2e9e5b", "#d9a21b", "#8a8f98", "#C8102E"


def palette_for(light):
    """(background, text, muted text, border) for the current look."""
    return ("#ffffff", "#1c1f24", "#5d6470", "#d4d7dc") if light else ("#24262b", "#eceef0", "#a8a09a", "#3a3d44")


# ---------------------------------------------------------------- toast
class Toast(QFrame):
    """A small message at the bottom of the window that goes away by itself, with an optional action button (Undo, Open folder)."""

    def __init__(self, win, is_light):
        super().__init__(win)
        self.win, self.is_light = win, is_light
        self._action = None
        self.setObjectName("toast")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 10, 10, 10)
        lay.setSpacing(12)
        self.lbl = QLabel("")
        self.lbl.setWordWrap(False)
        lay.addWidget(self.lbl)
        self.btn = QPushButton("")
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.clicked.connect(self._clicked)
        lay.addWidget(self.btn)
        self.x = QPushButton("✕")
        self.x.setFixedWidth(28)
        self.x.setFlat(True)
        self.x.clicked.connect(self.hide)
        lay.addWidget(self.x)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hide)
        win.installEventFilter(self)
        self.hide()

    def _style(self):
        bg, tx, mu, bd = palette_for(self.is_light())
        self.setStyleSheet(
            "#toast{background:%s;border:1px solid %s;border-left:5px solid %s;border-radius:10px;}"
            "#toast QLabel{color:%s;background:transparent;font-size:13px;}"
            "#toast QPushButton{color:%s;background:transparent;border:none;padding:6px 10px;font-weight:700;}"
            "#toast QPushButton:hover{background:rgba(200,16,46,40);border-radius:6px;}" % (bg, bd, RED, tx, RED))
        self.x.setStyleSheet("QPushButton{color:%s;font-weight:400;}" % mu)

    def show_message(self, text, action_text="", action=None, ms=9000):
        self._style()
        self.lbl.setText(text)
        self._action = action
        self.btn.setText(action_text)
        self.btn.setVisible(bool(action_text and action))
        self.adjustSize()
        self.place()
        was = self.isVisible()
        self.show()
        self.raise_()
        self.timer.start(ms)
        if not was:                                                 # slides in from the right edge and fades up
            try:
                end = self.pos()
                an = QVariantAnimation(self)
                an.setStartValue(0.0)
                an.setEndValue(1.0)
                an.setDuration(260)
                an.setEasingCurve(QEasingCurve.Type.OutCubic)
                an.valueChanged.connect(lambda v, e=end: self.move(QPoint(e.x() + int(60 * (1.0 - float(v))), e.y())))
                self._slide = an
                an.start()
            except Exception:
                pass

    def _clicked(self):
        a, self._action = self._action, None
        self.hide()
        if a:
            a()

    def place(self):
        w = self.win
        self.setMaximumWidth(max(300, w.width() - 60))
        self.adjustSize()
        self.move(QPoint(max(10, w.width() - self.width() - 24), w.height() - self.height() - 46))

    def eventFilter(self, o, e):
        if o is self.win and e.type() in (QEvent.Type.Resize, QEvent.Type.Move) and self.isVisible():
            self.place()
        return False


def open_folder_of(path):
    QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(os.path.abspath(path))))


# ---------------------------------------------------------------- empty state
class EmptyHint(QObject):
    """Shows a friendly 'what to do' text over a table while it has no rows."""

    def __init__(self, table, title, hint, is_light):
        super().__init__(table)
        self.table, self.is_light = table, is_light
        self.lbl = QLabel(table.viewport())
        self.lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.lbl.setWordWrap(True)
        self._title, self._hint = title, hint
        table.viewport().installEventFilter(self)
        m = table.model()
        for sig in (m.rowsInserted, m.rowsRemoved, m.modelReset, m.layoutChanged):
            sig.connect(self.sync)
        self.sync()

    def restyle(self):
        _bg, tx, mu, bd = palette_for(self.is_light())
        self.lbl.setText("<div style='font-size:16px;font-weight:700;color:%s'>%s</div><div style='font-size:12px;color:%s'>%s</div>"
                         % (tx, self._title, mu, self._hint))
        self.lbl.setStyleSheet("background:transparent;border:2px dashed %s;border-radius:14px;padding:18px;" % bd)

    def sync(self, *_a):
        try:
            empty = self.table.rowCount() == 0
        except RuntimeError:                      # the table is already gone (window closing)
            return
        if empty:
            self.restyle()
            self.place()
        self.lbl.setVisible(empty)

    def place(self):
        r = self.table.viewport().rect().adjusted(24, 16, -24, -16)
        r.setTop(r.top() + 28)                         # leave the header line alone
        self.lbl.setGeometry(r)

    def eventFilter(self, o, e):
        try:
            if o is self.table.viewport() and e.type() == QEvent.Type.Resize:
                self.place()
        except RuntimeError:
            pass
        return False


# ---------------------------------------------------------------- drag and drop
class DropFilter(QObject):
    """Lets a widget accept dropped files: handler(list of paths) is called with the ones whose extension is wanted (folders are opened)."""

    def __init__(self, widget, exts, handler):
        super().__init__(widget)
        self.exts, self.handler = tuple(x.lower() for x in exts), handler
        widget.setAcceptDrops(True)
        widget.installEventFilter(self)

    def _paths(self, e):
        out = []
        for u in e.mimeData().urls():
            p = u.toLocalFile()
            if os.path.isdir(p):
                out += [os.path.join(p, f) for f in sorted(os.listdir(p)) if f.lower().endswith(self.exts)]
            elif p.lower().endswith(self.exts):
                out.append(p)
        return out

    def eventFilter(self, o, e):
        t = e.type()
        if t in (QEvent.Type.DragEnter, QEvent.Type.DragMove) and e.mimeData().hasUrls() and self._paths(e):
            e.acceptProposedAction()
            return True
        if t == QEvent.Type.Drop and e.mimeData().hasUrls():
            ps = self._paths(e)
            if ps:
                e.acceptProposedAction()
                QTimer.singleShot(0, lambda: self.handler(ps))
                return True
        return False


# ---------------------------------------------------------------- progress strip
class _Step(QLabel):
    def __init__(self, cb):
        super().__init__("")
        self.cb = cb
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setContentsMargins(8, 3, 8, 3)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.cb()


class StepStrip(QWidget):
    """A slim line of steps with a dot each (green done, amber needs a look, grey not started). Click a step to go there."""

    def __init__(self, win, steps, is_light):
        super().__init__()
        self.win, self.steps, self.is_light = win, steps, is_light
        self.items = {}
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 0, 8, 0)
        lay.setSpacing(2)
        for i, (key, label, tab) in enumerate(steps):
            w = _Step(lambda t=tab: win.goto_main_tab(t))
            self.items[key] = (w, label)
            lay.addWidget(w)
            if i < len(steps) - 1:
                a = QLabel("\u203A")
                a.setStyleSheet("color:#8a8f98;background:transparent;")
                lay.addWidget(a)
        lay.addStretch(1)
        self.setFixedHeight(28)

    def update_states(self, states):
        """states: {key: (state, tip)} where state is 'done', 'look' or 'todo'."""
        _bg, tx, mu, _bd = palette_for(self.is_light())
        for key, (w, label) in self.items.items():
            st, tip = states.get(key, ("todo", ""))
            col = {"done": GREEN, "look": AMBER}.get(st, GREY)
            w.setText("<span style='color:%s;font-size:14px'>\u25CF</span>&nbsp;<span style='color:%s;font-size:12px'>%s</span>"
                      % (col, tx if st != "todo" else mu, label))
            w.setToolTip(tip)
            w.setStyleSheet("background:transparent;")


# ---------------------------------------------------------------- what's new
def _vtuple(s):
    return tuple(int(x) for x in re.findall(r"\d+", s))


def notes_since(md_text, last):
    """The bullet entries of RELEASE_NOTES.md whose version (the x.y.z after the title) is newer than `last` (a tuple)."""
    out = []
    for line in md_text.splitlines():
        m = re.match(r"^- \*\*(.*?),\s*(\d+\.\d+\.\d+)\*\*:?\s*(.*)$", line.strip())
        if m and _vtuple(m.group(2)) > last:
            out.append((_vtuple(m.group(2)), m.group(1), m.group(3)))
    return out


def whats_new_dialog(win, items, current):
    d = QDialog(win)
    d.setWindowTitle("What's new in version %s" % ".".join(str(x) for x in current))
    d.resize(680, 560)
    v = QVBoxLayout(d)
    head = QLabel("<div style='font-size:19px;font-weight:700'>What's new</div>"
                  "<div style='color:#8a8f98'>Since the version you used before. Everything is also under File &gt; Release notes.</div>")
    v.addWidget(head)
    tb = QTextBrowser()
    html = ""
    for _ver, title, text in items[:25]:
        html += "<p><b>%s</b> <span style='color:#8a8f98'>(%s)</span><br>%s</p>" % (title, ".".join(str(x) for x in _ver), text)
    tb.setHtml(html or "<p>No new entries.</p>")
    v.addWidget(tb, 1)
    row = QHBoxLayout()
    row.addStretch(1)
    ok = QPushButton("Got it")
    ok.setDefault(True)
    ok.clicked.connect(d.accept)
    row.addWidget(ok)
    v.addLayout(row)
    d.exec()


# ---------------------------------------------------------------- command search (Ctrl+K)
class CommandPalette(QDialog):
    """Type a few letters, press Enter: jump to a tab or run a command from any menu."""

    def __init__(self, win, commands, is_light):
        super().__init__(win, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        from PySide6.QtWidgets import QLineEdit, QListWidget, QListWidgetItem
        self.win, self.commands = win, commands
        self._Item = QListWidgetItem
        bg, tx, mu, bd = palette_for(is_light())
        self.setObjectName("cmdPalette")
        self.setStyleSheet(
            "#cmdPalette{background:%s;border:1px solid %s;border-radius:12px;}"
            "QLineEdit{background:transparent;border:none;border-bottom:1px solid %s;color:%s;font-size:16px;padding:10px 14px;}"
            "QListWidget{background:transparent;border:none;color:%s;font-size:13px;outline:0;}"
            "QListWidget::item{padding:7px 14px;}"
            "QListWidget::item:selected{background:rgba(200,16,46,60);color:%s;}" % (bg, bd, bd, tx, tx, tx))
        v = QVBoxLayout(self)
        v.setContentsMargins(4, 4, 4, 8)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Type what you want to do: send, IFC, export, register, dark mode ...")
        self.edit.textChanged.connect(self._filter)
        v.addWidget(self.edit)
        self.list = QListWidget()
        self.list.itemActivated.connect(self._run)
        self.list.itemClicked.connect(self._run)
        v.addWidget(self.list)
        self.hint = QLabel("Enter to run  ·  Up / Down to choose  ·  Esc to close")
        self.hint.setStyleSheet("color:%s;font-size:11px;padding:0 14px;" % mu)
        v.addWidget(self.hint)
        self.resize(min(640, max(420, win.width() - 80)), 420)
        self.edit.installEventFilter(self)
        self._filter("")

    def showEvent(self, e):
        w = self.win
        self.move(w.x() + (w.width() - self.width()) // 2, w.y() + 90)
        self.edit.setFocus()
        super().showEvent(e)

    def _filter(self, text):
        words = [x for x in text.lower().split() if x]
        scored = []
        for label, fn, sc in self.commands:
            low = label.lower()
            if all(w in low for w in words):
                pos = min((low.find(w) for w in words), default=0)
                scored.append((pos, len(label), label, fn, sc))
        scored.sort(key=lambda t: (t[0], t[1]))
        self.list.clear()
        for _p, _l, label, fn, sc in scored[:60]:
            it = self._Item(label + (("      " + sc) if sc else ""))
            it.setData(Qt.ItemDataRole.UserRole, fn)
            self.list.addItem(it)
        if self.list.count():
            self.list.setCurrentRow(0)

    def _run(self, it):
        fn = it.data(Qt.ItemDataRole.UserRole)
        self.accept()
        if fn:
            QTimer.singleShot(60, fn)

    def eventFilter(self, o, e):
        if o is self.edit and e.type() == QEvent.Type.KeyPress:
            k = e.key()
            if k in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                r = self.list.currentRow() + (1 if k == Qt.Key.Key_Down else -1)
                self.list.setCurrentRow(max(0, min(self.list.count() - 1, r)))
                return True
            if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                it = self.list.currentItem()
                if it:
                    self._run(it)
                return True
        return False


# ---------------------------------------------------------------- tables: remembered column widths, row count, right-click menu
def _cell_text(table, r, c):
    from PySide6.QtWidgets import QAbstractButton, QComboBox, QDoubleSpinBox, QSpinBox
    w = table.cellWidget(r, c)
    if w is not None:
        if isinstance(w, QComboBox):
            return w.currentText()
        if isinstance(w, (QDoubleSpinBox, QSpinBox)):
            return w.text()
        if isinstance(w, QAbstractButton):
            return w.text() or ("yes" if w.isChecked() else "")
        inner = w.findChild(QAbstractButton)
        if inner is not None:
            return inner.text() or ("yes" if inner.isChecked() else "")
    it = table.item(r, c)
    return it.text() if it is not None else ""


class _HeaderRelease(QObject):
    def __init__(self, header, cb):
        super().__init__(header)
        self.cb = cb
        header.viewport().installEventFilter(self)

    def eventFilter(self, o, e):
        if e.type() == QEvent.Type.MouseButtonRelease:
            QTimer.singleShot(0, self.cb)
        return False


def remember_columns(table, key, store, save):
    """Column widths you set by dragging are kept (in `store`, a dict) and put back next time."""
    from PySide6.QtWidgets import QHeaderView
    hd = table.horizontalHeader()
    saved = store.get(key)
    if isinstance(saved, list) and len(saved) == table.columnCount():
        for c, wd in enumerate(saved):
            try:
                if hd.sectionResizeMode(c) == QHeaderView.ResizeMode.Interactive and int(wd) > 12:
                    table.setColumnWidth(c, int(wd))
            except Exception:
                pass

    def grab():
        try:
            store[key] = [table.columnWidth(c) for c in range(table.columnCount())]
            save()
        except RuntimeError:
            pass
    _HeaderRelease(hd, grab)


def count_label(table, noun="rows"):
    """A small 'N rows' label that follows the table."""
    lb = QLabel("")
    lb.setStyleSheet("color:#8a8f98;padding:0 8px;")

    def sync(*_a):
        try:
            n = table.rowCount() - sum(1 for r in range(table.rowCount()) if table.isRowHidden(r))
            lb.setText("%d %s" % (n, noun if n != 1 else noun.rstrip("s")))
        except RuntimeError:
            pass
    m = table.model()
    for sig in (m.rowsInserted, m.rowsRemoved, m.modelReset, m.layoutChanged):
        sig.connect(sync)
    sync()
    return lb


def table_menu(table, is_light, extras=None):
    """Right-click menu on a table: copy the selected cells, select all, plus the actions in extras [(label, fn)]."""
    from PySide6.QtWidgets import QApplication, QMenu

    def show(pos):
        m = QMenu(table)
        rows = sorted({i.row() for i in table.selectedIndexes()})
        a = m.addAction("Copy the selected rows" if len(rows) != 1 else "Copy the selected row")
        a.setEnabled(bool(rows))

        def copy():
            lines = ["\t".join(_cell_text(table, r, c) for c in range(table.columnCount())) for r in rows]
            QApplication.clipboard().setText("\n".join(lines))
        a.triggered.connect(copy)
        m.addAction("Select all", table.selectAll)
        for label, fn in (extras or []):
            if label == "-":
                m.addSeparator()
                continue
            x = m.addAction(label)
            x.setEnabled(bool(rows) or not label.lower().startswith(("remove selected", "open", "show")))
            x.triggered.connect(lambda _c=False, f=fn: f())
        m.exec(table.viewport().mapToGlobal(pos))
    table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    table.customContextMenuRequested.connect(show)


# ---------------------------------------------------------------- link between a register / costing and the open project
class LinkBar(QWidget):
    """One line under the Register: / Costing: list that says whether the open project is linked to it, with a button to link or unlink.
    `owner` has: host (main window), what ("register" or "costing"), linked, link_ok."""

    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.lbl = QLabel("")
        self.lbl.setWordWrap(True)
        lay.addWidget(self.lbl, 1)
        self.btn = QPushButton("")
        self.btn.clicked.connect(self._click)
        lay.addWidget(self.btn)
        self.refresh()

    def project_name(self):
        h = self.owner.host
        f = getattr(h, "current_file", None)
        if f:
            return os.path.splitext(os.path.basename(f))[0]
        return str((getattr(h, "rd", {}) or {}).get("project", "") or "").strip()

    def refresh(self):
        o, p = self.owner, self.project_name()
        what = o.what
        if not p:
            self.lbl.setText("Working on its own: no project is open.")
            self.lbl.setStyleSheet("color:gray;")
            self.btn.hide()
        elif o.linked:
            self.lbl.setText("Linked to project <b>%s</b>. Opening that project brings this %s back." % (p, what))
            self.lbl.setStyleSheet("color:%s;" % GREEN)
            self.btn.setText("Unlink")
            self.btn.show()
        elif o.link_ok:
            self.lbl.setText("Not linked to project <b>%s</b> yet. Saving the project links it, or press Link now." % p)
            self.lbl.setStyleSheet("color:%s;" % AMBER)
            self.btn.setText("Link now")
            self.btn.show()
        else:
            self.lbl.setText("Not linked to project <b>%s</b>: this %s stays separate and the project keeps no copy." % (p, what))
            self.lbl.setStyleSheet("color:gray;")
            self.btn.setText("Link to this project")
            self.btn.show()

    def _click(self):
        o = self.owner
        if o.linked:
            o.linked, o.link_ok = False, False
        else:
            o.linked, o.link_ok = True, True
        try:
            o.host._mark_dirty()
        except Exception:
            pass
        self.refresh()


# ---------------------------------------------------------------- guided steps (a step bar on top, Back / Next at the bottom)
from PySide6.QtCore import Signal as _Signal


STEP_HUES = ["#5b9be6", "#36b3a6", "#e2a93f", "#a587e0", "#d9628f"]
_STEP_ICONS = (("stand", "land"), ("house", "building"), ("connection", "pin"), ("result", "results"), ("room", "room"), ("total", "calc"), ("report", "pdf"), ("rule", "clipboard"),
               ("review", "eye"), ("application", "edit"), ("checklist", "check_circle"), ("pack", "folder"), ("who", "user"), ("drawing", "layers"), ("send", "mail"), ("building", "building"))


def _step_icon(name, k):
    n = name.lower()
    for key, ico in _STEP_ICONS:
        if key in n:
            return ico
    return ("land", "layers", "results", "folder")[k % 4]


class _StepLine(QWidget):
    """a thin line under the steps that fills as you go through them, in the open tool's colour"""
    def __init__(self, bar):
        super().__init__()
        self.bar, self.v = bar, 0.0
        self.setFixedHeight(4)
        self._an = QVariantAnimation(self)
        self._an.setDuration(320)
        self._an.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._an.valueChanged.connect(lambda v: (setattr(self, "v", float(v)), self.update()))

    def to(self, frac):
        self._an.stop()
        self._an.setStartValue(self.v)
        self._an.setEndValue(float(frac))
        self._an.start()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.rect()
        track = QColor(128, 128, 128, 45)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(r, 2, 2)
        c = QColor(ACCENT_BASE[0] or "#d8132b")
        p.setBrush(c)
        p.drawRoundedRect(0, 0, int(r.width() * self.v), r.height(), 2, 2)
        p.end()


class StepBar(QObject):
    """The same guided look in every tool: numbered step buttons, a one-line hint for the step, and Back / Next buttons.
    `top` goes above the content, `bottom` below it. Connect `changed(int)` to show the step."""
    changed = _Signal(int)

    def __init__(self, names, hints=None, parent=None):
        super().__init__(parent)
        from flow_layout import FlowLayout
        self.names, self.hints, self.i = list(names), list(hints or []), 0
        self.top = QWidget()
        tv = QVBoxLayout(self.top)
        tv.setContentsMargins(0, 0, 0, 4)
        tv.setSpacing(4)
        row = QWidget()
        fl = FlowLayout(row, 6, 6)
        self.btns = []
        for k, t in enumerate(self.names):
            b = QPushButton("%d   %s" % (k + 1, t))
            b.setCheckable(True)
            b.setMinimumHeight(32)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            hue = STEP_HUES[k % len(STEP_HUES)]
            dk = QColor(hue).darker(150).name()
            b.setStyleSheet("QPushButton:checked{background:%s;color:#ffffff;font-weight:700;border:1px solid %s;}" % (dk, hue))
            try:                                                # each step has its own icon and its own muted colour
                mod = sys.modules.get("mot_xa_energy") or sys.modules.get("__main__")
                ic_ = QIcon()
                ic_.addPixmap(mod.icon_pixmap(_step_icon(t, k), hue, 18), QIcon.Mode.Normal, QIcon.State.Off)
                ic_.addPixmap(mod.icon_pixmap(_step_icon(t, k), "#ffffff", 18), QIcon.Mode.Normal, QIcon.State.On)      # white on the chosen step
                b.setIcon(ic_)
                b.setIconSize(QSize(18, 18))
            except Exception:
                pass
            b.clicked.connect(lambda _=False, k=k: self.go(k))
            fl.addWidget(b)
            self.btns.append(b)
        tv.addWidget(row)
        self.prog = _StepLine(self)
        tv.addWidget(self.prog)
        self.hint = QLabel("")
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("color: gray;")
        tv.addWidget(self.hint)
        self.bottom = QWidget()
        bl = QHBoxLayout(self.bottom)
        bl.setContentsMargins(0, 4, 0, 0)
        self.back = QPushButton("‹  Back")
        self.back.setMinimumHeight(34)
        self.back.clicked.connect(lambda: self.go(self.i - 1))
        self.next = QPushButton("Next  ›")
        self.next.setMinimumHeight(34)
        self.next.setStyleSheet("font-weight:700; padding: 0 24px;")
        self.next.clicked.connect(lambda: self.go(self.i + 1))
        bl.addWidget(self.back)
        bl.addStretch(1)
        bl.addWidget(self.next)
        self.go(0, emit=True)

    def go(self, i, emit=True):
        i = max(0, min(int(i), len(self.names) - 1))
        self.i = i
        for k, b in enumerate(self.btns):
            b.setChecked(k == i)
        self.back.setVisible(i > 0)
        self.next.setVisible(i < len(self.names) - 1)
        if i < len(self.names) - 1:
            self.next.setText("Next: %s  ›" % self.names[i + 1].lower())
        self.hint.setText(self.hints[i] if i < len(self.hints) else "")
        self.hint.setVisible(bool(self.hint.text()))
        self.prog.to((i + 1.0) / max(1, len(self.names)))
        if ACCENT_BASE[0]:                                             # the chosen step wears the open tool's colour
            c_ = QColor(ACCENT_BASE[0])
            for k_, b_ in enumerate(self.btns):
                b_.setStyleSheet("QPushButton:checked{background:%s;color:#ffffff;font-weight:700;border:1px solid %s;}" % (c_.darker(150).name(), c_.name()))
        if emit:
            self.changed.emit(i)


class BoxSteps(StepBar):
    """A long page made of framed boxes, shown one box at a time. `boxes` are the group boxes in order."""

    def __init__(self, boxes, names, hints=None, parent=None):
        self.boxes = list(boxes)
        super().__init__(names, hints, parent)
        self.changed.connect(self._show)
        self._show(0)

    def _show(self, i):
        for k, b in enumerate(self.boxes):
            b.setVisible(k == i)
        from PySide6.QtWidgets import QScrollArea
        p = self.boxes[0].parentWidget() if self.boxes else None
        while p is not None and not isinstance(p, QScrollArea):
            p = p.parentWidget()
        if p is not None:
            p.verticalScrollBar().setValue(0)

    def reveal(self, w):
        """Show the step that holds widget w (used by the ribbon's Sections menu). True when it was one of ours."""
        while w is not None:
            if w in self.boxes:
                self.go(self.boxes.index(w))
                return True
            w = w.parentWidget()
        return False


def icon_group(title):
    """A group box with a small icon in its title when the main module provides IconGroupBox (else a plain one)."""
    import sys
    from PySide6.QtWidgets import QGroupBox
    for n in ("__main__", "mot_xa_energy"):
        cls = getattr(sys.modules.get(n), "IconGroupBox", None)
        if cls is not None:
            return cls(title)
    return QGroupBox(title)


class WelcomeTour(QDialog):
    """A short first-run tour: what the four squares are, how the step bars work, and the keyboard shortcuts."""
    PAGES = [
        ("Welcome", "Start from the home screen and click the tool you need: Drawing register, Detail tool, Costing, SDP Creator, "
                    "the SANS tools (Light & ventilation, Energy XA, Coverage & FAR) and more. The left bar then shows only that tool, "
                    "and Home takes you back. Stuck? Click the chat bubble at the bottom right and just ask, for example 'take me to costing'. "
                    "Right-click any button to see what it does."),
        ("Work one step at a time", "Each tool has numbered step buttons along the top, with a short hint under them. Do step 1, "
                                    "press Next, and carry on. You can click any step to jump to it. Technical settings are tucked behind 'More settings', and the program already uses sensible values for them."),
        ("Everything is saved for you", "The drawing register and the costing save themselves as you work. The line at the bottom "
                                        "shows what is open and whether it is saved. 'Switch tool' in the left bar moves between tools."),
        ("Keyboard shortcuts", "Alt+Right / Alt+Left: next / previous step.\nF5: run the check.\nCtrl+S: save.   Ctrl+K: search commands.\n"
                               "Ctrl+H: back to the home screen.   F1: release notes.\nYou can reopen this tour from File > Quick tour."),
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Quick tour")
        self.setMinimumSize(520, 300)
        v = QVBoxLayout(self)
        self.title = QLabel("")
        self.title.setStyleSheet("font-size:20px; font-weight:700;")
        self.body = QLabel("")
        self.body.setWordWrap(True)
        self.body.setStyleSheet("font-size:14px;")
        self.count = QLabel("")
        self.count.setStyleSheet("color:gray;")
        v.addWidget(self.title)
        v.addWidget(self.body, 1)
        v.addWidget(self.count)
        h = QHBoxLayout()
        self.skip = QPushButton("Skip")
        self.back = QPushButton("‹  Back")
        self.next = QPushButton("Next  ›")
        self.next.setDefault(True)
        h.addWidget(self.skip)
        h.addStretch(1)
        h.addWidget(self.back)
        h.addWidget(self.next)
        v.addLayout(h)
        self.i = 0
        self.skip.clicked.connect(self.accept)
        self.back.clicked.connect(lambda: self._go(self.i - 1))
        self.next.clicked.connect(lambda: self.accept() if self.i >= len(self.PAGES) - 1 else self._go(self.i + 1))
        self._go(0)

    def _go(self, i):
        self.i = max(0, min(i, len(self.PAGES) - 1))
        t, b = self.PAGES[self.i]
        self.title.setText(t)
        self.body.setText(b)
        self.count.setText("%d of %d" % (self.i + 1, len(self.PAGES)))
        self.back.setVisible(self.i > 0)
        self.next.setText("Done" if self.i == len(self.PAGES) - 1 else "Next  ›")
        self.skip.setVisible(self.i < len(self.PAGES) - 1)


# ---------------------------------------------------------------- icon motion
ACCENT = ["#ff4056"]
ACCENT_BASE = [None]             # the open tool's own colour (None on the start screen and in the SANS tools)            # the colour of the tool that is open: icons take it on when pointed at


class AnimIcon(QLabel):
    """A big icon that comes alive: on hover it lifts, grows, wobbles once and glows; on a press it squeezes and pops back with a ring."""

    def __init__(self, pixmap, accent="#ff4056", box=104, parent=None):
        super().__init__(parent)
        self._pm = pixmap
        self._accent = QColor(accent)
        self._h = 0.0                                            # hover 0..1
        self._p = 0.0                                            # press 0..1
        self._w = 1.0                                            # wobble 0..1 (1 = at rest)
        self._r = 1.0                                            # ring 0..1 (1 = gone)
        self.setFixedSize(box, box)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._anims = {}

    def enable_spin(self, offset=0.0, period=5.5):
        """turn the icon on a vertical axis as a thin solid: the face, a dark edge made of stacked copies, and the back face.
        Drawn live from the clock (not from ready-made pictures), so the turn is as smooth as the screen allows."""
        self._spin_on = True
        self._spin_off = float(offset)
        self._spin_period = float(period)
        self._spin_t = 0.0
        pm = self._pm
        try:
            from PySide6.QtGui import QGuiApplication
            sdpr = max(1.0, float(QGuiApplication.primaryScreen().devicePixelRatio()))
        except Exception:
            sdpr = 2.0
        lw = pm.width() / max(1.0, pm.devicePixelRatio())
        want = int(round(lw * sdpr * 1.5))                          # one clean downsize to just above the screen's own pixels: turning then never skips pixels, so no stepping
        if pm.width() != want:
            pm = pm.scaled(want, want, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            pm.setDevicePixelRatio(want / lw)
            self._pm = pm
        dpr = max(1.0, pm.devicePixelRatio())
        self._dpr = dpr
        self._sdpr = sdpr
        side = QPixmap(pm.width(), pm.height())                            # the edge has the same sharpness as the face, so nothing looks stepped
        side.setDevicePixelRatio(dpr)
        side.fill(Qt.GlobalColor.transparent)
        q = QPainter(side)
        q.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        q.drawPixmap(0, 0, pm)
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        q.fillRect(side.rect(), QColor(self._accent).lighter(135))
        q.end()
        self._side = side
        self._side_rect = QRectF(side.rect())
        pw, ph = pm.width(), pm.height()                      # one picture holding the face and the dark edge side by side: all layers go out in one call
        atl = QPixmap(pw * 2, ph)
        atl.fill(Qt.GlobalColor.transparent)
        q2 = QPainter(atl)
        q2.drawPixmap(0, 0, pm)
        q2.drawPixmap(QRectF(pw, 0, pw, ph), side, QRectF(side.rect()))
        q2.end()
        self._atlas = atl
        self._aw, self._ah = pw, ph
        _SPINNERS.append(self)
        _spin_clock()

    def _run(self, name, a, b, ms, curve):
        old = self._anims.get(name)
        if old is not None:
            old.stop()
        an = QVariantAnimation(self)
        an.setStartValue(float(a))
        an.setEndValue(float(b))
        an.setDuration(ms)
        an.setEasingCurve(curve)
        an.valueChanged.connect(lambda v, n=name: self._set(n, float(v)))
        self._anims[name] = an
        an.start()

    def _set(self, name, v):
        setattr(self, "_" + name, v)
        self.update()

    def hover(self, on):
        self._run("h", self._h, 1.0 if on else 0.0, 240 if on else 200, QEasingCurve.Type.OutCubic)

    def press(self, down):
        if down:
            self._run("p", self._p, 1.0, 90, QEasingCurve.Type.OutCubic)
            self._run("r", 0.0, 1.0, 520, QEasingCurve.Type.OutCubic)
        else:
            self._run("p", self._p, 0.0, 220, QEasingCurve.Type.OutCubic)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        c = QPointF(self.width() / 2.0, self.height() / 2.0)
        h, pr = max(0.0, self._h), self._p
        if h > 0.01:                                             # a soft glow behind
            g = QRadialGradient(c, self.width() * 0.5)
            col = QColor(self._accent)
            col.setAlpha(int(90 * min(h, 1.0)))
            g.setColorAt(0.0, col)
            col.setAlpha(0)
            g.setColorAt(1.0, col)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawEllipse(c, self.width() * 0.5 * (0.7 + 0.3 * h), self.height() * 0.5 * (0.7 + 0.3 * h))
        if self._r < 0.999:                                      # a ring that spreads out from a press
            ring = QColor(self._accent)
            ring.setAlpha(int(200 * (1.0 - self._r)))
            p.setPen(QPen(ring, 2.5 * (1.0 - self._r) + 0.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            rad = self.width() * (0.28 + 0.24 * self._r)
            p.drawEllipse(c, rad, rad)
        wob = math.sin(self._w * math.pi * 3.0) * (1.0 - self._w) * 14.0 if self._w < 1.0 else 0.0
        scale = 1.0 + 0.2 * h - 0.14 * pr
        p.translate(c.x(), c.y() - 5.0 * h + 2.0 * pr)
        p.rotate(wob)
        p.scale(scale, scale)
        w, hh = self._pm.width() / max(1.0, self._pm.devicePixelRatio()), self._pm.height() / max(1.0, self._pm.devicePixelRatio())
        if self.__dict__.get("_spin_on"):
            ang = 0.68 * math.sin(self._spin_t / self._spin_period * 2.0 * math.pi + self._spin_off)       # rocks about 40 degrees each way: smooth, always readable
            ca, sa = math.cos(ang), math.sin(ang)
            if abs(ca) < 0.08:
                ca = 0.08 if ca >= 0 else -0.08                  # edge-on it still shows the thickness
            D = 5.0
            N = max(5, min(14, int(D * abs(sa) * self.__dict__.get("_sdpr", 2.0) * 2.0) + 3))      # enough layers that the edge is solid, not stair-stepped
            dst, src = QRectF(-w / 2.0, -hh / 2.0, w, hh), QRectF(self._pm.rect())
            gl = QRadialGradient(QPointF(0.0, 0.0), w * 0.62)                          # the edge glows: a soft halo in the tool's colour, brighter as the icon tilts
            gc = QColor(self._accent)
            gc.setAlpha(int(34 + 70 * abs(sa)))
            gl.setColorAt(0.0, gc)
            gc.setAlpha(0)
            gl.setColorAt(1.0, gc)
            p.save()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(gl)
            p.drawEllipse(QPointF(0.0, 0.0), w * 0.62, w * 0.62)
            p.restore()
            base = p.transform()
            sh = QRadialGradient(QPointF(0.0, hh / 2.0 + 9.0), w * 0.42)                  # a soft floor shadow that narrows as the icon turns
            sc_ = QColor(0, 0, 0, 70)
            sh.setColorAt(0.0, sc_)
            sc_.setAlpha(0)
            sh.setColorAt(1.0, sc_)
            p.save()
            p.translate(0.0, hh / 2.0 + 9.0)
            p.scale(0.55 + 0.45 * abs(ca), 0.16)
            p.translate(0.0, -(hh / 2.0 + 9.0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(sh)
            p.drawEllipse(QPointF(0.0, hh / 2.0 + 9.0), w * 0.42, w * 0.42)
            p.restore()
            base = p.transform()
            shy = 0.09 * sa                                                              # a touch of perspective: the near side is lower
            for k in sorted(range(N), key=lambda k: ((k / (N - 1.0)) - 0.5) * D * ca):      # far layers first
                z = ((k / (N - 1.0)) - 0.5) * D
                p.setTransform(QTransform(ca, shy, 0.0, 1.0, z * sa, 0.0) * base)
                if k == 0 or k == N - 1:
                    p.drawPixmap(dst, self._pm, src)
                else:
                    p.drawPixmap(dst, self._side, QRectF(self._side.rect()))
            p.setTransform(base)
        else:
            p.drawPixmap(QRectF(-w / 2.0, -hh / 2.0, w, hh), self._pm, QRectF(self._pm.rect()))
        p.end()


_SPINNERS = []
_SPIN_CK = {}


def _spin_clock():
    """one clock for every turning icon: ticks about 60 times a second, only while the program is the active window and the icon is on screen"""
    if _SPIN_CK.get("t") is not None:
        return
    from PySide6.QtCore import QElapsedTimer
    el = QElapsedTimer()
    el.start()
    tm = QTimer(QApplication.instance())
    tm.setTimerType(Qt.TimerType.PreciseTimer)
    tm.setInterval(33)

    def tick():
        t = el.elapsed() / 1000.0
        for w in list(_SPINNERS):
            try:
                if w.isVisible() and not w.visibleRegion().isEmpty():
                    w._spin_t = t
                    a_ = 0.68 * math.sin(t / w._spin_period * 2.0 * math.pi + w._spin_off)
                    if abs(a_ - w.__dict__.get("_spin_last", 9.0)) > 0.003:        # nothing to redraw while it hardly moves (the ends of the sway)
                        w._spin_last = a_
                        w.update()
            except RuntimeError:
                _SPINNERS.remove(w)
    tm.timeout.connect(tick)
    tm.start()
    _SPIN_CK["t"] = tm


_TIP = {}


def _tip_hide():
    w = _TIP.get("w")
    if w is not None:
        w.hide()


def _tip_split(b):
    t = b.toolTip().strip()
    if "<" in t and ">" in t:
        return None                                                     # rich tool tips keep their own look
    txt = (b.text() or "").replace("&&", "&").replace("&", "").strip()
    if "\n" in t:
        head, body = t.split("\n", 1)
    elif txt and txt.lower() not in t.lower()[:len(txt) + 2]:
        head, body = txt, t
    else:
        i = min([k for k in (t.find(". "), t.find(" - ")) if k > 0] or [len(t)])
        head, body = t[:i], t[i + 2:] if i < len(t) else ""
    return head.strip().rstrip("."), body.strip()


def _tip_show(b, ev):
    """a small card instead of the grey tool tip: the icon, the name in bold and what it does"""
    try:
        parts = _tip_split(b)
        if parts is None:
            return False
        head, body = parts
        w = _TIP.get("w")
        if w is None:
            w = QFrame(None, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
            w.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            lay = QHBoxLayout(w)
            lay.setContentsMargins(12, 9, 14, 10)
            lay.setSpacing(10)
            w._ic = QLabel()
            w._tx = QLabel()
            w._tx.setWordWrap(True)
            w._tx.setMaximumWidth(300)
            lay.addWidget(w._ic, 0, Qt.AlignmentFlag.AlignTop)
            lay.addWidget(w._tx, 1)
            w._an = QVariantAnimation(w)
            w._an.setDuration(140)
            w._an.setStartValue(0.0)
            w._an.setEndValue(1.0)
            w._an.valueChanged.connect(lambda v, w=w: w.setWindowOpacity(float(v)))
            w._tm = QTimer(w)
            w._tm.setSingleShot(True)
            w._tm.timeout.connect(w.hide)
            _TIP["w"] = w
        pal = QApplication.palette()
        dark = pal.color(QPalette.ColorRole.Window).lightness() < 128
        bg, fg, sub, bd = ("#1f2125", "#eceef0", "#9aa0a8", "#3a3f46") if dark else ("#ffffff", "#1c1f24", "#5b626b", "#d4d8de")
        w.setStyleSheet("QFrame{background:%s;border:1px solid %s;border-left:3px solid %s;border-radius:9px;} QLabel{border:none;background:transparent;}" % (bg, bd, ACCENT[0]))
        ic = b.property("_ia_icon") or b.icon()
        if ic is not None and not ic.isNull():
            w._ic.setPixmap(ic.pixmap(QSize(24, 24)))
            w._ic.show()
        else:
            w._ic.hide()
        esc = lambda x: x.replace("&", "&amp;").replace("<", "&lt;")
        w._tx.setText("<div style='color:%s'><b>%s</b></div>%s" % (fg, esc(head), ("<div style='color:%s'>%s</div>" % (sub, esc(body))) if body else ""))
        w.adjustSize()
        g = b.mapToGlobal(QPoint(0, b.height() + 6))
        scr = QApplication.screenAt(g) or QApplication.primaryScreen()
        r = scr.availableGeometry()
        x = min(max(r.left() + 4, g.x()), r.right() - w.width() - 4)
        y = g.y() if g.y() + w.height() < r.bottom() else b.mapToGlobal(QPoint(0, 0)).y() - w.height() - 6
        w.move(x, y)
        if not w.isVisible():
            w.setWindowOpacity(0.0)
            w.show()
            w._an.start()
        w._tm.start(7000)
        return True
    except Exception:
        return False


class IconMotion(QObject):
    """Installed once on the application: the big tile icons (AnimIcon) and the small icons on buttons all move when you point at them or press them."""

    def __init__(self, parent=None):
        super().__init__(parent)

    @staticmethod
    def _lock(b):
        if b.property("_ia_locked") is None:
            b.setProperty("_ia_locked", [b.minimumSize(), b.maximumSize()])
            b.setMinimumSize(b.size())
            b.setMaximumSize(b.size())

    @staticmethod
    def _unlock(b):
        old = b.property("_ia_locked")
        if old is not None:
            b.setMinimumSize(old[0])
            b.setMaximumSize(old[1])
            b.setProperty("_ia_locked", None)

    @staticmethod
    def _red(b, on):
        """the icon turns red while pointed at or pressed, and goes back to its own colour afterwards"""
        try:
            orig = b.property("_ia_icon")
            if on:
                if orig is None:
                    ic = b.icon()
                    sz = b.iconSize()
                    pm = ic.pixmap(QSize(sz.width() * 2, sz.height() * 2))
                    if pm.isNull():
                        return
                    q = QPainter(pm)
                    q.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
                    q.fillRect(pm.rect(), QColor(ACCENT[0]))
                    q.end()
                    b.setProperty("_ia_icon", ic)
                    b.setIcon(QIcon(pm))
            elif orig is not None:
                b.setIcon(orig)
                b.setProperty("_ia_icon", None)
        except Exception:
            pass

    def _to(self, b, target, ms=170):
        base = b.property("_ia_base")
        if base is None:
            base = b.iconSize()
            b.setProperty("_ia_base", base)
        cur = b.property("_ia_scale")
        cur = 1.0 if cur is None else float(cur)
        an = b.property("_ia_anim")
        if an is not None:
            an.stop()
        an = QVariantAnimation(b)
        an.setStartValue(cur)
        an.setEndValue(float(target))
        an.setDuration(ms)
        an.setEasingCurve(QEasingCurve.Type.OutCubic)

        def step(v, b=b, base=base):
            b.setProperty("_ia_scale", float(v))
            b.setIconSize(QSize(max(1, int(base.width() * float(v))), max(1, int(base.height() * float(v)))))

        def done(b=b, base=base, target=target):
            if abs(target - 1.0) < 1e-6:
                b.setIconSize(base)
                b.setProperty("_ia_base", None)
                b.setProperty("_ia_scale", None)
                self._unlock(b)
        an.valueChanged.connect(step)
        an.finished.connect(done)
        b.setProperty("_ia_anim", an)
        an.start()

    def eventFilter(self, obj, ev):
        try:
            t = ev.type()
            if t == QEvent.Type.ToolTip and isinstance(obj, QAbstractButton) and obj.toolTip():
                return _tip_show(obj, ev)
            if t in (QEvent.Type.Leave, QEvent.Type.MouseButtonPress, QEvent.Type.Hide, QEvent.Type.Wheel, QEvent.Type.KeyPress):
                _tip_hide()
            if t not in (QEvent.Type.Enter, QEvent.Type.Leave, QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
                return False
            big = getattr(obj, "_anim_icon", None)
            if big is not None:
                if t == QEvent.Type.Enter:
                    big.hover(True)
                elif t == QEvent.Type.Leave:
                    big.hover(False)
                    big.press(False)
                elif t == QEvent.Type.MouseButtonPress:
                    big.press(True)
                else:
                    big.press(False)
                return False
            if isinstance(obj, QAbstractButton) and obj.isEnabled() and not obj.icon().isNull() and obj.isVisible():
                if t == QEvent.Type.Enter:
                    self._lock(obj)
                    self._red(obj, True)
                    self._to(obj, 1.15)
                elif t == QEvent.Type.Leave:
                    self._red(obj, False)
                    self._to(obj, 1.0, 220)
                elif t == QEvent.Type.MouseButtonPress:
                    self._to(obj, 0.86, 90)
                else:
                    self._to(obj, 1.15, 200)
        except Exception:
            pass
        return False


def install_icon_motion():
    """once per program"""
    app = QApplication.instance()
    if app is None or getattr(app, "_icon_motion", None) is not None:
        return
    app._icon_motion = IconMotion(app)
    app.installEventFilter(app._icon_motion)


class _Wipe(QWidget):
    """A title card: the background is drawn once at the screen's own resolution and only moved; the icon, name and line are drawn live
    as vector text, so they are crisp on any screen, and come in one after another."""
    def __init__(self, parent, bg, col, title, sub, pm):
        super().__init__(parent)
        self.bg, self.col, self.title, self.sub, self.pm = bg, QColor(col), title, sub, pm
        self.y = 1.0                      # 1 = below the window, 0 = covering it
        self.a = 1.0                      # opacity of everything while it leaves
        self.t = 0.0                      # 0..1: the icon, name and line coming in
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    @staticmethod
    def _ease(x):
        x = max(0.0, min(1.0, x))
        return 1.0 - (1.0 - x) ** 3

    def paintEvent(self, _e):
        from PySide6.QtGui import QFont, QFontMetrics
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        w, h = self.width(), self.height()
        oy = int(self.y * h)
        p.setOpacity(self.a)
        p.drawPixmap(0, oy, self.bg)
        cx, cy = w // 2, h // 2 + oy
        e_i, e_t, e_s = self._ease((self.t - 0.05) / 0.55), self._ease((self.t - 0.25) / 0.55), self._ease((self.t - 0.45) / 0.55)
        if self.pm is not None:
            sz = 84
            q = max(0.0, min(1.0, (self.t - 0.05) / 0.6))
            back = 1.0 + 2.2 * (q - 1.0) ** 3 + 1.2 * (q - 1.0) ** 2            # ease-out-back: grows past its size and settles
            ix, iy = cx, cy - sz // 2 - 40
            p.save()
            ring = (self.t - 0.1) / 0.7                                         # a ring pulses out behind the icon and fades
            if 0.0 < ring < 1.0:
                r = 34 + 62 * self._ease(ring)
                p.setOpacity(self.a * 0.55 * (1.0 - ring))
                p.setPen(QPen(QColor(255, 255, 255), 2.0))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(ix, iy), r, r)
            p.setOpacity(self.a * e_i)
            p.translate(ix, iy + (1 - e_i) * 20)
            p.rotate(-14.0 * (1.0 - e_i))                                       # a small turn as it lands
            p.scale(max(0.01, 0.55 + 0.45 * back), max(0.01, 0.55 + 0.45 * back))
            p.drawPixmap(int(-sz / 2), int(-sz / 2), sz, sz, self.pm)
            p.restore()
        f = QFont()
        f.setPixelSize(max(30, min(64, w // 18)))
        f.setBold(True)
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2)
        fm = QFontMetrics(f)
        th = fm.height()
        p.setFont(f)
        p.setPen(QColor("#ffffff"))
        p.setOpacity(self.a * e_t)
        ty = cy - 14 + (1 - e_t) * 26
        p.drawText(0, int(ty), w, th, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, self.title)
        lw = 90 * e_t
        p.fillRect(int(cx - lw / 2), int(ty + th + 10), int(lw), 4, QColor("#d8132b"))
        if self.sub:
            f2 = QFont()
            f2.setPixelSize(16)
            p.setFont(f2)
            p.setPen(QColor(255, 255, 255, 215))
            p.setOpacity(self.a * e_s)
            p.drawText(w // 6, int(ty + th + 28 + (1 - e_s) * 18), w * 2 // 3, 44, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, self.sub)
        f3 = QFont()
        f3.setPixelSize(11)
        f3.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 3)
        p.setFont(f3)
        p.setPen(QColor(255, 255, 255, 130))
        p.setOpacity(self.a * e_s)
        p.drawText(0, h - 40 + oy, w, 20, Qt.AlignmentFlag.AlignHCenter, "MCP ARCHITECTURE & INTERIORS")
        p.end()


def _card_bg(w, h, col, dpr):
    from PySide6.QtGui import QLinearGradient, QPixmap, QPolygonF
    from PySide6.QtCore import QPointF
    bg = QPixmap(int(w * dpr), int(h * dpr))
    bg.setDevicePixelRatio(dpr)
    q = QPainter(bg)
    q.setRenderHint(QPainter.RenderHint.Antialiasing)
    c = QColor(col)
    g = QLinearGradient(0, h, w, 0)
    g.setColorAt(0.0, c.darker(260))
    g.setColorAt(0.55, c.darker(190))
    g.setColorAt(1.0, c.darker(130))
    q.fillRect(0, 0, w, h, g)
    q.setPen(Qt.PenStyle.NoPen)                       # two soft diagonal bands, like the MCP mark
    q.setBrush(QColor(255, 255, 255, 14))
    q.drawPolygon(QPolygonF([QPointF(w * 0.62, 0), QPointF(w * 0.78, 0), QPointF(w * 0.42, h), QPointF(w * 0.26, h)]))
    q.setBrush(QColor(255, 255, 255, 9))
    q.drawPolygon(QPolygonF([QPointF(w * 0.80, 0), QPointF(w * 0.90, 0), QPointF(w * 0.54, h), QPointF(w * 0.44, h)]))
    q.end()
    return bg


def wipe_open(win, src, col, on_covered, pm=None, ms=700, title="", sub=""):
    """Open a tool or a project with a title card: it slides up over the window while its icon, name and line come in one after another
    (700 ms), `on_covered` runs under it (the page changes, the project loads), it holds a moment and lifts away (380 ms)."""
    top = win.centralWidget() or win
    try:
        dpr = float(top.devicePixelRatioF())
    except Exception:
        dpr = 1.0
    ov = _Wipe(top, _card_bg(max(top.width(), 200), max(top.height(), 200), col, dpr), col, title, sub, pm)
    ov.setGeometry(top.rect())
    ov.show()
    ov.raise_()
    an = QVariantAnimation(ov)
    an.setDuration(ms)
    an.setStartValue(0.0)
    an.setEndValue(1.0)
    an.setEasingCurve(QEasingCurve.Type.Linear)

    def step(v):
        v = float(v)
        ov.y = (1.0 - min(1.0, v / 0.32)) ** 3          # the card arrives in the first third, then the words take their time
        ov.t = v
        ov.update()

    def covered():
        ov.y, ov.t = 0.0, 1.0
        ov.repaint()
        try:
            on_covered()
        finally:
            fa = QVariantAnimation(ov)
            fa.setDuration(380)
            fa.setStartValue(0.0)
            fa.setEndValue(1.0)
            fa.setEasingCurve(QEasingCurve.Type.InOutCubic)

            def out(v):
                ov.a = 1.0 - float(v)
                ov.y = -0.06 * float(v)            # it lifts a little as it fades
                ov.update()
            fa.valueChanged.connect(out)
            fa.finished.connect(ov.deleteLater)
            QTimer.singleShot(260, fa.start)        # hold a moment: the new page paints once under the card
            ov._fa = fa
    an.valueChanged.connect(step)
    an.finished.connect(covered)
    ov._an = an
    an.start()
    an.start()
    ov._an = an


def cascade(page, step_ms=95, rise=34, dur=480):
    """The boxes of a page come in one after another: each rises a little and fades in."""
    from PySide6.QtWidgets import QGroupBox
    from PySide6.QtCore import QPropertyAnimation, QPoint, QTimer
    boxes = []
    for g in page.findChildren(QGroupBox):
        p, top = g.parentWidget(), True
        while p is not None and p is not page:
            if isinstance(p, QGroupBox):
                top = False
                break
            p = p.parentWidget()
        if top and g.isVisible():
            boxes.append(g)
    boxes.sort(key=lambda g: (g.mapTo(page, g.rect().topLeft()).y(), g.mapTo(page, g.rect().topLeft()).x()))
    anims = []
    for k, g in enumerate(boxes[:8]):
        try:
            end = g.pos()
            eff = QGraphicsOpacityEffect(g)
            eff.setOpacity(0.0)
            g.setGraphicsEffect(eff)
            g.move(end + QPoint(0, rise))
            fa = QPropertyAnimation(eff, b"opacity", g)
            fa.setDuration(dur)
            fa.setStartValue(0.0)
            fa.setEndValue(1.0)
            fa.setEasingCurve(QEasingCurve.Type.OutCubic)
            pa = QPropertyAnimation(g, b"pos", g)
            pa.setDuration(dur + 120)
            pa.setStartValue(end + QPoint(0, rise))
            pa.setEndValue(end)
            pa.setEasingCurve(QEasingCurve.Type.OutCubic)

            def fin(g=g, eff=eff, lay=g.parentWidget().layout() if g.parentWidget() else None):
                if g.graphicsEffect() is eff:
                    g.setGraphicsEffect(None)
                if lay is not None:
                    lay.activate()
            fa.finished.connect(fin)
            QTimer.singleShot(k * step_ms, fa.start)
            QTimer.singleShot(k * step_ms, pa.start)
            anims += [fa, pa]
        except Exception:
            pass
    page._cascade = anims


class RingGauge(QWidget):
    """A small ring that fills to ok/total, with the count in the middle and a label under it. Painted by hand; the fill eases to its value."""
    def __init__(self, label="", parent=None):
        super().__init__(parent)
        self.label, self.ok, self.total, self.shown = label, 0, 0, 0.0
        self.col = QColor("#2e9e5b")
        self.setFixedHeight(118); self.setMinimumWidth(96)
        self._an = QVariantAnimation(self)
        self._an.setDuration(450)
        self._an.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._an.valueChanged.connect(self._tick)

    def _tick(self, v):
        self.shown = float(v)
        self.update()

    def set_value(self, ok, total):
        self.ok, self.total = int(ok), int(total)
        self.col = QColor("#8a93a3") if not total else QColor("#2e9e5b") if ok >= total else QColor("#e0a030") if ok else QColor("#d8132b")
        tgt = (ok / total) if total else 0.0
        self._an.stop()
        self._an.setStartValue(self.shown)
        self._an.setEndValue(tgt)
        self._an.start()
        self.setToolTip("%s: %d of %d comply" % (self.label, ok, total) if total else "%s: nothing to check yet" % self.label)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        d = min(self.width(), self.height() - 22) - 10
        r = QRectF((self.width() - d) / 2.0, 4, d, d)
        pen = QPen(QColor(138, 147, 163, 70), 7)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(r, 0, 360 * 16)
        if self.shown > 0.002:
            pen2 = QPen(self.col, 7)
            pen2.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen2)
            p.drawArc(r, 90 * 16, -int(360 * 16 * min(1.0, self.shown)))
        p.setPen(self.palette().windowText().color())
        f = p.font()
        f.setPixelSize(int(d * 0.30))
        f.setBold(True)
        p.setFont(f)
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, ("%d/%d" % (self.ok, self.total)) if self.total else "-")
        f.setPixelSize(12)
        f.setBold(False)
        p.setFont(f)
        p.drawText(QRectF(0, d + 8, self.width(), 18), Qt.AlignmentFlag.AlignCenter, self.label)
        p.end()


def fade_pages(tw):
    """a tab widget: the page you switch to fades in instead of snapping"""
    if tw is None or getattr(tw, "_mot_fade", False):
        return
    tw._mot_fade = True

    def go(i):
        try:
            w = tw.widget(i)
            if w is None or not tw.isVisible() or w.graphicsEffect() is not None:
                return
            eff = QGraphicsOpacityEffect(w)
            eff.setOpacity(0.0)
            w.setGraphicsEffect(eff)
            an = QVariantAnimation(eff)
            an.setStartValue(0.0)
            an.setEndValue(1.0)
            an.setDuration(120)
            an.setEasingCurve(QEasingCurve.Type.OutCubic)
            an.valueChanged.connect(lambda v, e=eff: e.setOpacity(float(v)))

            def fin(w=w, eff=eff):
                if w.graphicsEffect() is eff:
                    w.setGraphicsEffect(None)
            an.finished.connect(fin)
            eff._an = an
            an.start()
        except Exception:
            pass
    tw.currentChanged.connect(go)


def fade_all(root):
    """every tab widget under root fades its pages (the main tabs and the tabs inside the tools)"""
    for tw in [root] + root.findChildren(QTabWidget) if isinstance(root, QTabWidget) else root.findChildren(QTabWidget):
        fade_pages(tw)


class _Busy(QWidget):
    """a thin red bar across the top of the window and a small 'working' pill, shown while a long job runs"""

    def __init__(self, win):
        super().__init__(win)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._t = 0.0
        self._txt = ""
        self.tm = QTimer(self)
        self.tm.timeout.connect(self._tick)
        self.hide()

    def _tick(self):
        self._t = (self._t + 0.035) % 1.0
        self.update()

    def start(self, txt):
        w = self.parentWidget()
        self._txt = txt
        self.setGeometry(0, 0, w.width(), 60)
        self.raise_()
        self.show()
        self.tm.start(25)

    def stop(self):
        self.tm.stop()
        self.hide()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W = self.width()
        a = -0.3 + 1.6 * self._t
        x0, x1 = W * a, W * (a + 0.3)
        p.fillRect(QRectF(0, 0, W, 3), QColor(255, 64, 86, 40))
        p.fillRect(QRectF(max(0.0, x0), 0, min(W, x1) - max(0.0, x0), 3), QColor("#ff4056"))
        f = p.font()
        f.setPointSizeF(9.5)
        p.setFont(f)
        tw = p.fontMetrics().horizontalAdvance(self._txt)
        r = QRectF(W - tw - 62, 10, tw + 50, 28)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(31, 33, 37, 235))
        p.drawRoundedRect(r, 14, 14)
        c = QPointF(r.left() + 16, r.center().y())
        p.setBrush(Qt.BrushStyle.NoBrush)
        pen = QPen(QColor("#ff4056"), 2.4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(QRectF(c.x() - 7, c.y() - 7, 14, 14), int(-self._t * 360 * 16 * 3) % (360 * 16), 100 * 16)
        p.setPen(QColor("#eceef0"))
        p.drawText(QRectF(r.left() + 30, r.top(), tw + 18, r.height()), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self._txt)


class busy:
    """with busy("Making the PDF..."): ... the bar shows while the block runs. It moves whenever the program lets the window redraw."""
    _depth = 0

    def __init__(self, text="Working..."):
        self.text = text
        self.b = None

    def __enter__(self):
        try:
            win = QApplication.activeWindow() or next((w for w in QApplication.topLevelWidgets() if w.isVisible()), None)
            if win is not None and busy._depth == 0:
                bar = getattr(win, "_mot_busy", None)
                if bar is None:
                    bar = win._mot_busy = _Busy(win)
                bar.start(self.text)
                self.b = bar
                QApplication.setOverrideCursor(QCursor(Qt.CursorShape.BusyCursor))
                QApplication.processEvents()
            busy._depth += 1
        except Exception:
            pass
        return self

    def __exit__(self, *a):
        try:
            busy._depth = max(0, busy._depth - 1)
            if self.b is not None:
                self.b.stop()
                QApplication.restoreOverrideCursor()
        except Exception:
            pass
        return False


class EmptyCard(QFrame):
    """A friendly empty screen: a soft round picture, what is missing, and one big button for the next step."""

    def __init__(self, title, hint, button="", action=None, icon=None, parent=None):
        super().__init__(parent)
        self.setObjectName("emptyCard")
        self.setStyleSheet("QFrame#emptyCard{background:rgba(128,128,128,14);border:2px dashed rgba(128,128,128,90);border-radius:14px;} QFrame#emptyCard QLabel{border:none;background:transparent;}")
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(6)
        v.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        pic = QLabel()
        pic.setFixedSize(54, 54)
        pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pic.setStyleSheet("QLabel{background:rgba(255,64,86,34);border-radius:27px;color:#ff4056;font-size:26px;font-weight:700;}")
        if icon is not None:
            pic.setPixmap(icon)
        else:
            pic.setText("+")
        v.addWidget(pic, 0, Qt.AlignmentFlag.AlignHCenter)
        t = QLabel("<b style='font-size:15px'>%s</b>" % title)
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(t)
        h = QLabel(hint)
        h.setWordWrap(True)
        h.setAlignment(Qt.AlignmentFlag.AlignCenter)
        h.setMinimumWidth(320)
        h.setMinimumHeight(58)
        h.setStyleSheet("QLabel{color:rgba(128,128,128,230);}")
        self.setMinimumHeight(236)
        v.addWidget(h)
        self.btn = None
        if button and action:
            self.btn = QPushButton(button)
            self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn.setMinimumHeight(38)
            self.btn.setStyleSheet("QPushButton{background:#d8132b;color:white;border:none;border-radius:10px;padding:8px 26px;font-weight:700;} QPushButton:hover{background:#ff4056;}")
            self.btn.clicked.connect(lambda _=False: action())
            v.addWidget(self.btn, 0, Qt.AlignmentFlag.AlignHCenter)


class KeyHints(QObject):
    """Hold Ctrl for a moment and the keys show on the buttons that have one (the tools in the left bar: Ctrl+1 ... Ctrl+9)."""

    def __init__(self, app, rail_fn):
        super().__init__(app)
        self.rail_fn = rail_fn
        self.tags = []
        self.tm = QTimer(self)
        self.tm.setSingleShot(True)
        self.tm.timeout.connect(self.show_tags)
        app.installEventFilter(self)

    def show_tags(self):
        try:
            rail = self.rail_fn()
            if rail is None:
                return
            for idx, b in rail.nav.items():
                if idx < 9 and b.isVisible():
                    t = QLabel("Ctrl+%d" % (idx + 1), b)
                    t.setStyleSheet("QLabel{background:#d8132b;color:white;border-radius:7px;padding:1px 6px;font-size:10px;font-weight:700;}")
                    t.adjustSize()
                    t.move(b.width() - t.width() - 6, (b.height() - t.height()) // 2)
                    t.show()
                    self.tags.append(t)
        except Exception:
            pass

    def hide_tags(self):
        self.tm.stop()
        for t in self.tags:
            try:
                t.deleteLater()
            except RuntimeError:
                pass
        self.tags = []

    def eventFilter(self, o, e):
        try:
            if e.type() == QEvent.Type.KeyPress and e.key() == Qt.Key.Key_Control and not e.isAutoRepeat():
                self.tm.start(450)
            elif e.type() == QEvent.Type.KeyRelease and e.key() == Qt.Key.Key_Control and not e.isAutoRepeat():
                self.hide_tags()
            elif e.type() in (QEvent.Type.WindowDeactivate, QEvent.Type.ApplicationDeactivate):
                self.hide_tags()
        except Exception:
            pass
        return False


class _Splash(QWidget):
    """Start-up card. The logo is built from its own pieces: each one spins in from a different side and snaps into place with a small
    squash, then a light sweeps across the finished logo while a thin red line moves underneath."""

    def __init__(self, logo):
        super().__init__(None, Qt.WindowType.SplashScreen | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setFixedSize(440, 260)
        self.logo = None
        self.pieces = []                      # (pixmap, x, y) for every separate shape of the logo, left to right
        if logo is not None and not logo.isNull():
            self.logo = logo.scaledToHeight(104, Qt.TransformationMode.SmoothTransformation)
            img = self.logo.toImage().convertToFormat(QImage.Format.Format_ARGB32)
            w, h = img.width(), img.height()
            lab = [[0] * w for _ in range(h)]
            n = 0
            for y0 in range(h):
                for x0 in range(w):
                    if lab[y0][x0] or img.pixelColor(x0, y0).alpha() <= 40:
                        continue
                    n += 1
                    st = [(x0, y0)]
                    lab[y0][x0] = n
                    while st:
                        x, y = st.pop()
                        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                            if 0 <= nx < w and 0 <= ny < h and not lab[ny][nx] and img.pixelColor(nx, ny).alpha() > 40:
                                lab[ny][nx] = n
                                st.append((nx, ny))
            for k in range(1, n + 1):
                pts = [(x, y) for y in range(h) for x in range(w) if lab[y][x] == k]
                if len(pts) < 30:
                    continue
                x1, x2 = min(p[0] for p in pts), max(p[0] for p in pts)
                y1, y2 = min(p[1] for p in pts), max(p[1] for p in pts)
                pi = QImage(x2 - x1 + 1, y2 - y1 + 1, QImage.Format.Format_ARGB32)
                pi.fill(0)
                for x, y in pts:
                    pi.setPixelColor(x - x1, y - y1, img.pixelColor(x, y))
                self.pieces.append((QPixmap.fromImage(pi), x1, y1))
            self.pieces.sort(key=lambda p: p[1])
        self.t = QElapsedTimer()
        self.t.start()
        self.tm = QTimer(self)
        self.tm.timeout.connect(self.update)
        self.tm.start(16)

    @staticmethod
    def _back(t):
        c = 1.9
        return 1 + (c + 1) * (t - 1) ** 3 + c * (t - 1) ** 2

    def paintEvent(self, e):
        import math
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        W, H = self.width(), self.height()
        ms = self.t.elapsed()
        p.fillRect(0, 0, W, H, QColor("#16171a"))
        p.setPen(QPen(QColor("#2a2c31"), 1))
        p.drawRect(0, 0, W - 1, H - 1)
        cx, cy = W / 2, H / 2 - 18
        pulse = 0.5 + 0.5 * math.sin(ms / 380.0)
        g = QRadialGradient(cx, cy, 125)
        g.setColorAt(0, QColor(255, 64, 86, int(30 + 38 * pulse)))
        g.setColorAt(1, QColor(255, 64, 86, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawEllipse(QPointF(cx, cy), 125, 125)
        if self.logo is not None and self.pieces:
            lw, lh = self.logo.width(), self.logo.height()
            ox, oy = cx - lw / 2.0, cy - lh / 2.0
            dirs = ((-1, 0), (0, 1), (1, 0), (0, -1))
            for i, (pm, px, py) in enumerate(self.pieces):
                st = 120 + i * 230
                k = max(0.0, min(1.0, (ms - st) / 700.0))
                if k <= 0:
                    continue
                e_ = self._back(k)
                dx, dy = dirs[i % 4][0] * W * 0.7 * (1 - e_), dirs[i % 4][1] * H * 0.7 * (1 - e_)
                rot = (1 - (1 - (1 - k) ** 3)) * (1 if i % 2 else -1) * 2.2 * 57.2958
                land = max(0.0, min(1.0, (ms - st - 640) / 260.0))
                sq = 1 + 0.06 * math.sin(land * math.pi) * (1 - land)
                p.save()
                p.setOpacity(min(1.0, k * 3))
                p.translate(ox + px + pm.width() / 2.0 + dx, oy + py + pm.height() / 2.0 + dy)
                p.rotate(rot)
                p.scale(1 / sq, sq)
                p.drawPixmap(QPointF(-pm.width() / 2.0, -pm.height() / 2.0), pm)
                p.restore()
            if ms > 1900:                                                   # a light sweeps over the finished logo
                ph = ((ms - 1900) % 2200) / 2200.0
                x = ox - 30 + ph * (lw + 90)
                sweep = QImage(lw, lh, QImage.Format.Format_ARGB32_Premultiplied)
                sweep.fill(0)
                q = QPainter(sweep)
                q.drawPixmap(0, 0, self.logo)
                q.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
                lg = QLinearGradient(x - ox - 24, 0, x - ox + 24, lh * 0.35)
                lg.setColorAt(0, QColor(255, 255, 255, 0))
                lg.setColorAt(0.5, QColor(255, 255, 255, 200))
                lg.setColorAt(1, QColor(255, 255, 255, 0))
                q.fillRect(0, 0, lw, lh, lg)
                q.end()
                p.drawImage(QPointF(ox, oy), sweep)
        elif self.logo is None:
            p.setPen(QColor("#eceef0"))
            f = QFont(self.font())
            f.setPointSize(16)
            f.setBold(True)
            p.setFont(f)
            p.drawText(QRectF(0, cy - 20, W, 40), Qt.AlignmentFlag.AlignCenter, "MCP Architecture & Interiors")
        ly = H - 38
        p.setPen(QPen(QColor("#2a2c31"), 2))
        p.drawLine(70, ly, W - 70, ly)
        ph = (ms % 1300) / 1300.0
        seg = 90
        x0 = 70 + (W - 140 + seg) * ph - seg
        a0, a1 = max(70, x0), min(W - 70, x0 + seg)
        if a1 > a0:
            lg = QLinearGradient(x0, 0, x0 + seg, 0)
            lg.setColorAt(0, QColor(255, 64, 86, 0))
            lg.setColorAt(0.5, QColor(255, 64, 86, 255))
            lg.setColorAt(1, QColor(255, 64, 86, 0))
            p.setPen(QPen(QBrush(lg), 2))
            p.drawLine(QPointF(a0, ly), QPointF(a1, ly))
        p.end()


class HomeGrid(QObject):
    """The start-screen cards: drag one onto another to put it where you want it. The order is remembered."""
    MIME = "application/x-mcp-tile"

    def __init__(self, grid, items, S, save):
        super().__init__(grid)
        self.g, self.S, self.save, self.items = grid, S, save, list(items)
        self.default = [t for t, _b in self.items]
        pos = {t: i for i, t in enumerate(S.get("home_order") or [])}
        self.items.sort(key=lambda it: pos.get(it[0], 999))
        for t, b in self.items:
            b.setAcceptDrops(True)
            b.installEventFilter(self)
            b._press = None
            b.setToolTip(b.toolTip() + "\n(Drag this card to move it. Right-click to reset the layout.)")
        self.relayout()

    def relayout(self):
        for t, b in self.items:
            self.g.removeWidget(b)
        for i, (t, b) in enumerate(self.items):
            self.g.addWidget(b, i // 3, i % 3)

    def _title(self, b):
        return next((t for t, x in self.items if x is b), None)

    def eventFilter(self, o, e):
        from PySide6.QtCore import QMimeData
        from PySide6.QtGui import QDrag
        t = e.type()
        try:
            if t == QEvent.Type.MouseButtonPress and e.button() == Qt.MouseButton.LeftButton:
                o._press = e.position().toPoint()
            elif t == QEvent.Type.MouseMove and (e.buttons() & Qt.MouseButton.LeftButton) and getattr(o, "_press", None) is not None:
                if (e.position().toPoint() - o._press).manhattanLength() >= 14:
                    o._press = None
                    dr = QDrag(o)
                    md = QMimeData()
                    md.setData(self.MIME, (self._title(o) or "").encode("utf-8"))
                    dr.setMimeData(md)
                    pm = o.grab().scaledToWidth(max(60, o.width() // 2), Qt.TransformationMode.SmoothTransformation)
                    dr.setPixmap(pm)
                    dr.setHotSpot(QPoint(pm.width() // 2, pm.height() // 2))
                    dr.exec(Qt.DropAction.MoveAction)
                    o.setDown(False)
                    return True
            elif t == QEvent.Type.MouseButtonRelease:
                o._press = None
            elif t in (QEvent.Type.DragEnter, QEvent.Type.DragMove):
                if e.mimeData().hasFormat(self.MIME):
                    e.acceptProposedAction()
                    return True
            elif t == QEvent.Type.Drop and e.mimeData().hasFormat(self.MIME):
                moved = bytes(e.mimeData().data(self.MIME)).decode("utf-8")
                target = self._title(o)
                it = next((x for x in self.items if x[0] == moved), None)
                if it is not None and target and moved != target:
                    self.items.remove(it)
                    names = [x[0] for x in self.items]
                    self.items.insert(names.index(target), it)
                    self.relayout()
                    self.S["home_order"] = [x[0] for x in self.items]
                    try:
                        self.save()
                    except Exception:
                        pass
                e.acceptProposedAction()
                return True
            elif t == QEvent.Type.ContextMenu:
                m = QMenu(o)
                m.addAction("Reset the card layout").triggered.connect(self.reset)
                m.exec(e.globalPos())
                return True
        except Exception:
            pass
        return False

    def reset(self):
        self.S.pop("home_order", None)
        try:
            self.save()
        except Exception:
            pass
        self.items.sort(key=lambda it: self.default.index(it[0]) if it[0] in self.default else 99)
        self.relayout()


def splash_show(app, logo_pixmap=None):
    """appears at once (before anything slow runs) and keeps animating"""
    w = _Splash(logo_pixmap)
    scr = app.primaryScreen().availableGeometry()
    w.move(scr.center().x() - w.width() // 2, scr.center().y() - w.height() // 2)
    w.show()
    w.repaint()
    app.processEvents()
    return w


def splash_close(w):
    if w is None:
        return
    an = QVariantAnimation(w)
    an.setStartValue(1.0)
    an.setEndValue(0.0)
    an.setDuration(260)
    an.valueChanged.connect(lambda v: w.setWindowOpacity(float(v)))
    an.finished.connect(w.close)
    w._out = an
    an.start()


class ModelPopup(QWidget):
    """A card that floats beside a recent project when the mouse rests on its 3D picture: the same model, bigger, still turning."""

    def __init__(self):
        super().__init__(None, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.frames, self.title, self.key, self.i = [], "", None, 0
        self.W, self.H = 360, 230
        self.setFixedSize(self.W + 28, self.H + 58)
        self.t = QTimer(self)
        self.t.setInterval(66)
        self.t.timeout.connect(self._tick)

    def set(self, title, frames, key):
        self.title, self.frames, self.key = title, frames, key
        self.update()

    def _tick(self):
        self.i += 1
        self.update()

    def showEvent(self, e):
        self.t.start()
        super().showEvent(e)

    def hideEvent(self, e):
        self.t.stop()
        super().hideEvent(e)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor(255, 64, 86, 140), 1.2))
        p.setBrush(QColor(27, 29, 34, 246))
        p.drawRoundedRect(r, 14, 14)
        p.setPen(QColor(236, 238, 240))
        f = p.font()
        f.setBold(True)
        f.setPointSizeF(10.5)
        p.setFont(f)
        p.drawText(QRectF(16, 10, self.W, 26), Qt.AlignmentFlag.AlignVCenter, self.title)
        if self.frames:
            img = self.frames[self.i % len(self.frames)]
            dpr = img.devicePixelRatio() or 1.0
            lw, lh = img.width() / dpr, img.height() / dpr
            if abs(lw - self.W) > 2:                                  # the small pictures (until the big ones are ready) are stretched to fit
                p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawImage(QRectF(14, 40, self.W, self.H), img)
        p.end()


class CardModelHover(QObject):
    """Watches a recent-project card: when the mouse rests on its 3D picture, show it bigger."""

    def __init__(self, card, pic, show, hide):
        super().__init__(card)
        self.card, self.pic, self._show, self._hide = card, pic, show, hide
        self.t = QTimer(self)
        self.t.setSingleShot(True)
        self.t.setInterval(220)
        self.t.timeout.connect(lambda: self._show(self.card, self.pic))
        card.setMouseTracking(True)
        card.installEventFilter(self)

    def eventFilter(self, obj, ev):
        t = ev.type()
        try:
            if t == QEvent.Type.MouseMove:
                inside = self.pic.geometry().contains(ev.position().toPoint())
                if inside and not self.t.isActive() and not self.__dict__.get("_on"):
                    self.t.start()
                elif not inside:
                    self.t.stop()
                    if self.__dict__.get("_on"):
                        self._on = False
                        self._hide()
            elif t in (QEvent.Type.Leave, QEvent.Type.MouseButtonPress, QEvent.Type.Hide):
                self.t.stop()
                if self.__dict__.get("_on"):
                    self._on = False
                    self._hide()
            elif t == QEvent.Type.Timer:
                pass
        except RuntimeError:
            pass
        return False

    def mark_on(self):
        self._on = True


class SpinPic(QWidget):
    """The turning picture on a card: paints the ready-made frame straight to the screen (no pixmap made per frame)."""

    def __init__(self, img, w=120, h=70):
        super().__init__()
        self.img = img
        self.setFixedSize(w, h)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def show_img(self, img):
        self.img = img
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.drawImage(self.rect(), self.img)
        p.end()


# ==================================================================== Mail tab: a live view of the Gmail account
# Nothing is downloaded or kept: every list and message is fetched from Gmail when it is opened and drawn on screen.
import app_shell as _ZSH
import base64 as _b64
import datetime as _dt
import html as _html
import json as _json
import threading as _th
import time as _time
from email.message import EmailMessage as _EmailMessage
def _formataddr(a):
    nm, ad = a
    return '"%s" <%s>' % (nm.replace('"', ''), ad) if nm else ad


from email.utils import getaddresses as _getaddr, parseaddr as _parseaddr

from PySide6.QtCore import QRect, QSize as _QSize, Signal as _Signal
from PySide6.QtGui import QIcon as _QIcon, QTextDocument, QAction as _QAction
from PySide6.QtGui import QFont as _QFont, QFontMetrics as _QFM
from PySide6.QtWidgets import (QAbstractItemView as _AIV, QCheckBox as _QCheck, QFileDialog as _QFD, QHBoxLayout as _HB, QLineEdit as _QLE, QListWidget as _QLW,
                               QListWidgetItem as _QLWI, QMessageBox as _QMB, QPushButton as _QPB, QSplitter as _QSplit, QStackedWidget as _QStack, QStyledItemDelegate as _QSID,
                               QTabBar as _QTabBar, QTextBrowser as _QTB, QTextEdit as _QTE, QVBoxLayout as _VB, QWidget as _QW, QLabel as _QL, QDialog as _QD, QFrame as _QF,
                               QScrollArea as _QSA, QSizePolicy as _QSP, QMenu as _QMenu, QComboBox as _QCombo, QInputDialog as _QID)

MAIL_REPAIR_DAYS = 14        # only conversations this recent are ever put back in the Inbox by the repair
MAIL_UNFILE_DAYS = 90        # about 3 months stay in the Inbox; older conversations that carry your labels live in their label


def _is_user_label(lid):
    """A label you made yourself (Gmail gives those ids like Label_12), not Inbox, Sent, Unread, a category tab..."""
    return bool(lid) and lid not in ("INBOX", "SENT", "DRAFT", "SPAM", "TRASH", "UNREAD", "STARRED", "IMPORTANT", "CHAT") and not str(lid).startswith("CATEGORY_")


MAIL_PAGE = 20                                           # conversations per page
MAIL_SYSTEM = [("INBOX", "Inbox"), ("STARRED", "Starred"), ("SENT", "Sent"), ("DRAFT", "Drafts"), ("SPAM", "Spam"), ("TRASH", "Trash"), ("ALL", "All Mail")]
MAIL_AUTO_READ = ("CATEGORY_PROMOTIONS", "CATEGORY_SOCIAL", "CATEGORY_UPDATES", "CATEGORY_FORUMS")
MAIL_CATEGORIES = [("CATEGORY_PERSONAL", "Primary"), ("CATEGORY_PROMOTIONS", "Promotions"), ("CATEGORY_SOCIAL", "Social"), ("CATEGORY_UPDATES", "Updates")]
ROLE_THREAD, ROLE_SENDER, ROLE_SUBJECT, ROLE_SNIP, ROLE_DATE, ROLE_UNREAD, ROLE_STAR, ROLE_CHECK, ROLE_CLIP = [Qt.ItemDataRole.UserRole + i for i in range(1, 10)]
ROLE_LABI = Qt.ItemDataRole.UserRole + 12          # the ids of those labels
ROLE_LABN = Qt.ItemDataRole.UserRole + 11          # the names of those labels, in the same order
ROLE_ATTS = Qt.ItemDataRole.UserRole + 41          # the names of the files attached to a conversation (little chips under the subject, like Gmail)
ROLE_LABS = Qt.ItemDataRole.UserRole + 10          # the colours of the user labels on a conversation
# Gmail only accepts colours from its own palette
MAIL_PALETTE = [("Red", "#fb4c2f"), ("Orange", "#ffad47"), ("Yellow", "#fad165"), ("Green", "#16a766"), ("Mint", "#43d692"), ("Blue", "#4a86e8"),
                ("Purple", "#a479e2"), ("Pink", "#f691b3"), ("Grey", "#999999")]
MAIL_NOCOL = "#8a93a3"
MAIL_GRID = [["#f6c5be", "#efa093", "#e66550", "#fb4c2f", "#cc3a21", "#ac2b16"],        # Gmail's own label palette: light to dark in each colour
             ["#ffe6c7", "#ffd6a2", "#ffbc6b", "#ffad47", "#eaa041", "#cf8933"],
             ["#fef1d1", "#fce8b3", "#fcda83", "#fad165", "#f2c960", "#d5ae49"],
             ["#b9e4d0", "#89d3b2", "#44b984", "#16a766", "#149e60", "#0b804b"],
             ["#c6f3de", "#a0eac9", "#68dfa9", "#43d692", "#3dc789", "#2a9c68"],
             ["#c9daf8", "#a4c2f4", "#6d9eeb", "#4a86e8", "#3c78d8", "#285bac"],
             ["#e4d7f5", "#d0bcf1", "#b694e8", "#a479e2", "#8e63ce", "#653e9b"],
             ["#fcdee8", "#fbc8d9", "#f7a7c0", "#f691b3", "#e07798", "#b65775"],
             ["#efefef", "#cccccc", "#999999", "#666666", "#434343", "#000000"]]


_PLAIN_BG = re.compile(r"(?is)bgcolor\s*=|\sbackground\s*=|background(?:-color|-image)?\s*:\s*(?!(?:#fff\b|#ffffff\b|white\b|transparent\b|none\b|inherit\b|rgb\(\s*255\s*,\s*255\s*,\s*255\s*\)))")
_CLR = re.compile(r"(?i)((?<![-\w])color\s*[:=]\s*[\"']?)(#[0-9a-f]{6}|#[0-9a-f]{3}|rgb\([^)]*\)|black|navy|blue|maroon|purple|green|gray|grey)")


def mail_plain(html):
    """True for a simple email (no pictures, no colours of its own): it can wear the program's dark look without spoiling anything."""
    if not html:
        return True
    if re.search(r"(?i)<img\b", html) or _PLAIN_BG.search(html):
        return False
    return True


def mail_lighten(html):
    """Dark text colours in a plain email become light and the blue links lighter, so it reads on the dark page."""
    def fix(m):
        c = QColor(m.group(2))
        if not c.isValid():
            m2 = re.match(r"rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", m.group(2))
            c = QColor(int(m2.group(1)), int(m2.group(2)), int(m2.group(3))) if m2 else QColor("#000000")
        lum = 0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()
        if c.blue() > c.red() + 40 and c.blue() > c.green() and lum < 190:
            return m.group(1) + "#7cb7f0"
        if lum < 120:
            return m.group(1) + "#eceef0"
        return m.group(0)
    return _CLR.sub(fix, html)


def mail_text_on(hx):
    c = QColor(hx)
    return "#000000" if (0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()) > 150 else "#ffffff"


def mail_pick_color(parent, current=""):
    """A grid of Gmail's label colours (54 of them); returns the chosen colour, "" for none, or None when cancelled."""
    from PySide6.QtWidgets import QDialog, QGridLayout, QPushButton, QVBoxLayout, QLabel
    d = QDialog(parent)
    d.setWindowTitle("Label colour")
    v = QVBoxLayout(d)
    v.addWidget(QLabel("Choose a colour for the label"))
    g = QGridLayout()
    g.setSpacing(6)
    out = {"v": None}

    def pick(hx):
        out["v"] = hx
        d.accept()
    for r, row in enumerate(MAIL_GRID):
        for c, hx in enumerate(row):
            b = QPushButton()
            b.setFixedSize(34, 26)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            ring = "3px solid #ffffff" if hx.lower() == (current or "").lower() else "1px solid rgba(0,0,0,70)"
            b.setStyleSheet("QPushButton{background:%s;border:%s;border-radius:6px;} QPushButton:hover{border:2px solid #4aa3df;}" % (hx, ring))
            b.clicked.connect(lambda _=False, hx=hx: pick(hx))
            g.addWidget(b, r, c)
    v.addLayout(g)
    none = QPushButton("No colour")
    none.clicked.connect(lambda: pick(""))
    v.addWidget(none)
    d.exec()
    return out["v"]


def mail_swatch(col, n=14):
    pm = QPixmap(n, n)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(col))
    p.drawRoundedRect(1, 1, n - 2, n - 2, 3, 3)
    p.end()
    return _QIcon(pm)



def mail_b64(d):
    d = d or ""
    return _b64.urlsafe_b64decode(d + "=" * (-len(d) % 4))


def mail_strip_active(html):
    """Take script, iframe, object, embed and link tags out of an email. One pass, no backtracking: the old pattern re-read the rest of the email for
    every unclosed <link> tag, so a big newsletter froze the whole program for many seconds when it was opened."""
    html = html or ""
    low = html.lower()
    out, i = [], 0
    pat = re.compile(r"<(script|iframe|object|embed)\b", re.I)
    while True:
        m = pat.search(html, i)
        if not m:
            out.append(html[i:])
            break
        out.append(html[i:m.start()])
        e = low.find(">", m.end())
        if e < 0:
            break
        if html[e - 1] == "/":                                   # <embed ... />: only that tag
            i = e + 1
            continue
        close = low.find("</" + m.group(1).lower(), e)
        if close < 0:
            i = e + 1                                            # never closed: only the opening tag goes
            continue
        e2 = low.find(">", close)
        i = (e2 + 1) if e2 >= 0 else len(html)
    return re.sub(r"(?is)<link\b[^>]*>", "", "".join(out))


def mail_header(msg, name):
    for h in (msg.get("payload") or {}).get("headers", []) or []:
        if str(h.get("name", "")).lower() == name.lower():
            return str(h.get("value", ""))
    return ""


def mail_cid_keys(att, refs):
    """The cid: names in the page that this attachment answers to (empty when none): its Content-ID, that with %-codes decoded, the part before an '@',
    or its file name. The first is the key the fetched picture is stored under."""
    import urllib.parse as _up
    cands = []
    for c in ((att.get("cid") or "").strip().lower(), (att.get("xid") or "").strip().lower()):
        if c:
            cands += [c, _up.unquote(c), c.split("@")[0]]
    n = (att.get("name") or "").strip().lower()
    if n:
        cands.append(n)
    rl = {_up.unquote(r): r for r in refs}
    rl.update({r: r for r in refs})
    keys = []
    for x in cands:
        r = rl.get(x)
        if r and r not in keys:
            keys.append(r)
    return keys


def mail_parts(payload):
    """(html, plain, attachments) of one Gmail message payload. attachments: [{name, mime, size, id, cid, data}]."""
    out = {"html": [], "plain": [], "att": []}

    def walk(p):
        if not p:
            return
        mime = str(p.get("mimeType", "")).lower()
        body = p.get("body") or {}
        name = p.get("filename") or ""
        hdrs = {str(h.get("name", "")).lower(): str(h.get("value", "")) for h in p.get("headers", []) or []}
        cid = hdrs.get("content-id", "").strip("<> ")
        xid = hdrs.get("x-attachment-id", "").strip("<> ")
        if name or (body.get("attachmentId") and not mime.startswith("text/")):
            out["att"].append({"name": name or "attachment", "mime": mime, "size": int(body.get("size", 0) or 0), "id": body.get("attachmentId", ""),
                               "cid": cid, "xid": xid, "data": body.get("data", "")})
        elif not mime.startswith(("text/", "multipart/", "message/")) and (cid or body.get("data")) and mime:
            out["att"].append({"name": "", "mime": mime, "size": int(body.get("size", 0) or 0), "id": body.get("attachmentId", ""),
                               "cid": cid, "xid": xid, "data": body.get("data", "")})        # a picture the sender's program put in without a file name
        elif mime == "text/html" and body.get("data"):
            out["html"].append(mail_b64(body["data"]).decode("utf-8", "replace"))
        elif mime == "text/plain" and body.get("data"):
            out["plain"].append(mail_b64(body["data"]).decode("utf-8", "replace"))
        for c in p.get("parts", []) or []:
            walk(c)
    walk(payload)
    return "".join(out["html"]), "\n".join(out["plain"]), out["att"]


_IMG_RE = re.compile(r"(?is)<img\b[^>]*?>")
_SRC_RE = re.compile(r"""(?is)\bsrc\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""")


def mail_img_src(tag):
    m = _SRC_RE.search(tag)
    return _html.unescape((m.group(1) or m.group(2) or m.group(3) or "").strip()) if m else ""


_SQ_DROP = {"stand", "erf", "plot", "the", "for", "of", "and", "van", "die"}
_SQ_EXT = {"extension", "extensions", "ext", "uitbreiding"}


def mail_smart_q(q):
    """What a person types ('stand 2037 Blue Hills extension') becomes a search that finds the mail: filler words (stand, erf) are left out when something more specific is there,
    and extension / ext / uitbreiding find each other. Words with a colon (from:, has:) are left exactly as typed."""
    toks = re.findall(r'(-?\w+:"[^"]*"|-?\w+:\S+|"[^"]*"|\S+)', q or "")
    plain = [t for t in toks if ":" not in t and not t.startswith('"')]
    keep_drop = len([t for t in plain if t.lower() not in _SQ_DROP]) >= 1
    out = []
    for t in toks:
        lw = t.lower()
        if ":" not in t and not t.startswith('"'):
            if keep_drop and lw in _SQ_DROP:
                continue
            if lw in _SQ_EXT:
                out.append("(extension OR ext OR uitbreiding)")
                continue
        out.append(t)
    return " ".join(out)


def mail_sniff(data):
    """What a block of picture bytes really is, in a word (for the message when Qt cannot read it)."""
    h = bytes(data[:16])
    if h.startswith(b"\x89PNG"):
        return "png"
    if h.startswith(b"\xff\xd8"):
        return "jpeg"
    if h.startswith(b"GIF8"):
        return "gif"
    if h[:4] == b"RIFF" and h[8:12] == b"WEBP":
        return "webp"
    if h[4:12] in (b"ftypavif", b"ftypavis"):
        return "avif"
    if h[4:8] == b"ftyp":
        return "heic"
    low = bytes(data[:200]).lower().lstrip()
    if low.startswith((b"<svg", b"<?xml")):
        return "svg"
    if low.startswith((b"<!doc", b"<html", b"{")):
        return "a web page, not a picture"
    return "unknown (%s)" % h[:6].hex()


def mail_pixmap(data):
    """A QPixmap from picture bytes: Qt first, then OpenCV (reads webp and others the installed Qt may lack); a null pixmap when neither can."""
    img = QPixmap()
    if img.loadFromData(data) and not img.isNull():
        return img
    try:
        import cv2
        import numpy as _np
        arr = cv2.imdecode(_np.frombuffer(bytes(data), _np.uint8), cv2.IMREAD_UNCHANGED)
        if arr is not None:
            ok, png = cv2.imencode(".png", arr)
            if ok and img.loadFromData(bytes(png.tobytes())) and not img.isNull():
                return img
    except Exception:
        pass
    return QPixmap()


def mail_qimage(data):
    """Like mail_pixmap but a QImage: it can be decoded in a background thread, so opening an email only has to lay it out."""
    img = QImage()
    if img.loadFromData(data) and not img.isNull():
        return img
    try:
        import cv2
        import numpy as _np
        arr = cv2.imdecode(_np.frombuffer(bytes(data), _np.uint8), cv2.IMREAD_UNCHANGED)
        if arr is not None:
            ok, png = cv2.imencode(".png", arr)
            if ok and img.loadFromData(bytes(png.tobytes())) and not img.isNull():
                return img
    except Exception:
        pass
    return QImage()


_ORIG = {}                                     # (document id, picture resource) -> the picture's own bytes, for Save picture


def mail_warm(inline):
    """Decode the pictures of an email ahead of time (called from a background thread) into the shared cache."""
    for v in list(inline.values()):
        if isinstance(v, (bytes, bytearray)) and v:
            hk = hash(bytes(v))
            if hk not in _PIXC:
                im = QImage()
                if im.loadFromData(bytes(v)) and not im.isNull():
                    if len(_PIXC) > 120:
                        _PIXC.clear()
                    _PIXC[hk] = im


_ATTR_DROP = re.compile(r"""(?is)\s(?:width|height|style)\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""")
_W_ATTR = re.compile(r"""(?is)\bwidth\s*=\s*["']?\s*(\d+)\s*(%?)""")
_W_STYLE = re.compile(r"""(?is)(?<![-\w])width\s*:\s*(\d+(?:\.\d+)?)\s*(px|%)""")


def _dpr():
    try:
        return max(1.0, float(QApplication.primaryScreen().devicePixelRatio()))
    except Exception:
        return 1.0


_TR_RE = re.compile(r"(?is)<tr\b[^>]*>((?:(?!<tr\b|<table\b).)*?)</tr>")
_TDP_RE = re.compile(r"(?is)(<td\b[^>]*?\bwidth\s*=\s*[\"']?)([\d.]+)(\s*%)")


def mail_fix_rows(body):
    """A row of cells with percentage widths that adds up to less than 100 % (signature pieces sent by earlier versions) is stretched to the full row."""
    def row(m):
        cells = re.findall(r"(?is)<td\b[^>]*>", m.group(1))
        pcts = []
        for c in cells:
            pm = re.search(r"(?is)\bwidth\s*=\s*[\"']?([\d.]+)\s*%", c)
            if not pm:
                return m.group(0)
            pcts.append(float(pm.group(1)))
        tot = sum(pcts)
        if not pcts or tot >= 99.0 or tot < 40.0:
            return m.group(0)
        k = 100.0 / tot
        return m.group(0).replace(m.group(1), _TDP_RE.sub(lambda q: q.group(1) + ("%.3f" % (float(q.group(2)) * k)) + q.group(3), m.group(1)), 1)
    return _TR_RE.sub(row, body)


def mail_drop_hidden(body):
    """Qt ignores display:none, so the dark-mode logo, the phone-only signature and other hidden parts would all show at once. They are removed."""
    body = re.sub(r"(?is)<img\b[^>]*display\s*:\s*none[^>]*>", "", body)
    for _ in range(20):
        m = re.search(r"(?is)<(div|table|span|td|tr|p)\b[^>]*display\s*:\s*none[^>]*>", body)
        if not m:
            break
        name = m.group(1).lower()
        depth, end = 1, None
        for t in re.finditer(r"(?is)<(/?)" + name + r"\b[^>]*>", body[m.end():]):
            depth += -1 if t.group(1) else 1
            if depth == 0:
                end = m.end() + t.end()
                break
        body = body[:m.start()] + (body[end:] if end else body[m.end():])
    return body


def mail_fit_widths(body, maxw):
    """Fixed widths wider than the window (600/900 px tables, min-width) become 100% so the email fits its view."""
    body = re.sub(r"(?is)(?:min-width|min-height)\s*:\s*[\d.]+\s*(?:px|pt|%)?\s*;?", "", body)
    body = re.sub(r"(?is)(<(?:table|td|th|div|center)\b[^>]*?\bwidth\s*=\s*[\"']?)(\d+)([\"']?)",
                  lambda m: m.group(1) + ("100%" if int(m.group(2)) > maxw else m.group(2)) + m.group(3), body)
    body = re.sub(r"(?is)(?<![-\w])width\s*:\s*(\d+(?:\.\d+)?)\s*px", lambda m: ("width:100%" if float(m.group(1)) > maxw else m.group(0)), body)
    return body


_PIXC = {}


def _sig_px_plain(body, maxw):
    """The same signature when the sender's mail service has removed our data-t / data-pw marks (Gmail does this for some senders): the structure is
    recognised by its picture names (cid:mcpsig0...) and every percentage width is turned into pixels from the table it sits in."""
    m0 = re.search(r'(?is)<table\b[^>]*table-layout\s*:\s*fixed[^>]*>\s*<tr>\s*<td\b[^>]*>\s*(?:<a\b[^>]*>\s*)?<img\b[^>]*cid:mcpsig0', body)
    if not m0:
        return body
    start = m0.start()
    depth, pos, end = 0, start, None
    for t in re.finditer(r"(?is)<(/?)table\b", body[start:]):
        depth += -1 if t.group(1) else 1
        if depth == 0:
            end = start + t.end()
            end = body.find(">", end) + 1
            break
    if end is None:
        return body
    T = max(200, min(620, int(maxw)))
    stack = [float(T)]                                        # the width available to what is inside
    out, last = [], start
    for t in re.finditer(r"(?is)<(/?)(table|td)\b[^>]*>", body[start:end]):
        tag, closing, name = t.group(0), t.group(1), t.group(2).lower()
        out.append(body[last:start + t.start()])
        last = start + t.end()
        if closing:
            if len(stack) > 1:
                stack.pop()
            out.append(tag)
            continue
        wm = re.search(r'(?i)\swidth\s*=\s*["\']?\s*([\d.]+)\s*(%?)', tag)
        avail = stack[-1]
        if wm and wm.group(2):
            px = max(1, int(round(avail * float(wm.group(1)) / 100.0)))
        elif wm:
            px = max(1, int(float(wm.group(1))))
        else:
            px = int(avail)
        if name == "td" and wm and wm.group(2):
            tag = re.sub(r'(?i)\swidth\s*=\s*["\'][^"\']*["\']', "", tag, count=1)
            tag = tag[:-1] + ' width="%d" data-pw="%d">' % (px, px)
        elif name == "table" and wm and wm.group(2):
            tag = re.sub(r'(?i)\swidth\s*=\s*["\'][^"\']*["\']', "", tag, count=1)
            tag = tag[:-1] + ' width="%d">' % px
        out.append(tag)
        stack.append(float(px))
    out.append(body[last:end])
    return body[:start] + "".join(out) + body[end:]


def mail_sig_px(body, maxw):
    """Our own signature (a left picture and linked pieces on the right): the text engine sizes percentage widths inside it wrongly,
    so every piece gets its width in pixels, worked out from the width the email has."""
    m = re.search(r'<table\b[^>]*\bdata-t="(\d+)"', body)
    if not m:
        return _sig_px_plain(body, maxw)
    T = max(200, min(int(m.group(1)), int(maxw)))

    def fix(mm):
        tag = mm.group(0)
        pw = float(mm.group(1))
        px = max(1, int(round(T * pw / 100.0)))
        tag = re.sub(r'(?i)\swidth="[^"]*"', "", tag, count=1)
        return tag[:-1] + ' width="%d">' % px
    return re.sub(r'<(?:table|td)\b[^>]*\bdata-pw="([\d.]+)"[^>]*>', fix, body)


def mail_fix_images(body, doc, inline, remote_ok, maxw=700):
    """Make every picture in an email either show or vanish (never Qt's big grey 'missing picture' box).
    cid: pictures come from the attachments, data: pictures are decoded, web pictures show only when fetched (inline['url:...'])."""
    seen = {}
    body = re.sub(r"(?is)<span\b[^>]*>\s*\[picture - see the original email\]\s*</span>", "", body)      # forwards sent by older versions: that text squeezed signature banners into thin columns
    body = _ZSH.zs(body)                                      # the program's zoom (Ctrl + wheel) makes the email's own sizes bigger or smaller too
    cm = [int(x) for x in re.findall(r"(?is)(?<![-\w])max-width\s*:\s*(\d+)\s*px", body)]
    cm = [x for x in cm if x >= 300]
    imgw = max(cm) if cm and max(cm) < maxw else maxw          # pictures never wider than the email's own column

    def one(m):
        tag = m.group(0)
        src = mail_img_src(tag)
        data = None
        if src.lower().startswith("cid:"):
            data = inline.get(src[4:].strip().lower())
        elif src.lower().startswith("data:") and "," in src:
            try:
                head, payload = src.split(",", 1)
                data = _b64.b64decode(payload + "=" * (-len(payload) % 4)) if "base64" in head.lower() else None
            except Exception:
                data = None
        elif src.lower().startswith(("http://", "https://")):
            data = inline.get("url:" + src)
        if not data:
            if src.lower().startswith("cid:"):
                why = inline.get("err:" + src[4:].strip().lower())
                if not why and not inline.get("_done"):
                    return ""                                    # still on its way (the page says "Loading pictures..."): no placeholder text, which broke the layout of cut-up banners
                return "<span style='color:#8a9099;font-size:11px'>[picture not loaded: %s]</span>" % _html.escape(str(why or "it is not in the email"))
            return ""
        key = seen.get(src)
        if key is None:
            hk = hash(data)
            img = _PIXC.get(hk)
            if img is None:
                img = mail_qimage(data)
                if not img.isNull():
                    if len(_PIXC) > 120:
                        _PIXC.clear()
                    _PIXC[hk] = img
            if img.isNull():
                if src.lower().startswith(("http://", "https://")) or mail_sniff(data).startswith("a web page"):
                    return ""                                    # a web page where a picture should be (a login page): show nothing, not an error
                return "<span style='color:#8a9099;font-size:11px'>[picture could not be read: %s, %d KB]</span>" % (_html.escape(mail_sniff(data)), max(1, len(data) // 1024))
            key = "mimg:///%d" % len(seen)
            seen[src] = key
            dims[key] = (img.width(), img.height())
            pix[key] = img
        pw, ph = dims[key]
        w_attr = _W_ATTR.search(tag)
        w_sty = _W_STYLE.search(tag)
        if w_attr and not w_attr.group(2):
            target = int(w_attr.group(1))
        elif w_sty and w_sty.group(2) == "px":
            target = int(float(w_sty.group(1)))
        elif w_attr or w_sty:                                   # a percentage of its cell (a signature cut into pieces: each cell has its own share)
            pct = float((w_attr.group(1) if w_attr and w_attr.group(2) else (w_sty.group(1) if w_sty and w_sty.group(2) == "%" else 100)) or 100)
            share = 1.0
            td = m.string.rfind("<td", max(0, m.start() - 400), m.start())
            cellpx = 0
            if td >= 0:
                ttag = m.string[td:m.string.find(">", td) + 1]
                tm = re.search(r"(?is)\bwidth\s*=\s*[\"']?\s*([\d.]+)\s*%", ttag)
                if tm:
                    share = float(tm.group(1)) / 100.0
                else:
                    tp = re.search(r"(?is)\bwidth\s*=\s*[\"']?\s*(\d+)\s*[\"' >]", ttag)
                    if tp and "data-pw" in ttag:
                        cellpx = int(tp.group(1))                    # our own signature: the cell's width in pixels is the picture's width
            target = int(cellpx * pct / 100.0) if cellpx else int(imgw * pct / 100.0 * share)
        else:
            target = pw
        target = max(1, min(target, imgw))
        if target > pw * 2:
            target = pw * 2
        h = max(1, int(round(target * ph / float(max(1, pw)))))
        rk = "%s_%d_%d" % (key, target, int(dpr * 100))
        if rk not in made:
            made.add(rk)
            im2 = pix[key]
            if target != pw:                                    # a smooth resize here, because Qt's text view would otherwise squash it roughly (jagged edges)
                im2 = im2.scaled(int(target * dpr), int(h * dpr), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            doc.addResource(QTextDocument.ResourceType.ImageResource, QUrl(rk), im2)
            _ORIG[(id(doc), rk)] = data
            if len(_ORIG) > 200:
                _ORIG.clear()
        t2 = _ATTR_DROP.sub("", tag)
        t2 = _SRC_RE.sub('src="%s" width="%d" height="%d"' % (rk, target, h), t2, 1)
        return t2
    dims = {}
    pix = {}
    made = set()
    dpr = _dpr()
    return mail_round(mail_fit_widths(mail_maxwidth(_IMG_RE.sub(one, mail_fix_rows(mail_sig_px(mail_drop_hidden(body), maxw))), maxw), maxw), doc)


_RD_OPEN = re.compile(r"""(?is)<(td|table|div|span)\b[^>]*?border-radius[^>]*>""")
_RD_RES = {}
_RD_N = [0]


def _css(style, name):
    ms = re.findall(r"(?is)(?<![-\w])" + name + r"\s*:\s*([^;\"']+)", style or "")
    return ms[-1].strip() if ms else ""            # the last one wins, as in CSS


def _rd_color(v):
    m = re.search(r"(?i)#[0-9a-f]{3,8}\b|rgba?\([^)]*\)", v or "")
    if m:
        c = QColor(m.group(0)) if m.group(0).startswith("#") else None
        if c is None:
            n = [float(x) for x in re.findall(r"[\d.]+", m.group(0))]
            c = QColor(int(n[0]), int(n[1]), int(n[2]), int(n[3] * 255) if len(n) > 3 and n[3] <= 1 else 255)
        return c
    c = QColor(v.strip().split()[-1]) if v and v.strip() else QColor()
    return c if c.isValid() else None


def _rd_corner(doc, r, fill, line, bw, pos):
    """One rounded corner as a picture: fill colour inside, line colour as the border, transparent outside."""
    key = "mrc:///%s_%d_%s_%s_%d" % (fill.name(QColor.NameFormat.HexArgb) if fill else "n", r, line.name() if line else "n", pos, bw)
    if len(_RD_RES) > 300:
        _RD_RES.clear()
    if key in _RD_RES:
        doc.addResource(QTextDocument.ResourceType.ImageResource, QUrl(key), _RD_RES[key])      # every document gets it (a new document can sit where a closed one was: remembering "already added" left it without)
        return key
    k = max(2, int(math.ceil(_dpr())))
    im = QPixmap(2 * r * k, 2 * r * k)
    im.fill(Qt.GlobalColor.transparent)
    p = QPainter(im)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    if line is not None and bw:
        p.setBrush(line)
        p.drawEllipse(0, 0, 2 * r * k, 2 * r * k)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
        p.drawEllipse(bw * k, bw * k, (2 * r - 2 * bw) * k, (2 * r - 2 * bw) * k)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    if fill is not None and fill.alpha() > 0:
        p.setBrush(fill)
        p.drawEllipse(bw * k, bw * k, (2 * r - 2 * bw) * k, (2 * r - 2 * bw) * k)
    p.end()
    ox = 0 if pos[1] == "l" else r * k
    oy = 0 if pos[0] == "t" else r * k
    q = im.copy(ox, oy, r * k, r * k)
    doc.addResource(QTextDocument.ResourceType.ImageResource, QUrl(key), q)
    _RD_RES[key] = q
    return key


def _rd_pad(style):
    v = _css(style, "padding")
    nums = [int(float(x)) for x in re.findall(r"(-?[\d.]+)\s*(?:px)?", v)] if v else []
    if len(nums) == 1:
        nums *= 4
    elif len(nums) == 2:
        nums = [nums[0], nums[1], nums[0], nums[1]]
    elif len(nums) == 3:
        nums = [nums[0], nums[1], nums[2], nums[1]]
    elif len(nums) != 4:
        nums = [0, 0, 0, 0]
    for side, i in (("top", 0), ("right", 1), ("bottom", 2), ("left", 3)):
        m = re.search(r"(?is)padding-" + side + r"\s*:\s*(-?[\d.]+)", style or "")
        if m:
            nums[i] = int(float(m.group(1)))
    return nums


def _rd_strip(style):
    keep = []
    for d in (style or "").split(";"):
        n = d.split(":", 1)[0].strip().lower()
        if n and not (n.startswith(("border", "background", "padding", "overflow", "box-shadow"))):
            keep.append(d.strip())
    return ";".join(keep)


_RD_TAGS = {n: re.compile(r"(?is)<(/?)" + n + r"\b[^>]*>") for n in ("td", "table", "div", "span")}


def _rd_close(body, name, pos):
    depth = 1
    for m in _RD_TAGS[name].finditer(body, pos):
        depth += -1 if m.group(1) else 1
        if depth == 0:
            return m.start(), m.end()
    return None


def _rd_attr(tag, name):
    m = re.search(r"""(?is)\s%s\s*=\s*(?:"([^"]*)"|'([^']*)')""" % name, tag)
    return (m.group(1) if m.group(1) is not None else m.group(2)) if m else ""


def mail_round(body, doc):
    """Qt's text view cannot draw rounded corners. Every box with border-radius is rebuilt from small rounded-corner pictures
    (and small coloured pills become one picture), so cards, bars and chips look as they do in Gmail."""
    for m in reversed(list(_RD_OPEN.finditer(body))):
        tag, name = m.group(0), m.group(1).lower()
        style = _rd_attr(tag, "style")
        rad = _css(style, "border-radius")
        nums = [float(x) for x in re.findall(r"[\d.]+", rad)] if rad else []
        r = int(round(max(nums))) if nums else 0
        end = _rd_close(body, name, m.end())
        plain = re.sub(r"(?is)border-radius\s*:[^;\"']*;?", "", tag)
        if end is None or r < 2:
            body = body[:m.start()] + plain + body[m.end():]
            continue
        inner = body[m.end():end[0]]
        bgv = _css(style, "background-color") or _css(style, "background")
        fill = _rd_color(bgv) or _rd_color(_rd_attr(tag, "bgcolor"))
        bd = _css(style, "border")
        bw = 0
        line = None
        mb = re.search(r"([\d.]+)\s*px", bd) if bd else None
        if bd and mb and "none" not in bd.lower():
            bw = max(1, int(float(mb.group(1))))
            line = _rd_color(bd)
        pt, pr, pb, pl = _rd_pad(style)
        if name == "span":
            if re.search(r"<", inner) or fill is None or len(inner) > 40 or not inner.strip():
                body = body[:m.start()] + plain + body[m.end():]
                continue
            fs = _css(style, "font-size")
            px = int(float(re.search(r"[\d.]+", fs).group(0))) if re.search(r"[\d.]+", fs) else 13
            fw = _css(style, "font-weight").lower()
            f = _QFont(_css(style, "font-family").split(",")[0].strip(" \"'") or "Segoe UI")
            f.setPixelSize(px)
            f.setBold(fw in ("bold", "600", "700", "800", "900"))
            txt = _html.unescape(re.sub(r"(?is)&nbsp;", " ", inner))
            fm = _QFM(f)
            tw = fm.horizontalAdvance(txt)
            h = max(fm.height(), px) + pt + pb
            w = max(tw + pl + pr, h if r >= h // 2 else 0)
            k = max(2, int(math.ceil(_dpr())))
            im = QPixmap(w * k, h * k)
            im.fill(Qt.GlobalColor.transparent)
            pp = QPainter(im)
            pp.setRenderHint(QPainter.RenderHint.Antialiasing)
            pp.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            pp.setPen(Qt.PenStyle.NoPen)
            pp.setBrush(fill)
            pp.drawRoundedRect(0, 0, w * k, h * k, min(r, h / 2.0) * k, min(r, h / 2.0) * k)
            f2 = _QFont(f)
            f2.setPixelSize(px * k)
            pp.setFont(f2)
            pp.setPen(_rd_color(_css(style, "color")) or QColor("#ffffff"))
            pp.drawText(0, 0, w * k, h * k, int(Qt.AlignmentFlag.AlignCenter), txt)
            pp.end()
            _RD_N[0] += 1
            key = "mrc:///pill%d_%d" % (_RD_N[0], id(doc))
            doc.addResource(QTextDocument.ResourceType.ImageResource, QUrl(key), im)
            body = body[:m.start()] + '<img src="%s" width="%d" height="%d">' % (key, w, h) + body[end[1]:]
            continue
        r = min(r, 40)
        c = lambda pos: '<img src="%s" width="%d" height="%d" style="vertical-align:top;">' % (_rd_corner(doc, r, fill, line, bw, pos), r, r)
        bgattr = (' bgcolor="%s"' % fill.name()) if fill is not None and fill.alpha() > 0 else ""
        bl = ("border-%s:%dpx solid %s;" % ("%s", bw, line.name())) if line is not None and bw else ""
        side = lambda s: ('style="%s"' % (bl % s)) if bl else ""
        edge = lambda s: ('style="%sfont-size:1px;line-height:1px;"' % (bl % s if bl else ""))
        sp = 'valign="top" style="font-size:1px;line-height:1px;"'
        cpad = "padding:%dpx %dpx %dpx %dpx;" % (max(0, pt - r), max(0, pr - r), max(0, pb - r), max(0, pl - r))
        if name == "td":
            st2 = _rd_strip(style)
            tag2 = re.sub(r"""(?is)\sstyle\s*=\s*(?:"[^"]*"|'[^']*')""", (' style="%s"' % st2) if st2 else "", plain, 1)
            tag2 = re.sub(r"""(?is)\sbgcolor\s*=\s*(?:"[^"]*"|'[^']*')""", "", tag2)
            inner_w = "100%"
            core = inner
            head, tail = tag2, "</td>"
        elif name == "table":
            tag_t = re.sub(r"""(?is)\sstyle\s*=\s*(?:"[^"]*"|'[^']*')""", (' style="%s"' % _rd_strip(style)) if _rd_strip(style) else "", plain, 1)
            tag_t = re.sub(r"""(?is)\sbgcolor\s*=\s*(?:"[^"]*"|'[^']*')""", "", tag_t)
            tag_t = re.sub(r"""(?is)\swidth\s*=\s*(?:"[^"]*"|'[^']*')""", ' width="100%"', tag_t)
            core = tag_t + inner + "</table>"
            wv = _rd_attr(tag, "width") or _css(style, "width") or "100%"
            wv = wv if re.fullmatch(r"\d+%?", wv.strip()) else ("100%" if "%" in wv else re.sub(r"[^\d]", "", wv) or "100%")
            head, tail, inner_w = "", "", wv
            cpad = ""
        else:
            core = inner
            head, tail, inner_w = "", "", ("%dpx" % int(float(_css(style, "width")[:-2]))) if _css(style, "width").endswith("px") else "100%"
        al = _rd_attr(tag, "align")
        wrap = ('<table width="%s" cellspacing="0" cellpadding="0" border="0"%s>'
                '<tr><td width="%d" height="%d" %s>%s</td><td%s height="%d" valign="top" %s></td><td width="%d" %s>%s</td></tr>'
                '<tr><td width="%d"%s %s></td><td%s%s>%s</td><td width="%d"%s %s></td></tr>'
                '<tr><td width="%d" height="%d" %s>%s</td><td%s height="%d" valign="top" %s></td><td width="%d" %s>%s</td></tr></table>') % (
            inner_w, (' align="%s"' % al) if al and name == "table" else "",
            r, r, sp, c("tl"), bgattr, r, edge("top"), r, sp, c("tr"),
            r, bgattr, side("left"), bgattr, (' style="%s"' % cpad) if cpad else "", core, r, bgattr, side("right"),
            r, r, sp, c("bl"), bgattr, r, edge("bottom"), r, sp, c("br"))
        out = (head + wrap + tail) if name == "td" else wrap
        body = body[:m.start()] + out + body[end[1]:]
    return body


def mail_maxwidth(body, maxw=700):
    """Qt ignores max-width. An email that caps its column (max-width:680px) is shown in a centred column of that width."""
    body = re.sub(r"(?is)(?<![-\w])(?:line-height|font-size)\s*:\s*0(?:px|pt)?\s*(?:;|(?=[\"']))", "", body)     # zero-height lines would hide the pictures in them
    mm = re.search(r"(?is)<(?:table|td|div)\b[^>]*?(?<![-\w])max-width\s*:\s*(\d+)\s*px", body)
    lead = re.sub(r"(?is)<head\b.*?</head>|<style\b.*?</style>|<[^>]*>|&nbsp;|\s", "", body[:mm.start()]) if mm else "x"
    cols = [int(mm.group(1))] if mm and not lead and int(mm.group(1)) >= 300 else []     # only when the whole email sits in the capped column
    body = re.sub(r"(?is)(?<![-\w])max-width\s*:\s*[\d.]+\s*(?:px|%)\s*;?", "", body)
    if not cols or max(cols) >= maxw:
        return body
    n = max(cols)
    head = '<table width="100%" cellspacing="0" cellpadding="0" border="0"><tr><td></td><td width="' + str(n + 24) + '" valign="top">'
    tail = '</td><td></td></tr></table>'
    m = re.search(r"(?is)<body\b[^>]*>", body)
    if m:
        e = body.lower().rfind("</body>")
        e = len(body) if e < 0 else e
        return body[:m.end()] + head + body[m.end():e] + tail + body[e:]
    return head + body + tail


def mail_pdf_image(data, height, maxw=None):
    """The first page of a PDF as a QImage (safe to make in a worker thread) of the given height, at most maxw wide (PyMuPDF, which the program already contains)."""
    try:
        try:
            import pymupdf as fitz
        except ImportError:
            import fitz
        doc = fitz.open(stream=data, filetype="pdf")
        pg = doc[0]
        sc = height / float(pg.rect.height or 1)
        if maxw:
            sc = min(sc, maxw / float(pg.rect.width or 1))
        pix = pg.get_pixmap(matrix=fitz.Matrix(sc, sc), alpha=False)
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
        doc.close()
        return img
    except Exception:
        return QImage()


_CAD_LOCK = _threading.Lock() if "_threading" in globals() else __import__("threading").Lock()


def mail_cad_png(data, name):
    """A drawing (.dxf, or .dwg with the free ODA File Converter) as PNG bytes, for the little preview of an attached file."""
    import shutil
    import tempfile
    d = tempfile.mkdtemp(prefix="cadprev_")
    try:
        src = os.path.join(d, re.sub(r"[\\/:*?\"<>|]", "_", name) or "drawing.dxf")
        with open(src, "wb") as f:
            f.write(data)
        import detail_to_dwg as DD
        try:
            doc = DD.load_doc(src)
        except SystemExit:
            raise RuntimeError("A .dwg preview needs the free ODA File Converter (opendesign.com). A .dxf previews without it.")
        out = os.path.join(d, "preview.png")
        with _CAD_LOCK:
            DD.render_png(doc, out)
        with open(out, "rb") as f:
            return f.read()
    finally:
        shutil.rmtree(d, ignore_errors=True)


def mail_pdf_pixmap(data, height):
    """The first page of a PDF as a picture of the given height."""
    img = mail_pdf_image(data, height)
    return QPixmap.fromImage(img) if not img.isNull() else QPixmap()


def mail_dark(body):
    """Qt ignores the dark-mode rules (@media prefers-color-scheme) that the program's own designed emails carry, so in the dark theme they are applied by hand:
    the dark colours are written into the elements, the dark logo replaces the light one. Returns (html, page colour or None)."""
    m = re.search(r"(?is)@media\s*\(\s*prefers-color-scheme\s*:\s*dark\s*\)\s*\{(.*?)\n\}", body)
    if not m:
        return body, None
    rules = {}
    for cm in re.finditer(r"(?is)\.([\w-]+)\s*\{([^}]*)\}", m.group(1)):
        decl = {}
        for d in cm.group(2).split(";"):
            if ":" in d:
                k, v = d.split(":", 1)
                k, v = k.strip().lower(), re.sub(r"(?i)\s*!important", "", v).strip()
                if k in ("background-color", "color", "border-color"):
                    decl[k] = v
        if decl:
            rules[cm.group(1)] = decl
    page = (rules.get("pg") or {}).get("background-color")
    body = re.sub(r"(?is)<img\b[^>]*\bclass\s*=\s*[\"']lgl[\"'][^>]*>", "", body)                   # the light-mode logo goes, the dark-mode one stays
    body = re.sub(r"(?is)(<img\b[^>]*\bclass\s*=\s*[\"']lgd[\"'][^>]*style\s*=\s*[\"'])[^\"']*(display\s*:\s*none;?|max-height\s*:\s*0;?|overflow\s*:\s*hidden;?|mso-hide\s*:\s*all;?)+", r"\1", body)

    def tag(t):
        t0 = t.group(0)
        cls = re.search(r"(?is)\bclass\s*=\s*[\"']([^\"']*)[\"']", t0)
        if not cls:
            return t0
        props = {}
        for c in cls.group(1).split():
            props.update(rules.get(c, {}))
        if not props:
            return t0
        sm = re.search(r"(?is)\bstyle\s*=\s*\"([^\"]*)\"", t0)
        sty = sm.group(1) if sm else ""
        if "border-color" in props:
            sty = re.sub(r"(?is)(border\s*:\s*[\d.]+px\s+\w+\s+)(#[0-9a-fA-F]{3,8}|rgba?\([^)]*\))", lambda q: q.group(1) + props["border-color"], sty)
        extra = "".join("%s:%s;" % (k, v) for k, v in props.items() if k != "border-color")
        sty2 = (sty.rstrip(";") + ";" if sty else "") + extra
        t1 = t0.replace(sm.group(0), 'style="%s"' % sty2, 1) if sm else t0[:-1] + ' style="%s">' % sty2
        if "background-color" in props:
            if re.search(r"(?is)\sbgcolor\s*=", t1):
                t1 = re.sub(r"(?is)(\sbgcolor\s*=\s*)(\"[^\"]*\"|'[^']*')", lambda q: q.group(1) + '"%s"' % props["background-color"], t1, 1)
            else:
                t1 = t1[:-1] + ' bgcolor="%s">' % props["background-color"]
        return t1
    body = re.sub(r"(?is)<(?:table|td|th|tr|div|span|b|p|body|a)\b[^>]*\bclass\s*=[^>]*>", tag, body)
    return body, page


def mail_trusted_image(url):
    """Gmail signature pictures live on Google's own servers; those show without asking (the 'Show pictures' button is for the rest of the web)."""
    u = url.lower()
    return u.startswith("https://") and ".googleusercontent.com/mail-sig/" in u


def mail_web_images(html):
    """The http(s) picture addresses in an email body (what 'Show pictures' would fetch)."""
    out = []
    for m in _IMG_RE.finditer(html or ""):
        u = mail_img_src(m.group(0))
        if u.lower().startswith(("http://", "https://")) and u not in out:
            out.append(u)
    return out


def _is_picture(d):
    h = bytes(d[:16])
    return h.startswith((b"\x89PNG", b"\xff\xd8", b"GIF8", b"BM")) or (h[:4] == b"RIFF" and h[8:12] == b"WEBP") or h[4:8] == b"ftyp" or bytes(d[:400]).lstrip()[:5].lower() in (b"<svg ", b"<?xml")


def _web_picture(url):
    """A picture from the web for an email (a signature logo kept on a web server). Only real picture bytes are returned: a login or viewer page (Google Drive, Dropbox...) gives nothing,
    so the email shows no 'picture could not be read' text for it."""
    import urllib.request as _ur
    tries = [url]
    m = re.search(r"drive\.google\.com/(?:uc\?[^\s\"']*?id=|file/d/|open\?id=)([\w-]{15,})", url)
    if m:
        tries = ["https://drive.google.com/thumbnail?id=%s&sz=w1000" % m.group(1), "https://lh3.googleusercontent.com/d/%s=w1000" % m.group(1)] + tries
    for u in tries:
        try:
            req = _ur.Request(u, headers={"User-Agent": "Mozilla/5.0", "Accept": "image/png,image/jpeg,image/gif,image/*;q=0.5"})
            with _ur.urlopen(req, timeout=4) as r:
                d = r.read(1500000)
            if len(d) > 200 and _is_picture(d):
                return d
        except Exception:
            continue
    return b""


def mail_date_text(ms, now=None):
    try:
        d = _dt.datetime.fromtimestamp(int(ms) / 1000.0)
    except Exception:
        return ""
    now = now or _dt.datetime.now()
    if d.date() == now.date():
        return d.strftime("%I:%M %p").lstrip("0")
    if d.year == now.year:
        return d.strftime("%b ") + str(d.day)
    return d.strftime("%d/%m/%Y")


_QUOTE_STARTS = (
    re.compile(r"(?is)<div[^>]+class=[\"'][^\"']*gmail_(?:quote|attr)"),
    re.compile(r"(?is)<div[^>]+id=[\"'](?:appendonsend|divRplyFwdMsg)"),
    re.compile(r"(?is)<blockquote\b"),
    re.compile(r"(?is)<div[^>]+border-top\s*:\s*solid\s*#?\w+\s+1(?:\.0)?pt"),                      # Outlook: the line above 'From: ... Sent: ...'
    re.compile(r"(?is)<hr\b[^>]*>\s*(?:<[^>]+>\s*){0,6}(?:<b>|<strong>)\s*(?:From|Van)\s*:"),
    re.compile(r"(?is)(?:<b>|<strong>)\s*(?:From|Van)\s*:\s*(?:</b>|</strong>).{0,500}?(?:<b>|<strong>)\s*(?:Sent|Date|Gestuur|Datum)\s*:"),
    re.compile(r"(?is)-{3,}\s*(?:Original Message|Oorspronklike (?:boodskap|e-pos))\s*-{3,}"),
)


def mail_split_quote(html):
    """(new text, quoted text): a reply carries the whole earlier email under 'On ... wrote:'. The earlier email is already in the conversation above it,
    and what the sender's mail program made of it is often broken (logo gone, square corners), so it is hidden behind 'Show quoted text'."""
    if not html:
        return html, ""
    cut = None
    for rx in _QUOTE_STARTS:
        m = rx.search(html)
        if m and (cut is None or m.start() < cut):
            cut = m.start()
    if cut is None:
        return html, ""
    pre = html[max(0, cut - 300):cut]
    if re.match(r"(?is)(?:<b>|<strong>)\s*(?:From|Van)\s*:", html[cut:cut + 40]):
        st = [x.start() for x in re.finditer(r"(?is)<(?:p|div|hr|table)\b", pre)]
        if st:
            cut = cut - len(pre) + st[-1]                        # the paragraph the 'From:' line stands in goes with the quote
    before = html[max(0, cut - 400):cut]
    w = list(re.finditer(r"(?is)(?:On|Op)\s[^<>]{0,140}?(?:wrote|skryf|het geskryf|schreef)\s*:", before))
    if w:
        cut = cut - len(before) + w[-1].start()                # the 'On ... wrote:' line goes with the quote
    return html[:cut], html[cut:]


def mail_trim_quote(html, plain, inline, forward=False):
    """What goes under a reply. Only the message being answered (its own text, not the whole history it already carries - that is what made long
    back-and-forth chains grow and break), without the signature pictures of the sender, and with every picture name unique so my own new
    signature never clashes with an older one. A forward keeps the whole message but with unique picture names."""
    inline = dict(inline or {})
    if not forward:
        top, _rest = mail_split_quote(html)
        if re.sub(r"(?is)<[^>]+>|&nbsp;|\s", "", top or "") or re.search(r"(?i)<img\b", top or ""):
            html = top
        plain = re.split(r"(?m)^-- ?$", re.split(r"(?m)^(?:On|Op) .{0,160}(?:wrote|skryf|geskryf)\s*:?\s*$", plain or "")[0])[0]
        plain = "\n".join(x for x in plain.splitlines() if not x.lstrip().startswith(">")).strip()
        html = re.sub(r"(?is)<img\b[^>]*\bsrc=[\"']cid:mcpsig[^\"']*[\"'][^>]*>", "", html)
        for _ in range(4):                                              # tables left empty once the signature pictures are gone
            html = re.sub(r"(?is)<table\b[^>]*>(?:\s|<tr[^>]*>|</tr>|<td[^>]*>|</td>|<tbody>|</tbody>|<br\s*/?>)*</table>", "", html)
    n = [0]

    def uniq(mo):
        n[0] += 1
        return "cid:q%d-%s" % (n[0], mo.group(1))
    names = {}
    for k in list(inline):
        if k.lower().startswith("mcpsig"):
            names[k] = "qsig-" + k
    for k, nk in names.items():
        html = re.sub(r"(?i)cid:%s(?=[\"'\s>)])" % re.escape(k), "cid:" + nk, html)
        inline[nk.lower()] = inline.pop(k)
    return html, plain, inline


def mail_full_date(m):
    """The time the email arrived, in my own time zone ('Thu, 26 Nov 2026  15:14'); the sender's Date header is in their zone and was cut short, so it read hours off."""
    try:
        return _dt.datetime.fromtimestamp(int(m.get("internalDate", 0)) / 1000.0).strftime("%a, %d %b %Y  %H:%M")
    except Exception:
        return mail_header(m, "Date")[:31]


def mail_name(addr_field):
    n, a = _parseaddr(addr_field or "")
    return (n or a.split("@")[0] or addr_field or "").strip().strip('"')


_OWN_INLINE = re.compile(r"(?i)^(?:signature\d*|mcp[a-z]*[-_]?\w*|picture\d+|image\d{3})\.(?:jpe?g|png|gif)$|^mcp(?:paste|sig|logo|pic)")


def mail_attach_names(payload):
    """The names of the files attached to a message (every level of the message), without the pictures the program itself puts into a signature or a pasted screenshot."""
    out = []

    def walk(p):
        n = str(p.get("filename") or "").strip()
        if n and n != "attachment" and not _OWN_INLINE.search(n):
            out.append(n)
        for q in p.get("parts") or []:
            walk(q)
    try:
        walk(payload or {})
    except Exception:
        pass
    return out


def mail_thread_row(th, me=""):
    """One row for the list from a Gmail thread (format=metadata): who, subject, snippet, date, unread, starred, count."""
    msgs = th.get("messages") or []
    if not msgs:
        return None
    me = (me or "").lower()
    names, seen = [], set()
    for m in msgs:
        fr = mail_header(m, "From")
        a = _parseaddr(fr)[1].lower()
        n = "me" if (me and a == me) else mail_name(fr)
        if n and n not in seen:
            seen.add(n)
            names.append(n)
    last = msgs[-1]
    labels = set()
    for m in msgs:
        labels.update(m.get("labelIds") or [])
    first = msgs[0]
    unread = any("UNREAD" in (m.get("labelIds") or []) for m in msgs)
    shown = ", ".join(names[:3]) + ("" if len(names) <= 3 else " ..")
    attach = any(((m.get("payload") or {}).get("parts")) and any((p.get("filename") for p in (m.get("payload") or {}).get("parts", []))) for m in msgs)
    atts, _seen_a = [], set()
    for nm_ in th.get("_atts") or []:
        if nm_.lower() not in _seen_a:
            _seen_a.add(nm_.lower())
            atts.append(nm_)
    for m in msgs:
        for nm_ in mail_attach_names(m.get("payload") or {}):
            if nm_.lower() not in _seen_a:
                _seen_a.add(nm_.lower())
                atts.append(nm_)
    _from = " ".join((mail_header(m, "From") or "") for m in msgs).lower()
    _to = " ".join(((mail_header(m, "To") or "") + " " + (mail_header(m, "Cc") or "")) for m in msgs).lower()
    _addr = next((_parseaddr(mail_header(m, "From"))[1].lower() for m in msgs if _parseaddr(mail_header(m, "From"))[1].lower() != me), "")
    return {"id": th.get("id", ""), "sender": shown, "count": len(msgs), "_from": _from, "_to": _to, "addr": _addr, "subject": mail_header(first, "Subject") or "(no subject)",
            "snippet": _html.unescape(th.get("snippet") or last.get("snippet") or ""), "date": int(last.get("internalDate", 0) or 0), "unread": unread,
            "starred": "STARRED" in labels, "attach": attach, "atts": atts, "labels": sorted(labels)}


def mail_label_tree(labels):
    """User labels in the order Gmail shows them: [(display name, indent, id)]; 'Clty Dev/Zandspruit' sits under 'Clty Dev'."""
    sysids = {k for k, _ in MAIL_SYSTEM} | {"IMPORTANT", "CHAT", "UNREAD", "CATEGORY_PERSONAL", "CATEGORY_SOCIAL", "CATEGORY_PROMOTIONS", "CATEGORY_UPDATES", "CATEGORY_FORUMS"}
    users = sorted([x for x in labels if x.get("type") == "user" or (x.get("id") not in sysids and not str(x.get("id", "")).startswith("CATEGORY_") and x.get("type") != "system")],
                   key=lambda x: str(x.get("name", "")).lower())
    names = {str(x.get("name", "")) for x in users}
    allx = list(users)
    for lb in users:                                            # a group that only exists because something sits inside it still shows (and can hold new labels)
        parts = str(lb.get("name", "")).split("/")
        for i in range(1, len(parts)):
            anc = "/".join(parts[:i])
            if anc not in names:
                names.add(anc)
                allx.append({"id": anc, "name": anc, "type": "user"})
    out = []
    for lb in sorted(allx, key=lambda x: [q.lower() for q in str(x.get("name", "")).split("/")]):
        nm = str(lb.get("name", ""))
        out.append((nm.split("/")[-1], nm.count("/"), lb.get("id", ""), nm))
    return out


def mail_rule_match(rule, row):
    """Does an auto-label rule fit this email? Every box that is filled in has to match (part of the address, name, subject)."""
    f, t, sj = (str(rule.get(k, "") or "").strip().lower() for k in ("from", "to", "subject"))
    words = [w.strip().lower() for w in re.split(r"[,;\n]", str(rule.get("words", "") or "")) if w.strip()]
    if not (f or t or sj or words):
        return False
    if words:                                                          # a project: any of its words in the subject, the first lines of the text or who it is from
        hay = " ".join(str(row.get(k, "") or "") for k in ("subject", "snippet", "_from", "_to")).lower()
        if not any(w in hay for w in words):
            return False
    if f and f not in str(row.get("_from", "")):
        return False
    if t and t not in str(row.get("_to", "")):
        return False
    if sj and sj not in str(row.get("subject", "")).lower():
        return False
    return True


def mail_rule_text(r):
    """A rule as a plain sentence."""
    bits = []
    if r.get("from"):
        bits.append("from %s" % r["from"])
    if r.get("to"):
        bits.append("sent to %s" % r["to"])
    if r.get("subject"):
        bits.append("with \"%s\" in the subject" % r["subject"])
    if r.get("words"):
        bits.append("mentioning %s" % " or ".join("\"%s\"" % w.strip() for w in re.split(r"[,;\n]", r["words"]) if w.strip()))
    return "Emails %s  \u2192  go into  %s%s%s" % (" and ".join(bits) or "(nothing chosen)", r.get("label", "?"), "  (and are marked as read)" if r.get("read") else "",
                                               "" if not r.get("acct") else "   [only for %s]" % r["acct"])


def _rules_list_style(page, w):
    try:
        light = bool(page.is_light())
    except Exception:
        light = False
    bg, fg, bd = ("#FFFFFF", "#15181c", "#b8bec6") if light else ("#17181c", "#e8eaed", "#3a3d44")
    w.setStyleSheet("QListWidget{background:%s;color:%s;border:1px solid %s;border-radius:8px;padding:4px;}"
                    "QListWidget::item{padding:6px;}QListWidget::item:selected{background:#E0A030;color:#111111;}" % (bg, fg, bd))


class MailRuleEdit(_QD):
    """Sort emails automatically: three easy steps (who sends it, which label it goes into, mark as read), with a live line that shows how many emails it fits."""

    def __init__(self, page, rule=None, sender="", project=False):
        super().__init__(page)
        self.page = page
        r = dict(rule or {})
        self.setWindowTitle("Project label" if project else "Sort emails automatically")
        self.setMinimumWidth(560)
        v = _VB(self)
        v.setSpacing(8)
        v.addWidget(_QL("<h3>Sort emails automatically</h3>When an email like this arrives, the program puts it in the label you choose, by itself. You do not have to do anything."))
        v.itemAt(v.count() - 1).widget().setWordWrap(True)
        v.itemAt(v.count() - 1).widget().setMinimumHeight(74)
        v.addWidget(_QL("<b>Step 1.  Which emails?</b>"))
        _l1 = _QL("Emails from (pick one, or type an email address, a company like <i>@cosmo.co.za</i>, or a name):")
        _l1.setWordWrap(True)
        v.addWidget(_l1)
        self.f = _QCombo()
        self.f.setEditable(True)
        self.f.setMinimumHeight(32)
        seen = set()
        sugg = []
        for row in page.rows:
            ad, nm = str(row.get("addr", "") or ""), str(row.get("sender", "") or "")
            if ad and ad not in seen:
                seen.add(ad)
                sugg.append((ad, "%s   (%s)" % (nm, ad) if nm and nm != "me" else ad))
            dm = "@" + ad.split("@")[1] if "@" in ad else ""
            if dm and dm not in seen and dm.lower() not in ("@gmail.com", "@outlook.com", "@hotmail.com", "@yahoo.com", "@icloud.com"):
                seen.add(dm)
                sugg.append((dm, "Everyone at %s" % dm[1:]))
        self._sg = dict((t, val) for val, t in sugg)
        for val, t in sugg:
            self.f.addItem(t)
        start = r.get("from", "") or sender
        self.f.setEditText(next((t for val, t in sugg if val == start), start))
        v.addWidget(self.f)
        self.more_b = _QPB("More choices  (subject, sent to, one account only)  \u25be")
        self.more_b.setFlat(True)
        self.more_b.setCursor(Qt.CursorShape.PointingHandCursor)
        self.more_b.setStyleSheet("text-align:left;padding:2px;")
        v.addWidget(self.more_b)
        self.more = _QW()
        mv = _VB(self.more)
        mv.setContentsMargins(0, 0, 0, 0)
        self.sj = _QLE(r.get("subject", ""))
        self.sj.setPlaceholderText("only if the subject has these words (for example an erf number)")
        self.t = _QLE(r.get("to", ""))
        self.t.setPlaceholderText("only if it was sent to this address")
        self.wd = _QLE(r.get("words", ""))
        self.wd.setPlaceholderText("project words, any one of them: Erf 4901, Zwartkoppies, TV5267")
        self.wd.setToolTip("An email that mentions any of these words (in the subject, the first lines of the text, or who it is from) goes into the label")
        self.ac = _QCombo()
        self.ac.addItem("For all my email accounts", "")
        for a_ in page._accounts():
            ad = str(a_.get("address", "") or "")
            if ad:
                self.ac.addItem("Only for " + ad, ad.lower())
        self.ac.setCurrentIndex(max(0, self.ac.findData(str(r.get("acct", "") or "").lower())))
        self._ac_ready = False
        for w in (self.wd, self.sj, self.t, self.ac):
            w.setMinimumHeight(30)
            mv.addWidget(w)
        self.more.setVisible(bool(r.get("subject") or r.get("to") or r.get("acct") or r.get("words") or project))
        self.more_b.clicked.connect(lambda: (self.more.setVisible(not self.more.isVisible()), self.adjustSize()))
        v.addWidget(self.more)
        v.addWidget(_QL("<b>Step 2.  Which label should they go into?</b>"))
        from PySide6.QtWidgets import QListWidget as _LW, QListWidgetItem as _LI
        self._LI = _LI
        self.lw = _LW()
        self.lw.setMaximumHeight(150)
        _rules_list_style(page, self.lw)
        self._lab_tok = 0
        self._set_labels(page.labels)
        v.addWidget(self.lw)
        self.nl = _QLE()
        self.nl.setMinimumHeight(30)
        self.nl.setPlaceholderText("or make a new label here (to put it inside another, write it like Cosmo/Areas)")
        v.addWidget(self.nl)
        cur = r.get("label", "")
        for i in range(self.lw.count()):
            if self.lw.item(i).data(Qt.ItemDataRole.UserRole) == cur:
                self.lw.setCurrentRow(i)
        if cur and self.lw.currentRow() < 0:
            self.nl.setText(cur)
        if project and not cur:
            self.nl.setText("Projects/")                              # a project label sits under Projects, ready to be finished with the project's name
        self.lw.itemSelectionChanged.connect(lambda: (self.nl.clear() if self.lw.currentRow() >= 0 else None, self._pv()))
        self.nl.textChanged.connect(lambda *_: (self.lw.clearSelection(), self.lw.setCurrentRow(-1)) if self.nl.text() else None)
        self.nl.textChanged.connect(lambda *_: self._pv())
        v.addWidget(_QL("<b>Step 3.  Anything else?</b>"))
        self.rd = _QCheck("Also mark them as read (so they do not add to the unread number)")
        self.rd.setChecked(bool(r.get("read")))
        v.addWidget(self.rd)
        self.pvl = _QL("")
        self.pvl.setWordWrap(True)
        self.pvl.setStyleSheet("padding:8px;border:1px solid #888;border-radius:8px;")
        v.addWidget(self.pvl)
        self.msg = _QL("")
        self.msg.setStyleSheet("color:#E0A020;font-weight:700;")
        self.msg.setWordWrap(True)
        v.addWidget(self.msg)
        row = _HB()
        row.addStretch(1)
        no, ok = _QPB("Cancel"), _QPB("Save and sort my inbox")
        ok.setDefault(True)
        ok.setMinimumHeight(36)
        ok.setStyleSheet("font-weight:700;")
        no.setMinimumHeight(36)
        no.clicked.connect(self.reject)
        ok.clicked.connect(self._ok)
        row.addWidget(no)
        row.addWidget(ok)
        v.addLayout(row)
        for w in (self.sj, self.t, self.wd):
            w.textChanged.connect(lambda *_: self._pv())
        self.f.editTextChanged.connect(lambda *_: self._pv())
        self.rd.toggled.connect(lambda *_: self._pv())
        self.ac.currentIndexChanged.connect(self._account_changed)
        if self.ac.currentData():
            self._account_changed()
        self._pv()

    def _set_labels(self, labels):
        """The label list of the account the rule is for (each account has its own labels)."""
        keep = self._label() if hasattr(self, "nl") else ""
        self.lw.clear()
        for _n, ind, _l, full in mail_label_tree(labels):
            it = self._LI("    " * ind + _n)
            it.setData(Qt.ItemDataRole.UserRole, full)
            self.lw.addItem(it)
            if keep and full == keep:
                self.lw.setCurrentItem(it)

    def _account_changed(self, *_):
        """Another account was chosen: show that account's labels."""
        page = self.page
        addr = self.ac.currentData() or ""
        self._lab_tok += 1
        tok = self._lab_tok
        if not addr:
            self._set_labels(page.labels)
            self._pv()
            return
        try:
            acc = page._by_addr(addr)
        except Exception:
            acc = None
        if acc is None or acc is page._act:
            self._set_labels(page.labels)
            self._pv()
            return
        self.lw.clear()
        self.lw.addItem("Loading the labels of %s ..." % addr)

        def work():
            return page.mo.gmail_call(MailAcct(page.G, acc), "GET", "labels").get("labels", [])

        def done(res, err):
            if tok != self._lab_tok:
                return
            if err:
                self.lw.clear()
                self.lw.addItem("The labels of %s could not be read (%s). You can still type a label name below." % (addr, err))
                return
            self._set_labels(res or [])
            self._pv()
        page.run(work, done)

    def _from(self):
        t = self.f.currentText().strip()
        return self._sg.get(t, t)

    def _label(self):
        it = self.lw.currentItem()
        return (it.data(Qt.ItemDataRole.UserRole) or "") if it is not None else re.sub(r"\s*/\s*", "/", self.nl.text().strip().strip("/"))

    def _pv(self):
        part = {"from": self._from(), "to": self.t.text(), "subject": self.sj.text(), "words": self.wd.text()}
        lab = self._label()
        if not (part["from"] or part["to"] or part["subject"] or part["words"]):
            self.pvl.setText("Choose who the emails are from (step 1) and which label they go into (step 2).")
            return
        n = sum(1 for row in self.page.rows if mail_rule_match(part, row))
        who = part["from"] or part["subject"] or part["to"] or part["words"]
        self.pvl.setText("<b>What will happen:</b> every email %s <b>%s</b> %s%s. Right now %d email%s in your inbox fit%s." % (
            "mentioning" if (part["words"] and not (part["from"] or part["subject"] or part["to"])) else "from", _html.escape(who), ("will go into <b>%s</b>" % _html.escape(lab)) if lab else "will go into the label you pick in step 2",
            " and be marked as read" if self.rd.isChecked() else "", n, "" if n == 1 else "s", "s" if n == 1 else ""))

    def _ok(self):
        if not (self._from() or self.t.text().strip() or self.sj.text().strip() or self.wd.text().strip()):
            self.msg.setText("Step 1: type or pick who the emails are from, or type the project words.")
            return
        if not self._label():
            self.msg.setText("Step 2: pick the label they should go into, or type a new label name.")
            return
        self.accept()

    def rule(self):
        return {"from": self._from(), "to": self.t.text().strip(), "subject": self.sj.text().strip(), "words": self.wd.text().strip(), "label": self._label(),
                "read": self.rd.isChecked(), "acct": self.ac.currentData() or ""}


class MailRulesDialog(_QD):
    """Automatic sorting: the rules as plain sentences, with big clear buttons."""

    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.setWindowTitle("Automatic sorting")
        self.resize(760, 460)
        v = _VB(self)
        t = _QL("<h3>Automatic sorting</h3>Tell the program once, and new emails are put in the right label by themselves, like a filing assistant. "
                "<b>Tip:</b> you can also right-click any email in your inbox and choose <i>Always sort emails like this</i>.")
        t.setWordWrap(True)
        v.addWidget(t)
        from PySide6.QtWidgets import QListWidget as _LW
        self.empty = _QL("No sorting rules yet.\nPress the big button below to make your first one.")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(self.empty)
        self.lw = _LW()
        self.lw.setWordWrap(True)
        _rules_list_style(page, self.lw)
        self.lw.itemDoubleClicked.connect(lambda *_: self.edit())
        v.addWidget(self.lw, 1)
        big = _QPB("+  Make a new sorting rule")
        big.setMinimumHeight(44)
        big.setStyleSheet("font-weight:700;font-size:15px;")
        big.clicked.connect(self.add)
        v.addWidget(big)
        pj = _QPB("+  New project label  (emails that mention the project's words)")
        pj.setMinimumHeight(38)
        pj.clicked.connect(self.add_project)
        v.addWidget(pj)
        row = _HB()
        for lab, fn in (("Change the selected one", self.edit), ("Delete the selected one", self.remove), ("Sort my inbox now", self.run_now)):
            b = _QPB(lab)
            b.setMinimumHeight(32)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        c = _QPB("Close")
        c.setMinimumHeight(32)
        c.clicked.connect(self.accept)
        row.addWidget(c)
        v.addLayout(row)
        self.refill()

    def rules(self):
        return self.page.G.setdefault("mail_rules", [])

    def refill(self):
        self.lw.clear()
        for r in self.rules():
            self.lw.addItem(mail_rule_text(r))
        self.empty.setVisible(not self.rules())
        self.lw.setVisible(bool(self.rules()))

    def _save(self):
        try:
            self.page.get_M().save_settings()
        except Exception:
            pass
        self.refill()
        self.page._rules_reset()
        self.page._apply_rules(list(self.page.rows), force=True)

    def add(self):
        d = MailRuleEdit(self.page)
        if d.exec():
            self.rules().append(d.rule())
            self._save()

    def add_project(self):
        d = MailRuleEdit(self.page, {"label": ""}, project=True)
        if d.exec():
            self.rules().append(d.rule())
            self._save()

    def edit(self):
        i = self.lw.currentRow()
        if not (0 <= i < len(self.rules())):
            self.page.say("Click one of the rules in the list first.")
            return
        d = MailRuleEdit(self.page, self.rules()[i])
        if d.exec():
            self.rules()[i] = d.rule()
            self._save()

    def remove(self):
        i = self.lw.currentRow()
        if 0 <= i < len(self.rules()):
            self.rules().pop(i)
            self._save()

    def run_now(self):
        self.page._rules_reset()
        self.page._apply_rules(list(self.page.rows), force=True)
        self.accept()


_SIGC = {}


def mail_addr_html(value, scheme="mcpaddr:"):
    """The addresses of a To / Cc / Bcc line, each one a link you can click (to write to it, copy it, reuse the whole list)."""
    out = []
    for nm, ad in _getaddr([str(value or "")]):
        if not ad:
            continue
        shown = ("%s &lt;%s&gt;" % (_html.escape(nm), _html.escape(ad))) if nm and nm != ad else _html.escape(ad)
        out.append("<a href='%s%s' style='color:#1a73e8;text-decoration:underline'>%s</a>" % (scheme, _html.escape(ad, True), shown))
    return ", ".join(out)


def mail_sig_html(S):
    """My signature as the drawing register builds it: the banner cut into pieces, so the phone number, the email and the website are live links.
    Returns (html, [jpeg bytes for cid mcpsig0, mcpsig1, ...], plain text); cached until the signature settings change."""
    import sig_banner
    if not sig_banner.available(S):
        return "", [], ""
    key = tuple(str(S.get(k, "")) for k in ("sig_name", "sig_role", "sig_phone", "sig_email", "mail_address", "sig_photo", "sig_company"))
    hit = _SIGC.get(key)
    if hit:
        return hit
    rows, jp = sig_banner.slices(S)
    lt = sig_banner.link_text(S)
    web = "www.mcparchitecture.co.za"
    href = {"tel": "tel:" + lt.get("tel", ""), "mail": "mailto:" + lt.get("email", ""), "web": "https://" + web}
    alt = {"tel": lt.get("phone", ""), "mail": lt.get("email", ""), "web": web}
    tb = sig_banner.table_html(rows, href, alt, _html.escape, cap=620)
    html = '<br><table width="620" cellpadding="0" cellspacing="0" border="0" style="width:100%%;max-width:620px;"><tr><td style="border-radius:12px;overflow:hidden;">%s</td></tr></table>' % tb
    plain = "\n".join(x for x in (lt.get("name", ""), lt.get("role", ""), lt.get("phone", ""), lt.get("email", ""), web) if x)
    if len(_SIGC) > 4:
        _SIGC.clear()
    _SIGC[key] = (html, jp, plain)
    return _SIGC[key]


def mail_compose(S, to="", cc="", bcc="", subject="", html_body="", plain_body="", files=(), in_reply_to="", references="", signature=True, quote_html="", quote_plain="", quote_inline=None, pics=None, sig_S=None):
    """The finished email: plain and HTML, my signature picture (or my signature lines) at the end, and the attachments."""
    msg = _EmailMessage()
    me = S.get("mail_address") or S.get("sig_email") or ""
    nm = str(S.get("sig_name", "") or "").strip()
    if me:
        msg["From"] = _formataddr((nm, me)) if nm else me
    for k, v in (("To", to), ("Cc", cc), ("Bcc", bcc)):
        if str(v).strip():
            msg[k] = v
    msg["Subject"] = subject
    import email.utils as _eu
    msg["Date"] = _eu.formatdate(localtime=True)
    msg["Message-ID"] = _eu.make_msgid(domain=(me.split("@")[-1] if "@" in me else None))   # the copy kept in Sent must carry the SAME id as the sent mail, or the replies to it cannot be matched to it
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = (references + " " + in_reply_to).strip()
    sig_html, sig_jp, sig_text = "", [], ""
    if signature:
        try:
            sig_html, sig_jp, sig_text = mail_sig_html(sig_S or S)
        except Exception:
            sig_html, sig_jp, sig_text = "", [], ""
        if not sig_html:
            try:
                from register_ext import signature_text
                sig_text = signature_text(sig_S or S, "")
            except Exception:
                sig_text = ""
    html_full = "<div style=\"font-family:Arial,sans-serif;font-size:14px;color:#202124\">" + html_body + "</div>"
    plain_full = plain_body
    if sig_html:
        html_full += sig_html
        plain_full += "\n\n-- \n" + sig_text
    elif sig_text:
        html_full += "<br>-- <br>" + "<br>".join(_html.escape(x) for x in sig_text.split("\n"))
        plain_full += "\n\n-- \n" + sig_text
    if quote_html:                                                  # the original email goes below my text and signature; its pictures stay in the original email where the sender put them, they are not copied into this one
        fwd_ = "Forwarded message" in quote_html[:1500]

        def _q_img(mm):
            # a forwarded email keeps its pictures (signature, logo, banner), attached to this email; a reply does not copy them. A picture that cannot be had is taken out
            # completely: placeholder text in a cut-up banner squeezed the table and made the signature unreadable.
            ref = re.search(r"(?i)\bsrc=[\"']cid:([^\"'\s>]+)", mm.group(0))
            data = (quote_inline or {}).get(ref.group(1).lower()) if ref else None
            if fwd_ and data and mail_sniff(data) in ("png", "jpeg", "gif", "webp"):
                return mm.group(0)
            return ""
        quote_html = re.sub(r"(?is)<img\b[^>]*\bsrc=[\"']cid:[^\"']*[\"'][^>]*>", _q_img, quote_html)
        html_full += quote_html
        plain_full += quote_plain
    msg.set_content(plain_full or " ")
    msg.add_alternative(html_full, subtype="html")
    _done = set()
    for _ref in re.findall(r"(?i)cid:([^\"'\s>)]+)", quote_html or ""):
        _data = (quote_inline or {}).get(_ref.lower())
        _kind = mail_sniff(_data) if _data else ""
        if _data and _ref.lower() not in _done and _kind in ("png", "jpeg", "gif", "webp"):
            _done.add(_ref.lower())
            msg.get_payload()[1].add_related(_data, maintype="image", subtype=_kind, cid="<%s>" % _ref, filename=_ref.split("@")[0][:40] + "." + ("jpg" if _kind == "jpeg" else _kind), disposition="inline")
    for _i, _b in enumerate(sig_jp):
        msg.get_payload()[1].add_related(_b, maintype="image", subtype="jpeg", cid="<mcpsig%d>" % _i, filename="signature%d.jpg" % _i, disposition="inline")
    for _cid, _png in (pics or {}).items():                      # pictures pasted into the message (screenshots): shown inside the email, not as attachments
        msg.get_payload()[1].add_related(_png, maintype="image", subtype="png", cid="<%s>" % _cid, filename=_cid + ".png", disposition="inline")
    import mimetypes
    for f in files:
        try:
            with open(f, "rb") as fh:
                data = fh.read()
            mt, _ = mimetypes.guess_type(f)
            mt = mt or "application/octet-stream"
            msg.add_attachment(data, maintype=mt.split("/")[0], subtype=mt.split("/")[1], filename=os.path.basename(f))
        except Exception:
            raise RuntimeError("could not read the attachment %s" % f)
    return msg


class _MailRow(_QSID):
    """One conversation in the list: checkbox, star, who, subject - snippet, date. Unread is bold and brighter, like Gmail."""
    H = 44
    CH = 28                                                         # the extra height of a row that has attached files (the chips)

    def __init__(self, page):
        super().__init__(page)
        self.page = page

    def sizeHint(self, opt, idx):
        return _QSize(400, _ZSH.zn(self.H + (self.CH if idx.data(ROLE_ATTS) else 0)))

    def _cols(self, r):
        return QRect(r.left() + 26, r.top() + 12, 20, 20), QRect(r.left() + 56, r.top() + 10, 24, 24)

    WLAB, WWHO, GAP = 150, 190, 6

    def _tick(self, r):
        """The round tick on the far left of an Inbox row: Done, which files the conversation under its label."""
        return QRect(r.left() + 3, r.top() + 12, 20, 20)

    def _blocks(self, r):
        """(the label block, the sender block) of a row."""
        xl = r.left() + 92
        xw = xl + self.WLAB + self.GAP
        return QRect(xl, r.top() + 4, self.WLAB, r.height() - 8), QRect(xw, r.top() + 4, self.WWHO, r.height() - 8)

    def _chip_rects(self, full, has_clip, atts, fm):
        """[(rectangle, file name or None for '+N', text)] of the attachment chips of a row (the row's own, unzoomed coordinates)."""
        _lb, _wb = self._blocks(full)
        sx = _wb.left() + self.WWHO + 12 + (20 if has_clip else 0)
        cy = full.top() + self.H - 4
        ch_h, x_ = 22, sx
        xmax = full.right() - 20
        out = []
        for k_, nm_ in enumerate(atts):
            left_n = len(atts) - k_
            room = xmax - x_ - 30 - (40 if left_n > 1 else 0)
            label = fm.elidedText(nm_, Qt.TextElideMode.ElideMiddle, 150 if room >= 150 or k_ else max(60, min(150, room)))      # the first file always shows, shortened when the row is narrow
            w_ = 30 + fm.horizontalAdvance(label)
            if x_ + w_ > xmax - (40 if left_n > 1 else 0) and k_:
                if x_ + 34 <= xmax:
                    out.append((QRect(x_, cy, 34, ch_h), None, "+%d" % left_n))
                break
            out.append((QRect(x_, cy, w_, ch_h), nm_, label))
            x_ += w_ + 6
        return out

    def chip_at(self, idx, rr, pos):
        """(file name, chip rectangle in the list's coordinates) when the pointer (list coordinates) is on an attachment chip of that row; ('', None) otherwise.
        '+N' answers with name '+'."""
        atts = idx.data(ROLE_ATTS) or []
        if not atts or getattr(self, "_f", None) is None:
            return "", None
        z = _ZSH.ZOOM[0]
        full = QRect(0, 0, int(rr.width() / z) + 1, int(rr.height() / z) + 1)
        lp = pos.__class__(int((pos.x() - rr.left()) / z), int((pos.y() - rr.top()) / z))
        for box, nm_, _t in self._chip_rects(full, bool(idx.data(ROLE_CLIP)), atts, self._f["mn"]):
            if box.contains(lp):
                gb = QRect(int(rr.left() + box.left() * z), int(rr.top() + box.top() * z), int(box.width() * z), int(box.height() * z))
                return (nm_ if nm_ is not None else "+"), gb
        return "", None

    def _local(self, opt, pos):
        """The row's rectangle and the pointer in the row's own (unzoomed) coordinates."""
        z = _ZSH.ZOOM[0]
        rr = opt.rect
        if z != 1.0:
            return QRect(0, 0, int(rr.width() / z), int(rr.height() / z)), pos.__class__(int((pos.x() - rr.left()) / z), int((pos.y() - rr.top()) / z))
        return rr, pos

    def helpEvent(self, ev, view, opt, idx):
        """A bubble with the whole name when the pointer rests on the label block or on who it is from."""
        from PySide6.QtWidgets import QToolTip
        if ev.type() == QEvent.Type.ToolTip and idx.isValid():
            r, pos = self._local(opt, ev.pos())
            lb, wb = self._blocks(r)
            labs = idx.data(ROLE_LABI) or []
            if self.page.label == "INBOX" and self._tick(r).adjusted(-2, -4, 2, 4).contains(pos):
                QToolTip.showText(ev.globalPos(), "Done: file this conversation under its label and take it out of the Inbox", view)
                return True
            if labs and lb.contains(pos):
                QToolTip.showText(ev.globalPos(), "\n".join(f for _i, f in labs) + "\n(click to open this label)", view)
                return True
            if wb.contains(pos):
                QToolTip.showText(ev.globalPos(), idx.data(ROLE_SENDER) or "", view)
                return True
        return super().helpEvent(ev, view, opt, idx)

    def _st(self, opt):
        z = _ZSH.ZOOM[0]
        key = (opt.font.toString(), self.page.is_light(), z)
        if getattr(self, "_key", None) != key:
            self._key = key
            bg, fg, mute, line = self.page.colors()
            fn = _QFont(opt.font)
            fn.setBold(False)
            fb = _QFont(opt.font)
            fb.setBold(True)
            fs = _QFont(opt.font)
            for ft_ in (fn, fb, fs):                              # the row is drawn at the zoom with a transform: its fonts stay at the unzoomed size
                if z != 1.0 and ft_.pointSizeF() > 0:
                    ft_.setPointSizeF(ft_.pointSizeF() / z)
            fs.setPointSizeF(fs.pointSizeF() + 2)
            self._c = dict(fg=QColor(fg), mute=QColor(mute), line=QColor(line), red=QColor("#4aa3df"), white=QColor("#ffffff"), gold=QColor("#e0a800"),
                           pen_mute=QPen(QColor(mute), 1.4), pen_white=QPen(QColor("#ffffff"), 2), pen_line=QPen(QColor(line)),
                           rows={(u, s_, h): QColor(self.page.row_color(u, s_, h)) for u in (0, 1) for s_ in (0, 1) for h in (0, 1)})
            self._f = dict(n=fn, b=fb, star=fs, mn=_QFM(fn), mb=_QFM(fb))
        return self._c, self._f

    def _hl_tokens(self):
        """What the search box holds, as the words a row is looked for by: a stand number (3 or more digits) is looked for on its own."""
        try:
            q = self.page.search.text().strip().lower()
        except Exception:
            return ()
        if getattr(self, "_hq", None) != q:
            self._hq = q
            ws = [w_ for w_ in re.split(r"\s+", q) if w_ and ":" not in w_ and w_ not in _SQ_DROP and w_ not in _SQ_EXT]
            nums = [w_ for w_ in ws if re.fullmatch(r"\d{3,}\w*", w_)]
            self._ht = tuple(nums or ws)
        return self._ht

    def paint(self, p, opt, idx):
        self._paint0(p, opt, idx)
        tk = self._hl_tokens()
        if tk:
            hay = " ".join(str(idx.data(x) or "") for x in (ROLE_SUBJECT, ROLE_SNIP, ROLE_SENDER)) + " " + " ".join(str(a) for a in (idx.data(ROLE_ATTS) or []))
            hay = hay.lower()
            if all(w_ in hay for w_ in tk):                  # the row that holds the word or stand number gets a red frame
                p.save()
                p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                p.setPen(QPen(QColor("#E01E37"), 3))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(opt.rect.adjusted(3, 2, -3, -2), 10, 10)
                p.restore()

    def _paint0(self, p, opt, idx):
        c, f = self._st(opt)
        r = opt.rect
        unread = bool(idx.data(ROLE_UNREAD))
        sel = bool(opt.state & QStyle_State_Selected)
        hov = bool(opt.state & QStyle_State_MouseOver)
        p.save()
        z = _ZSH.ZOOM[0]
        if z != 1.0:
            p.translate(r.topLeft())
            p.scale(z, z)
            r = QRect(0, 0, int(r.width() / z) + 1, int(r.height() / z) + 1)
        atts = idx.data(ROLE_ATTS) or []
        full = r
        p.fillRect(full, c["rows"][(int(unread), int(sel), int(hov))])
        p.setPen(c["pen_line"])
        p.drawLine(full.left(), full.bottom(), full.right(), full.bottom())
        if atts:
            r = QRect(full.left(), full.top(), full.width(), self.H)          # the row's own line keeps its place; the chips go under it
        cb, st = self._cols(r)
        labs = idx.data(ROLE_LABS) or []
        on_lab = None
        names = idx.data(ROLE_LABN) or []
        WLAB, WWHO, GAP = self.WLAB, self.WWHO, self.GAP
        _lb, _wb = self._blocks(r)
        xl, xw = _lb.left(), _wb.left()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if labs:                                                   # first block: the label the email is filed under, in the label's own colour and with its name
            n_ = min(3, len(labs))
            p.setPen(Qt.PenStyle.NoPen)
            blk = QRect(xl, r.top() + 4, WLAB, r.height() - 8)
            clip = QPainterPath()
            clip.addRoundedRect(blk, 11, 11)
            p.save()
            p.setClipPath(clip, Qt.ClipOperation.IntersectClip)
            for k_ in range(n_):
                p.setBrush(QColor(labs[k_]))
                y1 = blk.top() + (blk.height() * k_) // n_
                y2 = blk.top() + (blk.height() * (k_ + 1)) // n_
                p.drawRect(QRect(blk.left(), y1, blk.width(), y2 - y1 + 1))
            p.restore()
            on_lab = QColor(mail_text_on(labs[0]))
            p.setFont(f["b"] if unread else f["n"])
            p.setPen(on_lab)
            more = " +%d" % (len(labs) - 1) if len(labs) > 1 else ""
            p.drawText(blk.adjusted(10, 0, -8, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       (f["mb"] if unread else f["mn"]).elidedText((names[0] if names else "") + more, Qt.TextElideMode.ElideRight, WLAB - 18))
        wb = QRect(xw, r.top() + 4, WWHO, r.height() - 8)             # second block: who it is from and to
        who_bg = QColor(c["fg"])
        who_bg.setAlpha(26)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(who_bg)
        p.drawRoundedRect(wb, 11, 11)
        if self.page.label == "INBOX":
            tk = self._tick(r)
            gc = QColor("#1fa855") if hov else QColor(c["mute"])
            p.setPen(QPen(gc, 1.6))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(tk)
            p.drawLine(tk.left() + 5, tk.center().y(), tk.left() + 9, tk.center().y() + 4)
            p.drawLine(tk.left() + 9, tk.center().y() + 4, tk.left() + 15, tk.center().y() - 4)
        checked = bool(idx.data(ROLE_CHECK))
        p.setPen(c["pen_mute"])
        p.setBrush(c["red"] if checked else Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(cb.adjusted(2, 2, -2, -2), 3, 3)
        if checked:
            p.setPen(c["pen_white"])
            p.drawLine(cb.left() + 6, cb.center().y(), cb.left() + 9, cb.center().y() + 3)
            p.drawLine(cb.left() + 9, cb.center().y() + 3, cb.left() + 15, cb.center().y() - 4)
        starred = bool(idx.data(ROLE_STAR))
        p.setFont(f["star"])
        p.setPen(c["gold"] if starred else c["mute"])
        p.drawText(st, Qt.AlignmentFlag.AlignCenter, "\u2605" if starred else "\u2606")
        ft, fm = (f["b"], f["mb"]) if unread else (f["n"], f["mn"])
        x0 = xw + 10
        wname = WWHO - 18
        mid = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
        p.setFont(ft)
        p.setPen(c["fg"])
        p.drawText(QRect(x0, r.top(), wname, r.height()), mid, fm.elidedText(idx.data(ROLE_SENDER) or "", Qt.TextElideMode.ElideRight, wname))
        dw = 84
        p.setPen(c["fg"] if unread else c["mute"])
        p.drawText(QRect(r.right() - dw - 12, r.top(), dw, r.height()), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, idx.data(ROLE_DATE) or "")
        sx = xw + WWHO + 12
        if idx.data(ROLE_CLIP):
            p.setFont(f["n"])
            p.setPen(c["mute"])
            p.drawText(QRect(sx, r.top(), 18, r.height()), mid, "\u29c9")
            sx += 20
        avail = r.right() - dw - 28 - sx
        subj = idx.data(ROLE_SUBJECT) or ""
        sw = min(fm.horizontalAdvance(subj) + 6, int(avail * 0.62))
        p.setFont(ft)
        p.setPen(c["fg"])
        p.drawText(QRect(sx, r.top(), sw, r.height()), mid, fm.elidedText(subj, Qt.TextElideMode.ElideRight, sw))
        rest = avail - sw - 10
        if rest > 30:
            p.setFont(f["n"])
            p.setPen(c["mute"])
            p.drawText(QRect(sx + sw + 10, r.top(), rest, r.height()), mid, f["mn"].elidedText("- " + (idx.data(ROLE_SNIP) or ""), Qt.TextElideMode.ElideRight, rest))
        if atts:                                                      # Gmail style: a small chip for each attached file, then +N for the rest
            p.setFont(f["n"])
            for box, nm_, label in self._chip_rects(full, bool(idx.data(ROLE_CLIP)), atts, f["mn"]):
                p.setPen(QPen(c["mute"], 1))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(box, 11, 11)
                if nm_ is None:                                       # the '+N' chip
                    p.drawText(box, Qt.AlignmentFlag.AlignCenter, label)
                    continue
                ext = nm_.rsplit(".", 1)[-1].lower() if "." in nm_ else ""
                col = QColor("#ea4335" if ext in ("pdf", "jpg", "jpeg", "png", "gif", "webp", "heic") else "#4285f4" if ext in ("doc", "docx", "txt", "rtf") else
                             "#0f9d58" if ext in ("xls", "xlsx", "csv") else "#f4b400" if ext in ("zip", "rar", "7z") else "#e8710a" if ext in ("dwg", "dxf", "pln", "rvt", "skp") else "#8a9099")
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(col)
                p.drawRoundedRect(QRect(box.left() + 8, box.top() + 5, 12, 12), 3, 3)
                p.setPen(c["fg"])
                p.drawText(QRect(box.left() + 25, box.top(), box.width() - 28, box.height()), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, label)
        p.restore()

    def editorEvent(self, ev, model, opt, idx):
        if ev.type() == QEvent.Type.MouseButtonRelease and ev.button() == Qt.MouseButton.LeftButton:
            z = _ZSH.ZOOM[0]
            rr = opt.rect
            pos = ev.position().toPoint() if hasattr(ev, "position") else ev.pos()
            if z != 1.0:
                cb, st = self._cols(QRect(0, 0, int(rr.width() / z), int(rr.height() / z)))
                pos = pos.__class__(int((pos.x() - rr.left()) / z), int((pos.y() - rr.top()) / z))
            else:
                cb, st = self._cols(rr)
            rl_ = QRect(0, 0, int(rr.width() / z), int(rr.height() / z)) if z != 1.0 else rr
            if self.page.label == "INBOX" and self._tick(rl_).adjusted(-2, -4, 2, 4).contains(pos):
                tid_ = idx.data(ROLE_THREAD)
                self.page.done_threads(self.page.checked_ids() if idx.data(ROLE_CHECK) else [tid_], at=QCursor.pos())
                return True
            nm_, _gb = self.chip_at(idx, opt.rect, ev.position().toPoint() if hasattr(ev, "position") else ev.pos())
            if nm_ and nm_ != "+":
                self.page._chip_open(idx.data(ROLE_THREAD), nm_)
                return True
            if cb.adjusted(-4, -4, 4, 4).contains(pos):
                model.setData(idx, not bool(idx.data(ROLE_CHECK)), ROLE_CHECK)
                self.page.update_bulk()
                return True
            if st.adjusted(-4, -4, 4, 4).contains(pos):
                self.page.toggle_star(idx.data(ROLE_THREAD), not bool(idx.data(ROLE_STAR)), idx.row())
                return True
            labs = idx.data(ROLE_LABI) or []
            blk_ = self._blocks(QRect(0, 0, int(rr.width() / z), int(rr.height() / z)) if z != 1.0 else rr)[0]
            if labs and blk_.contains(pos):
                n_ = min(3, len(labs))                            # with several labels the band that was clicked is the one that opens
                k_ = max(0, min(n_ - 1, (pos.y() - blk_.top()) * n_ // max(1, blk_.height())))
                self.page.open_label(labs[k_][0])
                return True
        return False


from PySide6.QtWidgets import QStyle as _QStyle
QStyle_State_Selected = _QStyle.StateFlag.State_Selected
QStyle_State_MouseOver = _QStyle.StateFlag.State_MouseOver


class _AutoBrowser(_QTB):
    """A message body that is as tall as its text, so the whole conversation scrolls as one page like Gmail."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(_QF.Shape.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setOpenExternalLinks(True)
        self.setMinimumWidth(0)
        self.setSizePolicy(_QSP.Policy.Ignored, _QSP.Policy.Fixed)
        self.document().documentLayout().documentSizeChanged.connect(lambda *_: self._fit(True))

    def sizeHint(self):
        return _QSize(300, 40)

    def _image_at(self, pos):
        """The picture under the pointer: (resource name) or ''."""
        from PySide6.QtGui import QTextCursor
        c = self.cursorForPosition(pos)
        for p in (c.position(), c.position() - 1):
            if p < 0 or p + 1 >= self.document().characterCount():
                continue
            t = QTextCursor(self.document())
            t.setPosition(p)
            t.setPosition(p + 1, QTextCursor.MoveMode.KeepAnchor)
            f = t.charFormat()
            if f.isImageFormat():
                im = f.toImageFormat()
                if (id(self.document()), im.name()) not in _ORIG:
                    continue                                     # the decorative corner and pill pictures are not the email's pictures
                t.setPosition(p)
                r0 = self.cursorRect(t)
                w = int(im.width()) or 40
                if QRectF(r0.left() - 3, r0.top() - 3, w + 6, r0.height() + 6).contains(QPointF(pos)):
                    return im.name()
        return ""

    def contextMenuEvent(self, e):
        name = self._image_at(e.pos())
        m = self.createStandardContextMenu()
        if name:
            first = m.actions()[0] if m.actions() else None
            a_save = _QAction("Save picture as...", m)
            a_copy = _QAction("Copy picture", m)
            a_save.triggered.connect(lambda: self.save_picture(name))
            a_copy.triggered.connect(lambda: self.copy_picture(name))
            m.insertAction(first, a_save)
            m.insertAction(first, a_copy)
            m.insertSeparator(first)
        self._spell_menu(m, e.pos())
        m.exec(e.globalPos())
        m.deleteLater()

    def _picture_bytes(self, name):
        return _ORIG.get((id(self.document()), name))

    def copy_picture(self, name):
        data = self._picture_bytes(name)
        im = mail_qimage(data) if data else QImage()
        if not im.isNull():
            QApplication.clipboard().setImage(im)

    def save_picture(self, name):
        import os as _os
        from PySide6.QtCore import QStandardPaths
        data = self._picture_bytes(name)
        if not data:
            return
        ext = {"jpeg": "jpg"}.get(mail_sniff(data), mail_sniff(data))
        if ext not in ("png", "jpg", "gif", "webp"):
            ext = "png"
        start = _os.path.join(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation) or _os.path.expanduser("~"), "picture." + ext)
        fn, _f = _QFD.getSaveFileName(self, "Save picture", start, "Pictures (*.%s);;All files (*)" % ext)
        if not fn:
            return
        try:
            if ext == "png" and mail_sniff(data) != "png":       # a format the program converted: save it as a PNG
                mail_qimage(data).save(fn, "PNG")
            else:
                with open(fn, "wb") as f:
                    f.write(bytes(data))
        except Exception as ex:
            _QMB.warning(self, "Save picture", "Could not save the picture: %s" % ex)

    def minimumSizeHint(self):
        return _QSize(0, 20)

    def _fit(self, force=False):
        if self.__dict__.get("_fitting"):
            return                                       # setting the height resizes the view, which asked for another fit: one pass is enough
        w = max(200, self.viewport().width())
        doc = self.document()
        if not force and w == self.__dict__.get("_fw") and self.__dict__.get("_fh") is not None and doc.revision() == self.__dict__.get("_frev"):
            return                                       # same width, same text: the height is already right (laying out a big table again is the slow part)
        self._fitting = True
        try:
            if w != self.__dict__.get("_fw"):
                doc.setTextWidth(w)
                self._fw = w
            self.horizontalScrollBar().setValue(0)
            h = int(doc.size().height()) + 14
            self._fh, self._frev = h, doc.revision()
            if self.height() != h:
                self.setFixedHeight(h)
        finally:
            self._fitting = False

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def wheelEvent(self, e):
        e.ignore()                                   # the wheel scrolls the page, not each message


class MailBody(_QTE):
    """The message box. Ctrl+V (or dropping a picture file) puts a picture, such as a marked-up screenshot, into the message itself."""

    def __init__(self, *a):
        super().__init__(*a)
        self.pics = {}                                            # name -> png bytes, for every picture in the message
        self._n = 0
        self._hl = None
        self._user_words = lambda: ()
        self._add_word = lambda w: None

    def enable_spell(self, user_words, add_word):
        """Red wavy underline under misspelled words (English and Afrikaans); right-click a word for suggestions."""
        import spellcheck
        spellcheck.load_async()
        self._user_words, self._add_word = user_words, add_word
        self._hl = spellcheck.SpellHighlighter(self.document(), user_words)
        QTimer.singleShot(900, self._hl_when_ready)

    def _hl_when_ready(self, tries=0):
        import spellcheck
        if self._hl is None:
            return
        if spellcheck.ready():
            self._hl.rehighlight()
        elif tries < 40:
            QTimer.singleShot(300, lambda: self._hl_when_ready(tries + 1))

    def _spell_menu(self, m, pos):
        import spellcheck
        if self._hl is None or not spellcheck.ready():
            return
        c = self.cursorForPosition(pos)
        hit = self._hl.word_at(c.block().text(), c.positionInBlock())
        if not hit or spellcheck.check_word(hit[0], self._user_words()):
            return
        word, a, b = hit
        first = m.actions()[0] if m.actions() else None
        sug = spellcheck.suggestions(word, self._user_words())

        def fix(new):
            t = self.textCursor()
            t.setPosition(c.block().position() + a)
            t.setPosition(c.block().position() + b, t.MoveMode.KeepAnchor)
            t.insertText(new)
        for sg in sug:
            ac = _QAction(sg, m, triggered=lambda _=False, sg=sg: fix(sg))
            f = ac.font()
            f.setBold(True)
            ac.setFont(f)
            m.insertAction(first, ac)
        if not sug:
            ac = _QAction("(no suggestion)", m)
            ac.setEnabled(False)
            m.insertAction(first, ac)
        m.insertAction(first, _QAction("Add \"%s\" to the dictionary" % word, m, triggered=lambda: (self._add_word(word.lower()), self._hl.rehighlight())))
        m.insertSeparator(first)

    def canInsertFromMimeData(self, src):
        return src.hasImage() or self._files(src) != [] or super().canInsertFromMimeData(src)

    files_dropped = _Signal(list)

    @staticmethod
    def _all_files(src):
        out = []
        if src.hasUrls():
            for u in src.urls():
                f = u.toLocalFile()
                if f:
                    out.append(f)
        return out

    def dragEnterEvent(self, e):
        if self._all_files(e.mimeData()):
            e.acceptProposedAction()
            return
        super().dragEnterEvent(e)

    def dragMoveEvent(self, e):
        if self._all_files(e.mimeData()):
            e.acceptProposedAction()
            return
        super().dragMoveEvent(e)

    def dropEvent(self, e):
        fl = self._all_files(e.mimeData())
        if fl:
            e.acceptProposedAction()
            self.files_dropped.emit(fl)                          # any file dropped on the message is attached to the email
            return
        super().dropEvent(e)

    @staticmethod
    def _files(src):
        out = []
        if src.hasUrls():
            for u in src.urls():
                f = u.toLocalFile()
                if f and f.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp")):
                    out.append(f)
        return out

    def add_picture(self, img, border=False):
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice
        from PySide6.QtGui import QTextImageFormat
        if img is None or img.isNull():
            return False
        if border:                                                # a red frame, like the pictures of the Drawing register emails
            from PySide6.QtGui import QPainter, QPen, QColor
            img = img.convertToFormat(img.Format.Format_RGB32).copy()
            pn = QPainter(img)
            pn.setPen(QPen(QColor("#E01E37"), max(4, img.width() // 220)))
            t_ = max(4, img.width() // 220) // 2
            pn.drawRect(t_, t_, img.width() - 2 * t_ - 1, img.height() - 2 * t_ - 1)
            pn.end()
        self._n += 1
        name = "pasted%d.png" % self._n
        ba = QByteArray()
        bf = QBuffer(ba)
        bf.open(QIODevice.OpenModeFlag.WriteOnly)
        img.save(bf, "PNG")
        self.pics[name] = bytes(ba)
        self.document().addResource(2, QUrl(name), img)           # 2 = QTextDocument.ResourceType.ImageResource
        fmt = QTextImageFormat()
        fmt.setName(name)
        w = min(img.width(), 640)                                 # shown (and sent) at most 640 px wide; the full picture travels with it
        fmt.setWidth(w)
        fmt.setHeight(img.height() * w / float(img.width()))
        self.textCursor().insertImage(fmt)
        return True

    def insertFromMimeData(self, src):
        if src.hasImage():
            img = src.imageData()
            if isinstance(img, QImage) and self.add_picture(img):
                return
        fl = self._all_files(src)
        if fl:
            self.files_dropped.emit(fl)                          # files copied in Explorer and pasted (Ctrl+V) are attached too
            return
        super().insertFromMimeData(src)

    def _image_cursor(self, pos):
        """A cursor that has the picture under the pointer selected, or None."""
        from PySide6.QtGui import QTextCursor
        c = self.cursorForPosition(pos)
        for p_ in (c.position(), c.position() - 1):
            if p_ < 0 or p_ >= self.document().characterCount() - 1:
                continue
            t = QTextCursor(self.document())
            t.setPosition(p_)
            t.setPosition(p_ + 1, QTextCursor.MoveMode.KeepAnchor)
            f = t.charFormat()
            if f.isImageFormat():
                im = f.toImageFormat()
                t0 = QTextCursor(self.document())
                t0.setPosition(p_)
                r0 = self.cursorRect(t0)
                if QRectF(r0.left() - 3, r0.top() - 3, (im.width() or 40) + 6, max(r0.height(), im.height()) + 6).contains(QPointF(pos)):
                    return t
        return None

    def _natural(self, name):
        data = self.pics.get(name)
        im = QImage()
        if data:
            im.loadFromData(data)
        return im

    def _resize_to(self, t, width):
        """Make the selected picture `width` pixels wide, keeping its shape."""
        im = t.charFormat().toImageFormat()
        nat = self._natural(im.name())
        ratio = (nat.height() / float(nat.width())) if not nat.isNull() and nat.width() else ((im.height() / im.width()) if im.width() else 0.75)
        width = max(24, int(width))
        im.setWidth(width)
        im.setHeight(width * ratio)
        t.setCharFormat(im)

    def contextMenuEvent(self, e):
        t = self._image_cursor(e.pos())
        m = self.createStandardContextMenu()
        if t is not None:
            from PySide6.QtWidgets import QInputDialog
            im = t.charFormat().toImageFormat()
            nat = self._natural(im.name())
            nw = nat.width() or int(im.width() or 400)
            avail = max(120, self.viewport().width() - 30)
            first = m.actions()[0] if m.actions() else None
            rm = _QMenu("Picture size", m)
            for label, w in (("Small (25 %)", nw * 0.25), ("Medium (50 %)", nw * 0.5), ("Large (75 %)", nw * 0.75), ("Original size", nw), ("Fit to the message width", avail)):
                rm.addAction(label, lambda w=w: self._resize_to(t, min(w, 4000)))
            rm.addAction("Choose a width...", lambda: (lambda v: self._resize_to(t, v[0]) if v[1] else None)(QInputDialog.getInt(self, "Picture width", "Width in pixels:", int(im.width() or nw), 24, 4000)))
            m.insertMenu(first, rm)
            m.insertAction(first, _QAction("Delete picture", m, triggered=lambda: t.removeSelectedText()))
            m.insertAction(first, _QAction("Copy picture", m, triggered=lambda: QApplication.clipboard().setImage(nat) if not nat.isNull() else None))
            m.insertAction(first, _QAction("Save picture as...", m, triggered=lambda: self._save_pic(im.name())))
            m.insertSeparator(first)
        m.exec(e.globalPos())
        m.deleteLater()

    def _save_pic(self, name):
        import os as _o
        data = self.pics.get(name)
        if not data:
            return
        dest, _ = _QFD.getSaveFileName(self, "Save picture", _o.path.join(_o.path.expanduser("~"), "Downloads", name))
        if dest:
            with open(dest, "wb") as f:
                f.write(data)

    def paste_picture(self):
        cb = QApplication.clipboard()
        if cb.mimeData().hasImage():
            self.insertFromMimeData(cb.mimeData())
            return True
        return False


class _SigView:
    """The settings as one chosen signature sees them: its own name, position, phone, photo and company; everything else is the account's."""

    def __init__(self, S, sig, address=""):
        self.S, self.sig, self.address = S, dict(sig or {}), address

    def get(self, k, d=None):
        if k in self.sig:
            return self.sig[k]
        if k == "mail_address" and self.address:
            return self.address
        return self.S.get(k, d)

    __getitem__ = get


MAIL_ATTACH_WORDS = re.compile(r"(?i)\b(attach(?:ed|ing|ment|ments)?|enclos(?:ed|ing|ure|ures)|aangeheg|aangehegte|heg\s+(?:dit\s+)?aan|aanhangsel|bylae|bylaes|hierby)\b")


class MailSchedulePick(_QD):
    """When should it go? Quick choices and an exact date and time."""

    def __init__(self, parent, when=None, title="Send later"):
        super().__init__(parent)
        from PySide6.QtCore import QDateTime
        from PySide6.QtWidgets import QDateTimeEdit
        self.setWindowTitle(title)
        v = _VB(self)
        v.addWidget(_QL("<b>When should this email be sent?</b>"))
        now = _dt.datetime.now()
        self.ed = QDateTimeEdit()
        self.ed.setCalendarPopup(True)
        self.ed.setDisplayFormat("ddd d MMM yyyy   HH:mm")
        first = _dt.datetime.fromtimestamp(when) if when else (now + _dt.timedelta(days=1)).replace(hour=7, minute=30, second=0, microsecond=0)
        self.ed.setDateTime(QDateTime(first.year, first.month, first.day, first.hour, first.minute))
        self.ed.setMinimumDateTime(QDateTime.currentDateTime().addSecs(60))
        for label, dt in mail_schedule_presets(now):
            b = _QPB(label)
            b.clicked.connect(lambda _=False, dt=dt: self.ed.setDateTime(QDateTime(dt.year, dt.month, dt.day, dt.hour, dt.minute)))
            v.addWidget(b)
        v.addWidget(_QL("Or choose the exact day and time:"))
        v.addWidget(self.ed)
        note = _QL("The program sends it at that time, so it has to be open (the computer on) then. If it was closed, you are asked first when it opens again.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#8a9099;")
        v.addWidget(note)
        row = _HB()
        ok, no = _QPB("Schedule it"), _QPB("Cancel")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        no.clicked.connect(self.reject)
        row.addStretch(1)
        row.addWidget(no)
        row.addWidget(ok)
        v.addLayout(row)

    def when(self):
        return float(self.ed.dateTime().toSecsSinceEpoch())


def mail_schedule_presets(now):
    """The usual times: tomorrow morning and afternoon, Monday morning, in a minute."""
    tm = (now + _dt.timedelta(days=1)).replace(second=0, microsecond=0)
    mon = (now + _dt.timedelta(days=(7 - now.weekday()) % 7 or 7)).replace(hour=7, minute=30, second=0, microsecond=0)
    return [("Tomorrow morning  (%s 07:30)" % tm.strftime("%a %d %b"), tm.replace(hour=7, minute=30)),
            ("Tomorrow afternoon  (%s 13:00)" % tm.strftime("%a %d %b"), tm.replace(hour=13, minute=0)),
            ("Monday morning  (%s 07:30)" % mon.strftime("%a %d %b"), mon)]


def mail_schedule_text(it):
    when = _dt.datetime.fromtimestamp(float(it.get("when", 0))).strftime("%a %d %b %H:%M")
    st = {"waiting": "", "overdue": "   [time passed while the program was closed - press Send now or change the time]",
          "failed": "   [could not be sent: %s]" % str(it.get("err", ""))[:90]}.get(it.get("state"), "")
    return "%s   to %s   \u2022   %s%s%s" % (when, str(it.get("to", ""))[:50], str(it.get("subject", "") or "(no subject)")[:60],
                                         "" if not it.get("acct") else "   (" + str(it["acct"]) + ")", st)


class MailScheduledDialog(_QD):
    """The emails waiting to be sent at their time."""

    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.setWindowTitle("Scheduled emails")
        self.resize(820, 400)
        v = _VB(self)
        v.addWidget(_QL("<h3>Scheduled emails</h3>These go out by themselves at the time shown, while the program is open."))
        self.lw = _QLW()
        _rules_list_style(page, self.lw)
        v.addWidget(self.lw, 1)
        row = _HB()
        for lab, fn in (("Send now", self.send_now), ("Change the time...", self.change), ("Cancel this email", self.remove)):
            b = _QPB(lab)
            b.setMinimumHeight(32)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        c = _QPB("Close")
        c.clicked.connect(self.accept)
        row.addWidget(c)
        v.addLayout(row)
        self.refill()

    def items(self):
        return sorted(self.page.G.get("mail_scheduled") or [], key=lambda x: x.get("when", 0))

    def refill(self):
        self.lw.clear()
        for it in self.items():
            self.lw.addItem(mail_schedule_text(it))
        if not self.items():
            self.lw.addItem("Nothing is scheduled. In a new email press Send later.")

    def cur(self):
        i = self.lw.currentRow()
        its = self.items()
        return its[i] if 0 <= i < len(its) else None

    def send_now(self):
        it = self.cur()
        if it:
            it.update(when=_time.time(), next=0, state="waiting", tries=0, err="")
            self.page._sched_save()
            self.page._sched_tick()
            self.refill()

    def change(self):
        it = self.cur()
        if not it:
            return
        d = MailSchedulePick(self, it.get("when"), "Change the time")
        if d.exec():
            it.update(when=d.when(), next=0, state="waiting", tries=0, err="")
            self.page._sched_save()
            self.refill()

    def remove(self):
        it = self.cur()
        if not it:
            return
        from PySide6.QtWidgets import QMessageBox
        if QMessageBox.question(self, "Cancel this email", "Cancel this scheduled email? It will not be sent and is deleted.") == QMessageBox.StandardButton.Yes:
            self.page._sched_drop(it)
            self.refill()


class LabelPicker(_QW):
    """A small pop-up to pick a label or folder: a search box on top and a short list that scrolls (instead of a menu that fills two screens when there
    are hundreds of labels). Type to narrow the list, Enter picks the first match, Esc closes. Recently used labels come first.
    entries: [(key, text, icon or None, indent, checked or None)]; picked(key) is called with the choice."""

    def __init__(self, parent, title, entries, picked, recent=(), extra=None):
        from PySide6.QtWidgets import QListWidget, QListWidgetItem, QLineEdit as _LE, QFrame as _FR
        super().__init__(parent, Qt.WindowType.Popup)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._picked, self._entries = picked, entries
        self.setObjectName("lpick")
        dark = self.palette().color(self.palette().ColorRole.Window).lightness() < 128
        bg, fg, line, mute = ("#1f2125", "#eceef0", "#3a3f46", "#8a8f98") if dark else ("#ffffff", "#1c1f23", "#c9ccd2", "#6b7280")
        self.setStyleSheet("#lpick{background:%s;border:1px solid %s;border-radius:8px;} QLabel{color:%s;} QLineEdit{background:%s;color:%s;border:1px solid %s;border-radius:6px;padding:5px 8px;}"
                           "QListWidget{background:%s;color:%s;border:none;outline:0;} QListWidget::item{padding:4px 6px;border-radius:4px;}"
                           "QListWidget::item:selected{background:#d8132b;color:#ffffff;}" % (bg, line, mute, bg, fg, line, bg, fg))
        v = _VB(self)
        v.setContentsMargins(8, 8, 8, 8)
        v.setSpacing(6)
        t = _QL(title)
        t.setStyleSheet("font-weight:700;")
        v.addWidget(t)
        self.find = _LE()
        self.find.setPlaceholderText("Search %d labels..." % len([e for e in entries if e[0] not in ("__new__",)]))
        self.find.setClearButtonEnabled(True)
        v.addWidget(self.find)
        self.lst = QListWidget()
        self.lst.setUniformItemSizes(True)
        self.lst.setMinimumHeight(120)
        v.addWidget(self.lst, 1)
        self._recent = [k for k in recent if any(e[0] == k for e in entries)][:6]
        self._extra = extra or []
        self._fill("")
        self.find.textChanged.connect(self._fill)
        self.find.returnPressed.connect(self._enter)
        self.lst.itemClicked.connect(self._click)
        self.lst.itemActivated.connect(self._click)
        self.find.installEventFilter(self)
        self.resize(340, 420)

    def _item(self, key, text, icon, indent, checked, bold=False):
        from PySide6.QtWidgets import QListWidgetItem
        it = QListWidgetItem(("    " * int(indent or 0)) + text)
        if icon is not None:
            it.setIcon(icon)
        if checked is not None:
            it.setText(("\u2713  " if checked else "     ") + it.text())
        if bold:
            f = it.font()
            f.setBold(True)
            it.setFont(f)
        it.setData(Qt.ItemDataRole.UserRole, key)
        it.setToolTip(text)
        self.lst.addItem(it)
        return it

    def _head(self, text):
        from PySide6.QtWidgets import QListWidgetItem
        it = QListWidgetItem(text.upper())
        it.setFlags(Qt.ItemFlag.NoItemFlags)
        f = it.font()
        f.setPointSizeF(max(7.0, f.pointSizeF() - 1.5))
        f.setBold(True)
        it.setFont(f)
        self.lst.addItem(it)

    def _fill(self, q):
        self.lst.clear()
        words = q.lower().split()
        by = {e[0]: e for e in self._entries}
        if not words:
            for k, txt, ic, ind, chk in self._extra:
                self._item(k, txt, ic, 0, chk, True)
            if self._recent:
                self._head("Recent")
                for k in self._recent:
                    e = by[k]
                    self._item(e[0], e[1].split("/")[-1] + (("   (" + e[1].rsplit("/", 1)[0] + ")") if "/" in e[1] else ""), e[2], 0, e[4])
                self._head("All labels")
            for e in self._entries:
                self._item(e[0], e[1].split("/")[-1], e[2], e[3], e[4])
        else:
            for k, txt, ic, ind, chk in self._extra:
                if all(w in txt.lower() for w in words):
                    self._item(k, txt, ic, 0, chk, True)
            hits = [e for e in self._entries if all(w in e[1].lower() for w in words)]
            hits.sort(key=lambda e: (not e[1].split("/")[-1].lower().startswith(words[0]), e[1].lower()))
            for e in hits:
                self._item(e[0], e[1], e[2], 0, e[4])                   # the full path, so 'Albertsdal x 45/Perimeter wall' is clear
            if not hits:
                self._item("__new__:" + q.strip(), 'Create the label "%s"' % q.strip(), None, 0, None, True)
        for i in range(self.lst.count()):
            if self.lst.item(i).flags() & Qt.ItemFlag.ItemIsEnabled:
                self.lst.setCurrentRow(i)
                break

    def eventFilter(self, o, e):
        from PySide6.QtCore import QEvent
        if o is self.find and e.type() == QEvent.Type.KeyPress and e.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up, Qt.Key.Key_PageDown, Qt.Key.Key_PageUp):
            self.lst.setFocus()
            self.lst.keyPressEvent(e)
            return True
        return False

    def _enter(self):
        it = self.lst.currentItem()
        if it is not None:
            self._click(it)

    def _click(self, it):
        k = it.data(Qt.ItemDataRole.UserRole)
        if k is None:
            return
        self.close()
        QTimer.singleShot(0, lambda: self._picked(k))

    def popup(self, at):
        scr = QApplication.screenAt(at) or QApplication.primaryScreen()
        g = scr.availableGeometry()
        x = min(max(g.left(), at.x()), g.right() - self.width())
        y = min(max(g.top(), at.y()), g.bottom() - self.height())
        self.move(x, y)
        self.show()
        self.find.setFocus()


class MailCompose(_QD):
    """New email, reply, reply to all or forward, with my signature. Sends through the Gmail account that is signed in."""
    _prog = _Signal(int, str)

    def __init__(self, page, to="", cc="", subject="", html_body="", in_reply_to="", references="", thread_id="", quote=None):
        super().__init__(page)
        self.page, self.S = page, page.S
        self.quote, self._qw = quote, 0
        self.in_reply_to, self.references, self.thread_id = in_reply_to, references, thread_id
        self.files = []
        self.setWindowTitle("New message")
        self.resize(760, 640)
        # a rounded window like the rest of the program: no Windows frame, our own title bar, the corners drawn by the program
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAcceptDrops(True)
        try:
            _bg, _tx, _mu, _bd = palette_for(page.is_light())
        except Exception:
            _bg, _tx, _mu, _bd = "#1b1f26", "#e8eaed", "#8a9099", "#3a4150"
        _outer = _VB(self)
        _outer.setContentsMargins(2, 2, 2, 2)
        self._frame = _QF()
        self._frame.setObjectName("mcFrame")
        self._frame.setStyleSheet("#mcFrame{background:%s;border:1px solid %s;border-radius:14px;}" % (_bg, _bd))
        _outer.addWidget(self._frame)
        v = _VB(self._frame)
        v.setContentsMargins(14, 8, 14, 12)
        self._hdr = _HB()
        _tl = _QL("New message")
        _tl.setStyleSheet("font-weight:700;color:%s;" % _tx)
        _tl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        _xb = _QPB("\u00d7")
        _xb.setFixedSize(30, 26)
        _xb.setStyleSheet("QPushButton{font-size:18px;font-weight:700;border-radius:8px;color:%s;background:transparent;border:none;}QPushButton:hover{background:%s;}" % (_tx, _bd))   # the colour is set: in light mode the x was drawn in the button colour and vanished
        _xb.setFlat(True)
        _xb.setToolTip("Close (Esc)")
        _xb.clicked.connect(self.reject)
        self._hdr.addWidget(_tl)
        self._hdr.addStretch(1)
        self._hdr.addWidget(_xb)
        v.addLayout(self._hdr)
        g = {}
        import chips as _chips
        for key, lab in (("to", "To"), ("cc", "Cc"), ("bcc", "Bcc"), ("subject", "Subject")):
            row = _HB()
            l = _QL(lab)
            l.setFixedWidth(60)
            e = _QLE() if key == "subject" else _chips.AddressChips()           # addresses as pebbles, like Gmail
            row.addWidget(l)
            row.addWidget(e, 1)
            v.addLayout(row)
            g[key] = (l, e)
        self.to, self.cc, self.bcc, self.subject = (g[k][1] for k in ("to", "cc", "bcc", "subject"))
        self.to.setText(to)
        self.cc.setText(cc)
        self.subject.setText(subject)
        for k in ("cc", "bcc"):
            if not (cc if k == "cc" else ""):
                g[k][0].hide()
                g[k][1].hide()
        self._extra = g
        try:
            for le in (self.to, self.cc, self.bcc):
                le.contacts(page.get_M)
        except Exception:
            pass
        bar = _HB()
        self.bcc_btn = _QPB("Cc / Bcc")
        self.bcc_btn.clicked.connect(self._show_cc)
        att = _QPB("Attach files...")
        att.clicked.connect(self._attach)
        pst = _QPB("Paste picture")
        pst.setToolTip("Paste a screenshot you copied (Win+Shift+S, then mark it up): it goes into the message. Ctrl+V in the message does the same.")
        pst.clicked.connect(self._paste_pic)
        self.sig = _QCheck("Add my signature")
        self.sig.setChecked(True)
        bar.addWidget(self.bcc_btn)
        bar.addWidget(att)
        bar.addWidget(pst)
        bar.addWidget(self.sig)
        from PySide6.QtWidgets import QComboBox as _QCB
        self.sig_pick = _QCB()
        self.sig_pick.setToolTip("Which signature goes at the end of this email")
        self.sig_pick.setMinimumWidth(190)
        self.sig_edit = _QPB("Edit signature")
        self.sig_edit.setToolTip("Change your signature here: name, position, phone, email and photo")
        self.sig_edit.clicked.connect(self._sig_edit_menu)
        self._sig_fill("default")
        self.sig_pick.activated.connect(self._sig_changed)
        self.sig.toggled.connect(self.sig_pick.setEnabled)
        bar.addWidget(self.sig_pick)
        bar.addWidget(self.sig_edit)
        from writing_tools import WritingTools
        self.wt = WritingTools(self, self.S, lambda: self.page.get_M().save_settings(), self.body_text, self.body_set, lambda t: self.status.setText(t),
                               insert_text=lambda t: self.body.insertPlainText(t), get_to=lambda: self.to.text(), set_to=lambda t: self.to.setText(t),
                               get_subject=lambda: self.subject.text(), set_subject=lambda t: self.subject.setText(t),
                               has_pics=lambda: bool(self.body.pics), edit=lambda: getattr(self, "body", None))
        self.ai_btn, self.mic_btn = self.wt.ai_btn, self.wt.mic_btn
        bar.addWidget(self.ai_btn)
        bar.addWidget(self.mic_btn)
        bar.addWidget(self.wt.voice_box)
        bar.addStretch(1)
        v.addLayout(bar)
        self.vbar = self.wt.vbar
        if self.vbar is not None:
            v.addWidget(self.vbar)
        self.att_lbl = _QL("")
        self.att_lbl.setWordWrap(True)
        v.addWidget(self.att_lbl)
        self.body = MailBody()
        self.body.setAcceptRichText(True)
        self.body.files_dropped.connect(self.add_files)
        if self.S.get("mail_spell", True):
            self.body.enable_spell(lambda: set(self.S.get("mail_dict") or ()), self._add_dict_word)
        if html_body:
            self.body.setStyleSheet("QTextEdit{background:#ffffff;color:#202124;border:1px solid #d9dde2;border-radius:8px;padding:6px;}")   # a quoted email is drawn on white: typed text is dark on it
            self.body.setHtml(html_body)
            from PySide6.QtGui import QTextCursor as _TC
            self.body.moveCursor(_TC.MoveOperation.Start)
        if quote:
            # a reply: my own empty pane on top, the original email below it, drawn exactly as in the reading view (logo, rounded boxes)
            from PySide6.QtWidgets import QSplitter as _SP
            self.body.setStyleSheet("QTextEdit{background:#ffffff;color:#202124;border:1px solid #d9dde2;border-radius:8px;padding:6px;}")
            self.body.setPlaceholderText("Type your reply here")
            sp = _SP(Qt.Orientation.Vertical)
            sp.setChildrenCollapsible(False)
            sp.addWidget(self.body)
            host = QWidget()
            hv = _VB(host)
            hv.setContentsMargins(0, 0, 0, 0)
            self.quote_lbl = _QL(quote["head_html"])
            self.quote_lbl.setTextFormat(Qt.TextFormat.RichText)
            self.quote_lbl.setWordWrap(True)
            self.quote_lbl.setStyleSheet("color:#8a9099;")
            hv.addWidget(self.quote_lbl)
            self.qv = QTextBrowser()
            self.qv.setOpenLinks(False)
            self.qv.setStyleSheet("QTextBrowser{background:#ffffff;color:#202124;border:1px solid #d9dde2;border-radius:8px;padding:6px;}")
            hv.addWidget(self.qv, 1)
            sp.addWidget(host)
            sp.setStretchFactor(0, 1)
            sp.setStretchFactor(1, 3)
            sp.setSizes([170, 430])
            v.addWidget(sp, 1)
            self._rq = QTimer(self)
            self._rq.setSingleShot(True)
            self._rq.setInterval(150)
            self._rq.timeout.connect(self._requote)
        else:
            v.addWidget(self.body, 1)
        from format_bar import FormatBar
        self.fmt = FormatBar(self.body)                      # bold, italic, underline, highlight, lists, emoji ... as in Gmail
        v.addWidget(self.fmt)
        self.status = _QL("")
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        from PySide6.QtWidgets import QProgressBar as _QPBar
        self.prog = _QPBar()
        self.prog.setRange(0, 100)
        self.prog.setTextVisible(True)
        self.prog.setFixedHeight(22)
        self.prog.setStyleSheet("QProgressBar{border:1px solid #3a4150;border-radius:11px;text-align:center;background:#1b1f26;color:#ffffff;}QProgressBar::chunk{background:#4aa3df;border-radius:10px;}")
        self.prog.setVisible(False)
        self._prog.connect(self._prog_show_pct)
        v.addWidget(self.prog)
        row = _HB()
        self.send_btn = _QPB("Send")
        self.send_btn.setStyleSheet("QPushButton{background:#4aa3df;color:#ffffff;font-weight:700;padding:8px 26px;border-radius:6px;}")
        self.send_btn.clicked.connect(self._send)
        cl = _QPB("Discard")
        cl.clicked.connect(self.reject)
        row.addWidget(self.send_btn)
        self.later_btn = _QPB("Send later  \u25be")
        self.later_btn.setToolTip("Choose a day and time: the program sends this email then")
        self.later_btn.clicked.connect(self._later_menu)
        row.addWidget(self.later_btn)
        row.addWidget(cl)
        row.addStretch(1)
        from PySide6.QtWidgets import QSizeGrip as _SG
        row.addWidget(_SG(self), 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight)
        v.addLayout(row)
        for le_ in self.findChildren(_QLE):
            le_.setAcceptDrops(False)                                  # a file dropped on the To / Subject line goes to the window, which attaches it
        self._drop = _QL("Drop the files here to attach them to this email", self._frame)
        self._drop.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._drop.setStyleSheet("QLabel{background:rgba(74,163,223,60);color:%s;border:2px dashed #4aa3df;border-radius:14px;font-size:18px;font-weight:700;}" % _tx)
        self._drop.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._drop.hide()
        (self.body if (html_body or quote) else self.subject if to else self.to).setFocus()      # a reply starts in the empty pane above the quote

    # ---- window: dragged by its top bar, centred on the program, files dropped on it are attached
    def mousePressEvent(self, e):
        try:
            if e.button() == Qt.MouseButton.LeftButton and e.position().y() < 46 and self.windowHandle():
                self.windowHandle().startSystemMove()
                return
        except Exception:
            pass
        super().mousePressEvent(e)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and any(u.toLocalFile() for u in e.mimeData().urls()):
            e.acceptProposedAction()
            self._drop.setGeometry(self._frame.rect())
            self._drop.raise_()
            self._drop.show()
            return
        super().dragEnterEvent(e)

    def dragLeaveEvent(self, e):
        self._drop.hide()
        super().dragLeaveEvent(e)

    def dropEvent(self, e):
        self._drop.hide()
        fl = [u.toLocalFile() for u in e.mimeData().urls() if u.toLocalFile()] if e.mimeData().hasUrls() else []
        if fl:
            e.acceptProposedAction()
            self.add_files(fl)
            return
        super().dropEvent(e)

    def add_files(self, fs):
        """Files (any kind: zip, video, PDF, pictures ...) dropped on the window, pasted or chosen with Attach files are added to the email."""
        self._drop.hide()
        added, skipped = [], []
        for f in fs:
            if os.path.isdir(f):
                skipped.append(os.path.basename(f))                 # a folder cannot be attached: put it in a zip first
            elif f not in self.files:
                self.files.append(f)
                added.append(f)
        self._att_show()
        msg = ""
        if skipped:
            msg = "A folder cannot be attached (%s): zip it first, then drop the zip." % ", ".join(skipped[:3])
        try:
            tot = sum(os.path.getsize(f) for f in self.files)
            if tot > 20 * 1048576:
                msg = (msg + " " if msg else "") + "Together these are %.0f MB: Gmail only delivers emails up to about 25 MB. Send big files as a link instead." % (tot / 1048576.0)
        except Exception:
            pass
        self.status.setText(msg)

    def _att_show(self):
        def size(f):
            try:
                n = os.path.getsize(f)
            except Exception:
                return ""
            return ("%.1f MB" % (n / 1048576.0)) if n >= 1048576 else ("%d KB" % max(1, n // 1024))
        if not self.files:
            self.att_lbl.setText("")
            return
        self.att_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.att_lbl.setText("Attached: " + "  ".join("%s (%s) <a href='x:%d' style='color:#ff4056;text-decoration:none;font-weight:700'>&nbsp;\u00d7&nbsp;</a>" % (_html.escape(os.path.basename(f)), size(f), i) for i, f in enumerate(self.files)))
        if not getattr(self, "_att_wired", False):
            self._att_wired = True
            self.att_lbl.linkActivated.connect(lambda h: (self.files.pop(int(h[2:])) if h.startswith("x:") and int(h[2:]) < len(self.files) else None, self._att_show()))

    def showEvent(self, e):
        super().showEvent(e)
        if not getattr(self, "_centred", False):
            self._centred = True
            try:
                w = self.page.window()
                g = w.frameGeometry()
                self.move(g.x() + max(0, (g.width() - self.width()) // 2), g.y() + max(0, (g.height() - self.height()) // 3))
            except Exception:
                pass
        if self.quote:
            self._requote()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.quote and self.isVisible():
            self._rq.start()                                          # the quote is laid out again once the resizing stops, not at every step

    def _requote(self):
        q = self.quote
        w = max(320, self.qv.viewport().width() - 24)
        if not q or abs(w - self._qw) < 30:
            return
        self._qw = w
        self.qv.setHtml(mail_fix_images(q["html"], self.qv.document(), q["inline"], bool(self.S.get("mail_images")), w))

    # ---- the signature chooser
    def _sig_fill(self, select):
        self.sig_pick.blockSignals(True)
        self.sig_pick.clear()
        for label, key in self.page._sig_options():
            self.sig_pick.addItem(label, key)
        self.sig_pick.addItem("New signature...", "new")
        i = self.sig_pick.findData(select)
        self.sig_pick.setCurrentIndex(max(0, i))
        self.sig_pick.blockSignals(False)
        self._sig_key = self.sig_pick.currentData()
        self.sig_edit.setVisible(str(self._sig_key) == "default" or str(self._sig_key).startswith("p:"))

    def _sig_changed(self, _i=0):
        key = self.sig_pick.currentData()
        if key == "new":
            made = self.page._sig_new(self)
            self._sig_fill(made or self._sig_key)
            return
        self._sig_key = key
        self.sig_edit.setVisible(str(key) == "default" or str(key).startswith("p:"))

    def _sig_edit_menu(self):
        from PySide6.QtWidgets import QMenu
        key = str(self._sig_key)
        if key == "default":
            self.page._sig_edit_account(self)                       # your name, position, phone, email and photo, right here
            return
        if not key.startswith("p:"):
            return
        m = QMenu(self)
        m.addAction("Change this signature...", lambda: (self.page._sig_new(self, key), self._sig_fill(key)))
        m.addAction("Delete this signature", lambda: (self.page._sig_delete(key), self._sig_fill("default")))
        m.exec(self.sig_edit.mapToGlobal(self.sig_edit.rect().bottomLeft()))

    def _sig_source(self):
        return self.page._sig_view(self._sig_key, self.S)

    def _missing_attachment(self):
        """True when the text says something is attached and nothing is: no file, no pasted picture."""
        txt = (self.body.toPlainText() + " " + self.subject.text()).strip()
        return bool(MAIL_ATTACH_WORDS.search(txt)) and not self.files and not self.body.pics

    def _confirm_attach(self):
        """Asked before sending: False when the person wants to go back and attach something."""
        from PySide6.QtWidgets import QMessageBox
        b = QMessageBox(self)
        b.setWindowTitle("Nothing attached")
        b.setText("You wrote that something is attached, but this email has no attachment (aangeheg / attached).")
        att = b.addButton("Attach a file...", QMessageBox.ButtonRole.AcceptRole)
        anyway = b.addButton("Send anyway", QMessageBox.ButtonRole.DestructiveRole)
        b.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        b.exec()
        if b.clickedButton() is att:
            self._attach()
        return b.clickedButton() is anyway

    def body_text(self):
        return self.body.toPlainText()

    def body_set(self, t):
        self.body.setPlainText(t)

    def _add_dict_word(self, w):
        lst = list(self.S.get("mail_dict") or ())
        if w not in lst:
            lst.append(w)
            self.S["mail_dict"] = lst
            try:
                self.page.get_M().save_settings()
            except Exception:
                pass

    def _show_cc(self):
        for k in ("cc", "bcc"):
            self._extra[k][0].show()
            self._extra[k][1].show()
        self.bcc_btn.hide()

    def _paste_pic(self):
        self.body.setFocus()
        if not self.body.paste_picture():
            self.status.setText("There is no picture on the clipboard. Copy a screenshot first (Win+Shift+S), then press this again.")
        else:
            self.status.setText("")

    def _attach(self):
        start = ""
        try:                                                        # starts in the open project's documents, when it has them
            import project_docs as _pd
            h_ = self.page.host
            r_ = _pd.root_for(h_, self.page.get_M().SETTINGS) if getattr(h_, "current_file", None) else ""
            start = r_ if r_ and os.path.isdir(r_) else ""
        except Exception:
            start = ""
        fs, _ = _QFD.getOpenFileNames(self, "Attach files", start)
        if fs:
            self.add_files(fs)

    def build(self):
        q = self.quote
        extra = {}
        if q:
            qp = q["plain"] or _html.unescape(re.sub(r"(?is)<(br|/p|/div|/tr)\b[^>]*>", "\n", re.sub(r"(?is)<(style|script)\b.*?</\1>", "", q["html"])))
            qp = re.sub(r"<[^>]+>", "", qp)
            extra = dict(quote_html="<br><div style='color:#5f6368;font-family:Arial,sans-serif;font-size:13px'>%s</div><blockquote style='margin:0 0 0 8px;border-left:2px solid #bbb;padding-left:10px'>%s</blockquote>" % (q["head_html"], q["html"]),
                         quote_plain="\n\n" + q["head_plain"] + "\n" + "\n".join("> " + x for x in qp.strip().splitlines()),
                         quote_inline=q["inline"])
        html, used = self._html(), {}
        for nm, png in self.body.pics.items():                        # pasted pictures become inline pictures of the email (cid), only those still in the text
            if re.search(r"src=[\"']%s[\"']" % re.escape(nm), html):
                cid = "mcppaste-" + nm.replace(".png", "")
                html = re.sub(r"src=([\"'])%s\1" % re.escape(nm), 'src="cid:%s"' % cid, html)
                used[cid] = png
        return mail_compose(self.S, self.to.text().strip(), self.cc.text().strip(), self.bcc.text().strip(), self.subject.text().strip(),
                            html, self.body.toPlainText(), self.files, self.in_reply_to, self.references, self.sig.isChecked(), pics=used, sig_S=self._sig_source(), **extra)

    def _html(self):
        h = self.body.toHtml()
        m = re.search(r"<body[^>]*>(.*)</body>", h, re.S | re.I)
        return m.group(1) if m else h

    def _send(self):
        if not self.to.text().strip():
            self.status.setText("Type who it is for in To.")
            return
        if self._missing_attachment() and not self._confirm_attach():
            return
        try:
            msg = self.build()
        except Exception as e:
            self.status.setText(str(e))
            return
        self.send_btn.setEnabled(False)
        size = len(bytes(msg))
        self._tot = ("%.1f MB" % (size / 1048576.0)) if size >= 1048576 else ("%d KB" % max(1, size // 1024))
        self._prog_show(3, "Preparing the email (%s)..." % self._tot)

        def progress(f, what):
            try:
                self._prog.emit(int(8 + 87 * max(0.0, min(1.0, f))) if what == "Sending" else 96, ("Sending... %s" % self._tot) if what == "Sending" else what + "...")
            except RuntimeError:
                pass

        def work():
            from register_ext import deliver
            deliver(self.S, msg, thread_id=self.thread_id, progress=progress)
            return True
        self.page.run(work, self._sent)

    def _later_menu(self):
        from PySide6.QtWidgets import QMenu
        m = QMenu(self)
        for label, dt in mail_schedule_presets(_dt.datetime.now()):
            m.addAction(label, lambda dt=dt: self._schedule(dt.timestamp()))
        m.addSeparator()
        m.addAction("Pick a day and time...", self._schedule_pick)
        m.exec(self.later_btn.mapToGlobal(self.later_btn.rect().topLeft()))

    def _schedule_pick(self):
        d = MailSchedulePick(self)
        if d.exec():
            self._schedule(d.when())

    def _schedule(self, when):
        """Keep the finished email until its time: it is saved on this computer and the program sends it then."""
        if not self.to.text().strip():
            self.status.setText("Type who it is for in To.")
            return
        if self._missing_attachment() and not self._confirm_attach():
            return
        try:
            msg = self.build()
        except Exception as e:
            self.status.setText(str(e))
            return
        try:
            self.page._sched_add(msg, when, self.thread_id)
        except Exception as e:
            self.status.setText("It could not be scheduled: %s" % e)
            return
        self.accept()
        self.page.say("Scheduled for %s. It is sent by itself then (the program must be open)." % _dt.datetime.fromtimestamp(when).strftime("%a %d %b at %H:%M"))

    def _prog_show_pct(self, pct, text):
        self._prog_show(pct, text)

    def _prog_show(self, pct, text):
        self.prog.setVisible(True)
        self.prog.setValue(pct)
        self.prog.setFormat("%s   %d%%" % (text, pct))

    def _sent(self, ok, err):
        if err:
            self.send_btn.setEnabled(True)
            self.prog.setVisible(False)
            self.status.setText("Not sent: %s" % err)
            return
        self._prog_show(100, "Sent")
        self.accept()
        self.page.say("Sent.")
        self.page.after_send()


class MailPulse(_QW):
    """Shown while a conversation opens: the mail icon of the home screen, still, with rings that pulse out from it."""

    def __init__(self, col="#4aa3df", parent=None):
        super().__init__(parent)
        self._col = QColor(col)
        self._t = 0.0
        self.setFixedSize(180, 180)
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(1500)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._tick)
        self._anim.start()

    def _tick(self, v):
        self._t = float(v)
        self.update()

    def hideEvent(self, e):
        self._anim.stop()
        super().hideEvent(e)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = self.rect().center()
        for k in range(3):                                       # three rings, one third of a cycle apart
            t = (self._t + k / 3.0) % 1.0
            r = 28 + 62 * t
            col = QColor(self._col)
            col.setAlphaF(0.55 * (1.0 - t) ** 1.6)
            p.setPen(QPen(col, 2.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(c.x(), c.y()), r, r)
        w, h = 46.0, 32.0                                         # the envelope
        x, y = c.x() - w / 2, c.y() - h / 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._col)
        p.drawRoundedRect(QRectF(x, y, w, h), 6, 6)
        pen = QPen(QColor("#ffffff"), 2.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.drawLine(QPointF(x + 6, y + 8), QPointF(c.x(), y + h * 0.58))
        p.drawLine(QPointF(c.x(), y + h * 0.58), QPointF(x + w - 6, y + 8))
        p.end()


MAIL_ACC_COLS = ("#4aa3df", "#e2a93f", "#55b57a", "#a587e0", "#d9628f", "#f0795a", "#36b3a6", "#c08e5c")


MAIL_DRAG = "application/x-mcp-mail-threads"


class _MailDragList(_QLW):
    """The conversation list: pick a row up (or several ticked ones) and the row follows the pointer as a see-through ghost, to be dropped on a folder or label."""

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.setDragEnabled(True)
        self.setDragDropMode(_AIV.DragDropMode.DragOnly)
        self.setDefaultDropAction(Qt.DropAction.CopyAction)
        self.setMouseTracking(True)
        self._hov = ("", "")

    def mouseMoveEvent(self, e):
        super().mouseMoveEvent(e)
        try:
            pos = e.position().toPoint()
            it = self.itemAt(pos)
            hit = ("", None)
            if it is not None and it.data(ROLE_ATTS):
                dg = self.itemDelegate()
                hit = dg.chip_at(self.indexFromItem(it), self.visualItemRect(it), pos)
            key = (it.data(ROLE_THREAD) if it is not None else "", hit[0])
            if key != self._hov:
                self._hov = key
                self.page._chip_hover(it.data(ROLE_THREAD) if it is not None else "", hit[0], hit[1], self)
        except Exception:
            pass

    def leaveEvent(self, e):
        super().leaveEvent(e)
        self._hov = ("", "")
        try:
            self.page._chip_hover("", "", None, self)
        except Exception:
            pass

    def startDrag(self, actions):
        from PySide6.QtCore import QMimeData
        from PySide6.QtGui import QDrag
        it = self.currentItem() or (self.selectedItems() or [None])[0]
        if it is None:
            return
        ids = self.page.checked_ids() if it.data(ROLE_CHECK) else [it.data(ROLE_THREAD)]
        ids = [t for t in ids if t]
        if not ids:
            return
        rect = self.visualItemRect(it)
        src = self.viewport().grab(rect)
        d = src.devicePixelRatio() or 1.0
        gh = QPixmap(src.size())
        gh.setDevicePixelRatio(d)
        gh.fill(Qt.GlobalColor.transparent)
        p = QPainter(gh)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setOpacity(0.62)                                          # the ghost: the row itself, see-through
        p.drawPixmap(0, 0, src)
        p.setOpacity(1.0)
        p.setPen(QPen(QColor(self.page._accent()), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(1, 1, rect.width() - 2, rect.height() - 2), 8, 8)
        if len(ids) > 1:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(self.page._accent()))
            p.drawEllipse(QRectF(rect.width() - 30, 2, 26, 26))
            p.setPen(QColor("#ffffff"))
            p.drawText(QRectF(rect.width() - 30, 2, 26, 26), Qt.AlignmentFlag.AlignCenter, str(len(ids)))
        p.end()
        mime = QMimeData()
        mime.setData(MAIL_DRAG, ",".join(ids).encode("utf-8"))
        mime.setText(it.data(ROLE_SUBJECT) or "")
        dr = QDrag(self)
        dr.setMimeData(mime)
        dr.setPixmap(gh)
        dr.setHotSpot(self.viewport().mapFromGlobal(QCursor.pos()) - rect.topLeft())
        dr.exec(Qt.DropAction.CopyAction)
        self.page._drag_end()


class _MailDropSide(_QLW):
    """The folders and labels: they light up under a dragged email and take it when it is let go."""

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setDropIndicatorShown(False)
        self._hl = None

    def _clear_hl(self):
        if self._hl is not None:
            try:
                self._hl.setBackground(QBrush())
            except RuntimeError:
                pass
            self._hl = None

    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(MAIL_DRAG):
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        it = self.itemAt(e.position().toPoint())
        plan = self.page._drop_plan(it) if it is not None and e.mimeData().hasFormat(MAIL_DRAG) else None
        if it is not self._hl:
            self._clear_hl()
        if plan is None:
            e.ignore()
            return
        if it is not self._hl:
            c = QColor(self.page._accent())
            c.setAlpha(70)
            it.setBackground(QBrush(c))
            self._hl = it
        e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self._clear_hl()
        super().dragLeaveEvent(e)

    def dropEvent(self, e):
        it = self.itemAt(e.position().toPoint())
        self._clear_hl()
        if it is None or not e.mimeData().hasFormat(MAIL_DRAG):
            e.ignore()
            return
        ids = bytes(e.mimeData().data(MAIL_DRAG)).decode("utf-8").split(",")
        e.acceptProposedAction()
        self.page._drop_on(it, [t for t in ids if t])


class _SmoothWheel(QObject):
    """Mouse-wheel scrolling that glides: each notch moves the page a set distance with an ease-out, and notches that come quickly add up instead of jumping.
    A touchpad already scrolls smoothly and is left alone."""
    STEP = 96                                                     # pixels for one notch of the wheel

    def __init__(self, area):
        super().__init__(area)
        self.area = area
        self.sb = area.verticalScrollBar()
        self.target = 0.0
        self.an = QVariantAnimation(self)
        self.an.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.an.setDuration(230)
        self.an.valueChanged.connect(lambda v: self.sb.setValue(int(round(float(v)))))
        area.viewport().installEventFilter(self)

    def eventFilter(self, o, e):
        if e.type() != QEvent.Type.Wheel or (e.modifiers() & Qt.KeyboardModifier.ControlModifier) or not e.pixelDelta().isNull():
            return False
        dy = e.angleDelta().y()
        if not dy or self.sb.maximum() <= self.sb.minimum():
            return False
        base = self.target if self.an.state() == QVariantAnimation.State.Running else float(self.sb.value())
        self.target = max(float(self.sb.minimum()), min(float(self.sb.maximum()), base - dy / 120.0 * self.STEP))
        self.an.stop()
        self.an.setStartValue(float(self.sb.value()))
        self.an.setEndValue(self.target)
        self.an.start()
        e.accept()
        return True


class MailAcct:
    """The settings as one Gmail account of the Mail tab sees them: that account's own sign-in, address and change marker; everything else is shared.
    The main account (the one the rest of the program uses) is passed straight through, so nothing changes for it."""
    OWN = {"google_refresh": "refresh", "gmail_modify": "modify", "gmail_read": "read", "mail_address": "address", "mail_notify_hid": "hid"}
    IMAP_OWN = ("imap_host", "imap_port", "imap_security", "imap_user", "imap_pass", "smtp_host", "smtp_port", "smtp_security", "smtp_user", "smtp_pass")

    def __init__(self, G, acct=None):
        self.G, self.a = G, acct

    def _imap(self):
        return self.a is not None and not self.a.get("main") and self.a.get("kind") == "imap"

    SIG_KEYS = ("sig_name", "sig_role", "sig_phone", "sig_email", "sig_photo", "sig_company")

    def _sig(self):
        return self.a is not None and not self.a.get("main") and bool(self.a.get("sig"))

    def _own(self, k):
        if k in self.SIG_KEYS:
            return self._sig()
        return self.a is not None and not self.a.get("main") and (k in self.OWN or (k in self.IMAP_OWN and self._imap()))

    def _store(self, k):
        return self.a["sig"] if k in self.SIG_KEYS else self.a

    def _acct_addr(self):
        return str(self.a.get("address") or "") if (self.a is not None and not self.a.get("main")) else ""

    def get(self, k, d=None):
        if self._own(k):
            v = self._store(k).get(self.OWN.get(k, k))
            if k == "sig_email" and not v and self._acct_addr():
                return self._acct_addr()                       # an account of its own signs with its own address, never the main account's
            return d if v is None else v
        if k == "sig_email" and self._acct_addr():
            return self._acct_addr()
        if self._imap():
            if k == "mail_provider":
                return "smtp"
            if k in ("gmail_modify", "gmail_read"):
                return True
            if k == "imap_host":
                return self.a.get("imap_host")
        if k == "mail_provider" and self.a is not None and not self.a.get("main"):
            return "gmail"
        return self.G.get(k, d)

    def __getitem__(self, k):
        v = self.get(k, None)
        if v is None:
            raise KeyError(k)
        return v

    def __setitem__(self, k, v):
        if self._own(k):
            self._store(k)[self.OWN.get(k, k)] = v
        else:
            self.G[k] = v

    def __contains__(self, k):
        return self.get(k, None) is not None

    def setdefault(self, k, d=None):
        if k not in self:
            self[k] = d
        return self.get(k)

    def pop(self, k, d=None):
        v = self.get(k, d)
        if self._own(k):
            self._store(k).pop(self.OWN.get(k, k), None)
        else:
            self.G.pop(k, None)
        return v


class ImapAccountDialog(_QD):
    """Add an email account that is not Gmail (your own domain, Outlook, Yahoo, iCloud ...): address + password, the servers are found automatically."""
    prog = _Signal(str)
    fin = _Signal(bool, str, object)

    def __init__(self, parent, existing=None):
        super().__init__(parent)
        self.setWindowTitle("Add an email account")
        self.setMinimumWidth(560)
        self.cfg = None
        self._closed = False
        v = _VB(self)
        intro = _QL("<h3>Add another email account</h3>Type the address and password of the mailbox (for example <i>you@yourcompany.co.za</i>). "
                    "The program finds the mail server by itself and shows this mailbox next to your Gmail ones.")
        intro.setWordWrap(True)
        v.addWidget(intro)
        self.addr = _QLE()
        self.addr.setPlaceholderText("name@yourdomain.co.za")
        self.pw = _QLE()
        self.pw.setEchoMode(_QLE.EchoMode.Password)
        self.pw.setPlaceholderText("Email password (Yahoo, iCloud, Outlook: an app password)")
        v.addWidget(_QL("<b>Email address</b>"))
        v.addWidget(self.addr)
        v.addWidget(_QL("<b>Password</b>"))
        v.addWidget(self.pw)
        self.adv = _QCheck("Other ways to connect (type the servers by hand)")
        v.addWidget(self.adv)
        self.man = _QW()
        from PySide6.QtWidgets import QGridLayout as _QGL
        g = _QGL(self.man)
        g.setContentsMargins(0, 4, 0, 4)
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(6)
        g.setColumnStretch(0, 1)
        for c, t in enumerate(("Server", "Port", "Security")):
            g.addWidget(_QL("<b>%s</b>" % t), 0, c)
        self.f = {}
        r = 1
        for key, lab, ph in (("imap_host", "Incoming (IMAP)", "mail.yourdomain.co.za"), ("smtp_host", "Outgoing (SMTP)", "mail.yourdomain.co.za")):
            g.addWidget(_QL(lab), r, 0, 1, 3)
            e = _QLE()
            e.setPlaceholderText(ph)
            e.setMinimumHeight(30)
            pt = _QLE()
            pt.setFixedWidth(70)
            pt.setMinimumHeight(30)
            pt.setText("993" if key == "imap_host" else "465")
            sc = _QCombo()
            sc.addItems(["SSL", "STARTTLS", "None"])
            sc.setMinimumHeight(30)
            sc.setMinimumWidth(100)
            g.addWidget(e, r + 1, 0)
            g.addWidget(pt, r + 1, 1)
            g.addWidget(sc, r + 1, 2)
            self.f[key] = (e, pt, sc)
            r += 2
        g.addWidget(_QL("User name (only if it is not the email address)"), r, 0, 1, 3)
        self.user = _QLE()
        self.user.setMinimumHeight(30)
        g.addWidget(self.user, r + 1, 0, 1, 3)
        self.man.setVisible(False)
        self.adv.toggled.connect(self._toggle_man)
        v.addWidget(self.man)
        self.status = _QL("")
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        row = _HB()
        row.addStretch(1)
        self.go = _QPB("Connect")
        self.go.setDefault(True)
        cancel = _QPB("Cancel")
        row.addWidget(cancel)
        row.addWidget(self.go)
        v.addLayout(row)
        cancel.clicked.connect(self.reject)
        self.go.clicked.connect(self.connect_now)
        self.prog.connect(self.status.setText)
        self.fin.connect(self._finished)
        self.existing = existing

    def _toggle_man(self, on):
        self.man.setVisible(on)
        self.layout().activate()
        self.resize(self.width(), max(self.minimumSizeHint().height(), 120))
        self.adjustSize()

    def done(self, r):
        self._closed = True
        super().done(r)

    def _emit(self, sig, *a):
        try:
            if not self._closed:
                sig.emit(*a)
        except RuntimeError:
            pass

    def connect_now(self):
        import mail_autoconfig as ac
        addr, pw = self.addr.text().strip(), self.pw.text()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", addr):
            self.status.setText("Type the full email address first.")
            return
        if not pw:
            self.status.setText("Type the password first.")
            return
        dom = addr.split("@")[1].lower()
        if dom in ac.APP_PASSWORD_DOMAINS:
            pw = pw.replace(" ", "")
        if self.existing and addr.lower() in self.existing:
            self.status.setText("%s is already in the Mail tab." % addr)
            return
        manual = self.adv.isChecked() and self.f["imap_host"][0].text().strip()
        user = self.user.text().strip()
        self.go.setEnabled(False)
        self.status.setText("Connecting ...")
        fl = {k: (e.text().strip(), pt.text().strip(), sc.currentText()) for k, (e, pt, sc) in self.f.items()}

        def work():
            try:
                if manual:
                    h, p, sec = fl["imap_host"]
                    h = re.sub(r"^(?:imaps?|https?)://", "", h).strip("/ ")
                    if not re.fullmatch(r"\d{0,5}", p) or not re.fullmatch(r"\d{0,5}", fl["smtp_host"][1]):
                        raise RuntimeError("the port must be a number, like 993 or 465")
                    u = user or addr
                    r, why = __import__("mail_imap").test_login(h, int(p or 993), sec, u, pw)
                    if r != "ok":
                        raise RuntimeError("the incoming server %s did not accept the login (%s)" % (h, why or "refused"))
                    cfg = {"imap_host": h, "imap_port": int(p or 993), "imap_security": sec, "imap_user": u}
                    sh, sp, ss = fl["smtp_host"]
                    sh = re.sub(r"^(?:smtps?|https?)://", "", sh).strip("/ ") or re.sub(r"^imap\.", "smtp.", h)
                    if sh:
                        cfg.update({"smtp_host": sh, "smtp_port": int(sp or 465), "smtp_security": ss, "smtp_user": u})
                else:
                    cfg = ac.detect_imap(addr, pw, progress=lambda t: self._emit(self.prog, t))
                    try:
                        self._emit(self.prog, "Found the incoming server. Now looking for the outgoing server ...")
                        cfg.update(ac.detect(addr, pw, progress=lambda t: self._emit(self.prog, t)))
                    except Exception as e:
                        cfg["smtp_warning"] = str(e)
                cfg["imap_pass"] = pw
                cfg["smtp_pass"] = pw
                cfg["address"] = addr.lower()
                self._emit(self.fin, True, "", cfg)
            except Exception as e:
                self._emit(self.fin, False, str(e), None)
        _th.Thread(target=work, daemon=True).start()

    def _finished(self, ok, msg, cfg):
        self.go.setEnabled(True)
        if not ok:
            self.status.setText("Could not connect: " + msg + ("" if self.adv.isChecked() else "\nTick \"Other ways to connect\" and type the servers your email provider gave you."))
            return
        self.cfg = cfg
        self.accept()


class _AccTile(_QF):
    """One Gmail account as a square like the ones on the home screen: a coloured initial, the address and what is waiting; click to switch, right-click for more."""

    def __init__(self, letter, line1, line2, col, active, pal, click, menu=None, photo=None, drop=None):
        super().__init__()
        self._click, self._menu, self._drop, self._glow_col = click, menu, drop, col
        if drop:
            self.setAcceptDrops(True)                                 # an email dropped on this account moves there
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(54)
        self.setMinimumWidth(170)
        self.setObjectName("acctile")
        h = _HB(self)
        h.setContentsMargins(10, 6, 14, 6)
        h.setSpacing(10)
        sq = _QL(letter)
        sq.setFixedSize(34, 34)
        sq.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sq.setStyleSheet("background:%s;color:#ffffff;border-radius:9px;font-weight:800;font-size:16px;" % col)
        if photo is not None and not photo.isNull():
            d = _dpr()
            pm = QPixmap(int(34 * d), int(34 * d))
            pm.fill(Qt.GlobalColor.transparent)
            pp = QPainter(pm)
            pp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            pp.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            from PySide6.QtGui import QPainterPath as _QPP
            path = _QPP()
            path.addRoundedRect(0, 0, 34 * d, 34 * d, 9 * d, 9 * d)
            pp.setClipPath(path)
            pp.drawPixmap(0, 0, photo.scaled(int(34 * d), int(34 * d), Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation))
            pp.end()
            pm.setDevicePixelRatio(d)
            sq.setText("")
            sq.setPixmap(pm)
            sq.setStyleSheet("background:transparent;")
        sq.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lab = _QL("<b style='font-size:13px'>%s</b><br><span style='color:%s;font-size:11px'>%s</span>" % (_html.escape(line1), pal["muted"], _html.escape(line2)))
        lab.setTextFormat(Qt.TextFormat.RichText)
        lab.setStyleSheet("background:transparent;color:%s;" % pal["text"])
        lab.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        h.addWidget(sq)
        h.addWidget(lab, 1)
        import app_shell as _as
        bg = _as._mix(pal["rail"], col, 0.16) if active else pal["rail"]
        self.setStyleSheet("QFrame#acctile{background:%s;border:%s;border-radius:12px;} QFrame#acctile:hover{background:%s;}" % (
            bg, ("2px solid " + col) if active else ("1px solid " + pal["line"]), _as._mix(pal["hover"], col, 0.12)))
        self._base_ss = self.styleSheet()

    def _glow(self, on):
        c = QColor(self._glow_col)
        c.setAlpha(60)
        self.setStyleSheet(self._base_ss + ("QFrame#acctile{background:rgba(%d,%d,%d,60);border:2px dashed %s;}" % (c.red(), c.green(), c.blue(), self._glow_col) if on else ""))

    def dragEnterEvent(self, e):
        if self._drop and e.mimeData().hasFormat(MAIL_DRAG):
            self._glow(True)
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        if self._drop and e.mimeData().hasFormat(MAIL_DRAG):
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragLeaveEvent(self, e):
        self._glow(False)

    def dropEvent(self, e):
        self._glow(False)
        if not (self._drop and e.mimeData().hasFormat(MAIL_DRAG)):
            e.ignore()
            return
        ids = [t for t in bytes(e.mimeData().data(MAIL_DRAG)).decode("utf-8").split(",") if t]
        e.acceptProposedAction()
        self._drop(ids)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.RightButton and self._menu:
            self._menu(e.globalPosition().toPoint())
        elif e.button() == Qt.MouseButton.LeftButton:
            self._click()


class ToastIcon(_QW):
    """The animated picture on a pop-up. kind "mail": an envelope flies in, its flap opens, a letter rises out and a badge pops with the number of new emails.
    kind "order": a price tag (the Orders card's picture) drops in on its string, swings, rings and gets ticked, with the number of new orders."""

    def __init__(self, kind, color, count=1, urgent=False, size=64, bg="#1d2025", parent=None):
        super().__init__(parent)
        self.bg = bg
        from PySide6.QtCore import QVariantAnimation
        self.kind, self.col, self.count, self.urgent = kind, QColor(color), max(0, int(count)), bool(urgent)
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._T = 0.0
        self._len = 3.4 if urgent else 4.4
        self._an = QVariantAnimation(self)
        self._an.setStartValue(0.0)
        self._an.setEndValue(self._len)
        self._an.setDuration(int(self._len * 1000))
        self._an.setLoopCount(-1)
        self._an.valueChanged.connect(self._tick)
        self._an.start()

    def _tick(self, v):
        self._T = float(v)
        self.update()

    @staticmethod
    def _pg(T, a, b):
        return max(0.0, min(1.0, (T - a) / float(b - a)))

    @staticmethod
    def _back(x):
        s = 1.70158
        x -= 1.0
        return 1 + (s + 1) * x ** 3 + s * x ** 2

    @staticmethod
    def _cub(x):
        return 1 - (1 - x) ** 3

    @staticmethod
    def _bounce(x):
        n1, d1 = 7.5625, 2.75
        if x < 1 / d1:
            return n1 * x * x
        if x < 2 / d1:
            x -= 1.5 / d1
            return n1 * x * x + 0.75
        if x < 2.5 / d1:
            x -= 2.25 / d1
            return n1 * x * x + 0.9375
        x -= 2.625 / d1
        return n1 * x * x + 0.984375

    def _spark(self, p, cx, cy, r, a):
        if a <= 0 or r <= 0:
            return
        c = QColor("#ffffff")
        c.setAlphaF(max(0.0, min(1.0, a)))
        p.setPen(QPen(c, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(cx - r, cy), QPointF(cx + r, cy))
        p.drawLine(QPointF(cx, cy - r), QPointF(cx, cy + r))
        p.drawLine(QPointF(cx - r * .55, cy - r * .55), QPointF(cx + r * .55, cy + r * .55))
        p.drawLine(QPointF(cx - r * .55, cy + r * .55), QPointF(cx + r * .55, cy - r * .55))

    def _badge(self, p, cx, cy, pop):
        if pop <= 0:
            return
        r = 10.5 * pop
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#ff3b4d"))
        p.drawEllipse(QPointF(cx, cy), r, r)
        if pop > 0.6:
            f = p.font()
            f.setBold(True)
            f.setPixelSize(int(11 * min(1.0, pop)))
            p.setFont(f)
            p.setPen(QColor("#ffffff"))
            p.drawText(QRectF(cx - r, cy - r, 2 * r, 2 * r), Qt.AlignmentFlag.AlignCenter, str(min(self.count, 99)))

    def paintEvent(self, _e):
        import math
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(self.width() / 64.0, self.height() / 64.0)
        T, col, pg = self._T, self.col, self._pg
        g = QRadialGradient(QPointF(32, 34), 30)                          # the soft glow behind it, breathing
        gc = QColor(col)
        gc.setAlphaF(0.20 + 0.10 * math.sin(T * 2.4))
        g.setColorAt(0, gc)
        gc2 = QColor(col)
        gc2.setAlpha(0)
        g.setColorAt(1, gc2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(QPointF(32, 34), 30, 30)
        if self.kind == "mail":
            self._paint_mail(p, T, col, pg)
        elif self.kind == "project":
            self._paint_project(p, T, col, pg)
        else:
            self._paint_order(p, T, col, pg)

    def _line_pen(self, col, w=1.6):
        return QPen(col, w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)

    def _paint_mail(self, p, T, col, pg):
        """The Mail card's picture (thin line envelope, the program's icon style) that flies in, opens its flap and lifts a letter out."""
        k = self._back(pg(T, 0.0, 0.75))
        away = self._cub(pg(T, 3.7, 4.3))
        ping = pg(T, 0.55, 1.4)
        if 0 < ping < 1:
            c = QColor(col)
            c.setAlphaF(0.5 * (1 - ping))
            p.setPen(QPen(c, 1.6))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(32, 36), 14 + 20 * ping, 14 + 20 * ping)
        fo = self._cub(pg(T, 0.85, 1.35)) * (1 - self._cub(pg(T, 3.3, 3.75)))
        lt = self._cub(pg(T, 1.3, 2.0)) * (1 - self._cub(pg(T, 3.2, 3.7)))
        bg = QColor(self.bg)
        p.save()
        p.translate(32 + (1 - k) * -30 + away * 40, 36 + (1 - k) * -34 - away * 6)
        p.rotate((1 - k) * -22)
        sc = max(0.05, 0.3 + 0.7 * k) * (1 - 0.6 * away) * 2.0
        p.scale(sc, sc)
        p.translate(-12, -12)
        pen = self._line_pen(col)
        p.setPen(pen)
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(3, 5, 18, 14), 2, 2)                                   # the back
        apex = 13 - 12 * fo
        if fo > 0.02:                                                                    # the open flap
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPolyline([QPointF(3.5, 7), QPointF(12, apex), QPointF(20.5, 7)])
        ly = 11 - 8.5 * lt                                                               # the letter, rising out
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(6.5, ly, 11, 9), 1, 1)
        p.setPen(self._line_pen(col, 1.1))
        p.drawLine(QPointF(8.7, ly + 3), QPointF(15.3, ly + 3))
        p.drawLine(QPointF(8.7, ly + 5.6), QPointF(13.2, ly + 5.6))
        poly = QPainterPath()
        poly.moveTo(3, 7.2)
        poly.lineTo(12, 13)
        poly.lineTo(21, 7.2)
        poly.lineTo(21, 19)
        poly.lineTo(3, 19)
        poly.closeSubpath()
        rr = QPainterPath()
        rr.addRoundedRect(QRectF(3, 5, 18, 14), 2, 2)
        pocket = rr.intersected(poly)
        p.setBrush(bg)
        p.setPen(self._line_pen(col))
        p.drawPath(pocket)                                                               # the front pocket hides the letter's foot
        p.restore()
        self._badge(p, 51, 14, self._back(pg(T, 1.9, 2.4)) * (1 - away))
        for sx, sy, t0 in ((10, 14, 2.3), (54, 44, 2.7), (14, 52, 3.0)):
            ph = (T - t0) % 1.4
            if T > t0 and ph < 0.7 and away < 0.2:
                self._spark(p, sx, sy, 3 + 3 * math.sin(ph / 0.7 * math.pi), math.sin(ph / 0.7 * math.pi))

    def _paint_project(self, p, T, col, pg):
        """A clipboard that drops in, then its to-do lines are ticked one by one (urgent: red, with a shaking exclamation mark) and a badge pops with the count."""
        k = self._bounce(pg(T, 0.0, 0.8))
        away = self._cub(pg(T, 3.7, 4.2)) if not self.urgent else self._cub(pg(T, 2.9, 3.3))
        ping = pg(T, 0.55, 1.3)
        if 0 < ping < 1:
            c = QColor(col)
            c.setAlphaF(0.55 * (1 - ping))
            p.setPen(QPen(c, 1.8))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(32, 36), 12 + 22 * ping, 12 + 22 * ping)
        bg = QColor(self.bg)
        p.save()
        p.translate(32, 36 + (1 - k) * -46 - away * 46)
        p.scale(2.1, 2.1)
        p.translate(-12, -12)
        p.setPen(self._line_pen(col))
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(5, 4.5, 14, 17), 2, 2)
        p.drawRoundedRect(QRectF(9, 2.5, 6, 3.6), 1.2, 1.2)
        for i, (y, t0) in enumerate(((10.5, 1.2), (14.2, 1.7), (17.9, 2.2))):
            tk = pg(T, t0, t0 + 0.4)
            p.setPen(self._line_pen(col, 1.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(7.3, y - 1.4, 2.8, 2.8), 0.7, 0.7)
            p.drawLine(QPointF(11.8, y), QPointF(16.6, y))
            if tk > 0:
                p.setPen(self._line_pen(QColor("#ffffff"), 1.5))
                p.drawLine(QPointF(7.9, y), QPointF(8.7 , y + 0.9 * min(1, tk * 2)))
                if tk > 0.5:
                    f2 = (tk - 0.5) * 2
                    p.drawLine(QPointF(8.7, y + 0.9), QPointF(8.7 + 1.5 * f2, y - 1.2 * f2))
        p.restore()
        if self.urgent:
            sh = 3 * math.sin(T * 26) * max(0.0, 1 - pg(T, 2.0, 2.8)) if T > 1.3 else 0
            pop = self._back(pg(T, 1.3, 1.8)) * (1 - away)
            if pop > 0:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor("#ff3b4d"))
                r = 11 * pop
                p.drawEllipse(QPointF(51 + sh, 14), r, r)
                if pop > 0.6:
                    p.setPen(self._line_pen(QColor("#ffffff"), 2.2))
                    p.drawLine(QPointF(51 + sh, 9), QPointF(51 + sh, 15))
                    p.drawPoint(QPointF(51 + sh, 19))
        else:
            self._badge(p, 52, 13, self._back(pg(T, 1.3, 1.8)) * (1 - away))
        if T > 2.7 and away < 0.2:
            ph = (T - 2.7) % 1.3
            if ph < 0.65:
                self._spark(p, 12, 16, 3 + 3 * math.sin(ph / 0.65 * math.pi), math.sin(ph / 0.65 * math.pi))

    def _paint_order(self, p, T, col, pg):
        """The Orders card's picture (thin line tag): drops in on its hole, swings, rings and gets ticked."""
        k = self._bounce(pg(T, 0.0, 0.8))
        away = self._cub(pg(T, 3.7, 4.2)) if not self.urgent else self._cub(pg(T, 2.9, 3.3))
        rate = 1.6 if self.urgent else 1.15
        sw = max(0.0, T - 0.55)
        ang = 28 * math.exp(-1.3 * sw) * math.cos(2 * math.pi * rate * sw) if T > 0.55 else 0.0
        ping = pg(T, 0.55, 1.3)
        if 0 < ping < 1:
            c = QColor(col)
            c.setAlphaF(0.55 * (1 - ping))
            p.setPen(QPen(c, 1.8))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(32, 36), 12 + 22 * ping, 12 + 22 * ping)
        bg = QColor(self.bg)
        p.save()
        p.translate(32, 36 + (1 - k) * -46 - away * 46)
        p.scale(2.1, 2.1)
        p.translate(0, -1.5)
        p.rotate(ang)                                                                      # swings around the hole
        p.translate(-8.3, -8.3)
        pen = self._line_pen(col)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        from PySide6.QtSvg import QSvgRenderer
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="%s" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">'
               '<path d="M3.5 12.2V4.5a1 1 0 0 1 1-1h7.7l8.3 8.3a1.4 1.4 0 0 1 0 2l-6.2 6.2a1.4 1.4 0 0 1-2 0z"/><circle cx="8.3" cy="8.3" r="1.3"/></svg>' % col.name())
        QSvgRenderer(svg.encode("utf-8")).render(p, QRectF(0, 0, 24, 24))
        tk = pg(T, 1.7, 2.3)
        if tk > 0:
            pts = [QPointF(9.3, 14.2), QPointF(11.6, 16.5), QPointF(16.2, 11.6)]
            seg1, seg2 = min(1.0, tk * 2), max(0.0, tk * 2 - 1)
            p.setPen(self._line_pen(QColor("#ffffff"), 2.1))
            p.drawLine(pts[0], QPointF(pts[0].x() + (pts[1].x() - pts[0].x()) * seg1, pts[0].y() + (pts[1].y() - pts[0].y()) * seg1))
            if seg2 > 0:
                p.drawLine(pts[1], QPointF(pts[1].x() + (pts[2].x() - pts[1].x()) * seg2, pts[1].y() + (pts[2].y() - pts[1].y()) * seg2))
        p.restore()
        self._badge(p, 52, 13, self._back(pg(T, 1.3, 1.8)) * (1 - away))
        if T > 2.3 and away < 0.2:
            ph = (T - 2.3) % 1.3
            if ph < 0.65:
                self._spark(p, 12, 16, 3 + 3 * math.sin(ph / 0.65 * math.pi), math.sin(ph / 0.65 * math.pi))


class MailToast(_QW):
    """The corner pop-up for new mail (like the orders one): who it is from, the subject and the first lines, with Open and Dismiss."""
    G = 14

    def __init__(self, rows, icon, on_open, pal=None):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._rows, self._open_cb = rows, on_open
        # pal: (card, text, muted, row background, accent): the mail tab's own dark or light colours
        self._pal = pal = pal or ("#1d2025", "#f2f4f6", "#aab0b8", "#2a2e35", "#4aa3df")
        self.setFixedWidth(420 + 2 * self.G)
        v = _VB(self)
        g = self.G
        v.setContentsMargins(g + 16, g + 12, g + 16, g + 12)
        v.setSpacing(8)
        top = _HB()
        n = len(rows)
        top.addWidget(ToastIcon("mail", "#4aa3df", n, size=64, bg=pal[0]))                  # an envelope that flies in, opens and shows the number of new emails
        top.addWidget(_QL("<div style='font-size:18px;font-weight:800;color:%s'>%s</div><div style='font-size:12px;color:%s'>Gmail</div>" % (
            pal[1], "New email" if n == 1 else "%d new emails" % n, pal[2])), 1)
        v.addLayout(top)
        for r in rows[:3]:
            lab = _QL("<b style='font-size:14px'>%s</b><br><span style='font-size:13px'>%s</span><br><span style='color:%s;font-size:12px'>%s</span>%s" % (
                _html.escape(r["from"]), _html.escape(r["subject"] or "(no subject)"), pal[2], _html.escape(r["snippet"]),
                ("<br><span style='color:%s;font-size:11px'>to %s</span>" % (pal[4], _html.escape(r["acct"]))) if r.get("multi") and r.get("acct") else ""))
            lab.setWordWrap(True)
            lab.setTextFormat(Qt.TextFormat.RichText)
            lab.setStyleSheet("background:%s;color:%s;border-radius:9px;padding:8px 11px;" % (pal[3], pal[1]))
            v.addWidget(lab)
        if n > 3:
            more = _QL("and %d more..." % (n - 3))
            more.setStyleSheet("color:%s;" % pal[2])
            v.addWidget(more)
        bt = _HB()
        bt.setSpacing(8)
        for text, fn, look in (("Open", self._open, "background:%s;color:#ffffff;font-weight:800;" % pal[4]), ("Dismiss", self.close, "background:%s;color:%s;" % (pal[3], pal[1]))):
            b = _QPB(text)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setMinimumHeight(32)
            b.setStyleSheet("QPushButton{border:none;border-radius:8px;padding:0 18px;font-size:13px;%s}QPushButton:hover{border:2px solid %s;}" % (look, pal[1]))
            b.clicked.connect(fn)
            bt.addWidget(b)
        v.addLayout(bt)
        self.adjustSize()
        QTimer.singleShot(14000, self.close)

    def _open(self):
        try:
            self._open_cb(self._rows[0])
        finally:
            self.close()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        g = self.G
        card = QRectF(self.rect()).adjusted(g, g, -g, -g)
        col = QColor(self._pal[4])
        for i in range(g, 0, -1):
            c = QColor(col)
            c.setAlphaF(max(0.0, 0.34 * (1 - i / float(g)) ** 1.6))
            p.setPen(QPen(c, 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(card.adjusted(-i, -i, i, i), 14 + i, 14 + i)
        p.setBrush(QColor(self._pal[0]))
        ec = QColor(self._pal[4])
        ec.setAlpha(190)
        p.setPen(QPen(ec, 2.2))
        p.drawRoundedRect(card, 14, 14)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col)
        p.drawRoundedRect(QRectF(card.left(), card.top() + 14, 5, card.height() - 28), 2.5, 2.5)


class ProjectToast(_QW):
    """The corner pop-up for the Projects board: what changed and who did it, with its own animated picture. Red and urgent-looking when a project was marked urgent."""
    G = 14
    HEAD = {"urgent": ("Urgent", "#ff3b4d"), "assigned": ("Given to you", "#f0a020"), "done": ("Finished", "#3fb950"),
            "new": ("New on the board", "#9bc53d"), "moved": ("Moved", "#4aa3df"), "changed": ("Changed", "#4aa3df"), "removed": ("Removed", "#aab0b8"),
            "assigned_other": ("Handed over", "#4aa3df"), "overdue": ("Overdue", "#ff3b4d"), "due": ("Due soon", "#f0a020")}
    ORDER = ("overdue", "urgent", "due", "assigned", "done", "new", "assigned_other", "moved", "changed", "removed")

    def __init__(self, notes, kinds, on_open, light=False, head=None):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._open_cb = on_open
        top_kind = min(set(kinds) or {"changed"}, key=lambda k: self.ORDER.index(k) if k in self.ORDER else 99)
        head0, col = self.HEAD.get(top_kind, ("Projects", "#9bc53d"))
        head = head or head0
        urgent = top_kind in ("urgent", "overdue")
        pal = ("#ffffff", "#1d2025", "#5f6670", "#f1f3f5", col) if light else ("#1d2025", "#f2f4f6", "#aab0b8", "#2a2e35", col)
        self._pal = pal
        self.setFixedWidth(420 + 2 * self.G)
        v = _VB(self)
        g = self.G
        v.setContentsMargins(g + 16, g + 12, g + 16, g + 12)
        v.setSpacing(8)
        top = _HB()
        n = len(notes)
        top.addWidget(ToastIcon("project", col, n, urgent=urgent, size=64, bg=pal[0]))
        sub = "Projects" if n == 1 else "Projects  \u00b7  %d updates" % n
        top.addWidget(_QL("<div style='font-size:18px;font-weight:800;color:%s'>%s</div><div style='font-size:12px;color:%s'>%s</div>" % (
            col if urgent else pal[1], head, pal[2], sub)), 1)
        v.addLayout(top)
        for t in notes[:4]:
            lab = _QL("<span style='font-size:13px'>%s</span>" % _html.escape(t))
            lab.setWordWrap(True)
            lab.setTextFormat(Qt.TextFormat.RichText)
            lab.setStyleSheet("background:%s;color:%s;border-radius:9px;padding:8px 11px;" % (pal[3], pal[1]))
            v.addWidget(lab)
        if n > 4:
            more = _QL("and %d more..." % (n - 4))
            more.setStyleSheet("color:%s;" % pal[2])
            v.addWidget(more)
        bt = _HB()
        bt.setSpacing(8)
        for text, fn, look in (("Open Projects", self._open, "background:%s;color:#ffffff;font-weight:800;" % col), ("Dismiss", self.close, "background:%s;color:%s;" % (pal[3], pal[1]))):
            b = _QPB(text)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setMinimumHeight(32)
            b.setStyleSheet("QPushButton{border:none;border-radius:8px;padding:0 18px;font-size:13px;%s}QPushButton:hover{border:2px solid %s;}" % (look, pal[1]))
            b.clicked.connect(fn)
            bt.addWidget(b)
        v.addLayout(bt)
        self.adjustSize()
        QTimer.singleShot(20000 if urgent else 14000, self.close)

    def _open(self):
        try:
            self._open_cb()
        finally:
            self.close()

    paintEvent = MailToast.paintEvent


class MailPage(_QW):
    """The Mail tab: the Gmail account as a live, fast view with the program's own look. Sign-in uses the same Google permission as the rest of the program."""
    _done = _Signal(object, object, object)
    _signed = _Signal(bool, str)
    _added = _Signal(bool, str, object)

    def __init__(self, host, S, is_light, get_M):
        super().__init__()
        self.host, self.G, self.is_light, self.get_M = host, S, is_light, get_M
        self._main, self._acc_tag, self._accst, self._acc_sig = {"main": True}, 0, {}, None
        self._act = self._by_addr(S.get("mail_default")) or self._main          # the account marked as default is the one Mail opens on
        self.S = MailAcct(S, self._act)
        import mail_oauth
        self.mo = mail_oauth
        self.label, self.query, self.cat = "INBOX", "", 0
        self.tokens, self.gen, self.me = [""], 0, ""
        self.rows, self.labels, self.cur = [], [], None
        self.lcol = {}
        self.thread_view = None
        self._loaded = False
        self._done.connect(lambda cb, res, err: cb(res, err))
        self._signed.connect(self._after_signin)
        self._added.connect(self._after_added)
        self.setObjectName("mailpage")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        root = _VB(self)
        root.setContentsMargins(8, 8, 8, 8)
        top = _HB()
        home = _QPB("\u2039  Home")
        home.setToolTip("Back to the start screen")
        home.clicked.connect(lambda: self.host.main_tabs.setCurrentIndex(self.host.launcher_idx[0]))
        sw = _QPB("Switch tool  \u25be")
        sw.setToolTip("Jump straight to another tool")
        sw.clicked.connect(lambda _=False, b=sw: getattr(self.host, "shell_rail").\
                           _switch_menu(b) if getattr(self.host, "shell_rail", None) is not None else None)
        top.addWidget(home)
        top.addWidget(sw)
        self.search = _QLE()
        self.search.setPlaceholderText("Search mail  (for example: from:dewann has:attachment)")
        self.search.setClearButtonEnabled(True)
        self.search.returnPressed.connect(self._do_search)
        self.search.textChanged.connect(self._search_typed)
        self._st = QTimer(self)
        self._st.setSingleShot(True)
        self._st.setInterval(280)
        self._st.timeout.connect(self._do_search)
        self.account = _QL("")
        top.addWidget(self.search, 1)
        top.addWidget(self.account)
        self.all_read_btn = _QPB("Mark all as read")
        self.all_read_btn.setToolTip("Marks every unread email in this account's inbox as read, in Gmail too, so the number on the home screen goes away")
        self.all_read_btn.clicked.connect(self.mark_all_read)
        top.addWidget(self.all_read_btn)
        self.sort_btn = _QPB("Auto-sort")
        self.sort_btn.setToolTip("Tell the program once which emails go into which label, and new emails are sorted by themselves")
        self.sort_btn.clicked.connect(self._rules_dialog)
        top.addWidget(self.sort_btn)
        self.set_btn = _QPB("Settings  \u25be")
        self.set_btn.setToolTip("Your email signature and the new-mail pop-up")
        self.set_btn.clicked.connect(self._settings_menu)
        top.addWidget(self.set_btn)
        root.addLayout(top)
        self.acc_bar = _QW()                                      # the Gmail accounts as squares, like the home screen
        self.acc_lay = _HB(self.acc_bar)
        self.acc_lay.setContentsMargins(0, 0, 0, 0)
        self.acc_lay.setSpacing(10)
        root.addWidget(self.acc_bar)
        self.connect_box = _QF()
        cv = _VB(self.connect_box)
        self.connect_msg = _QL("")
        self.connect_msg.setWordWrap(True)
        self.connect_msg.setTextFormat(Qt.TextFormat.RichText)
        self.connect_btn = _QPB("Sign in with Google and allow Gmail")
        self.connect_btn.setStyleSheet("QPushButton{background:#4aa3df;color:#ffffff;font-weight:700;padding:10px 24px;border-radius:6px;}")
        self.connect_btn.clicked.connect(self._signin)
        cv.addStretch(1)
        cv.addWidget(self.connect_msg, 0, Qt.AlignmentFlag.AlignHCenter)
        cv.addWidget(self.connect_btn, 0, Qt.AlignmentFlag.AlignHCenter)
        cv.addStretch(2)
        root.addWidget(self.connect_box, 1)
        self.main = _QW()
        mh = _HB(self.main)
        mh.setContentsMargins(0, 0, 0, 0)
        left = _QF()
        left.setObjectName("mailside")
        left.setMinimumWidth(170)
        lv = _VB(left)
        lv.setContentsMargins(8, 8, 8, 8)
        lv.setSpacing(6)
        self.compose_btn = _QPB("  Compose")
        self.compose_btn.setStyleSheet("QPushButton{background:#4aa3df;color:#ffffff;font-weight:700;font-size:14px;padding:14px 22px;border-radius:14px;text-align:left;}")
        self.compose_btn.clicked.connect(lambda: self.compose())
        lv.addWidget(self.compose_btn)
        self.side = _MailDropSide(self)
        self.side.setFrameShape(_QF.Shape.NoFrame)
        self.side.setIconSize(_QSize(14, 14))
        self.side.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)   # long label names are cut with ... instead of a sideways bar
        self.side.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.side.setVerticalScrollMode(_AIV.ScrollMode.ScrollPerPixel)
        self._sw_side = _SmoothWheel(self.side)
        self.side.currentItemChanged.connect(self._side_changed)
        self.side.itemClicked.connect(self._side_clicked)
        self.side.viewport().installEventFilter(self)
        self.side.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.side.customContextMenuRequested.connect(self._side_menu)
        lv.addWidget(self.side, 1)
        self.stack = _QStack()
        self.split = _QSplit(Qt.Orientation.Horizontal)
        self.split.setObjectName("mailsplit")
        self.split.setHandleWidth(12)
        self.split.setChildrenCollapsible(False)
        self.split.addWidget(left)
        self.split.addWidget(self.stack)
        self.split.setStretchFactor(0, 0)
        self.split.setStretchFactor(1, 1)
        w0 = int(self.S.get("mail_side_w") or 250)
        self.split.setSizes([max(170, min(w0, 520)), 1200])
        self._side_save = QTimer(self)
        self._side_save.setSingleShot(True)
        self._side_save.timeout.connect(self._save_side_width)
        self.split.splitterMoved.connect(lambda *_: self._side_save.start(500))
        mh.addWidget(self.split, 1)
        # the list page
        lp = _QW()
        lpv = _VB(lp)
        lpv.setContentsMargins(0, 0, 0, 0)
        tb = _HB()
        self.sel_all = _QCheck("Select all")
        self.sel_all.setToolTip("Tick every conversation on this page; then mark them read, archive, delete or label them in one go")
        self.sel_all.toggled.connect(self._select_all)
        tb.addWidget(self.sel_all)
        self.refresh_btn = _QPB("Refresh")
        self.refresh_btn.clicked.connect(lambda: self._force_refresh())
        self.bulk = []
        for txt, fn in (("\u2713 Done", lambda: self.done_threads(self.checked_ids(), at=QCursor.pos())), ("Archive", lambda: self.act("archive")), ("Delete", lambda: self.act("trash")), ("Mark as read", lambda: self.act("read")), ("Mark as unread", lambda: self.act("unread"))):
            b = _QPB(txt)
            b.clicked.connect(fn)
            b.setVisible(False)
            self.bulk.append(b)
        lb = _QPB("Label as  \u25be")
        lb.setVisible(False)
        self.label_menu = _QMenu(lb)                                  # kept for older callers; the button opens the searchable list
        lb.clicked.connect(lambda: self.pick_label(self.checked_ids() or ([self.cur] if self.cur else []), set(), move=False,
                                                   at=lb.mapToGlobal(lb.rect().bottomLeft())))
        self.bulk.append(lb)
        tb.addWidget(self.refresh_btn)
        for b in self.bulk:
            tb.addWidget(b)
        tb.addStretch(1)
        self.page_lbl = _QL("")
        self.prev = _QPB("<")
        self.next = _QPB(">")
        self.prev.setFixedWidth(34)
        self.next.setFixedWidth(34)
        self.prev.clicked.connect(self._prev)
        self.next.clicked.connect(self._next)
        tb.addWidget(self.page_lbl)
        self.pages_w = QWidget()
        self.pages_l = QHBoxLayout(self.pages_w)
        self.pages_l.setContentsMargins(0, 0, 0, 0)
        self.pages_l.setSpacing(3)
        tb.addWidget(self.pages_w)
        tb.addWidget(self.prev)
        tb.addWidget(self.next)
        lpv.addLayout(tb)
        self.cats = _QTabBar()
        for _q, nm in MAIL_CATEGORIES:
            self.cats.addTab(nm)
        self.cats.setExpanding(False)
        self.cats.currentChanged.connect(self._cat_changed)
        lpv.addWidget(self.cats)
        self.list = _MailDragList(self)
        self.list.setFrameShape(_QF.Shape.NoFrame)
        self.list.setMouseTracking(True)
        self.list.setItemDelegate(_MailRow(self))
        self.list.setVerticalScrollMode(_AIV.ScrollMode.ScrollPerPixel)
        self._sw_list = _SmoothWheel(self.list)                       # the wheel glides
        self.list.itemClicked.connect(self._open_item)
        self.list.itemEntered.connect(self._hover_item)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._row_menu)
        self._topen = {}
        self._sweep = {}
        self._swept_now = False
        self._tlock = {}
        self._tpend = {}
        self._tprog = {}
        self._qopen = set()                                       # messages whose quoted text is shown
        self._lcache = {}
        self._tbusy = set()
        lpv.addWidget(self.list, 1)
        self.stack.addWidget(lp)
        # the reading page
        rp = _QW()
        rv = _VB(rp)
        rv.setContentsMargins(0, 0, 0, 0)
        rb = _HB()
        back = _QPB("← Back")
        back.clicked.connect(self._back)
        rb.addWidget(back)
        self.read_btns = {}
        for key, txt in (("archive", "Archive"), ("trash", "Delete"), ("unread", "Mark as unread"), ("reply", "Reply"), ("replyall", "Reply all"), ("forward", "Forward"), ("web", "Open in browser")):
            b = _QPB(txt)
            b.clicked.connect(lambda _=False, k=key: self._read_action(k))
            rb.addWidget(b)
            self.read_btns[key] = b
        rb.addStretch(1)
        rv.addLayout(rb)
        self.subject_lbl = _QL("")
        self.subject_lbl.setWordWrap(True)
        f = _QFont()
        f.setPointSize(16)
        self.subject_lbl.setFont(f)
        self.subject_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.subject_lbl.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.subject_lbl.customContextMenuRequested.connect(self._subj_menu)
        rv.addWidget(self.subject_lbl)
        self.sa = _QSA()
        self.sa.setWidgetResizable(True)
        self.sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.sa.setFrameShape(_QF.Shape.NoFrame)
        self.thread_host = _QW()
        self.thread_lay = _VB(self.thread_host)
        self.thread_lay.setContentsMargins(0, 0, 8, 0)
        self.sa.setWidget(self.thread_host)
        self._sw_sa = _SmoothWheel(self.sa)
        self._sa_vp = self.sa.viewport()
        self.sa.viewport().installEventFilter(self)
        rv.addWidget(self.sa, 1)
        self.stack.addWidget(rp)
        root.addWidget(self.main, 1)
        self.status = _QL("")
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        self.timer = QTimer(self)
        self._ntimer = QTimer(self)
        self._ntimer.timeout.connect(self._notify_tick)
        self._ntimer.start(1500)                               # asks Gmail for new mail every 1.5 s (one tiny call), also while another tool is open or the window is in the tray
        QTimer.singleShot(2000, self._notify_tick)
        self._sched_timer = QTimer(self)
        self._sched_timer.timeout.connect(self._sched_tick)
        self._sched_timer.start(15000)                          # scheduled emails go out at their time
        QTimer.singleShot(9000, self._sched_tick)
        QTimer.singleShot(5000, self._startup_warm)
        self.timer.timeout.connect(self._tick)
        self.timer.start(500)                                  # one tiny request twice a second (about 1% of Gmail's allowance): new mail shows within a fraction of a second of reaching Gmail
        self._hid = None
        self._busy = False
        self._last_full = 0.0
        self._push = _th.Event()                                 # set by the IDLE watcher of a non-Gmail account the moment the server reports a change
        self._ptimer = QTimer(self)
        self._ptimer.timeout.connect(self._push_tick)
        self._ptimer.start(120)
        self._disk_load()
        self._fill_side()
        self._refresh_state()
        self.restyle()

    # ---------------------------------------------- several Gmail accounts: squares to switch between them, one is the default
    def unread_total(self):
        """Unread emails in the inbox of every account (the home screen's Mail card shows it)."""
        n = 0
        try:
            for a in self._accounts():
                if a is getattr(self, "_act", None):
                    n += int(((getattr(self, "_counts_keep", {}) or {}).get("INBOX") or (0, 0))[0] or 0)
                else:
                    n += int(a.get("unread") or 0)
        except Exception:
            pass
        return n

    def _accounts(self):
        """[the main account (the one the whole program uses)] + the accounts added in the Mail tab."""
        self._main["address"] = str(self.G.get("mail_address") or "")
        self._main["color"] = self.G.get("mail_main_color") or MAIL_ACC_COLS[0]
        self._main["photo"] = self.G.get("mail_main_photo") or ""
        extra = [a for a in (self.G.get("mail_accounts") or []) if isinstance(a, dict) and a.get("address")]
        return [self._main] + extra

    def _accent(self):
        """The colour of the open account: the whole Mail tab is tinted with it."""
        c = (self._act or {}).get("color") or MAIL_ACC_COLS[0]
        return c if QColor(c).isValid() else MAIL_ACC_COLS[0]

    def _acc_set(self, a, **kw):
        for k, v in kw.items():
            if a.get("main"):
                self.G["mail_main_" + k] = v
            else:
                a[k] = v
        try:
            self.get_M().save_settings()
        except Exception:
            pass
        if a is self._act:
            self.restyle()
        else:
            self._rebuild_acc_bar(True)

    def _acc_photo(self, a):
        p = a.get("photo")
        if p and os.path.exists(p):
            pm = QPixmap(p)
            if not pm.isNull():
                return pm
        return None

    def _pick_photo(self, a):
        from PySide6.QtWidgets import QFileDialog
        f, _ = QFileDialog.getOpenFileName(self, "Profile photo for " + str(a.get("address")), "", "Pictures (*.png *.jpg *.jpeg *.bmp *.webp)")
        if not f:
            return
        im = QImage(f)
        if im.isNull():
            self.say("That picture could not be opened.")
            return
        sd = min(im.width(), im.height())
        im = im.copy((im.width() - sd) // 2, (im.height() - sd) // 2, sd, sd).scaled(
            128, 128, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        out = os.path.join(os.path.dirname(self.get_M().SETTINGS_PATH), "mail_photo_%s.png" % re.sub(r"[^a-z0-9]+", "_", str(a.get("address", "")).lower()))
        if not im.save(out, "PNG"):
            self.say("The photo could not be saved.")
            return
        self._acc_set(a, photo=out)
        self.say("Photo set for %s." % a.get("address"))

    def _by_addr(self, addr):
        addr = str(addr or "").strip().lower()
        if not addr:
            return None
        for a in self._accounts():
            if str(a.get("address", "")).lower() == addr:
                return a
        return None

    def _acc_key(self, a):
        return "main" if a.get("main") else str(a.get("address", "")).lower()

    def _acc_ready(self, a):
        S = MailAcct(self.G, a)
        if S.get("imap_host"):
            return True
        return bool(self.mo.configured(S, "gmail") and self.mo.signed_in(S, "gmail") and S.get("gmail_modify"))

    def _rebuild_acc_bar(self, force=False):
        accs = self._accounts()
        pal = self._pal()
        dflt = self._by_addr(self.G.get("mail_default")) or self._main
        sig = (self._acc_key(self._act), self._acc_key(dflt), self.is_light(), tuple((a.get("address"), a.get("unread"), a.get("color"), a.get("photo")) for a in accs),
               self._counts_keep.get("INBOX") if hasattr(self, "_counts_keep") else None)
        shown = self.ready() or len(accs) > 1
        self.acc_bar.setVisible(shown)
        if sig == self._acc_sig and not force:
            return
        self._acc_sig = sig
        while self.acc_lay.count():
            it = self.acc_lay.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        if not shown:
            return
        for i, a in enumerate(accs):
            addr = str(a.get("address") or "")
            if not addr:
                continue
            active = a is self._act
            unread = ((getattr(self, "_counts_keep", {}) or {}).get("INBOX") or (0, 0))[0] if active else a.get("unread")
            bits = []
            if a is dflt:
                bits.append("\u2605 default")
            if unread:
                bits.append("%s unread" % unread)
            col = a.get("color") or MAIL_ACC_COLS[i % len(MAIL_ACC_COLS)]
            t = _AccTile(addr[:1].upper() or "?", addr, "  \u00b7  ".join(bits) or "inbox", col, active, pal,
                         lambda a=a: self._switch_account(a.get("address")), lambda pos, a=a: self._tile_menu(a, pos), self._acc_photo(a),
                         None if active else (lambda ids, a=a: self._move_to_account(a, ids)))
            t.setToolTip("%s\nClick to switch to this account; drop an email here to move it; right-click for photo, colour and default" % addr)
            self.acc_lay.addWidget(t)
        add = _AccTile("+", "Add account", "Gmail or other email", "#8a9099", False, pal, self._add_menu)
        add.setMinimumWidth(150)
        self.acc_lay.addWidget(add)
        self.acc_lay.addStretch(1)

    def _move_to_account(self, a, ids):
        """An email (or several) dropped on another account's square: every message of the conversation is put into that mailbox's Inbox, and only when
        all of it arrived are the originals moved to the Trash here (they stay there for 30 days)."""
        ids = [t for t in dict.fromkeys(ids) if t]
        if not ids or a is self._act:
            return
        T = MailAcct(self.G, a)
        src = self.S
        if src.get("imap_host") or T.get("imap_host"):
            self.say("Moving between accounts works for Gmail accounts so far.", True)
            return
        if not self._acc_ready(a):
            self.say("%s is not signed in yet: open it once and allow Gmail." % a.get("address"), True)
            return
        if self._need_modify():
            return
        self.say("Moving %d conversation%s to %s..." % (len(ids), "" if len(ids) == 1 else "s", a.get("address")))

        def work():
            done, fresh = [], 0
            for t in ids:
                th = self.mo.gmail_call(src, "GET", "threads/" + t, {"format": "minimal"})
                for mm in th.get("messages", []) or []:
                    lab = mm.get("labelIds") or []
                    if "DRAFT" in lab:
                        continue
                    raw = self.mo.gmail_call(src, "GET", "messages/%s" % mm["id"], {"format": "raw"}, timeout=90).get("raw", "")
                    if not raw:
                        raise RuntimeError("an email could not be read")
                    self.mo.gmail_call(T, "POST", "messages/import", {"internalDateSource": "dateHeader"},
                                       {"raw": raw, "labelIds": ["INBOX"] + (["UNREAD"] if "UNREAD" in lab else [])}, timeout=120)
                    fresh += 1 if "UNREAD" in lab else 0
                done.append(t)
            return done, fresh

        def fin(res, err):
            if res:
                done, fresh = res
                if fresh:
                    a["unread"] = int(a.get("unread") or 0) + fresh
                self.modify(done, trash=True, cb=lambda: self._drop_removed(done))
                self._rebuild_acc_bar(True)
                self.say("Moved %d conversation%s to %s. The originals are in the Trash here for 30 days." % (len(done), "" if len(done) == 1 else "s", a.get("address")))
            if err:
                self.say("Not everything could be moved to %s (%s). Nothing was deleted here." % (a.get("address"), err), True)
        self.run(work, fin)

    def _tile_menu(self, a, pos):
        from PySide6.QtWidgets import QMenu
        m = QMenu(self)
        m.addAction("Switch to this account", lambda: self._switch_account(a.get("address")))
        m.addAction("Make this my default account", lambda: self._make_default(a))
        m.addSeparator()
        m.addAction("Choose profile photo...", lambda: self._pick_photo(a))
        if a.get("photo"):
            m.addAction("Remove profile photo", lambda: self._acc_set(a, photo=""))
        cm = m.addMenu("Account colour")
        names = ("Blue", "Yellow", "Green", "Purple", "Pink", "Orange", "Teal", "Brown")
        for c, nm in zip(MAIL_ACC_COLS, names):
            cm.addAction(nm + ("  \u2713" if c == a.get("color") else ""), lambda c=c: self._acc_set(a, color=c))
        if not a.get("main"):
            m.addSeparator()
            m.addAction("Remove this account from Mail", lambda: self._remove_account(a))
        m.exec(pos)

    def _make_default(self, a):
        self.G["mail_default"] = str(a.get("address") or "")
        try:
            self.get_M().save_settings()
        except Exception:
            pass
        self.say("%s is now the account Mail opens on." % a.get("address"))
        self._rebuild_acc_bar(True)

    _ST_KEYS = ("_topen", "_lcache", "labels", "lcol", "_hid", "_counts_keep", "me", "label", "query", "cat", "rows", "tokens", "_vtok")

    def _switch_account(self, addr):
        _t0 = _time.time()
        try:
            return self._switch_account_(addr)
        finally:
            dt_ = _time.time() - _t0
            if dt_ > 0.4:
                try:
                    self._diag("Mail: switching account took %.1f s on the screen thread" % dt_)
                except Exception:
                    pass

    def _switch_account_(self, addr):
        acc = self._by_addr(addr)
        if acc is None or acc is self._act:
            return
        self._accst[self._acc_key(self._act)] = {k: getattr(self, k, None) for k in self._ST_KEYS}
        self._act = acc
        self.S = MailAcct(self.G, acc)
        self._acc_tag += 1
        st = self._accst.get(self._acc_key(acc))
        fresh = dict(_topen={}, _lcache={}, labels=[], lcol={}, _hid=None, _counts_keep={}, me="", label="INBOX", query="", cat=0, rows=[], tokens=[""], _vtok={})
        for k in self._ST_KEYS:
            setattr(self, k, (st or fresh)[k] if (st or fresh).get(k) is not None else fresh[k])
        self._tlock, self._tpend, self._tbusy, self._qopen = {}, {}, set(), set()
        self._busy = False
        self._pw_busy, self.cur, self.thread_view, self.msgs = False, None, None, []
        self.gen += 1
        self.search.blockSignals(True)
        self.search.setText("")
        self.search.blockSignals(False)
        self.stack.setCurrentIndex(0)
        self._clear_thread()
        self.restyle()                                          # the whole Mail tab takes this account's colour
        if not st:
            self._disk_load()                                       # that account's last view from disk: mail on screen at once
        self.cats.blockSignals(True)
        self.cats.setCurrentIndex(self.cat)
        self.cats.blockSignals(False)
        self._loaded = False
        self._fill_side()
        self.rows = list(self.rows)
        hit = self._lcache.get((self.label, "", self.cat, ""))
        if hit:
            self.rows, self.next_token = list(hit[0]), hit[1]
        self._fill_list()
        self._refresh_state()
        self._rebuild_acc_bar(True)
        self.ensure_loaded()
        QTimer.singleShot(0, lambda: self.say(""))

    def _add_menu(self):
        m = _QMenu(self)
        m.addAction("Gmail account (sign in with Google)...", self._add_account)
        m.addAction("Other email account (your own domain, Outlook, Yahoo ...)...", self._add_other)
        m.exec(QCursor.pos())

    def _add_other(self):
        have = {str(a.get("address", "")).lower() for a in self._accounts()}
        d = ImapAccountDialog(self, have)
        if d.exec() != _QD.DialogCode.Accepted or not d.cfg:
            return
        cfg = d.cfg
        lst = self.G.setdefault("mail_accounts", [])
        used = {a.get("color") for a in self._accounts()}
        col = next((c for c in MAIL_ACC_COLS if c not in used), MAIL_ACC_COLS[len(lst) % len(MAIL_ACC_COLS)])
        warn = cfg.pop("smtp_warning", "")
        acc = {"kind": "imap", "hid": "", "color": col, "modify": True, "read": True}
        acc.update(cfg)
        lst.append(acc)
        try:
            self.get_M().save_settings()
        except Exception:
            pass
        self._rebuild_acc_bar(True)
        self._switch_account(acc["address"])
        self.say("Added %s.%s" % (acc["address"], (" Reading works, but sending did not: " + warn) if warn else ""), bool(warn))

    def _add_account(self):
        if not (self.mo.configured(self.G, "gmail") and self._main.get("address") is not None):
            return
        self.say("Waiting for Google in your browser: choose the Gmail account to add...")
        scratch = dict(self.G)                                      # the new sign-in is kept apart from the program's own account
        scratch["gmail_read"] = True
        scratch["gmail_modify"] = True
        scratch["google_refresh"] = ""
        self.mo.sign_in_thread(scratch, "gmail", "", lambda ok, m: self._added.emit(ok, m, scratch), extra_scope=self.mo.GMAIL_MODIFY, chooser=True)

    def _after_added(self, ok, msg, scratch):
        if not ok or not msg:
            self.say(msg or "adding the account did not finish", True)
            return
        addr = msg.strip().lower()
        old = self._by_addr(addr)
        if old is not None and old.get("main"):
            self.say("%s is already your main account." % addr)
            return
        lst = self.G.setdefault("mail_accounts", [])
        if old is not None:
            old["refresh"] = scratch.get("google_refresh", "")
            old["modify"], old["read"] = True, True
        else:
            used = {a.get("color") for a in self._accounts()}
            col = next((c for c in MAIL_ACC_COLS if c not in used), MAIL_ACC_COLS[len(lst) % len(MAIL_ACC_COLS)])
            lst.append({"address": addr, "refresh": scratch.get("google_refresh", ""), "modify": bool(scratch.get("gmail_modify", True)),
                        "read": True, "hid": "", "color": col})
        try:
            self.get_M().save_settings()
        except Exception:
            pass
        self._rebuild_acc_bar(True)
        self._switch_account(addr)
        self.say("Added %s." % addr)

    def _remove_account(self, a):
        if a.get("main"):
            return
        if _QMB.question(self, "Remove account", "Remove %s from the Mail tab?\nThe mail stays where it is on the mail server; you can add the account again later." % a.get("address")) != _QMB.StandardButton.Yes:
            return
        if a is self._act:
            self._switch_account(self._main.get("address"))
        self.G["mail_accounts"] = [x for x in (self.G.get("mail_accounts") or []) if x is not a]
        if str(self.G.get("mail_default") or "").lower() == str(a.get("address", "")).lower():
            self.G["mail_default"] = ""
        self._accst.pop(self._acc_key(a), None)
        try:
            import os as _o
            _o.remove(self._disk_path(a))
        except Exception:
            pass
        try:
            self.get_M().save_settings()
        except Exception:
            pass
        self._rebuild_acc_bar(True)

    # ---------------------------------------------- the last mailbox view is kept on disk, so Mail opens with mail on screen at once
    def _disk_path(self, acc=None):
        import os as _o
        acc = acc or self._act
        nm = "mail_cache.json" if (acc is None or acc.get("main")) else "mail_cache_%s.json" % re.sub(r"[^a-z0-9]+", "_", str(acc.get("address", "")).lower())
        return _o.path.join(_o.path.dirname(self.get_M().SETTINGS_PATH), nm)

    def _disk_load(self):
        import json as _j
        try:
            if not self.ready():
                return
            with open(self._disk_path(), encoding="utf-8") as f:
                d = _j.load(f)
            if str(d.get("acct", "")).lower() != str(self.S.get("mail_address", "")).lower() or not d.get("acct"):
                return
            if int(d.get("ps") or 0) != MAIL_PAGE:                       # saved with another page size: its pages and page addresses do not fit
                d["lists"], d["toks"] = {}, {}
            for k, v in (d.get("lists") or {}).items():
                parts = k.split("|")
                pg_ = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
                lab, cat = parts[0], parts[1]
                self._lcache[(lab, "", int(cat), pg_ if pg_ > 1 else "")] = (v["rows"], v.get("next", ""), None)         # shown first, then checked against Gmail
            vt_ = self.__dict__.setdefault("_vtok", {})
            for k, t_ in (d.get("toks") or {}).items():
                lab, cat = k.rsplit("|", 1)
                if isinstance(t_, list) and t_:
                    vt_[(lab, "", int(cat))] = list(t_)
            if d.get("labels"):
                self.labels = d["labels"]
                self.lcol = {x.get("id"): (x.get("color") or {}).get("backgroundColor") or MAIL_NOCOL for x in self.labels}
        except Exception:
            pass

    def _disk_soon(self):
        if getattr(self, "_dk_pend", False):
            return
        self._dk_pend = True
        QTimer.singleShot(4000, self._disk_save)

    def _disk_save(self):
        import json as _j
        self._dk_pend = False
        try:
            import os as _o0
            if not self.ready() or not self.S.get("mail_address") or (_o0.environ.get("MOT_TEST") and not getattr(self, "_disk_test", False)):
                return
            lists = {("%s|%d" % (k[0], k[2])) + ("" if not k[3] else "|%d" % k[3]): {"rows": v[0], "next": v[1]}
                     for k, v in self._lcache.items() if not k[1] and (not k[3] or (isinstance(k[3], int) and k[3] <= 12))}
            toks = {"%s|%d" % (v_[0], v_[2]): t_[:13] for v_, t_ in (getattr(self, "_vtok", {}) or {}).items() if not v_[1]}
            tmp = self._disk_path() + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                _j.dump({"acct": str(self.S.get("mail_address", "")).lower(), "ps": MAIL_PAGE, "lists": lists, "toks": toks, "labels": self.labels}, f)
            import os as _o
            _o.replace(tmp, self._disk_path())
        except Exception:
            pass

    # ----------------------------------------------------------------- look
    MAIL_BLUE = "#4aa3df"                      # the Mail card's colour on the home screen

    def _pal(self):
        """The program's palette in the Mail card's blue: selection, accents and the hot tint all follow it."""
        import app_shell
        old = app_shell.ACC[0]
        app_shell.ACC[0] = self._accent()
        try:
            return app_shell._palette(self.is_light())
        finally:
            app_shell.ACC[0] = old

    def colors(self):
        """(page, text, muted text, line) in the program's own dark or light look."""
        if self.is_light():
            return "#ffffff", "#1c1f23", "#6b727b", "#d9dde2"
        return "#1f2125", "#eceef0", "#8a9099", "#30353b"

    def restyle(self):
        p = self._pal()
        bg, fg, mute, line = self.colors()
        _ss = {}
        _ss[self] = (
            "#mailpage{background:%(bg)s;} #mailpage QLabel{color:%(fg)s;background:transparent;} #mailpage QCheckBox{color:%(fg)s;} "
            "#mailpage QFrame#mcard{border:1px solid %(line)s;border-radius:8px;} #mailpage QScrollArea{background:%(bg)s;border:none;} "
            "#mailpage QFrame#mailside{background:%(rail)s;border:1px solid %(pline)s;border-radius:14px;} "
            "#mailpage QSplitter::handle{background:transparent;} "
            "#mailpage QSplitter::handle:horizontal{margin:6px 4px;border-radius:2px;background:%(pline)s;} "
            "#mailpage QSplitter::handle:horizontal:hover{background:%(accent)s;} "
            "#mailpage QPushButton{background:%(rail)s;color:%(fg)s;border:1px solid %(pline)s;border-radius:10px;padding:6px 14px;min-height:20px;font-weight:500;} "
            "#mailpage QPushButton:hover{background:%(hover)s;} #mailpage QPushButton:disabled{color:%(muted)s;} "
            "#mailpage QPushButton::menu-indicator{width:0px;} "
            "#mailpage QTabBar{background:transparent;} "
            "#mailpage QTabBar::tab{background:%(rail)s;color:%(muted)s;border:1px solid %(pline)s;border-radius:10px;padding:7px 20px;margin:3px 6px 3px 0;} "
            "#mailpage QTabBar::tab:hover{background:%(hover)s;color:%(fg)s;} "
            "#mailpage QTabBar::tab:selected{background:%(sel)s;color:%(fg)s;border:1px solid %(hotline)s;font-weight:700;} "
            "#mailpage QLineEdit{background:%(rail)s;color:%(fg)s;border:1px solid %(pline)s;border-radius:10px;padding:6px 12px;} "
            "#mailpage QLineEdit:focus{border:1px solid %(accent)s;}" 
            "#mailpage QScrollBar:vertical{background:transparent;width:10px;margin:4px 2px;border:none;} "
            "#mailpage QScrollBar:horizontal{background:transparent;height:10px;margin:2px 4px;border:none;} "
            "#mailpage QScrollBar::handle:vertical{background:%(pline)s;border-radius:3px;min-height:36px;margin:0 1px;} "
            "#mailpage QScrollBar::handle:horizontal{background:%(pline)s;border-radius:3px;min-width:36px;margin:1px 0;} "
            "#mailpage QScrollBar::handle:vertical:hover,#mailpage QScrollBar::handle:horizontal:hover{background:%(accent)s;} "
            "#mailpage QScrollBar::add-line,#mailpage QScrollBar::sub-line{width:0;height:0;background:none;border:none;} "
            "#mailpage QScrollBar::add-page,#mailpage QScrollBar::sub-page{background:transparent;} "
            "#mailpage QAbstractScrollArea::corner{background:transparent;} " %
            dict(bg=bg, fg=fg, line=line, rail=p["rail"], pline=p["line"], accent=p["accent"], hover=p["hover"], muted=p["muted"], sel=p["sel"], hotline=p["hotline"]))
        self.cats.setDrawBase(False)
        _ss[self.compose_btn] = ("QPushButton{background:%s;color:#ffffff;font-weight:700;font-size:14px;padding:14px 22px;border-radius:12px;text-align:left;border:none;} "
                                       "QPushButton:hover{background:%s;}" % (self._accent(), QColor(self._accent()).lighter(125).name()))
        _ss[self.side] = ("QListWidget{background:transparent;color:%s;border:none;outline:0;} QListWidget::item{padding:7px 12px;border-radius:9px;} "
                                "QListWidget::item:selected{background:%s;color:%s;font-weight:700;border-left:3px solid %s;} QListWidget::item:hover{background:%s;}"
                                % (p["text"], p["sel"], p["text"], p["accent"], p["hover"]))
        _ss[self.list] = ("QListWidget{background:%s;border:1px solid %s;border-radius:14px;outline:0;}" % (bg, p["line"]))
        _ss[self.thread_host] = ("background:%s;" % bg)
        _ss[self.connect_box] = ("QFrame{background:%s;border:none;}" % bg)
        old_ = self.__dict__.setdefault("_ss_last", {})
        self.setUpdatesEnabled(False)                                # one repaint at the end, and style sheets that did not change are not set again (that is what made switching slow)
        try:
            for w_, st_ in _ss.items():
                if old_.get(id(w_)) != st_:
                    old_[id(w_)] = st_
                    w_.setStyleSheet(st_)
        finally:
            self.setUpdatesEnabled(True)
        self._row_cache_reset()
        self._rebuild_acc_bar(True)

    def _on_zoom(self):
        """The program's zoom changed (Ctrl + wheel): colours, rows and the open email are redrawn at the new size."""
        self.restyle()
        if self.ready() and self.list.count():
            self._fill_list()
        if self.cur and self.stack.currentIndex() == 1 and getattr(self, "msgs", None):
            self._clear_thread()
            self._render_thread()

    def _settings_menu(self):
        from PySide6.QtWidgets import QMenu
        m = QMenu(self)
        m.addAction("Add another Gmail account...", self._add_account)
        m.addAction("Add other email account (your own domain, Outlook, Yahoo)...", self._add_other)
        m.addAction("Make this account my default", lambda: self._make_default(self._act))
        m.addSeparator()
        _a = getattr(self, "_act", None)
        _sec = _a is not None and not _a.get("main")
        m.addAction("Email signature for this account..." if _sec else "My email signature...", self._edit_signature)
        if _sec and _a.get("sig"):
            m.addAction("Use the main signature for this account", self._reset_signature)
        w_ = m.addAction("Always show emails on white")
        w_.setCheckable(True)
        w_.setChecked(bool(self.S.get("mail_white")))
        w_.toggled.connect(self._set_white)
        sp_ = m.addAction("Check spelling when I write (English and Afrikaans)")
        sp_.setCheckable(True)
        sp_.setChecked(bool(self.G.get("mail_spell", True)))
        sp_.toggled.connect(lambda on: (self.G.__setitem__("mail_spell", bool(on)), self.get_M().save_settings()))
        ar = m.addAction("Mark Promotions, Social and Updates as read by itself")
        ar.setCheckable(True)
        ar.setChecked(bool(self.G.get("mail_auto_read", True)))
        ar.toggled.connect(lambda on: (self.G.__setitem__("mail_auto_read", bool(on)), self.get_M().save_settings()))
        m.addAction("Put recent unfiled conversations with replies back in the Inbox", lambda: self._repair_inbox())
        m.addAction("Move conversations older than 3 months out of the Inbox (keeps labels, deletes nothing)", lambda: self._unfile_old())
        m.addAction("Back up and restore email (all accounts)...", lambda: __import__("mail_backup_ui").open_dialog(self))
        m.addAction("Automatic sorting (rules)...", self._rules_dialog)
        m.addAction("New project label (sort emails by project words)...", self._project_dialog)
        n_ = len(self.G.get("mail_scheduled") or [])
        m.addAction("Scheduled emails (%d)..." % n_, self._scheduled_dialog)
        m.addAction("Report a bug or request a feature...", lambda: getattr(self.window(), "send_feedback", lambda: None)())
        a = m.addAction("Pop-up when new mail arrives")
        a.setCheckable(True)
        a.setChecked(bool(self.S.get("mail_notify", True)))
        a.toggled.connect(self._set_notify)
        m.exec(self.set_btn.mapToGlobal(self.set_btn.rect().bottomLeft()))

    def _set_white(self, on):
        self.S["mail_white"] = bool(on)
        try:
            self.get_M().save_settings()
        except Exception:
            pass
        if self.cur and self.stack.currentIndex() == 1 and getattr(self, "msgs", None):
            self._clear_thread()
            self._render_thread()

    def _set_notify(self, on):
        self.S["mail_notify"] = bool(on)
        try:
            self.get_M().save_settings()
        except Exception:
            pass

    # ---- more than one signature to pick from in a new email
    def _sig_options(self):
        out = [("My signature", "default")]
        for a in self._accounts():
            if a is not self._act and str(a.get("address") or "") and (a.get("main") or a.get("sig")):
                out.append(("Signature of %s" % a.get("address"), "acct:" + str(a.get("address")).lower()))
        for p in self.G.get("mail_sigs") or []:
            out.append((str(p.get("name") or "Signature"), "p:" + str(p.get("name"))))
        return out

    def _sig_view(self, key, S):
        key = str(key or "default")
        if key == "default":
            return None
        if key.startswith("acct:"):
            a = self._by_addr(key[5:])
            if a is None:
                return None
            if a.get("main"):
                st = {k: self.G.get(k, "") for k in MailAcct.SIG_KEYS}
            else:
                st = {k: (a.get("sig") or {}).get(k, self.G.get(k, "")) for k in MailAcct.SIG_KEYS}
            st.setdefault("sig_email", a.get("address", ""))
            return _SigView(S, st, str(a.get("address") or ""))
        if key.startswith("p:"):
            for p in self.G.get("mail_sigs") or []:
                if "p:" + str(p.get("name")) == key:
                    return _SigView(S, p.get("sig") or {}, str((p.get("sig") or {}).get("sig_email") or ""))
        return None

    def _sig_edit_account(self, parent):
        """Edit the signature of the account this email is sent from (its own details; the main account edits the program's signature)."""
        import register_ext
        a = self._act
        M = self.get_M()
        if a is None or a.get("main") or not str(a.get("address") or ""):
            register_ext.SignatureDialog(M, parent).exec()
        else:
            base = {k: (a.get("sig") or {}).get(k, self.G.get(k, "")) for k in MailAcct.SIG_KEYS}
            base["sig_email"] = (a.get("sig") or {}).get("sig_email") or a.get("address")
            base["mail_address"] = a.get("address")

            def keep(st):
                a["sig"] = {k: st.get(k, "") for k in MailAcct.SIG_KEYS}
            register_ext.SignatureDialog(M, parent, store=base, on_save=keep, title="Signature of %s" % a.get("address"), tag="_a" + re.sub(r"[^a-z0-9]+", "", str(a.get("address")).lower())).exec()
        _SIGC.clear()
        try:
            M.save_settings()
        except Exception:
            pass
        self.say("Signature saved.")

    def _sig_new(self, parent, key=None):
        """A saved signature of its own (a second company, a shorter one): made here, kept in the settings, offered in every new email. Returns its key, or None."""
        import register_ext
        from PySide6.QtWidgets import QInputDialog
        lst = self.G.setdefault("mail_sigs", [])
        cur = next((p for p in lst if "p:" + str(p.get("name")) == key), None) if key else None
        if cur is None:
            nm, ok = QInputDialog.getText(parent, "New signature", "Name for this signature (for example MOT Studio):")
            nm = str(nm or "").strip()
            if not ok or not nm:
                return None
            if any(str(p.get("name")).lower() == nm.lower() for p in lst):
                self.say("There is already a signature called %s." % nm, True)
                return None
            base = {k: self.S.get(k, "") for k in MailAcct.SIG_KEYS}
            cur = {"name": nm, "sig": base}
        base = dict(cur["sig"])
        base["mail_address"] = base.get("sig_email") or self.S.get("mail_address", "")

        def keep(st):
            cur["sig"] = {k: st.get(k, "") for k in MailAcct.SIG_KEYS}
        tag = "_p" + re.sub(r"[^a-z0-9]+", "", str(cur["name"]).lower())
        ok = register_ext.SignatureDialog(self.get_M(), parent, store=base, on_save=keep, title="Signature: %s" % cur["name"], tag=tag).exec()
        if not ok:
            return None
        if cur not in lst:
            lst.append(cur)
        _SIGC.clear()
        try:
            self.get_M().save_settings()
        except Exception:
            pass
        return "p:" + str(cur["name"])

    def _sig_delete(self, key):
        self.G["mail_sigs"] = [p for p in (self.G.get("mail_sigs") or []) if "p:" + str(p.get("name")) != key]
        try:
            self.get_M().save_settings()
        except Exception:
            pass

    def _edit_signature(self):
        """The same signature editor as in the drawing register. For a second email account it edits that account's own signature."""
        import register_ext
        M = self.get_M()
        a = getattr(self, "_act", None)
        if a is not None and not a.get("main"):
            base = dict(a.get("sig") or {})
            for k, dv in (("sig_name", self.G.get("sig_name", "")), ("sig_role", self.G.get("sig_role", "")), ("sig_phone", self.G.get("sig_phone", "")),
                          ("sig_photo", self.G.get("sig_photo", "")), ("sig_company", self.G.get("sig_company", ""))):
                base.setdefault(k, dv)
            base.setdefault("sig_email", a.get("address", ""))
            base["mail_address"] = a.get("address", "")

            def keep(st):
                a["sig"] = {k: st.get(k, "") for k in MailAcct.SIG_KEYS}
            tag = "_" + re.sub(r"[^a-z0-9]+", "", str(a.get("address", "")).lower())
            ok = register_ext.SignatureDialog(M, self, store=base, on_save=keep, title="Email signature for %s" % a.get("address", ""), tag=tag).exec()
        else:
            ok = register_ext.SignatureDialog(M, self).exec()
        if ok:
            _SIGC.clear()

    def _reset_signature(self):
        a = getattr(self, "_act", None)
        if a is not None and not a.get("main") and a.get("sig"):
            a.pop("sig", None)
            _SIGC.clear()
            try:
                self.get_M().save_settings()
            except Exception:
                pass
            self.say("This account now uses the main signature.")

    def _row_cache_reset(self):
        d = self.list.itemDelegate()
        if hasattr(d, "_key"):
            d._key = None
        self.list.viewport().update()

    def row_color(self, unread, sel, hov):
        if self.is_light():
            return "#dcedf9" if sel else "#e8ecf1" if hov else ("#ffffff" if unread else "#f2f4f7")
        return "#233647" if sel else "#2e3238" if hov else ("#24262b" if unread else "#1b1d21")

    def say(self, text, err=False):
        self.status.setText(("<span style='color:#e03050'>%s</span>" % _html.escape(text)) if err else _html.escape(text))
        self.status.setTextFormat(Qt.TextFormat.RichText)
        if text and not err:
            QTimer.singleShot(6000, lambda: self.status.setText("") if self.status.text() == _html.escape(text) else None)

    # --------------------------------------------------------------- plumbing
    def run(self, fn, cb, any_account=False):
        tag = self._acc_tag

        def cb2(res, err):
            if any_account or tag == self._acc_tag:                 # an answer for an account you have since left is dropped
                cb(res, err)

        def work():
            try:
                res, err = fn(), None
            except Exception as e:
                res, err = None, str(e)
            try:
                self._done.emit(cb2, res, err)
            except RuntimeError:
                pass                                              # the window was closed while this was running
        _th.Thread(target=work, daemon=True).start()

    def ready(self):
        if self.S.get("imap_host"):
            return True
        return bool(self.mo.configured(self.S, "gmail") and self.mo.signed_in(self.S, "gmail") and self.S.get("gmail_modify"))

    def _refresh_state(self):
        ok = self.ready()
        self.connect_box.setVisible(not ok)
        self.main.setVisible(ok)
        if not ok:
            if not self.mo.configured(self.S, "gmail"):
                self.connect_msg.setText("<h3>Mail</h3>Gmail sign-in is not set up in this program yet (Email account, then Gmail).")
                self.connect_btn.setEnabled(False)
            elif self.mo.signed_in(self.S, "gmail"):
                self.connect_msg.setText("<h3>Mail</h3>To read and manage your mail here, press the button, sign in with Google and press Allow.<br>"
                                         "Google will say the program is not verified: press Advanced, then continue.<br>Nothing is copied to this computer; the mail stays in Gmail.")
                self.connect_btn.setEnabled(True)
            else:
                self.connect_msg.setText("<h3>Mail</h3>Sign in with Google and press Allow to read and manage your Gmail here.<br>"
                                         "Google will say the program is not verified: press Advanced, then continue.<br>Nothing is copied to this computer; the mail stays in Gmail.")
                self.connect_btn.setEnabled(True)
        else:
            self.account.setText(self.S.get("mail_address", ""))
        self._rebuild_acc_bar()

    def _signin(self):
        self.connect_btn.setEnabled(False)
        self.connect_msg.setText("<h3>Mail</h3>Waiting for Google in your browser...")
        self.mo.sign_in_thread(self.S, "gmail", self.S.get("mail_address", ""), lambda ok, m: self._signed.emit(ok, m), extra_scope=self.mo.GMAIL_MODIFY)

    def _after_signin(self, ok, msg):
        if ok:
            if msg and not self.S.get("mail_address"):
                self.S["mail_address"] = msg
            self.S["mail_provider"] = self.S.get("mail_provider") or "gmail"
            try:
                self.get_M().save_settings()
            except Exception:
                pass
        else:
            self.say(msg or "sign-in did not finish", True)
        self._refresh_state()
        if ok:
            self._loaded = False
            self.ensure_loaded()

    def showEvent(self, e):
        super().showEvent(e)
        self.restyle()
        self.ensure_loaded()

    def ensure_loaded(self):
        if self._loaded or not self.ready():
            return
        self._loaded = True
        self.load_labels()
        self.load_list(reset=True)
        self._prewarm()

    # ------------------------------------------------------------- new-mail pop-up (works while the window is hidden in the tray)
    def _notify_tick(self):
        G = self.G
        if getattr(self, "_nbusy", False) or not G.get("mail_notify", True) or self.mo.gmail_blocked():
            return
        accs = [a for a in self._accounts() if self._acc_ready(a)]
        if not accs:
            return
        self._nbusy = True
        mo = self.mo
        due = _time.time() - self.__dict__.get("_ucnt", 0) > 20          # the unread counts on the squares are refreshed every 20 s
        multi = len(self._accounts()) > 1

        def one(a):
            S = MailAcct(G, a)
            hid = S.get("mail_notify_hid")
            if not hid:
                return mo.gmail_call(S, "GET", "profile").get("historyId", ""), []
            try:
                h = mo.gmail_call(S, "GET", "history", {"startHistoryId": hid, "historyTypes": "messageAdded", "labelId": "INBOX", "maxResults": 50})
            except Exception:
                return mo.gmail_call(S, "GET", "profile").get("historyId", ""), []         # the marker was too old: start again from now
            ids = []
            for rec in h.get("history", []) or []:
                for ma in rec.get("messagesAdded", []) or []:
                    m = ma.get("message", {})
                    lb = m.get("labelIds") or []
                    if any(x in lb for x in MAIL_AUTO_READ):
                        continue                                                    # Promotions / Social / Updates: no pop-up, and they are marked read below
                    if m.get("id") and "INBOX" in lb and "DRAFT" not in lb and m["id"] not in ids:          # mail you send to yourself is in the inbox too
                        ids.append(m["id"])
            rows = []
            for mid in ids[-5:]:
                try:
                    g = mo.gmail_call(S, "GET", "messages/" + mid, {"format": "metadata", "metadataHeaders": ["From", "Subject"]})
                except Exception:
                    continue
                hd = {x.get("name", "").lower(): x.get("value", "") for x in g.get("payload", {}).get("headers", [])}
                nm, ad = _parseaddr(hd.get("from", ""))
                rows.append({"from": nm or ad or "Unknown sender", "subject": hd.get("subject", ""), "snippet": _html.unescape(g.get("snippet", ""))[:150],
                             "tid": g.get("threadId", mid), "acct": str(S.get("mail_address", "")), "multi": multi})
            return h.get("historyId") or hid, rows

        S_on = bool(G.get("mail_auto_read", True))

        def work():
            out = []
            for a in accs:                                               # every account is watched, whichever one is open
                try:
                    hid, rows = one(a)
                except Exception:
                    continue
                swept = 0
                if S_on and not MailAcct(G, a).get("imap_host") and _time.time() - self._sweep.get(self._acc_key(a), 0) > 40:
                    self._sweep[self._acc_key(a)] = _time.time()
                    try:
                        swept = self._auto_read(MailAcct(G, a))
                    except Exception:
                        swept = 0
                if swept and a is self._act:
                    self._swept_now = True
                unread = None
                if due and a is not self._act:
                    try:
                        unread = mo.gmail_call(MailAcct(G, a), "GET", "labels/INBOX").get("threadsUnread")
                    except Exception:
                        unread = None
                out.append((a, hid, rows, unread))
            return out

        def done(res, err):
            self._nbusy = False
            if due:
                self._ucnt = _time.time()
            if err or not res:
                return
            allrows = []
            if getattr(self, "_swept_now", False):
                self._swept_now = False
                if self.isVisible() and self.stack.currentIndex() == 0 and not self.query:
                    self.load_labels(quiet=True)
                    self.load_list(reset=False, quiet=True)
            for a, hid, rows, unread in res:
                if hid:
                    MailAcct(G, a)["mail_notify_hid"] = hid
                if unread is not None:
                    a["unread"] = unread
                allrows += rows
                if rows and a is self._act:
                    for r_ in rows:
                        self._topen.pop(r_.get("tid"), None)             # the read-ahead of the other conversations stays
                    if self.isVisible() and self.label == "INBOX" and not self.query and self.stack.currentIndex() == 0:
                        self.load_labels(quiet=True)
                        self.load_list(reset=False, quiet=True)               # the new mail is in the list the moment the pop-up shows
            if allrows:
                self._show_toast(allrows)
            self._rebuild_acc_bar()
        self.run(work, done, any_account=True)

    def _auto_read(self, S):
        """Promotions, Social, Updates and Forums mail is marked as read by itself: only real mail (Primary) stays unread. Returns how many were changed."""
        q = "is:unread (category:promotions OR category:social OR category:updates OR category:forums)"
        n = 0
        for _ in range(4):
            res = self.mo.gmail_call(S, "GET", "messages", params={"q": q, "labelIds": ["INBOX"], "maxResults": 500}) or {}
            ids = [m["id"] for m in (res.get("messages") or [])]
            if not ids:
                break
            self.mo.gmail_call(S, "POST", "messages/batchModify", body={"ids": ids, "removeLabelIds": ["UNREAD"]})
            n += len(ids)
            if len(ids) < 500:
                break
        return n

    def _show_toast(self, rows):
        try:
            w = self.window()
            if w.isActiveWindow() and self.isVisible() and self.host.main_tabs.currentWidget() is self:
                here = str(self.S.get("mail_address", "")).lower()
                rows = [r for r in rows if str(r.get("acct", "")).lower() != here]       # you are looking at this account's mail right now; another account's mail still pops up
                if not rows:
                    return
            old = getattr(self, "_toast", None)
            if old is not None:
                try:
                    old.close()
                except Exception:
                    pass
            ic = self.host.windowIcon().pixmap(64, 64) if hasattr(self.host, "windowIcon") else None
            bg_, fg_, mute_, line_ = self.colors()
            t = MailToast(rows, ic, self._toast_open, (bg_, fg_, mute_, "#2a2e35" if not self.is_light() else "#f1f3f5", self._accent()))
            self._toast = t
            ag = (self.screen() or QApplication.primaryScreen()).availableGeometry()
            t.move(ag.right() - t.width() - 14, ag.bottom() - t.height() - 14)
            t.show()
            try:
                QApplication.alert(w, 0)
            except Exception:
                pass
        except Exception:
            pass

    def _toast_open(self, row):
        h = self.host
        try:
            h.showNormal()
            h.raise_()
            h.activateWindow()
            h.main_tabs.setCurrentWidget(self)
            if row.get("acct") and str(row["acct"]).lower() != str(self.S.get("mail_address", "")).lower():
                self._switch_account(row["acct"])                   # the mail came in on another account: open that one
            self.open_thread(row.get("tid", ""), row.get("subject", ""))
        except Exception:
            pass

    def _push_tick(self):
        try:
            if self.S.get("imap_host") and self.ready():
                import mail_imap as _mi
                _mi.watch(self.S, self._push)
            if self._push.is_set():
                self._push.clear()
                self._pause = 0
                self._busy = False if _time.time() - getattr(self, "_busy_t", 0) > 3 else self._busy
                self._tick()
                self._notify_tick()
        except Exception:
            pass

    def _tick(self):
        # Gmail has no push to a desktop app, so ask for the tiny mailbox change marker every 2 s and reload only when it moves
        import time as _t0
        if self._busy and _t0.time() - getattr(self, "_busy_t", 0) > 12:
            self._busy = False                                       # an answer that never came back (account switched, line dropped) must not stop the mail from updating for good
        if self._busy or self.mo.gmail_blocked() or _t0.time() < getattr(self, "_pause", 0) or not (self.isVisible() and self.ready() and self._loaded and self.stack.currentIndex() == 0):
            return
        import time as _t
        self._busy = True
        self._busy_t = _t0.time()

        old_ = self._hid

        def work():
            tids = []
            cur = ""
            if old_ is not None:
                try:                                                  # ONE request does both jobs: it names the new mailbox marker and what changed since the last one
                    h = self.mo.gmail_call(self.S, "GET", "history", {"startHistoryId": old_, "historyTypes": "messageAdded", "maxResults": 100})
                    cur = h.get("historyId", "") or old_
                    tids = [(ma.get("message") or {}).get("threadId") for rec in (h.get("history") or []) for ma in (rec.get("messagesAdded") or [])]
                except Exception:
                    cur = self.mo.gmail_call(self.S, "GET", "profile").get("historyId", "")
                    tids = None if (cur and cur != old_) else []     # the marker was too old: forget them all
            else:
                cur = self.mo.gmail_call(self.S, "GET", "profile").get("historyId", "")
            new_ = [t for t in dict.fromkeys(x for x in (tids or []) if x)][:20]
            if new_ and cur != old_ and hasattr(self.mo, "gmail_batch"):
                try:                                                  # the new mail itself comes in the same breath, so opening it needs no wait
                    got = self.mo.gmail_batch(self.S, ["threads/%s?format=full" % t for t in new_])
                    mem = self.__dict__.setdefault("_rawmem", {})
                    for t, th in zip(new_, got or []):
                        if isinstance(th, dict) and th.get("messages"):
                            mem[t] = (_t.time(), th)
                            self._raw_put(t, th)
                except Exception:
                    pass
            return cur, tids

        def done(res, err):
            self._busy = False
            if err or not res or not res[0]:
                return
            hid, tids = res
            changed = self._hid is not None and hid != self._hid
            self._hid = hid
            if changed:
                if tids is None:
                    self._topen.clear()
                for t_ in (tids or ()):
                    self._topen.pop(t_, None)
            if changed or _t.time() - self._last_full > 90:
                self._last_full = _t.time()
                self.load_labels(quiet=True)
                self.load_list(reset=False, quiet=True)
        self.run(work, done)

    # ------------------------------------------------------------- sidebar
    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.stack.currentIndex() == 1 and getattr(self, "msgs", None) and abs(self.sa.viewport().width() - getattr(self, "_rw", 0)) > 80:
            t_ = self.__dict__.get("_rrt")
            if t_ is None:
                t_ = self._rrt = QTimer(self)
                t_.setSingleShot(True)
                t_.timeout.connect(self._rerender)
            t_.start(220)                                        # drawn again once, when the dragging stops (not every quarter second while it goes on)

    def _rerender(self):
        if self.stack.currentIndex() == 1 and getattr(self, "msgs", None) and abs(self.sa.viewport().width() - getattr(self, "_rw", 0)) > 80:
            self._clear_thread()
            self._render_thread()

    def _save_side_width(self):
        w = self.split.sizes()[0]
        if w >= 170 and w != self.S.get("mail_side_w"):
            self.S["mail_side_w"] = int(w)
            try:
                self.get_M().save_settings()
            except Exception:
                pass

    def _collapsed(self):
        if "mail_collapsed" not in self.S:                       # first time: every group starts closed
            names = {full for _n, _i, _l, full in mail_label_tree(self.labels)}
            return {n for n in names if any(o.startswith(n + "/") for o in names)}
        return set(self.S.get("mail_collapsed") or [])

    def _fill_side(self):
        self.side.blockSignals(True)
        self.side.clear()
        for lid, nm in MAIL_SYSTEM:
            it = _QLWI(nm)
            it.setData(Qt.ItemDataRole.UserRole, lid)
            it.setData(Qt.ItemDataRole.UserRole + 1, nm)
            self.side.addItem(it)
        hdr = _QLWI("Labels")
        hdr.setFlags(Qt.ItemFlag.NoItemFlags)
        f = hdr.font()
        f.setBold(True)
        hdr.setFont(f)
        self.side.addItem(hdr)
        new = _QLWI("+  Create label")
        new.setData(Qt.ItemDataRole.UserRole, "__NEW__")
        new.setData(Qt.ItemDataRole.UserRole + 1, "+  Create label")
        self.side.addItem(new)
        tree = mail_label_tree(self.labels)
        names = {full for _n, _i, _l, full in tree}
        coll = self._collapsed()
        for nm, ind, lid, full in tree:
            parts = full.split("/")
            if any("/".join(parts[:k]) in coll for k in range(1, len(parts))):
                continue                                           # a parent above it is collapsed
            has_kids = any(o.startswith(full + "/") for o in names)
            arrow = ("\u25b8 " if full in coll else "\u25be ") if has_kids else "    "
            base = "    " * ind + arrow + nm
            it = _QLWI(base)
            it.setData(Qt.ItemDataRole.UserRole, lid)
            it.setData(Qt.ItemDataRole.UserRole + 1, base)
            it.setData(Qt.ItemDataRole.UserRole + 2, full)
            it.setData(Qt.ItemDataRole.UserRole + 3, (ind, has_kids))
            it.setIcon(mail_swatch(self.lcol.get(lid, MAIL_NOCOL)))
            self.side.addItem(it)
        for i in range(self.side.count()):
            if self.side.item(i).data(Qt.ItemDataRole.UserRole) == self.label:
                self.side.setCurrentRow(i)
                break
        self.side.blockSignals(False)

    def _drag_end(self):
        try:
            self.side._clear_hl()
        except Exception:
            pass

    def _drop_plan(self, it):
        """What dropping an email on this folder or label does: (add, remove, trash, words), or None when it cannot take one."""
        lid = it.data(Qt.ItemDataRole.UserRole)
        if lid == "INBOX":
            return (["INBOX"], ["TRASH", "SPAM"], False, "Moved back to the Inbox")
        if lid == "TRASH":
            return ([], [], True, "Moved to the Trash")
        if lid == "SPAM":
            return (["SPAM"], ["INBOX"], False, "Moved to Spam")
        if lid == "STARRED":
            return (["STARRED"], [], False, "Starred")
        if lid and lid not in ("SENT", "DRAFT", "ALL", "__NEW__") and any(lid == x[2] for x in mail_label_tree(self.labels)):
            return ([lid], [], False, "Labelled " + str(it.data(Qt.ItemDataRole.UserRole + 2) or ""))
        return None

    def _drop_on(self, it, ids):
        plan = self._drop_plan(it)
        if not plan or not ids:
            return
        add, remove, trash, words = plan
        done = (lambda: self._drop_removed(ids)) if trash else (lambda: self.say(words))
        self.modify(ids, add=add, remove=remove, trash=trash, cb=done)
        if trash:
            self.say(words)

    def _drop_removed(self, ids):
        for t in ids:
            r = self._row_of(t)
            if r >= 0:
                self.list.takeItem(r)
        self.rows = [x for x in self.rows if x["id"] not in ids]
        self.update_bulk()

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.Resize and obj is getattr(self, "_sa_vp", None) and getattr(self, "msgs", None) and self.stack.currentIndex() == 1:
            t_ = self.__dict__.get("_vrt")
            if t_ is None:
                t_ = self._vrt = QTimer(self)
                t_.setSingleShot(True)
                t_.timeout.connect(self._settle_check)
            t_.start(60)                                         # the page got its real width: if the email was drawn for another one, it is drawn again
        if obj is self.side.viewport() and ev.type() == QEvent.Type.MouseButtonPress and ev.button() == Qt.MouseButton.LeftButton:
            it = self.side.itemAt(ev.position().toPoint())
            info = it.data(Qt.ItemDataRole.UserRole + 3) if it else None
            if info and info[1]:
                fm = _QFM(it.font())
                x0 = self.side.visualItemRect(it).left() + 14 + 14 + 14 + fm.horizontalAdvance("    " * info[0])          # the colour square sits in front of the text
                if x0 - 8 <= ev.position().x() <= x0 + fm.horizontalAdvance("\u25be ") + 12:
                    full = it.data(Qt.ItemDataRole.UserRole + 2)
                    coll = self._collapsed()
                    coll.symmetric_difference_update({full})
                    self.S["mail_collapsed"] = sorted(coll)
                    try:
                        self.get_M().save_settings()
                    except Exception:
                        pass
                    self._fill_side()
                    self._apply_counts()
                    return True
        return super().eventFilter(obj, ev)

    def _apply_counts(self):
        counts = getattr(self, "_counts_keep", {})
        for i in range(self.side.count()):
            it = self.side.item(i)
            lid = it.data(Qt.ItemDataRole.UserRole)
            if lid in counts:
                un, tot = counts[lid]
                n = tot if lid == "DRAFT" else un
                base = it.data(Qt.ItemDataRole.UserRole + 1)
                it.setText("%s   %d" % (base, n) if n else base)
                f = it.font()
                f.setBold(bool(un) and lid != "DRAFT")
                it.setFont(f)

    # ---- labels made here are made in Gmail itself
    def _label_dialog(self, title, name="", parent=""):
        d = _QD(self)
        d.setWindowTitle(title)
        v = _VB(d)
        v.addWidget(_QL("Label name"))
        le = _QLE(name)
        v.addWidget(le)
        cb = None
        if not name:
            v.addWidget(_QL("Put it inside"))
            cb = _QCombo()
            cb.addItem("(top level)", "")
            for _n, _i, _l, full in mail_label_tree(self.labels):
                cb.addItem(full, full)
            if parent:
                k = cb.findData(parent)
                cb.setCurrentIndex(max(0, k))
            v.addWidget(cb)
        cc = None
        if not name:
            v.addWidget(_QL("Colour"))
            cc = _QPB("No colour  (press to choose)")
            cc._hx = ""

            def choose(_=False, cc=cc):
                hx = mail_pick_color(d, cc._hx)
                if hx is not None:
                    cc._hx = hx
                    cc.setIcon(mail_swatch(hx) if hx else _QIcon())
                    cc.setText("Colour chosen" if hx else "No colour  (press to choose)")
            cc.clicked.connect(choose)
            v.addWidget(cc)
        row = _HB()
        row.addStretch(1)
        ok = _QPB("Create" if not name else "Rename")
        no = _QPB("Cancel")
        ok.clicked.connect(d.accept)
        no.clicked.connect(d.reject)
        ok.setDefault(True)
        row.addWidget(no)
        row.addWidget(ok)
        v.addLayout(row)
        if d.exec() != _QD.DialogCode.Accepted or not le.text().strip():
            return None
        self._dlg_col = cc._hx if cc else ""
        return le.text().strip().replace("/", "-"), (cb.currentData() if cb else "")

    def new_label(self, parent="", name=""):
        r = self._label_dialog("Create label", name or "", parent or "")
        if not r or self._need_modify():
            return
        full = (r[1] + "/" if r[1] else "") + r[0]
        col = getattr(self, "_dlg_col", "")

        def work():
            body = {"name": full, "labelListVisibility": "labelShow", "messageListVisibility": "show"}
            if col:
                body["color"] = {"backgroundColor": col, "textColor": mail_text_on(col)}
            return self.mo.gmail_call(self.S, "POST", "labels", body=body)

        def done(res, err):
            if err:
                self.say(err, True)
                return
            self.say("Label created: " + full)
            try:
                self.get_M().save_settings()
            except Exception:
                pass
            self.load_labels(quiet=True)
        self.run(work, done)

    def _side_menu(self, pos):
        it = self.side.itemAt(pos)
        full = it.data(Qt.ItemDataRole.UserRole + 2) if it else None
        if not full:
            return
        lid = it.data(Qt.ItemDataRole.UserRole)
        m = _QMenu(self)
        a1 = m.addAction("New label inside it")
        a2 = m.addAction("Rename")
        a3 = m.addAction("Delete label")
        a4 = m.addAction(mail_swatch(self.lcol.get(lid, MAIL_NOCOL)), "Colour...")
        act = m.exec(self.side.viewport().mapToGlobal(pos))
        if act is a4:
            hx = mail_pick_color(self, self.lcol.get(lid, ""))
            if hx and not self._need_modify():
                self.run(lambda: self.mo.gmail_call(self.S, "PUT", "labels/" + lid, body={"id": lid, "name": full, "color": {"backgroundColor": hx, "textColor": mail_text_on(hx)}}),
                         lambda res, err: (self.say(err, True) if err else (self.say("Colour changed"), self.load_labels(quiet=True))))
            return
        if act is a1:
            self.new_label(full)
        elif act is a2:
            r = self._label_dialog("Rename label", full.split("/")[-1])
            if r and not self._need_modify():
                newfull = "/".join(full.split("/")[:-1] + [r[0]])
                self.run(lambda: self.mo.gmail_call(self.S, "PUT", "labels/" + lid, body={"id": lid, "name": newfull}),
                         lambda res, err: (self.say(err, True) if err else (self.say("Renamed"), self.load_labels(quiet=True))))
        elif act is a3:
            if _QMB.question(self, "Delete label", "Delete the label '%s'? The emails stay, they just lose this label." % full) == _QMB.StandardButton.Yes and not self._need_modify():
                self.run(lambda: self.mo.gmail_call(self.S, "DELETE", "labels/" + lid),
                         lambda res, err: (self.say(err, True) if err else (self.say("Label deleted"), self.load_labels(quiet=True))))

    def _set_labs(self, it, ids):
        it.setData(ROLE_LABS, self._label_cols(ids))
        it.setData(ROLE_LABN, self._label_names(ids))
        user = {l: f for _n, _i, l, f in mail_label_tree(self.labels)}
        it.setData(ROLE_LABI, [(i, user[i]) for i in (ids or []) if i in user and self.lcol.get(i, MAIL_NOCOL) != MAIL_NOCOL])

    def open_label(self, lid):
        """Go to that label's own list (a click on the label block of a row)."""
        for i in range(self.side.count()):
            if self.side.item(i).data(Qt.ItemDataRole.UserRole) == lid:
                self.side.setCurrentRow(i)
                self.side.scrollToItem(self.side.item(i))
                return
        self.label = lid
        self.search.clear()
        self.query = ""
        self.stack.setCurrentIndex(0)
        self.load_list(reset=True)

    def _label_names(self, ids):
        user = {l: f for _n, _i, l, f in mail_label_tree(self.labels)}
        return [user[i].split("/")[-1] for i in (ids or []) if i in user and self.lcol.get(i, MAIL_NOCOL) != MAIL_NOCOL]

    def _label_cols(self, ids):
        user = {l for _n, _i, l, _f in mail_label_tree(self.labels)}
        return [self.lcol[i] for i in (ids or []) if i in user and self.lcol.get(i, MAIL_NOCOL) != MAIL_NOCOL]   # a label with no colour of its own shows nothing: no grey box on mail nobody sorted

    def _mark_done(self, tids):
        """Remembers when a conversation was filed with Done (or moved out of the Inbox), so the Inbox check does not bring it back until something NEW arrives in it."""
        d = self.G.setdefault("mail_done", {})
        now = int(_time.time() * 1000)
        for t in tids:
            d[t] = now
        if len(d) > 4000:
            for k in sorted(d, key=d.get)[:len(d) - 3000]:
                d.pop(k, None)
        try:
            self.get_M().save_settings()
        except Exception:
            pass

    def done_threads(self, tids, at=None):
        """Done: each conversation goes under the label(s) it already has and out of the Inbox. One with no label asks which label."""
        tids = [t for t in dict.fromkeys(tids) if t]
        if not tids:
            return
        user = {l: f for _n, _i, l, f in mail_label_tree(self.labels)}
        rows = {r["id"]: r for r in self.rows}
        have = [t for t in tids if any(l in user for l in (rows.get(t) or {}).get("labels") or [])]
        none = [t for t in tids if t not in have]
        if have:
            nm = sorted({user[l].split("/")[-1] for t in have for l in (rows.get(t) or {}).get("labels") or [] if l in user})
            self.modify(have, remove=["INBOX"], cb=lambda: (self._drop_removed(have) if self.label == "INBOX" else None,
                                                             self.say("Done: moved to %s" % (", ".join(nm[:3]) + (" ..." if len(nm) > 3 else "")))))
        if none:
            self.say("Choose the label for %s" % ("this conversation" if len(none) == 1 else "these conversations"))
            self.pick_label(none, set(), move=True, at=at)

    def _recent_sweep(self):
        """Every few minutes, and only the LAST 3 DAYS (never the old mailbox): a conversation that is not in the Inbox (filed in one of your labels, or only under Sent) and in which somebody
        wrote NEW mail after you filed it goes back in the Inbox, keeping its labels, so a reply is never missed. One you filed (Done, Move to, Archive) stays filed until something newer arrives in it.
        A conversation under your own label only comes back for a new email from somebody else; your own sent reply never takes it out of its label."""
        if self.S.get("imap_host") or not self.S.get("gmail_modify"):
            return
        now = _time.time()
        if now - getattr(self, "_rs_at", 0) < 300:
            return
        self._rs_at = now
        S = self.S
        done = dict(self.G.get("mail_done") or {})
        seen = self.G.setdefault("mail_seen", {})                     # {conversation: newest mail time when the program first saw it outside the Inbox}
        TABS = ("CATEGORY_UPDATES", "CATEGORY_PROMOTIONS", "CATEGORY_SOCIAL", "CATEGORY_FORUMS")
        limit_ms = (now - 3 * 86400) * 1000

        def work():
            n = 0
            j = self.mo.gmail_call(S, "GET", "threads", {"q": "-in:inbox -in:trash -in:spam -in:drafts newer_than:3d", "maxResults": 40}) or {}
            for t in j.get("threads", []) or []:
                try:
                    th = self.mo.gmail_call(S, "GET", "threads/%s" % t["id"], {"format": "minimal"})
                    ms = [m for m in th.get("messages", []) or [] if "TRASH" not in (m.get("labelIds") or []) and "DRAFT" not in (m.get("labelIds") or [])]
                    if not ms:
                        continue
                    last = max(ms, key=lambda m: int(m.get("internalDate") or 0))
                    newest = int(last.get("internalDate") or 0)
                    if newest < limit_ms:
                        continue                                            # nothing in the last 3 days: never touched
                    labelled = any(_is_user_label(x) for m in ms for x in (m.get("labelIds") or []))
                    incoming = "SENT" not in (last.get("labelIds") or [])
                    if labelled and not incoming:
                        continue                                            # your own reply does not take it out of its label
                    if not incoming and not any("SENT" not in (m.get("labelIds") or []) for m in ms):
                        continue                                            # not a conversation: only you wrote
                    dts = done.get(t["id"])
                    if dts and newest <= dts + 8000:
                        continue                                            # you filed it and nothing newer came
                    if not dts and not incoming:
                        continue
                    # A conversation is only brought back for mail that arrived AFTER the program first saw it outside the Inbox. Mail you filed
                    # somewhere else (Gmail on the web, your phone, a Gmail filter) or while the program was closed has no record here, and must stay filed.
                    base = seen.get(t["id"])
                    if base is None:
                        seen[t["id"]] = newest
                        continue
                    if newest <= base + 8000:
                        continue
                    self.mo.gmail_call(S, "POST", "threads/%s/modify" % t["id"], body={"addLabelIds": ["INBOX", "CATEGORY_PERSONAL"], "removeLabelIds": list(TABS)})
                    seen.pop(t["id"], None)
                    n += 1
                except Exception as e:
                    if "limit" in str(e).lower():
                        break
            if len(seen) > 6000:
                for k_ in list(seen)[:len(seen) - 4000]:
                    seen.pop(k_, None)
            try:
                self.get_M().save_settings()
            except Exception:
                pass
            return n

        def fin(res, err):
            if res:
                self._diag("Mail: %d ongoing conversation(s) put back in the Inbox" % res)
                self._lcache.clear()
                self.load_list(reset=False, quiet=True)
        self.run(work, fin)

    # ---- the attachment chips of the list: hover to see it, click to open, right-click for more
    def _chip_files(self, tid):
        """{file name: (message id, attachment)} of a conversation (read once, then from memory)."""
        c = self.__dict__.setdefault("_chipc", {})
        if tid in c:
            return c[tid]
        th = self.mo.gmail_call(self.S, "GET", "threads/" + tid, {"format": "full"})
        out = {}
        for m_ in th.get("messages", []) or []:
            for a in mail_parts(m_.get("payload"))[2]:
                if a.get("name") and a["name"] not in out and (a.get("id") or a.get("data")):
                    out[a["name"]] = (m_["id"], a)
        if len(c) > 60:
            c.clear()
        c[tid] = out
        return out

    def _chip_open(self, tid, name):
        self.say("Opening %s..." % name)

        def work():
            mid, a = self._chip_files(tid)[name]
            return self._att_bytes(mid, a)
        self.run(work, lambda res, err: self._open_bytes(name, res) if not err else self.say("Could not open %s: %s" % (name, err), True))

    def _chip_save(self, tid, name):
        def work():
            return self._chip_files(tid)[name]
        self.run(work, lambda res, err: self._save_attachment(res[0], res[1]) if not err else self.say(str(err), True))

    def _chip_menu(self, tid, name, gpos):
        m = _QMenu(self)
        if name == "+":
            m.addAction("Open the mail to see all the files", lambda: self._open_thread_id(tid))
        else:
            m.addAction("Open  " + name, lambda: self._chip_open(tid, name))
            m.addAction("Save as...", lambda: self._chip_save(tid, name))
            m.addSeparator()
            m.addAction("Open the mail", lambda: self._open_thread_id(tid))
        m.exec(gpos)

    def _open_thread_id(self, tid):
        for i in range(self.list.count()):
            it = self.list.item(i)
            if it.data(ROLE_THREAD) == tid:
                self._open_item(it)
                return

    def _chip_hover(self, tid, name, gbox, lst):
        """A small preview next to the chip after a short pause: the picture, or the first page of a PDF; other files show their name."""
        t = self.__dict__.get("_chip_t")
        if t is None:
            t = self._chip_t = QTimer(self)
            t.setSingleShot(True)
            t.timeout.connect(self._chip_show)
        t.stop()
        pop = self.__dict__.get("_chip_pop")
        if pop is not None:
            pop.hide()
        self._chip_want = (tid, name, gbox, lst)
        if tid and name and name != "+" and gbox is not None:
            t.start(450)

    def _chip_show(self):
        tid, name, gbox, lst = self._chip_want
        if not (tid and name) or name == "+":
            return
        ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        gp = lst.viewport().mapToGlobal(gbox.bottomLeft())
        if ext not in ("jpg", "jpeg", "png", "gif", "webp", "bmp", "pdf", "dxf", "dwg", "tif", "tiff", "heic"):
            QToolTip.showText(gp, name + "\nClick to open, right-click for more.", lst)
            return
        key = ("chip", tid, name)
        pc = self.__dict__.setdefault("_chip_pm", {})
        if key in pc:
            self._chip_popup(pc[key], gp, name)
            return
        want = self._chip_want

        cad = ext in ("dxf", "dwg")

        def work():
            mid, a = self._chip_files(tid)[name]
            data = self._att_bytes(mid, a)
            return mail_cad_png(data, name) if cad else data                    # a drawing is drawn to a picture here, off the screen thread

        def done(res, err):
            if self._chip_want != want:
                return
            if err:
                QToolTip.showText(gp, name + "\n" + str(err)[:200], lst)
                return
            if not res:
                return
            pm = mail_pdf_pixmap(res, 520) if ext == "pdf" else mail_pixmap(res)
            if pm.isNull():
                QToolTip.showText(gp, name + "\nNo preview for this file. Click to open it.", lst)
                return
            pm = pm.scaled(420, 420, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            if len(pc) > 30:
                pc.clear()
            pc[key] = pm
            self._chip_popup(pm, gp, name)
        QToolTip.showText(gp, "Loading " + name + "...", lst)
        self.run(work, done)

    def _chip_popup(self, pm, gp, name):
        pop = self.__dict__.get("_chip_pop")
        if pop is None:
            pop = self._chip_pop = _QL()
            pop.setWindowFlags(Qt.WindowType.ToolTip)
            pop.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
            pop.setStyleSheet("background:#ffffff;border:1px solid #8a9099;padding:4px;")
        QToolTip.hideText()
        pop.setPixmap(pm)
        pop.adjustSize()
        pop.move(gp + QPoint(0, 4))
        pop.show()

    def _row_menu(self, pos):
        it = self.list.itemAt(pos)
        if it is None:
            return
        try:
            _nm, _gb = self.list.itemDelegate().chip_at(self.list.indexFromItem(it), self.list.visualItemRect(it), pos)
        except Exception:
            _nm = ""
        if _nm:
            self._chip_menu(it.data(ROLE_THREAD), _nm, self.list.viewport().mapToGlobal(pos))
            return
        tid = it.data(ROLE_THREAD)
        ids = self.checked_ids() if it.data(ROLE_CHECK) else [tid]
        rows = {r["id"]: r for r in self.rows}
        have = set.intersection(*[set((rows.get(t) or {}).get("labels") or []) for t in ids]) if ids else set()
        m = _QMenu(self)
        a_open = m.addAction("Open")
        m.addSeparator()
        a_read = m.addAction("Mark as read")
        a_unr = m.addAction("Mark as unread")
        a_star = m.addAction("Star / unstar")
        m.addSeparator()
        a_done = m.addAction("\u2713  Done: move to its label") if self.label == "INBOX" else None
        if a_done is not None:
            m.addSeparator()
        a_lab = m.addAction("Label as...")                              # a small searchable list, not a menu of every label
        a_mov = m.addAction("Move to...")
        acts, mvacts, a_new, a_spam = {}, {}, object(), object()
        a_inb = m.addAction("\u21a9  Move back to the Inbox") if self.label != "INBOX" else object()        # one click, from any label, Trash or Spam
        m.addSeparator()
        a_proj = m.addAction("Create a project from this mail") if (len(ids) == 1 and getattr(self.host, "board_page", None) is not None) else None
        a_link = m.addAction("Add to a project...") if (getattr(self.host, "board_page", None) is not None) else None
        m.addSeparator()
        a_arc = m.addAction("Archive")
        a_rule = m.addAction("Always sort emails like this into a label...")
        a_del = m.addAction("Delete")
        act = m.exec(self.list.viewport().mapToGlobal(pos))
        if act is None:
            return
        if a_done is not None and act is a_done:
            self.done_threads(ids, at=self.list.viewport().mapToGlobal(pos))
            return
        if act is a_lab:
            self.pick_label(ids, have, move=False, at=self.list.viewport().mapToGlobal(pos))
            return
        if act is a_mov:
            self.pick_label(ids, have, move=True, at=self.list.viewport().mapToGlobal(pos))
            return
        if act is a_open:
            self.open_thread(tid, it.data(ROLE_SUBJECT) or "")
        elif act is a_read:
            self.act("read", ids)
        elif act is a_unr:
            self.act("unread", ids)
        elif act is a_star:
            on = not bool(it.data(ROLE_STAR))
            for t in ids:
                r_ = self._row_of(t)
                if r_ >= 0:
                    self.toggle_star(t, on, r_)
        elif a_link is not None and act is a_link:
            self.link_to_project([rows.get(t) or {"id": t, "subject": it.data(ROLE_SUBJECT) or ""} for t in ids])
        elif a_proj is not None and act is a_proj:
            self.project_from_mail(rows.get(tid) or {"subject": it.data(ROLE_SUBJECT) or ""})
        elif act is a_rule:
            self._rule_from_row(rows.get(tid) or next((r_ for r_ in self.rows if r_["id"] == tid), {}))
        elif act is a_arc:
            self.act("archive", ids)
        elif act is a_del:
            self.act("trash", ids)
        elif act is a_new:
            self.new_label()
        elif act is a_inb:                                                  # back into the Inbox (also out of Trash and Spam), whatever folder it is in now
            self.modify(ids, add=["INBOX"] + ([] if self.S.get("imap_host") else ["CATEGORY_PERSONAL"]),
                        remove=["TRASH", "SPAM"] + ([] if self.S.get("imap_host") else ["CATEGORY_UPDATES", "CATEGORY_PROMOTIONS", "CATEGORY_SOCIAL", "CATEGORY_FORUMS"]),
                        cb=lambda: (self._drop_removed(ids) if self.label != "INBOX" else None, self.say("Moved back to the Inbox")))
        elif act is a_spam:
            self.modify(ids, add=["SPAM"], remove=["INBOX"], cb=lambda: (self._drop_removed(ids) if self.label not in ("SPAM", "ALL") else None, self.say("Moved to Spam")))
        elif act in mvacts:                                                 # moved: in the label and no longer in the Inbox
            lid, full = mvacts[act]
            self.modify(ids, add=[lid], remove=["INBOX"], cb=lambda: (self._drop_removed(ids) if self.label == "INBOX" else None, self.say("Moved to " + full)))
        elif act in acts:
            lid, full = acts[act]
            if lid in have:
                self.modify(ids, remove=[lid], cb=lambda: self.say("Removed " + full))
            else:
                self.modify(ids, add=[lid], cb=lambda: self.say("Labelled " + full))

    def link_to_project(self, rs):
        """Attaches the mail(s) to an existing project: the project shows it (and opens it from there) and the mail stays in Gmail as it is."""
        from PySide6.QtWidgets import QInputDialog
        bp = getattr(self.host, "board_page", None)
        if bp is None or not rs:
            return
        if not bp.api.signed_in():
            _QMB.information(self, "Projects", "Sign in to the Projects tool first.")
            return
        ps = bp.project_choices()
        if not ps:
            _QMB.information(self, "Projects", "There are no open projects yet. Use 'Create a project from this mail' instead.")
            return
        names = ["%s%s" % (p.get("title") or "", ("   [" + p["client"] + "]") if p.get("client") else "") for p in ps]
        pick, ok = QInputDialog.getItem(self, "Add to a project", "Add %d mail%s to:" % (len(rs), "" if len(rs) == 1 else "s"), names, 0, False)
        if not ok:
            return
        p = ps[names.index(pick)]
        n = 0
        for r in rs:
            n += 1 if bp.link_mail(p["id"], {"tid": r.get("id") or r.get("tid"), "subject": r.get("subject"), "from": r.get("from"), "acct": str(self.S.get("mail_address", ""))}) else 0
        self.say("Added to %s" % (p.get("title") or "the project") if n else "Already linked to %s" % (p.get("title") or "that project"))

    def project_from_mail(self, r):
        """A new project filled in from what the mail is about: its subject, who it is from, an erf number, urgency and a date if it names one."""
        bp = getattr(self.host, "board_page", None)
        if bp is None:
            return
        subj = re.sub(r"^\s*((re|fw|fwd|aw)\s*:\s*)+", "", str(r.get("subject") or ""), flags=re.I).strip()
        who = str(r.get("from") or "").strip()
        snip = str(r.get("snippet") or "").strip()
        blob = subj + " " + snip
        erf = re.search(r"\b(erf|stand|lot|plot)\s*(no\.?)?\s*(\d{1,6})\b", blob, re.I)
        client = " · ".join(x for x in (who if who != "Unknown sender" else "", ("Erf " + erf.group(3)) if erf else "") if x)
        pr = "urgent" if re.search(r"\b(urgent|urgently|asap|immediately|emergency)\b", blob, re.I) else ("high" if re.search(r"\b(today|deadline|tomorrow|by (monday|tuesday|wednesday|thursday|friday))\b", blob, re.I) else "normal")
        due = None
        d = re.search(r"\b(20\d\d)[-/](\d\d)[-/](\d\d)\b", blob)
        if d:
            due = "%s-%s-%s" % d.groups()
        title = subj or ("Mail from " + who if who else "New project")
        notes = "From: %s\nSubject: %s\n\n%s\n\n(Created from a mail on %s)" % (who, subj, snip, _btime.strftime("%Y-%m-%d"))
        row = {"title": title[:140], "client": client or None, "priority": pr, "due": due, "notes": notes, "status": "todo"}
        if r.get("id"):
            row["mails"] = _json.dumps([{"tid": r.get("id"), "subject": subj[:140], "from": who[:80], "acct": str(self.S.get("mail_address", ""))}])
        try:
            self.host.main_tabs.setCurrentWidget(bp)
        except Exception:
            pass
        bp.edit(row, "todo")

    def pick_label(self, ids, have=(), move=False, at=None):
        """Label or move the emails with the searchable label list. Recently used labels come first."""
        if not ids:
            return
        from PySide6.QtGui import QCursor
        tree = mail_label_tree(self.labels)
        entries = [(lid, full, mail_swatch(self.lcol.get(lid, MAIL_NOCOL)), ind, (lid in have) if not move else None) for nm, ind, lid, full in tree]
        extra = [("INBOX", "Inbox", None, 0, None), ("SPAM", "Spam", None, 0, None)] if move else []
        extra.append(("__new__", "Create new label...", None, 0, None))
        recent = list(self.G.get("mail_label_recent") or [])
        names = {lid: full for _n, _i, lid, full in tree}

        def chosen(k):
            if k == "__new__" or str(k).startswith("__new__:"):
                self.new_label("", str(k)[8:] if str(k).startswith("__new__:") else "")
                return
            if k == "INBOX":
                self.modify(ids, add=["INBOX"] + ([] if self.S.get("imap_host") else ["CATEGORY_PERSONAL"]), remove=["TRASH", "SPAM"],
                            cb=lambda: (self._drop_removed(ids) if self.label != "INBOX" else None, self.say("Moved back to the Inbox")))
                return
            if k == "SPAM":
                self.modify(ids, add=["SPAM"], remove=["INBOX"], cb=lambda: (self._drop_removed(ids) if self.label not in ("SPAM", "ALL") else None, self.say("Moved to Spam")))
                return
            full = names.get(k, k)
            rec = [k] + [x for x in (self.G.get("mail_label_recent") or []) if x != k]
            self.G["mail_label_recent"] = rec[:12]
            if move:
                self.modify(ids, add=[k], remove=["INBOX"], cb=lambda: (self._drop_removed(ids) if self.label == "INBOX" else None, self.say("Moved to " + full)))
            elif k in have:
                self.modify(ids, remove=[k], cb=lambda: self.say("Removed " + full))
            else:
                self.modify(ids, add=[k], cb=lambda: self.say("Labelled " + full))
        n = len(ids)
        title = ("Move %s to" if move else "Label %s as") % ("this email" if n == 1 else "%d emails" % n)
        p = LabelPicker(self, title, entries, chosen, recent=recent, extra=extra)
        p.popup(at or QCursor.pos())

    def _fill_label_menu(self):
        self.label_menu.clear()
        tree = mail_label_tree(self.labels)
        if not tree:
            self.label_menu.addAction("No labels yet").setEnabled(False)
        for nm, ind, lid, full in tree:
            a = self.label_menu.addAction(mail_swatch(self.lcol.get(lid, MAIL_NOCOL)), full)
            a.triggered.connect(lambda _=False, lid=lid, full=full: self.modify(self.checked_ids() or ([self.cur] if self.cur else []), add=[lid],
                                                                              cb=lambda: self.say("Labelled " + full)))
        self.label_menu.addSeparator()
        self.label_menu.addAction("Create new label...").triggered.connect(lambda: self.new_label())

    def _side_clicked(self, it):
        lid = it.data(Qt.ItemDataRole.UserRole)
        if lid in (None, "__NEW__") or lid != self.label:
            return                                           # a different label is handled by _side_changed
        if self.query:
            self.search.clear()
            self.query = ""
            self.stack.setCurrentIndex(0)
            self.load_list(reset=True)
        elif self.stack.currentIndex() == 1:
            self._back()                                      # Inbox clicked again while reading: back to the list

    def _side_changed(self, cur, _prev):
        if cur is None or cur.data(Qt.ItemDataRole.UserRole) is None:
            return
        if cur.data(Qt.ItemDataRole.UserRole) == "__NEW__":
            self.side.blockSignals(True)
            for i in range(self.side.count()):
                if self.side.item(i).data(Qt.ItemDataRole.UserRole) == self.label:
                    self.side.setCurrentRow(i)
            self.side.blockSignals(False)
            self.new_label()
            return
        self.label = cur.data(Qt.ItemDataRole.UserRole)
        self.search.clear()
        self.query = ""
        self.stack.setCurrentIndex(0)
        self.load_list(reset=True)

    def load_labels(self, quiet=False):
        def work():
            labs = self.mo.gmail_call(self.S, "GET", "labels").get("labels", [])
            prof = {}
            try:
                prof = self.mo.gmail_call(self.S, "GET", "profile")
            except Exception:
                pass
            counts = {}
            ids = ["INBOX", "DRAFT"] + ([] if quiet else [x["id"] for x in labs if x.get("type") == "user"][:40])
            for lid in ids:
                try:
                    j = self.mo.gmail_call(self.S, "GET", "labels/" + lid)
                    counts[lid] = (int(j.get("threadsUnread", 0) or 0), int(j.get("threadsTotal", 0) or 0))
                except Exception:
                    pass
            return labs, prof.get("emailAddress", ""), counts, prof.get("historyId", "")

        def done(res, err):
            if err:
                if not quiet:
                    self.say(err, True)
                return
            labs, me, counts, hid0 = res
            if self._hid is None and hid0:
                self._hid = hid0
            if me:
                self.me = me.lower()
            counts = dict(getattr(self, "_counts_keep", {}), **counts)
            self._counts_keep = counts
            QTimer.singleShot(0, self._rebuild_acc_bar)
            sg = lambda ls: [(x.get("id"), x.get("name"), (x.get("color") or {}).get("backgroundColor")) for x in ls]
            if sg(labs) != sg(self.labels):
                self.labels = labs
                self.lcol = {x.get("id"): (x.get("color") or {}).get("backgroundColor") or MAIL_NOCOL for x in labs}
                self._disk_soon()
                self._fill_side()
                for i in range(self.list.count()):
                    it = self.list.item(i)
                    r_ = self.rows[i] if i < len(self.rows) else None
                    if r_:
                        self._set_labs(it, r_.get("labels"))
                self.list.viewport().update()
            self._apply_counts()
        self.run(work, done)

    # ---------------------------------------------------------------- list
    def _do_search(self):
        self._st.stop()
        q = self.search.text().strip()
        if q == self.query and self.list.count() and not getattr(self, "_local_only", False):
            return
        self._local_only = False
        self.query = q
        self.stack.setCurrentIndex(0)
        self.load_list(reset=True)

    def _search_typed(self, text):
        """Search as you type: the conversations already on this computer that fit show at once (every keystroke); Gmail's full answer replaces them 0.3 s after you stop."""
        if getattr(self, "_loading_text", False) or not self.ready():
            return
        q = text.strip()
        if not q:
            self._st.stop()
            if self.query:
                self.query = ""
                self.stack.setCurrentIndex(0)
                self.load_list(reset=True)
            return
        self.stack.setCurrentIndex(0)
        words, ops = [], []
        for w_ in q.lower().split():
            if ":" in w_:
                k_, _s, v_ = w_.partition(":")
                (ops if k_ in ("from", "to", "subject") and v_ else []).append((k_, v_))
                if k_ not in ("from", "to", "subject"):
                    ops = None
                    break
            else:
                words.append(w_)
        if any(w_ not in _SQ_DROP for w_ in words):
            words = [("ext" if w_ in _SQ_EXT else w_) for w_ in words if w_ not in _SQ_DROP]          # same smart words as the full search
        if ops is not None:
            seen, rows = set(), []
            for key_, ent in list(self._lcache.items()):
                if key_[1]:
                    continue
                for r in ent[0]:
                    if r["id"] in seen:
                        continue
                    seen.add(r["id"])
                    hay = ((r.get("sender") or "") + " " + (r.get("subject") or "") + " " + (r.get("snippet") or "") + " " + (r.get("addr") or "") + " " + (r.get("_from") or "") + " " + (r.get("_to") or "")).lower()
                    if all(w_ in hay for w_ in words) and all(v_ in {"from": (r.get("_from") or "") + (r.get("addr") or ""), "to": r.get("_to") or "", "subject": (r.get("subject") or "").lower()}[k_].lower() for k_, v_ in ops):
                        rows.append(r)
            rows.sort(key=lambda r: -int(r.get("date") or 0))
            self._local_only = True
            self.rows = rows[:MAIL_PAGE]
            self.next_token = ""
            self.tokens = [""]
            self._fill_list()
            self.page_lbl.setText("%d found here, asking Gmail for the rest..." % len(rows) if rows else "Asking Gmail...")
        self._st.start()

    def _cat_changed(self, i):
        self.cat = i
        if self.label == "INBOX" and not self.query:
            self.load_list(reset=True)

    MAIL_AHEAD = 5                                              # pages read ahead in the background (8 x 50 = 400 older conversations ready)

    def _view(self):
        return (self.label, self.query, 0 if self.S.get("imap_host") else self.cat)

    def _vt(self, view=None):
        """Gmail's page addresses of a list: [page 1, page 2, ...] (page 1 is ""). Kept per folder, so any page seen once is one click away."""
        return self.__dict__.setdefault("_vtok", {}).setdefault(view or self._view(), [""])

    def _pkey(self, view, n):
        return (view[0], view[1], view[2], "" if n <= 1 else n)

    def _page_buttons(self):
        """Page numbers: every page already known is a button (1 ... 4 5 6 7 ... 12)."""
        lay = self.pages_w.layout()
        while lay.count():
            w = lay.takeAt(0).widget()
            if w:
                w.deleteLater()
        cur = len(self.tokens)
        vt = self._vt()
        known = max(cur + (1 if self.next_token else 0), len([t for t in vt if t]) + 1)
        nums = sorted(set([1, known] + list(range(max(1, cur - 2), min(known, cur + 4) + 1))))
        view = self._view()
        prev_ = 0
        for i in nums:
            if prev_ and i > prev_ + 1:
                lay.addWidget(_QL("..."))
            b = _QPB(str(i))
            b.setFixedSize(max(34, 9 * len(str(i)) + 20), 34)
            ready_ = self._pkey(view, i) in self._lcache
            b.setStyleSheet("QPushButton{padding:0px;min-width:0px;%s}" % ("font-weight:700;border:2px solid %s;" % ACCENT[0] if i == cur else ""))
            b.setToolTip("Page %d (conversations %d-%d)%s" % (i, (i - 1) * MAIL_PAGE + 1, i * MAIL_PAGE, " - ready" if ready_ else " - loads when clicked"))
            b.clicked.connect(lambda _c=False, n=i: self._goto(n))
            lay.addWidget(b)
            prev_ = i
        self.pages_w.setFixedWidth(sum(max(34, 9 * len(str(i)) + 20) + 3 for i in nums) + (24 * (len(nums) - 1 - len([1 for a, b in zip(nums, nums[1:]) if b == a + 1]))))
        self.pages_w.setVisible(len(nums) > 1)

    def _goto(self, n, n_try=0, nav=None):
        cur = len(self.tokens)
        if nav is None:                                              # a click of yours: it cancels every older page request that is still waiting
            self._nav = getattr(self, "_nav", 0) + 1
            nav = self._nav
        elif nav != getattr(self, "_nav", 0):
            return                                                   # you have gone somewhere else since: this old request must not drag you back
        if n == cur or n < 1:
            return
        vt = self._vt()
        if n <= len(vt) and (n == 1 or vt[n - 1]):
            self.tokens = list(vt[:n])                              # the page's address is known: straight there (from memory when it was read ahead)
            self.load_list(reset=False, keep_tokens=True)
            return
        view = self._view()
        toks = [""]
        for t in vt[1:]:
            if not t:
                break
            toks.append(t)
        self.say("Going to page %d..." % n)

        def work():
            t_ = list(toks)
            while len(t_) < n:
                hit = self._lcache.get(self._pkey(view, len(t_)))
                nxt = hit[1] if hit else self._page(view[0], view[1], view[2], t_[-1], ids_only=True)[1]
                if not nxt:
                    break
                t_.append(nxt)
            return t_

        def done(res, err):
            if nav != getattr(self, "_nav", 0):
                return
            if err:
                self.say(err, True)
                if ("limit" in str(err) or "catching up" in str(err)) and view == self._view() and n_try < 8:
                    QTimer.singleShot(2500, lambda: self._goto(n, n_try + 1, nav))
                return
            if view != self._view():
                return
            v_ = self._vt(view)
            v_[:len(res)] = res
            self.tokens = list(res)
            self.load_list(reset=False, keep_tokens=True)
        self.run(work, done)

    def _page_ahead(self):
        """The next pages (up to MAIL_AHEAD) are read in the background as soon as a page is on screen, oldest mail included,
        so the arrows and the page numbers show them at once. Kept on disk too, so they are there right after a restart."""
        if not self.ready():
            return
        view = self._view()
        busy = self.__dict__.setdefault("_ahead", set())
        if view in busy:
            return
        start = len(self.tokens)
        vt0 = list(self._vt(view))
        if len(vt0) < start + 1 and self.next_token:
            vt0 = (vt0 + [""] * start)[:start] + [self.next_token]
        cached = {n: self._lcache[self._pkey(view, n)][1] for n in range(start, start + self.MAIL_AHEAD + 1) if self._pkey(view, n) in self._lcache}
        busy.add(view)
        me_ = self.me

        def work():
            self.mo.background(True)
            vt, got, stopped = list(vt0), {}, False
            # 1) the pages' addresses, one quick request each (no conversations loaded yet)
            for n in range(start + 1, start + self.MAIL_AHEAD + 1):
                if len(vt) < n or not vt[n - 1]:
                    break
                if len(vt) > n and vt[n]:
                    continue
                if self._pkey(view, n) in self._lcache:
                    nx = self._lcache[self._pkey(view, n)][1]
                else:
                    if self.mo.gmail_blocked():
                        stopped = True
                        break
                    try:
                        nx = self._page(view[0], view[1], view[2], vt[n - 1], ids_only=True)[1]
                    except Exception:
                        stopped = True
                        break
                if len(vt) == n:
                    vt.append(nx)
                else:
                    vt[n] = nx
            # 2) the pages themselves, three at a time (nearest first), each shown as soon as it is in
            todo = [n for n in range(start + 1, start + self.MAIL_AHEAD + 1) if len(vt) >= n and vt[n - 1] and self._pkey(view, n) not in self._lcache]
            lk = _th.Lock()
            halt = []

            def worker():
                self.mo.background(True)
                while not halt:
                    with lk:
                        if not todo:
                            return
                        n = todo.pop(0)
                    if self.mo.gmail_blocked() or self.mo.gmail_load() > 0.3:
                        halt.append(1)
                        return                                      # the user's own clicks come first; carries on in a moment
                    try:
                        ths, nx = self._page(view[0], view[1], view[2], vt[n - 1])
                    except Exception:
                        halt.append(1)
                        return
                    rows_ = [r for r in (mail_thread_row(t, me_) for t in ths if t) if r]
                    self._lcache[self._pkey(view, n)] = (rows_, nx, self._hid)
            ws = [_th.Thread(target=worker, daemon=True) for _ in range(2)]
            for w_ in ws:
                w_.start()
            for w_ in ws:
                w_.join()
            return vt, got, stopped or bool(halt)

        def done(res, err):
            busy.discard(view)
            if err or not res:
                return
            vt, got, stopped = res
            v_ = self._vt(view)
            if len(vt) >= len(v_):
                v_[:] = vt
            for n, (rows, nx) in got.items():
                self._lcache[self._pkey(view, n)] = (rows, nx, self._hid)
            if got:
                self._disk_soon()
            if view == self._view():
                self._page_buttons()
            if stopped:
                QTimer.singleShot(15000, lambda: view == self._view() and self._page_ahead())
        self.run(work, done)

    def _prev(self):
        self._nav = getattr(self, "_nav", 0) + 1
        if len(self.tokens) > 1:
            self.tokens.pop()
            self.load_list(reset=False, keep_tokens=True)

    def _next(self):
        self._nav = getattr(self, "_nav", 0) + 1
        if self.next_token:
            self.tokens.append(self.next_token)
            self.load_list(reset=False, keep_tokens=True)

    next_token = ""

    def load_list(self, reset=True, quiet=False, keep_tokens=False):
        if not self.ready():
            return
        if reset:
            self.tokens = [""]
            self._nav = getattr(self, "_nav", 0) + 1
        self.gen += 1
        gen = self.gen
        tok = self.tokens[-1] if self.tokens else ""
        label, query, cat = self.label, self.query, self.cat
        if self.S.get("imap_host"):
            cat = 0                                                  # other mail servers have no Promotions / Social tabs
        self.cats.setVisible(label == "INBOX" and not query and not self.S.get("imap_host"))
        pg = len(self.tokens) or 1
        key = (label, query, cat, "" if pg <= 1 else pg)
        vt_ = self._vt((label, query, cat))
        if len(vt_) < pg:
            vt_.extend([""] * (pg - len(vt_)))
        if pg > 1:
            vt_[pg - 1] = tok
        hit = self._lcache.get(key)
        if hit and not quiet:
            self.rows, self.next_token = list(hit[0]), hit[1]
            self._fill_list()                                   # show what we had at once
            if label == "INBOX" and not query:
                try:
                    self._apply_rules(self.rows)
                except Exception:
                    pass
            if hit[2] is not None and hit[2] == self._hid:
                self.say("")
                return                                          # nothing changed in the mailbox since: no request at all
        elif not quiet:
            self.say("Loading...")

        _t_load = _time.time()

        def work():
            return self._page(label, query, cat, tok)

        def done(res, err):
            if gen != self.gen:
                return
            try:
                if not err and _time.time() - _t_load > 1.5:
                    self._diag("Mail: page %d of %s took %.1f s to load from Gmail (%s)" % (pg, label, _time.time() - _t_load, "shown from memory first" if hit else "nothing kept for it yet"))
            except Exception:
                pass
            if err:
                self.say(err, True)
                if ("limit" in str(err) or "catching up" in str(err)) and getattr(self, "_retry_n", 0) < 8:
                    self._retry_n = getattr(self, "_retry_n", 0) + 1             # what you asked for is asked again by itself until Gmail lets it through
                    QTimer.singleShot(2500, lambda: gen == self.gen and self.load_list(reset=False, keep_tokens=True, quiet=quiet))
                return
            self._retry_n = 0
            ths, nxt = res
            rows = [r for r in (mail_thread_row(t, self.me) for t in ths if t) if r]
            sig = lambda rs: [(r["id"], r["unread"], r["starred"], r["count"], r["snippet"]) for r in rs]
            same = sig(rows) == sig(self.rows) and nxt == self.next_token and self.list.count() == len(rows)
            self.next_token = nxt
            self.rows = rows
            if label == "INBOX" and not query:
                try:
                    self._apply_rules(rows)
                except Exception:
                    pass
            self._lcache[key] = (list(rows), nxt, self._hid)
            v2_ = self._vt((label, query, cat))
            if nxt:
                if len(v2_) <= pg:
                    v2_.extend([""] * (pg + 1 - len(v2_)))
                v2_[pg] = nxt
            if label == "INBOX" and not query:
                self._primary_sweep()
                self._unfile_old(auto=True)
                self._repair_inbox(auto=True)
                self._recent_sweep()
            self._disk_soon()
            if len(self._lcache) > 400:
                self._lcache.pop(next(iter(self._lcache)))
            if not same:
                self._fill_list()
            self.say("")
            QTimer.singleShot(400, self._prefetch_top)            # the newest conversations are fetched quietly now, so a click opens at once
        self.run(work, done)

    def _repair_inbox(self, auto=False):
        """Conversations that went back and forth with someone (you AND somebody else wrote in them) but are now only under Sent get the Inbox label again.
        Only recent conversations with none of your own labels: whatever you filed, or left alone for weeks, stays where it is. Runs once by itself per account, and any time from Settings."""
        if self.S.get("imap_host") or not self.S.get("gmail_modify"):
            if not auto:
                self.say("This needs a Gmail account signed in with permission to change mail", True)
            return
        me = str(self.S.get("mail_address") or "").lower()
        done_ = self.G.setdefault("mail_repaired2", {})
        if auto and done_.get(me):
            return
        S = self.S
        TABS = ("CATEGORY_UPDATES", "CATEGORY_PROMOTIONS", "CATEGORY_SOCIAL", "CATEGORY_FORUMS")
        if not auto:
            self.say("Looking for conversations that are only under Sent...")

        def work():
            fixed, tok, pages = 0, "", 0
            while pages < 6:
                prm = {"q": "in:sent -in:inbox -in:trash -in:spam -has:userlabels newer_than:%dd" % MAIL_REPAIR_DAYS, "maxResults": 100}
                if tok:
                    prm["pageToken"] = tok
                j = self.mo.gmail_call(S, "GET", "threads", prm) or {}
                for t in j.get("threads", []) or []:
                    try:
                        th = self.mo.gmail_call(S, "GET", "threads/%s" % t["id"], {"format": "minimal"})
                        ms = [m.get("labelIds") or [] for m in th.get("messages", []) or [] if "TRASH" not in (m.get("labelIds") or [])]
                        if any(_is_user_label(x) for lb in ms for x in lb):
                            continue                                        # you filed it under a label of your own: it stays where you put it
                        newest = max([int(m.get("internalDate") or 0) for m in th.get("messages", []) or []] or [0])
                        if newest and newest < (_time.time() - MAIL_REPAIR_DAYS * 86400) * 1000:
                            continue                                        # old: only recent conversations are brought back
                        dts_ = (self.G.get("mail_done") or {}).get(t["id"])
                        if dts_ and newest <= dts_ + 8000:
                            continue                                        # you filed or archived it, and nothing newer came: it stays
                        if any("INBOX" in lb for lb in ms) and not any(x in lb for lb in ms for x in TABS):
                            continue
                        if not any("SENT" in lb for lb in ms) or not any("SENT" not in lb and "DRAFT" not in lb for lb in ms):
                            continue                                        # not a conversation: only you wrote, or nobody answered
                        self.mo.gmail_call(S, "POST", "threads/%s/modify" % t["id"], body={"addLabelIds": ["INBOX", "CATEGORY_PERSONAL"], "removeLabelIds": list(TABS)})
                        fixed += 1
                    except Exception as e:
                        if "limit" in str(e).lower():
                            return fixed, True
                tok = j.get("nextPageToken", "")
                pages += 1
                if not tok:
                    break
            return fixed, False

        def done(res, err):
            if err:
                self.say("Could not finish: %s" % err, True)
                return
            n, stopped = res
            if not stopped:
                done_[me] = True
                try:
                    self.get_M().save_settings()
                except Exception:
                    pass
            self._diag("Mail: %d conversation(s) with replies from both sides put back in the Inbox%s" % (n, " (Gmail limit reached; run again later)" if stopped else ""))
            self.say("%d conversation%s put back in the Inbox%s" % (n, "" if n == 1 else "s", "; Gmail's limit was reached, press it again in a minute" if stopped else ""))
            self._lcache.clear()
            self.load_labels(quiet=True)
            self.load_list(reset=False, quiet=True)
        self.run(work, done)

    def _unfile_old(self, auto=False, labelled=None):
        """Brings the Inbox back to what belongs in it: every conversation with an email in the last MAIL_UNFILE_DAYS days (about 3 months) stays; older ones leave the Inbox,
        unless they are starred. Only the Inbox label is taken off: nothing is deleted, and they keep every label they have (so a filed one sits in its label again; one with no label
        stays in All Mail). A new email in a conversation brings it back, like Gmail does. (An earlier version put thousands of old conversations back in the Inbox.)"""
        if self.S.get("imap_host") or not self.S.get("gmail_modify"):
            if not auto:
                self.say("This needs a Gmail account signed in with permission to change mail", True)
            return
        me = str(self.S.get("mail_address") or "").lower()
        done_ = self.G.setdefault("mail_unfiled4", {})
        if auto and done_.get(me):
            return
        if getattr(self, "_unfiling", False):
            return
        self._unfiling = True
        S = self.S
        self.say("Putting old conversations out of the Inbox and into their labels (nothing is deleted)...")

        def work():
            limit_ms = (_time.time() - MAIL_UNFILE_DAYS * 86400) * 1000
            q = "in:inbox -is:starred older_than:%dd" % MAIL_UNFILE_DAYS
            ids, tok, pages = [], "", 0
            st_ = {"moved": 0, "labelled": 0, "recent": 0, "starred": 0, "total": 0, "stopped": False}
            try:
                while pages < 150:
                    prm = {"q": q, "maxResults": 500}
                    if tok:
                        prm["pageToken"] = tok
                    j = self.mo.gmail_call(S, "GET", "threads", prm) or {}
                    ids += [t["id"] for t in j.get("threads", []) or []]
                    tok = j.get("nextPageToken", "")
                    pages += 1
                    if not tok:
                        break
            except Exception as e:
                if "limit" not in str(e).lower():
                    raise
                st_["stopped"] = True
                st_["total"] = len(ids)
                return st_
            st_["total"] = len(ids)
            for i in range(0, len(ids), 100):
                chunk = ids[i:i + 100]
                got = self.mo.gmail_batch(S, ["threads/%s?format=minimal" % t for t in chunk]) if hasattr(self.mo, "gmail_batch") else None
                if got is None:
                    got = []
                    for t in chunk:
                        try:
                            got.append(self.mo.gmail_call(S, "GET", "threads/%s" % t, {"format": "minimal"}))
                        except Exception:
                            got.append(None)
                mids = []
                for th in got:
                    if not th:
                        st_["stopped"] = True
                        continue
                    ms = th.get("messages") or []
                    if not ms:
                        continue
                    if max(int(m.get("internalDate") or 0) for m in ms) > limit_ms:
                        st_["recent"] += 1                                  # something new in it: stays in the Inbox
                        continue
                    if any("STARRED" in (m.get("labelIds") or []) for m in ms):
                        st_["starred"] += 1
                        continue
                    if any(_is_user_label(x) for m in ms for x in (m.get("labelIds") or [])):
                        st_["labelled"] += 1
                    mids += [m["id"] for m in ms if "INBOX" in (m.get("labelIds") or [])]
                try:
                    for k in range(0, len(mids), 500):
                        self.mo.gmail_call(S, "POST", "messages/batchModify", body={"ids": mids[k:k + 500], "removeLabelIds": ["INBOX"]})
                        st_["moved"] += len(mids[k:k + 500])
                except Exception as e:
                    if "limit" in str(e).lower():
                        st_["stopped"] = True
                        return st_
                    raise
                if st_["stopped"]:
                    return st_
            return st_

        def done(res, err):
            self._unfiling = False
            if err:
                self.say("Could not finish: %s" % err, True)
                return
            stopped = res["stopped"]
            if not stopped:
                done_[me] = True
                try:
                    self.get_M().save_settings()
                except Exception:
                    pass
            self._diag("Mail: old conversations out of the Inbox: %d message(s) moved (%d of the conversations carry your labels), %d kept because of mail in the last %d days, %d kept because starred; %d conversations checked%s" % (
                res["moved"], res["labelled"], res["recent"], MAIL_UNFILE_DAYS, res["starred"], res["total"], "; Gmail limit reached, carries on in a minute" if stopped else ""))
            self.say("Old conversations are out of the Inbox%s" % ("; Gmail's limit was reached, carrying on in a minute" if stopped else (" (%d checked; the last 3 months stay)" % res["total"])))
            self._lcache.clear()
            self.load_labels(quiet=True)
            self.load_list(reset=False, quiet=True)
            if stopped:
                from PySide6.QtCore import QTimer as _QT
                _QT.singleShot(65000, lambda: self._unfile_old(auto=True))
        self.run(work, done)

    def _primary_sweep(self):
        """Once per start and account: conversations of the last 30 days you replied to, whose other emails Gmail put in another tab (Updates ...),
        are put back in the Inbox under Primary, where the Inbox list shows them (they seemed to be only under Sent)."""
        if self.S.get("imap_host") or not self.S.get("gmail_modify"):
            return
        me = str(self.S.get("mail_address") or "").lower()
        done_ = self.__dict__.setdefault("_psweep", set())
        if me in done_:
            return
        done_.add(me)
        S = self.S
        TABS = ("CATEGORY_UPDATES", "CATEGORY_PROMOTIONS", "CATEGORY_SOCIAL", "CATEGORY_FORUMS")

        def work():
            moved = []
            try:
                j = self.mo.gmail_call(S, "GET", "threads", {"q": "in:sent newer_than:30d", "maxResults": 40})
                for t in j.get("threads", []) or []:
                    try:
                        th = self.mo.gmail_call(S, "GET", "threads/%s" % t["id"], {"format": "minimal"})
                    except Exception:
                        continue
                    ms = [m.get("labelIds") or [] for m in th.get("messages", []) or [] if "TRASH" not in (m.get("labelIds") or [])]
                    got_in = [lb for lb in ms if "INBOX" in lb]
                    if not got_in or "SENT" not in sum(ms, []):
                        continue                                            # archived on purpose, or nothing you sent: left alone
                    if any(not any(x in lb for x in TABS) for lb in got_in):
                        continue                                            # already in Primary
                    self.mo.gmail_call(S, "POST", "threads/%s/modify" % t["id"], body={"addLabelIds": ["INBOX", "CATEGORY_PERSONAL"], "removeLabelIds": list(TABS)})
                    moved.append(t["id"])
            except Exception:
                pass
            return moved

        def done(res, err):
            if err or not res:
                return
            self._diag("Mail: %d conversation(s) you replied to were in another tab; put back in the Inbox (Primary)" % len(res))
            if self.label == "INBOX" and not self.query:
                self.load_list(reset=False, quiet=True)
        self.run(work, done)

    # ----- auto-label rules -----
    def _rules_reset(self):
        try:
            self.G.get("mail_ruled", {}).pop(str(self.S.get("mail_address", "")).lower(), None)
        except Exception:
            pass

    def _apply_rules(self, rows, force=False):
        """New emails in the inbox that fit a rule get its label (and are marked read when the rule says so)."""
        rules = [r for r in (self.G.get("mail_rules") or []) if r.get("label")]
        if not rules or not rows or self._need_modify_quiet():
            return
        me = str(self.S.get("mail_address", "")).lower()
        rules = [r for r in rules if not r.get("acct") or r["acct"] == me]
        if not rules:
            return
        done = self.G.setdefault("mail_ruled", {})
        seen = list(done.get(me, []))
        sset = set(seen)
        groups = {}
        for row in rows:
            if row["id"] in sset:
                continue
            seen.append(row["id"])
            for r in rules:
                if mail_rule_match(r, row):
                    groups.setdefault((r["label"], bool(r.get("read"))), []).append(row["id"])
                    break
        done[me] = seen[-3000:]
        if not groups:
            return
        for (lab, rd), ids in groups.items():
            self._rule_put(lab, rd, ids)

    def _need_modify_quiet(self):
        try:
            return not (self.S.get("gmail_modify") or self.S.get("imap_host"))
        except Exception:
            return True

    def _rule_put(self, lab, rd, ids):
        """Find the label (make it when it does not exist yet), then put the emails in it."""
        def work():
            labs = self.mo.gmail_call(self.S, "GET", "labels").get("labels", [])
            for l in labs:
                if str(l.get("name", "")) == lab and l.get("type") != "system":
                    return l.get("id")
            r = self.mo.gmail_call(self.S, "POST", "labels", body={"name": lab, "labelListVisibility": "labelShow", "messageListVisibility": "show"})
            return r.get("id") or lab

        def done(lid, err):
            if err or not lid:
                self.say("Automatic sorting: %s" % (err or "the label could not be made"), True)
                return
            self.modify(ids, add=[lid], remove=["UNREAD"] if rd else [], cb=lambda: self.say("%d email%s put in %s" % (len(ids), "" if len(ids) == 1 else "s", lab)))
            self.load_labels(quiet=True)
        self.run(work, done)

    def _rule_from_row(self, row):
        d = MailRuleEdit(self, {"from": (row or {}).get("addr", ""), "label": ""})
        if d.exec():
            self.G.setdefault("mail_rules", []).append(d.rule())
            try:
                self.get_M().save_settings()
            except Exception:
                pass
            self._rules_reset()
            self._apply_rules(list(self.rows), force=True)

    def _rules_dialog(self):
        MailRulesDialog(self).exec()

    def _project_dialog(self):
        d = MailRuleEdit(self, {"label": ""}, project=True)
        if d.exec():
            self.G.setdefault("mail_rules", []).append(d.rule())
            try:
                self.get_M().save_settings()
            except Exception:
                pass
            self._rules_reset()
            self._apply_rules(list(self.rows), force=True)

    def _force_refresh(self):
        """The Refresh button: always asks Gmail again (no cached list, no 'nothing changed' shortcut), folders and counts too."""
        if not self.ready():
            return
        self._hid = None          # every kept page now differs from the mailbox: each is shown at once and checked again, nothing is wiped
        self._topen.clear()
        self._busy = False
        self._last_full = _time.time()
        self.load_labels(quiet=True)
        self.load_list(reset=False)
        QTimer.singleShot(1200, self._page_ahead)

    def _startup_warm(self):
        # the mailbox is read in the background as the program starts, so the first time you open Mail it is already there
        if self.ready() and not self._loaded:
            self.load_labels(quiet=True)
            self._prewarm(500)

    def _prewarm(self, delay=2500):
        """Load the first page of every folder in the background, so switching folders shows its mail at once."""
        if getattr(self, "_pw_busy", False) or not self.ready():
            return
        self._pw_busy = True

        def work():
            import time as _tp
            self.mo.background(True)                                 # it never queues in front of what you click on
            _tp.sleep(delay / 1000.0)
            jobs = [("SENT", "", 0), ("DRAFT", "", 0), ("STARRED", "", 0)] + ([] if self.S.get("imap_host") else [("INBOX", "", i) for i in range(1, len(MAIL_CATEGORIES))]) + [("INBOX", "", 0), ("ALL", "", 0)]
            for lab, q, c in jobs:
                key = (lab, q, c, "")
                if key in self._lcache:
                    continue
                for _w in range(60):                                 # the pages of the folder on screen are read first; the other folders wait for them
                    if not self.__dict__.get("_ahead"):
                        break
                    _tp.sleep(0.5)
                if self.mo.gmail_load() > 0.4 or self.mo.gmail_blocked():
                    break                                           # never take the quota the user is using
                try:
                    ths, nxt = self._page(lab, q, c, "")
                    rows = [r for r in (mail_thread_row(t, self.me) for t in ths if t) if r]
                    self._lcache[key] = (rows, nxt, self._hid)
                except Exception:
                    break                                           # busy: carry on another time
            self.mo.background(False)
            return True
        self.run(work, lambda res, err: (setattr(self, "_pw_busy", False), self._disk_soon()))

    def _page(self, label, query, cat, tok, ids_only=False):
        """One page of the list as Gmail thread records (also used to load the other folders ahead of time)."""
        params = {"maxResults": MAIL_PAGE}
        q = query
        if query:
            params["includeSpamTrash"] = "false"
        else:
            if label == "ALL":
                pass
            elif label in ("TRASH", "SPAM"):
                params["labelIds"] = [label]
                params["includeSpamTrash"] = "true"
            else:
                params["labelIds"] = [label]
            if label == "INBOX":
                cat = max(0, min(cat, len(MAIL_CATEGORIES) - 1))
                if cat == 0:                                   # Primary: the conversations Gmail itself puts in Primary (a conversation with one older Updates message in it still belongs here when a new reply is Primary);
                    params["labelIds"] = ["INBOX"] if self.S.get("imap_host") else ["INBOX", "CATEGORY_PERSONAL"]
                    q = "-category:promotions -category:social -category:updates -category:forums" if self.S.get("imap_host") else ""    # mail you send to yourself (no tab label) is added below
                else:
                    params["labelIds"] = ["INBOX", MAIL_CATEGORIES[cat][0]]
        if q:
            params["q"] = q if (self.S.get("imap_host") or not query) else mail_smart_q(q)
        if tok:
            params["pageToken"] = tok
        j = self.mo.gmail_call(self.S, "GET", "threads", params)
        if ids_only:                                                    # only the page's address: used to jump to page 5 without loading pages 2-4
            return [], j.get("nextPageToken", "")
        thl = list(j.get("threads", []) or [])
        extra_ids = set()
        if label == "INBOX" and not query and cat == 0 and not tok and not self.S.get("imap_host"):
            try:                                                        # Inbox mail with no tab label at all (sent to yourself...) is Primary too
                j2 = self.mo.gmail_call(self.S, "GET", "threads", {"maxResults": MAIL_PAGE, "labelIds": ["INBOX"], "q": "-category:promotions -category:social -category:updates -category:forums -category:personal"})
                have_ = {t["id"] for t in thl}
                for t in j2.get("threads", []) or []:
                    if t["id"] not in have_:
                        thl.append(t)
                        extra_ids.add(t["id"])
            except Exception:
                pass
        ids = [t["id"] for t in thl]
        snips = {t["id"]: t.get("snippet", "") for t in thl}
        hids = {t["id"]: t.get("historyId", "") for t in thl}
        self.__dict__.setdefault("_hid_known", {}).update({k: v for k, v in hids.items() if v})
        cache = self.__dict__.setdefault("_tcache", {})
        out = [None] * len(ids)
        import threading as _thr

        def one(i):
            try:
                hit = cache.get(ids[i])
                if hit and hids.get(ids[i]) and hit[0] == hids[ids[i]]:
                    out[i] = hit[1]
                    return
                th = self.mo.gmail_call(self.S, "GET", "threads/" + ids[i], {"format": "metadata", "metadataHeaders": ["From", "Subject"]})
                th["snippet"] = snips.get(ids[i], "") or th.get("snippet", "")
                out[i] = th
                cache[ids[i]] = (hids.get(ids[i], ""), th)
                if len(cache) > 600:
                    cache.pop(next(iter(cache)))
            except Exception:
                out[i] = None
        need = [i for i in range(len(ids)) if not (cache.get(ids[i]) and hids.get(ids[i]) and cache[ids[i]][0] == hids[ids[i]])]
        if len(need) > 1 and hasattr(self.mo, "gmail_batch"):            # all the missing conversations in ONE request
            try:
                got = self.mo.gmail_batch(self.S, ["threads/%s?format=metadata&metadataHeaders=From&metadataHeaders=Subject" % ids[i] for i in need])
            except Exception:
                got = None
            if got:
                for i, th in zip(need, got):
                    if th:
                        th["snippet"] = snips.get(ids[i], "") or th.get("snippet", "")
                        cache[ids[i]] = (hids.get(ids[i], ""), th)
        if self.mo.gmail_blocked():
            raise RuntimeError("Gmail's per-minute limit was reached; it carries on by itself in %d seconds" % (self.mo.gmail_blocked() + 1))
        nxt = [0]
        lock = _thr.Lock()

        def worker():
            while True:
                with lock:
                    i = nxt[0]
                    nxt[0] += 1
                if i >= len(ids):
                    return
                one(i)
        ws = [_thr.Thread(target=worker) for _ in range(min(12, len(ids)))]
        for w in ws:
            w.start()
        for w in ws:
            w.join()
        if extra_ids:                                                   # the extra ones are put in date order among the rest
            def _last(th):
                try:
                    return max(int(m.get("internalDate") or 0) for m in (th or {}).get("messages", []))
                except Exception:
                    return 0
            keep = [t for t in out if t]
            keep.sort(key=_last, reverse=True)
            out = keep[:MAIL_PAGE + len(extra_ids)]
        try:
            self._gm_attach_names(out, params, q)
        except Exception:
            pass
        return out, j.get("nextPageToken", "")

    def _gm_attach_names(self, ths, params, q):
        """Gmail's list gives no file names: ask which conversations of this page have files (one search), then read only their file names."""
        if self.S.get("imap_host"):
            return                                                       # other accounts: the names come with the list
        cache = self.__dict__.setdefault("_atcache", {})
        todo = [t for t in ths if t and t.get("id") and (t["id"], t.get("historyId", "")) not in cache]
        for t in ths:
            hit = cache.get((t.get("id") if t else None, (t or {}).get("historyId", "")))
            if hit is not None:
                t["_atts"] = hit
        if not todo:
            return
        p = {k: v for k, v in params.items() if k != "pageToken"}
        p["maxResults"] = 100
        p["q"] = ((q or "") + " has:attachment").strip()
        have = {x["id"] for x in (self.mo.gmail_call(self.S, "GET", "threads", p).get("threads") or [])}
        withf = [t for t in todo if t["id"] in have]
        for t in todo:
            if t["id"] not in have:
                cache[(t["id"], t.get("historyId", ""))] = []
        if withf:
            import urllib.parse as _up
            fields = _up.quote("messages(payload(filename,parts(filename,parts(filename,parts(filename,parts(filename))))))", safe="(),")
            got = self.mo.gmail_batch(self.S, ["threads/%s?format=full&fields=%s" % (t["id"], fields) for t in withf]) if hasattr(self.mo, "gmail_batch") else None
            for t, g in zip(withf, got or [None] * len(withf)):
                if not g:
                    continue
                names = []
                for m_ in g.get("messages") or []:
                    names += [n for n in mail_attach_names(m_.get("payload") or {}) if n not in names]
                t["_atts"] = names
                cache[(t["id"], t.get("historyId", ""))] = names
        if len(cache) > 3000:
            cache.clear()

    def _fill_list(self):
        sel = self.cur
        self.list.setUpdatesEnabled(False)
        self.list.clear()
        for r in self.rows:
            it = _QLWI()
            who = r["sender"] + (" %d" % r["count"] if r["count"] > 1 else "")
            it.setData(ROLE_THREAD, r["id"])
            it.setData(ROLE_SENDER, who)
            it.setData(ROLE_SUBJECT, r["subject"])
            it.setData(ROLE_SNIP, r["snippet"])
            it.setData(ROLE_DATE, mail_date_text(r["date"]))
            it.setData(ROLE_UNREAD, r["unread"])
            it.setData(ROLE_STAR, r["starred"])
            it.setData(ROLE_CHECK, False)
            it.setData(ROLE_CLIP, r["attach"])
            it.setData(ROLE_ATTS, r.get("atts") or [])
            self._set_labs(it, r.get("labels"))
            it.setSizeHint(_QSize(400, _ZSH.zn(_MailRow.H + (_MailRow.CH if r.get("atts") else 0))))
            self.list.addItem(it)
        self.list.setUpdatesEnabled(True)
        n = len(self.rows)
        start = (len(self.tokens) - 1) * MAIL_PAGE + 1
        self.page_lbl.setText("%d-%d" % (start, start + n - 1) if n else "No conversations")
        self._page_buttons()
        self.prev.setEnabled(len(self.tokens) > 1)
        self.next.setEnabled(bool(self.next_token))
        self.sel_all.blockSignals(True)
        self.sel_all.setChecked(False)
        self.sel_all.blockSignals(False)
        self.update_bulk()
        t_ = self.__dict__.get("_bg_timer")                          # background reading starts only when you have rested on a page for a moment, so clicking through pages stays quick
        if t_ is None:
            t_ = self._bg_timer = QTimer(self)
            t_.setSingleShot(True)
            t_.timeout.connect(lambda: (self._prefetch(), self._page_ahead()))
        t_.start(1800)
        tb_ = self.__dict__.get("_bw_timer")                         # the page's emails are fetched together almost at once (the slower read-ahead above waits for you to rest on the page)
        if tb_ is None:
            tb_ = self._bw_timer = QTimer(self)
            tb_.setSingleShot(True)
            tb_.timeout.connect(self._batch_warm)
        tb_.start(150)

    def checked_ids(self):
        return [self.list.item(i).data(ROLE_THREAD) for i in range(self.list.count()) if self.list.item(i).data(ROLE_CHECK)]

    def update_bulk(self):
        on = bool(self.checked_ids())
        for b in self.bulk:
            b.setVisible(on)
        self.list.viewport().update()

    def _select_all(self, on):
        for i in range(self.list.count()):
            self.list.item(i).setData(ROLE_CHECK, bool(on))
        self.update_bulk()

    def _row_of(self, tid):
        for i in range(self.list.count()):
            if self.list.item(i).data(ROLE_THREAD) == tid:
                return i
        return -1

    # ----------------------------------------------------------- actions
    def _need_modify(self):
        if self.S.get("gmail_modify"):
            return False
        self.say("Press Allow Gmail again: changing mail needs one more permission.", True)
        self._refresh_state()
        return True

    def _local_apply(self, tids, add, remove, trash):
        """Show the change at once, on the screen and in every kept list, before Gmail has even been asked."""
        ts = set(tids)
        add, remove = set(add), set(remove)
        for key, ent in list(self._lcache.items()):
            lab = key[0]
            keep = []
            for r_ in ent[0]:
                if r_["id"] in ts:
                    if trash and lab not in ("TRASH", "ALL"):
                        continue
                    if (lab in remove) or (lab in ("STARRED", "UNREAD") and lab in remove):
                        continue
                    ls = (set(r_.get("labels") or []) | add) - remove
                    r_ = dict(r_, labels=sorted(ls), unread="UNREAD" in ls, starred="STARRED" in ls)
                keep.append(r_)
            self._lcache[key] = (keep, ent[1], ent[2])
        if not trash:
            for r_ in self.rows:
                if r_["id"] in ts:
                    ls = (set(r_.get("labels") or []) | add) - remove
                    r_["labels"] = sorted(ls)
                    r_["unread"] = "UNREAD" in ls
                    r_["starred"] = "STARRED" in ls
                    k_ = self._row_of(r_["id"])
                    if k_ >= 0:
                        self._set_labs(self.list.item(k_), r_["labels"])
            self.list.viewport().update()
        for t in ts:
            self._topen.pop(t, None)

    def modify(self, tids, add=(), remove=(), trash=False, cb=None):
        if self._need_modify() or not tids:
            return
        tids = list(dict.fromkeys(tids))
        try:
            user_ = {l for _n, _i, l, _f in mail_label_tree(self.labels)}
            for lid_ in add:
                if lid_ in user_ and self.lcol.get(lid_, MAIL_NOCOL) == MAIL_NOCOL:       # the first time you put something in a label without a colour, it gets one so the row shows it
                    hx_ = MAIL_PALETTE[sum(map(ord, lid_)) % len(MAIL_PALETTE)][1]
                    self.lcol[lid_] = hx_
                    nm_ = next((x.get("name") for x in self.labels if x.get("id") == lid_), "")
                    if nm_:
                        self.run(lambda lid_=lid_, nm_=nm_, hx_=hx_: self.mo.gmail_call(self.S, "PUT", "labels/" + lid_, body={"id": lid_, "name": nm_, "color": {"backgroundColor": hx_, "textColor": mail_text_on(hx_)}}), lambda r_, e_: None)
        except Exception:
            pass
        if "INBOX" in remove and not trash:
            self._mark_done(tids)
        self._local_apply(tids, add, remove, trash)                 # instant: the screen does not wait for Gmail
        if cb:
            cb()
        q = list(tids)
        lk = _th.Lock()
        errs = []

        def call(t):
            if trash:
                self.mo.gmail_call(self.S, "POST", "threads/%s/trash" % t, body={})
            else:
                self.mo.gmail_call(self.S, "POST", "threads/%s/modify" % t, body={"addLabelIds": list(add), "removeLabelIds": list(remove)})

        def worker():
            while True:
                with lk:
                    if not q:
                        return
                    t = q.pop(0)
                try:
                    call(t)
                except Exception as e:
                    try:
                        call(t)                                     # one more try
                    except Exception as e2:
                        errs.append(str(e2) or str(e))

        def work():
            ws = [_th.Thread(target=worker) for _ in range(min(8, len(tids)))]       # many at once, not one after the other
            for w in ws:
                w.start()
            for w in ws:
                w.join()
            if errs:
                raise RuntimeError(errs[0])
            return True

        def done(res, err):
            if err:
                self._lcache.clear()
                self.say("Gmail did not accept the change (%s); the list is being reloaded" % err, True)
                self.load_list(reset=False, quiet=True)
                return
            self.load_labels(quiet=True)                           # the counts next to the folders
            self._disk_soon()
            if self.S.get("imap_host"):
                try:
                    self.get_M().save_settings()                   # the labels of a custom account are kept by the program
                except Exception:
                    pass
        self.run(work, done)

    def mark_all_read(self):
        """Every unread email in the inbox of this account becomes read (all of them, not only the ones on screen)."""
        if self._need_modify():
            return
        c = dict(getattr(self, "_counts_keep", {}) or {})
        old = c.get("INBOX") or (0, 0)
        c["INBOX"] = (0, old[1])
        self._counts_keep = c                                       # the numbers go at once; Gmail follows
        for r_ in self.rows:
            r_["unread"] = False
            r_["labels"] = [x for x in (r_.get("labels") or []) if x != "UNREAD"]
        for key, ent in list(self._lcache.items()):
            for r_ in ent[0]:
                r_["unread"] = False
                r_["labels"] = [x for x in (r_.get("labels") or []) if x != "UNREAD"]
        self.list.viewport().update()
        try:
            self._rebuild_acc_bar(force=True)
        except Exception:
            pass
        self.say("Marking all unread mail as read...")

        def work():
            n, tok = 0, None
            while True:
                prm = {"labelIds": ["INBOX", "UNREAD"], "maxResults": 500}
                if tok:
                    prm["pageToken"] = tok
                res = self.mo.gmail_call(self.S, "GET", "messages", params=prm) or {}
                ids = [m["id"] for m in (res.get("messages") or [])]
                if ids:
                    self.mo.gmail_call(self.S, "POST", "messages/batchModify", body={"ids": ids, "removeLabelIds": ["UNREAD"]})
                    n += len(ids)
                tok = res.get("nextPageToken")
                if not tok or n > 20000:
                    return n

        def done(res, err):
            if err:
                self.say("Gmail did not accept it (%s)" % err, True)
            else:
                self.say("Marked %d email%s as read" % (res, "" if res == 1 else "s"))
            self._lcache.clear()
            self.load_list(reset=False, quiet=True)
            self.load_labels(quiet=True)
        self.run(work, done)

    def toggle_star(self, tid, on, row):
        it = self.list.item(row)
        if it is None:
            return
        it.setData(ROLE_STAR, on)
        self.list.viewport().update()
        self.modify([tid], add=["STARRED"] if on else [], remove=[] if on else ["STARRED"])

    def act(self, what, ids=None):
        ids = ids or self.checked_ids() or ([self.cur] if self.cur else [])
        if not ids:
            return

        def removed():
            for t in ids:
                r = self._row_of(t)
                if r >= 0:
                    self.list.takeItem(r)
            self.rows = [x for x in self.rows if x["id"] not in ids]
            self.update_bulk()
        if what == "archive":
            self.modify(ids, remove=["INBOX"], cb=removed)
        elif what == "trash":
            self.modify(ids, trash=True, cb=removed)
        elif what in ("read", "unread"):
            def flip():
                for t in ids:
                    r = self._row_of(t)
                    if r >= 0:
                        self.list.item(r).setData(ROLE_UNREAD, what == "unread")
                        self.list.item(r).setData(ROLE_CHECK, False)
                self.update_bulk()
            self.modify(ids, add=["UNREAD"] if what == "unread" else [], remove=[] if what == "unread" else ["UNREAD"], cb=flip)

    # ------------------------------------------------------------- reading
    def _open_item(self, it):
        if self.list.viewport().mapFromGlobal(QCursor.pos()).x() < 88:
            return                                  # that click was on the tick box or the star
        tid = it.data(ROLE_THREAD)
        self.open_thread(tid, it.data(ROLE_SUBJECT) or "")
        if it.data(ROLE_UNREAD):
            it.setData(ROLE_UNREAD, False)
            self.modify([tid], remove=["UNREAD"])

    def _fetch_thread(self, tid):
        hit = self._topen.get(tid)
        if hit and _time.time() - hit[0] < 900:
            return hit[1]
        lk = self._tlock.setdefault(tid, _th.Lock())
        got = lk.acquire(timeout=3)                                        # a click on a conversation that is being fetched waits for it, but never for long
        try:
            hit = self._topen.get(tid)
            if hit and _time.time() - hit[0] < 900:
                return hit[1]
            out = self._fetch_thread2(tid)
            try:
                for r_ in out[1]:
                    mail_warm(r_[4])                                 # the pictures that came with the text are decoded here, not while the email opens
            except Exception:
                pass
            return out
        finally:
            if got:
                lk.release()

    # ---------------------------------------------- opened conversations are kept on disk (per account); Gmail is asked again only when the conversation changed
    def _raw_dir(self):
        import os as _o
        acc = self._act
        nm = "main" if (acc is None or acc.get("main")) else re.sub(r"[^a-z0-9]+", "_", str(acc.get("address", "")).lower())
        d = _o.path.join(_o.path.dirname(self.get_M().SETTINGS_PATH), "mail_threads", nm)
        _o.makedirs(d, exist_ok=True)
        return d

    def _raw_get(self, tid):
        import os as _o, gzip as _gz, json as _j
        try:
            mem = self.__dict__.get("_rawmem", {}).get(tid)               # fetched with the whole page in one request a moment ago
            if mem and _time.time() - mem[0] < 600:
                kn = self.__dict__.get("_hid_known", {}).get(tid)
                if not kn or mem[1].get("historyId") == kn:
                    return mem[1]
        except Exception:
            pass
        try:
            known = self.__dict__.get("_hid_known", {}).get(tid)
            if not known:
                return None                                              # no change marker from the list: ask Gmail
            with _gz.open(_o.path.join(self._raw_dir(), re.sub(r"[^A-Za-z0-9_-]", "", tid) + ".json.gz"), "rt", encoding="utf-8") as f:
                th = _j.load(f)
            if th.get("historyId") == known:
                return th
        except Exception:
            pass
        return None

    def _raw_put(self, tid, th):
        """Kept very small: a conversation over 200 KB (packed) is not saved, at most 120 conversations and 10 MB per account, nothing older than 21 days."""
        import os as _o, gzip as _gz, json as _j, time as _t
        try:
            d = self._raw_dir()
            fn = _o.path.join(d, re.sub(r"[^A-Za-z0-9_-]", "", tid) + ".json.gz")
            with _gz.open(fn, "wt", encoding="utf-8", compresslevel=9) as f:
                _j.dump(th, f, separators=(",", ":"))
            if _o.path.getsize(fn) > 200000:
                _o.remove(fn)
                return
            n = self.__dict__["_raw_n"] = self.__dict__.get("_raw_n", 0) + 1
            if n % 10 == 0:
                fs = sorted(((_o.path.getmtime(x), _o.path.getsize(x), x) for x in (_o.path.join(d, y) for y in _o.listdir(d))), reverse=True)
                tot = 0
                for i_, (mt, sz, x) in enumerate(fs):
                    tot += sz
                    if i_ >= 120 or tot > 10000000 or _t.time() - mt > 21 * 86400:
                        try:
                            _o.remove(x)
                        except Exception:
                            pass
        except Exception:
            pass

    def _fetch_thread2(self, tid):
        th = self._raw_get(tid)
        if th is None:
            th = self.mo.gmail_call(self.S, "GET", "threads/" + tid, {"format": "full"})
            if th.get("messages"):
                self._raw_put(tid, th)
        res = []
        todo = []
        lazy = []
        parsed_ = []
        for m_ in th.get("messages", []) or []:
            self._big_text(m_)
            parsed_.append(mail_parts(m_.get("payload")))             # every email's parts are known before the first is drawn: a picture a later email names may sit in an earlier one
        for mi_, m in enumerate(th.get("messages", []) or []):
            html, plain, atts = parsed_[mi_]
            head_ = mail_split_quote(html)[0] if (mi_ > 0 and html) else html                # what is on screen: the oldest email whole, a reply without its quoted text
            vis_ = {x.lower() for x in re.findall(r"(?i)cid:([^\"'\s>)]+)", head_ or "")}
            ntodo0 = len(todo)
            refs = {x.lower() for x in re.findall(r"(?i)cid:([^\"'\s>)]+)", html or "")}
            inline = {}
            keysof = [mail_cid_keys(a, refs) for a in atts]
            whole = None
            left = [r for r in re.findall(r"(?i)cid:([^\"'\s>)]+)", html or "") if r.lower() not in {k for ks in keysof for k in ks}]
            left = list(dict.fromkeys(x.lower() for x in left))
            for i_, a in enumerate(atts):                              # a reference nothing answers to by name: the pictures the page does not name take it, in order
                if left and not keysof[i_] and not a["cid"] and not a.get("xid") and (a["mime"].startswith("image/") or self._is_pic(a)):
                    keysof[i_] = [left.pop(0)]
            for a, keys in zip(atts, keysof):                         # the name the page uses for it, even when the sender wrote it differently
                if keys:
                    a["_inl"] = True                                  # it is part of the email's own text: not listed again as an attachment
                    a["_keys"] = list(keys)
                if keys and a["size"] < 12000000:
                    if whole is None and not self.S.get("imap_host"):
                        whole = self._whole_mail(m["id"], atts, keysof)
                    for k_ in keys:
                        if a["data"]:
                            inline[k_] = mail_b64(a["data"])
                    if not a["data"] and a["id"]:
                        todo.append((inline, keys[0], lambda p="messages/%s/attachments/%s" % (m["id"], a["id"]), ks=keys[1:], sk=self._dupkey(keys[0], a["size"]), inl=inline, w=whole, c=a["cid"]: self._fetch_att_keys(p, inl, ks, sk, w, c)))
            for u in mail_web_images(html)[:8]:
                if self.S.get("mail_images") or mail_trusted_image(u):
                    todo.append((inline, "url:" + u, lambda u=u: self._pcache("url|" + u, lambda: _web_picture(u))))
            got_ = {k for ks in keysof for k in ks}
            miss_ = [r for r in dict.fromkeys(x.lower() for x in re.findall(r"(?i)cid:([^\"'\s>)]+)", html or "")) if r not in got_]
            poolkeys_ = set()
            if miss_:                                                  # a forward or reply names pictures that sit in an EARLIER email of the same conversation: they are taken from there, no search needed
                want_ = set(miss_)
                for mj_, (_h2, _p2, at2) in enumerate(parsed_):
                    if mj_ == mi_ or not want_:
                        continue
                    for a2 in at2:
                        ks2 = [k for k in mail_cid_keys(a2, want_) if k in want_]
                        if not ks2 or a2["size"] >= 12000000:
                            continue
                        mid2 = th["messages"][mj_]["id"]
                        if a2["data"]:
                            for k_ in ks2:
                                inline[k_] = mail_b64(a2["data"])
                        elif a2["id"]:
                            todo.append((inline, ks2[0], lambda p="messages/%s/attachments/%s" % (mid2, a2["id"]), ks=ks2[1:], sk=self._dupkey(ks2[0], a2["size"]), inl=inline: self._fetch_att_keys(p, inl, ks, sk)))
                        else:
                            continue
                        poolkeys_.update(ks2)
                        want_.difference_update(ks2)
                if poolkeys_:
                    self._diag("Mail pictures of message %s taken from earlier emails of the same conversation: %d" % (m.get("id"), len(poolkeys_)))
                miss_ = [r for r in miss_ if r in want_]
            if miss_ and not self.S.get("imap_host"):
                self._diag("Mail picture not matched: message %s references %s; the email's parts are: %s" % (
                    m.get("id"), miss_, [(a_["mime"], a_["name"], a_["cid"], a_.get("xid", ""), a_["size"], bool(a_["id"]), bool(a_["data"])) for a_ in atts]))
                todo.append((inline, "_raw:" + str(m.get("id")), lambda mid=m.get("id"), r_=miss_, inl=inline, t_=tid, sj=mail_header(m, "Subject"), ar=sorted(refs): self._raw_fill(mid, inl, r_, t_, sj, ar)))
            if not any(t_[0] is inline for t_ in todo):
                inline["_done"] = True                                # nothing is on its way for this email: a picture not found is said so, not left as a gap
            rawvis = bool(set(miss_) & vis_) if miss_ else True
            keyvis = {}
            for a_ in atts:
                for k_ in a_.get("_keys") or ():
                    keyvis[k_] = bool(set(a_["_keys"]) & vis_)
            for k_ in poolkeys_:
                keyvis[k_] = k_ in vis_
            for j_ in range(len(todo) - 1, ntodo0 - 1, -1):                           # the pictures that sit only in the hidden quoted text are fetched when it is opened, not now: a long chain carries every earlier picture again
                if keyvis.get(todo[j_][1]) is False or (todo[j_][1].startswith("_raw:") and not rawvis):
                    lazy.append((m.get("id"), todo.pop(j_)))
            if not any(t_[0] is inline for t_ in todo):
                inline["_done"] = True
            res.append((m, html, plain, atts, inline))

        out = (th, res)
        self._topen[tid] = (_time.time(), out)
        if len(self._topen) > 30:
            self._topen.pop(next(iter(self._topen)))
        self.__dict__.setdefault("_tlazy", {})[tid] = lazy
        if len(self._tlazy) > 40:
            self._tlazy.pop(next(iter(self._tlazy)))
        if todo:
            self._tpend[tid] = todo                                  # the pictures come after the text: the email opens at once
            self.__dict__.setdefault("_tall", {})[tid] = list(todo)
            if len(self._tall) > 40:
                self._tall.pop(next(iter(self._tall)))
        return out

    def _pcache(self, key, fn):
        """A picture that was fetched once is kept on disk, so the second time an email is opened it is there at once."""
        import hashlib
        import os as _o
        try:
            d = _o.path.join(_o.path.dirname(self.get_M().SETTINGS_PATH), "mailpics")
            _o.makedirs(d, exist_ok=True)
            fp = _o.path.join(d, hashlib.sha1(("%s|%s" % (self.S.get("mail_address", ""), key)).encode()).hexdigest() + ".bin")
            if _o.path.exists(fp):
                with open(fp, "rb") as f:
                    v = f.read()
                if v:
                    return v
        except Exception:
            fp = ""
        v = fn()
        if v and fp:
            try:
                with open(fp, "wb") as f:
                    f.write(v)
                if _time.time() - self.__dict__.get("_pc_trim", 0) > 600:         # the folder stays under about 300 MB: the oldest go first
                    self._pc_trim = _time.time()
                    fl = sorted(((_o.path.getmtime(_o.path.join(d, n)), _o.path.join(d, n), _o.path.getsize(_o.path.join(d, n))) for n in _o.listdir(d)))
                    tot = sum(x[2] for x in fl)
                    while tot > 300 * 1024 * 1024 and fl:
                        _m, pth, sz = fl.pop(0)
                        _o.remove(pth)
                        tot -= sz
            except Exception:
                pass
        return v

    def _diag(self, text):
        try:
            self.get_M().diag_log(text)
        except Exception:
            pass

    def _related_fill(self, tid, subject, inline, refs):
        """A forward or reply that was sent without the pictures of the email it carries (an older version of this program did that) names pictures its own parts do not have.
        The email they came from is in the mailbox: it is found by its subject and the pictures are taken from it by their Content-ID."""
        core = re.sub(r"(?i)^\s*(?:(?:re|fw|fwd|aw|antw|vs|tr)\s*:\s*)+", "", subject or "").strip().replace('"', " ")[:70]
        if len(core) < 4:
            return
        left = {r for r in refs if r not in inline}
        j = self.mo.gmail_call(self.S, "GET", "threads", {"q": 'subject:"%s"' % core, "maxResults": 12, "includeSpamTrash": "true"}, timeout=40)
        for t in (j.get("threads") or []):
            if not left:
                break
            if t.get("id") == tid:
                continue
            hit_ = self._topen.get(t["id"])
            th = hit_[1][0] if hit_ else self.mo.gmail_call(self.S, "GET", "threads/" + t["id"], {"format": "full"}, timeout=40)
            for mm in th.get("messages", []) or []:
                _h, _p, atts = mail_parts(mm.get("payload"))
                for a in atts:
                    ks = [k for k in mail_cid_keys(a, left) if k in left]
                    if not ks:
                        continue
                    if a["data"]:
                        v = mail_b64(a["data"])
                    elif a["id"]:
                        v = self._pcache("messages/%s/attachments/%s" % (mm["id"], a["id"]), lambda p="messages/%s/attachments/%s" % (mm["id"], a["id"]): self.mo.gmail_bytes(self.S, p, 45))
                    else:
                        v = None
                    if v:
                        for k in ks:
                            inline[k] = v
                            left.discard(k)
        self._diag("Mail pictures looked up in the related emails of '%s': %d found, %d still missing" % (core, len(refs) - len(left), len(left)))

    def _raw_fill(self, mid, inline, refs, tid="", subject="", allrefs=()):
        """Last resort for a picture the email's parts did not give: the whole email is read in one request and the pictures are taken from it by their Content-ID,
        file name or, failing that, in order."""
        import email as _em
        import email.policy as _ep
        mk_ = self.__dict__.setdefault("_rawmiss", {})
        hits_ = self.__dict__.setdefault("_rawhit", {})
        if mid in hits_:                                            # found before: the pictures come from memory, Gmail is not asked again (each look-up cost a whole email and up to 12 conversations)
            inline.update(hits_[mid])
            if all(r in inline for r in refs) or _time.time() - mk_.get(mid, 0) < 1200:
                return True
        if _time.time() - mk_.get(mid, 0) < 1200:                   # searched a moment ago and nothing was there: not asked of Gmail again on every open
            return True
        j = self.mo.gmail_call(self.S, "GET", "messages/%s" % mid, {"format": "raw"}, timeout=60)
        raw = mail_b64(j.get("raw", ""))
        msg = _em.message_from_bytes(raw, policy=_ep.default)
        pics = []
        for part in msg.walk():
            if part.get_content_maintype() == "image":
                data = part.get_payload(decode=True) or b""
                if data:
                    pics.append(((part.get("Content-ID") or "").strip("<> ").lower(), (part.get_filename() or "").lower(), data))
        import urllib.parse as _up

        def same(c, r):                                             # a Content-ID and a reference that are the same picture, however the sender's program wrote them
            c, r = _up.unquote(c.lower()), _up.unquote(r.lower())
            return bool(c) and (c == r or c.split("@")[0] == r.split("@")[0] or c.endswith("-" + r) or r.endswith("-" + c) or c.endswith("_" + r))
        self._diag("Mail raw pictures of message %s: %s; references still missing: %s" % (mid, [(x[0], x[1], len(x[2])) for x in pics], list(refs)))
        left = []
        for r in refs:
            hit = next((x for x in pics if x[0] and same(x[0], r)), None) or next((x for x in pics if x[1] and x[1] == r), None)
            if hit:
                inline[r] = hit[2]
                pics.remove(hit)
            else:
                left.append(r)
        # pictures the email's own text does not name at all (not the signature, not a pasted picture of the sender) are the pictures of the quoted emails
        # whose names were changed on the way: when there are as many of them as references nothing answers to, they belong to them in order
        everyref = list(allrefs)
        free = [x for x in pics if not (x[0] and any(same(x[0], q) for q in everyref))]
        if left and len(free) >= len(left):
            for r, x in zip(left, free):
                inline[r] = x[2]
            left = []
        if tid and [r for r in refs if r not in inline]:
            try:
                self._related_fill(tid, subject, inline, refs)
            except Exception as e:
                if str(e) == "busy":
                    raise
                self._diag("Mail related lookup failed: %s" % e)
        self._diag("Mail picture fallback for message %s: %d references, %d picture(s) in the raw email, %d reference(s) still without one" % (mid, len(refs), len(pics), len([r for r in refs if r not in inline])))
        if [r for r in refs if r not in inline]:
            mk_[mid] = _time.time()
        hits_[mid] = {r: inline[r] for r in list(refs) + list(allrefs) if r in inline and isinstance(inline[r], (bytes, bytearray))}
        while len(hits_) > 60:
            hits_.pop(next(iter(hits_)))
        return True

    def _big_text(self, m):
        """A very long email: Gmail does not put its text in the message but leaves it as a separate download (an attachment id and no data). It is fetched
        here and put where the text belongs, so the email shows its text and every picture it refers to instead of an empty page."""
        parts = []

        def walk(p):
            if not p:
                return
            bd = p.get("body") or {}
            if str(p.get("mimeType", "")).lower() in ("text/html", "text/plain") and bd.get("attachmentId") and not bd.get("data") and not p.get("filename"):
                parts.append(bd)
            for c in p.get("parts", []) or []:
                walk(c)
        walk(m.get("payload"))
        if not parts:
            return

        def get(bd):
            for _k in (0, 1):
                try:
                    j = self.mo.gmail_call(self.S, "GET", "messages/%s/attachments/%s" % (m["id"], bd["attachmentId"]), timeout=60)
                    if j.get("data"):
                        bd["data"] = j["data"]
                    return
                except Exception as e:
                    if _k:
                        self._diag("Mail text part not fetched for message %s: %s" % (m.get("id"), e))
        ws = [_th.Thread(target=get, args=(bd,), daemon=True) for bd in parts]
        for w in ws:
            w.start()
        for w in ws:
            w.join()

    @staticmethod
    def _dupkey(k, size):
        """The same picture comes again with every reply of a long conversation (same Content-ID, same size): it is fetched once, whichever email asks first."""
        k = (k or "").lower()
        return ("cid|%s|%d" % (k, size)) if size and (("@" in k) or k.startswith("ii_") or len(k) >= 16) else ""

    def _whole_mail(self, mid, atts, keysof):
        """Gmail: an email with three or more pictures is read in one request instead of one request for each. None when that would not pay."""
        pics = [a for a, k in zip(atts, keysof) if k and a.get("cid") and a.get("id") and not a.get("data")]
        other = sum(a["size"] for a, k in zip(atts, keysof) if not k)
        if len(pics) < 3 or other > 1500000:                     # large files attached as well: the pictures alone are quicker
            return None
        lock, got = _th.Lock(), {}

        def get(cid):
            with lock:
                if "pics" not in got:
                    import email as _em
                    import email.policy as _ep
                    j = self.mo.gmail_call(self.S, "GET", "messages/%s" % mid, {"format": "raw"}, timeout=60)
                    msg = _em.message_from_bytes(mail_b64(j.get("raw", "")), policy=_ep.default)
                    got["pics"] = {str(x.get("Content-ID") or "").strip("<> "): x.get_payload(decode=True) for x in msg.walk()
                                   if not x.is_multipart() and x.get("Content-ID")}
            return got["pics"].get(cid)
        return get

    def _fetch_att_keys(self, p, inline, ks, sk="", whole=None, cid=""):
        v = self._pcache(sk or p, lambda: (whole(cid) if whole and cid else None) or self.mo.gmail_bytes(self.S, p, 45))
        if v:
            for k_ in ks:
                inline[k_] = v
        return v

    def _thread_images(self, tid):
        """Phase two of opening: the inline pictures and web pictures, fetched in parallel. True when something was added."""
        lk0 = self._tlock.setdefault("img:" + tid, _th.Lock())
        busy = lk0.locked()                                          # another worker (the read-ahead) is already on it: wait for it, then show
        with lk0:
            todo = self._tpend.pop(tid, None)
            if not todo:
                return busy

            def get(t):
                for k in (0, 1):
                    try:
                        v = t[2]()
                        if v:
                            t[0][t[1]] = v
                            try:
                                mail_warm({t[1]: v})                  # decoded now, so showing it later costs nothing
                            except Exception:
                                pass
                            self._tprog[tid] = self._tprog.get(tid, 0) + 1
                        break
                    except Exception as e:
                        if str(e) == "busy":                         # the read-ahead gives way to what you click on: nothing is lost, the picture is fetched when the email is opened
                            self._tpend.setdefault(tid, []).append(t)
                            break
                        if k:
                            t[0]["err:" + t[1]] = str(e)[:80]
            q = list(todo)                                               # every picture of the conversation, not only the first sixty: a long chain has hundreds
            lk = _th.Lock()

            def worker():
                while True:
                    with lk:
                        if not q:
                            return
                        t = q.pop(0)                         # from the top of the email down: the logo and first photo come first
                    get(t)
            ws = [_th.Thread(target=worker) for _ in range(min(10, len(q)))]
            for w in ws:
                w.start()
            for w in ws:
                w.join()
            try:
                waiting = {id(x[0]) for x in (self._tpend.get(tid) or [])}
                for t in todo:
                    if id(t[0]) not in waiting:
                        t[0]["_done"] = True
                    mail_warm(t[0])
            except Exception:
                pass
            return True

    def _retry_pictures(self):
        self._topen.pop(self.cur, None)
        self._tpend.pop(self.cur, None)
        if self.cur:
            self.open_thread(self.cur, self.subject_lbl.text())

    def _show_pictures(self):
        self.S["mail_images"] = True
        try:
            self.get_M().save_settings()
        except Exception:
            pass
        self._topen.clear()
        if self.cur:
            self.open_thread(self.cur, self.subject_lbl.text())

    def _batch_warm(self):
        """The whole page's conversations come in ONE request (Gmail's batch, or all at once on other accounts), a fraction of a second after the list shows:
        a click then finds the text already here and opens at once."""
        if self.__dict__.get("_bw_on") or not self.ready() or not hasattr(self.mo, "gmail_batch"):
            return
        if self.mo.gmail_load() > 0.5 or self.mo.gmail_blocked():
            return
        ids = [r["id"] for r in (getattr(self, "rows", None) or [])[:MAIL_PAGE] if r.get("id") and r["id"] not in self._topen and r["id"] not in self._tbusy]
        if not ids:
            return
        self._bw_on = True
        tag = self._acc_tag

        def work():
            mem = self.__dict__.setdefault("_rawmem", {})
            need = [t for t in ids if self._raw_get(t) is None]
            if not need:
                return 0
            got = self.mo.gmail_batch(self.S, ["threads/%s?format=full" % t for t in need])
            n = 0
            for t, th in zip(need, got or []):
                if isinstance(th, dict) and th.get("messages") and tag == self._acc_tag:
                    mem[t] = (_time.time(), th)
                    self._raw_put(t, th)
                    n += 1
            while len(mem) > 60:
                mem.pop(next(iter(mem)))
            return n

        def done(res, err):
            self._bw_on = False
            try:
                self._prefetch_top()
                self._prefetch()
            except Exception:
                pass
        self.run(work, done)

    def _prefetch(self):
        """The conversations of the list on screen are loaded in the background (four at a time, newest first), so a click opens from memory."""
        ids = [r["id"] for r in self.rows[:12] if r["id"] not in self._topen and r["id"] not in self._tbusy]
        if not ids or not self.ready():
            return
        self._tbusy.update(ids)
        q = list(ids)
        lk = _th.Lock()
        stop = []

        def worker():
            self.mo.background(True)
            while not stop:
                with lk:
                    if not q:
                        return
                    t = q.pop(0)
                try:
                    if self.mo.gmail_load() > 0.6 or self.mo.gmail_blocked():
                        stop.append(1)
                        return                                        # never spend the quota the user needs
                    self._fetch_thread(t)
                    self._thread_images(t)
                except Exception:
                    stop.append(1)
                    return

        def work():
            ws = [_th.Thread(target=worker, daemon=True) for _ in range(2)]
            for w in ws:
                w.start()
            for w in ws:
                w.join()
            return True
        self.run(work, lambda res, err: self._tbusy.difference_update(ids))

    def _prefetch_top(self):
        """The newest conversations of the list are fetched quietly, one after the other, so that opening one is instant."""
        if self.__dict__.get("_pf_on") or not self.ready() or self.mo.gmail_load() > 0.4 or self.mo.gmail_blocked():
            return
        rows = [r for r in (getattr(self, "rows", None) or [])[:20]]
        rows.sort(key=lambda r: 0 if r.get("unread") else 1)               # unread first
        todo_all = [r["id"] for r in rows if r.get("id") and r["id"] not in self._topen and r["id"] not in self._tbusy][:12]
        if not todo_all:
            return
        self._pf_on = True
        tag = self._acc_tag
        left_ = [2]                                                         # two helpers work through the list side by side

        def work(todo):
            try:
                for tid in todo:
                    if tag != self._acc_tag or self.mo.gmail_load() > 0.5 or self.mo.gmail_blocked() or tid in self._topen or tid in self._tbusy:
                        continue
                    self._tbusy.add(tid)
                    try:
                        self._fetch_thread(tid)
                        self._thread_images(tid)
                    except Exception:
                        pass
                    finally:
                        self._tbusy.discard(tid)
                    _time.sleep(0.1)
            finally:
                left_[0] -= 1
                if left_[0] <= 0:
                    self._pf_on = False
        for part_ in (todo_all[0::2], todo_all[1::2]):
            _th.Thread(target=work, args=(part_,), daemon=True).start()

    def _hover_item(self, it):
        # start fetching a conversation as soon as the pointer rests on it, so the click opens it from memory
        tid = it.data(ROLE_THREAD)
        if not tid or tid in self._topen or tid in self._tbusy or not self.ready() or self.mo.gmail_load() > 0.5 or self.mo.gmail_blocked():
            return

        def go():
            if self.list.itemAt(self.list.viewport().mapFromGlobal(QCursor.pos())) is not it or tid in self._tbusy:
                return
            self._tbusy.add(tid)

            def done(res, err):
                self._tbusy.discard(tid)
            self.run(lambda: (self._fetch_thread(tid), self._thread_images(tid)), done)
        QTimer.singleShot(40, go)

    def _slow_open(self, tid, subject):
        """Opening takes more than ten seconds: say so and offer a retry, instead of spinning for ever."""
        if self.cur != tid or self.stack.currentIndex() != 1 or getattr(self, "msgs", None) and self.thread_lay.count() > 3:
            return
        if not any(isinstance(self.thread_lay.itemAt(i).widget(), MailPulse) for i in range(self.thread_lay.count())):
            return
        lb = _QL("Gmail is slow or busy right now.")
        rb = _QPB("Try again")
        rb.clicked.connect(lambda: (self._topen.pop(tid, None), self.open_thread(tid, subject)))
        self.thread_lay.insertWidget(self.thread_lay.count() - 1, lb, 0, Qt.AlignmentFlag.AlignHCenter)
        self.thread_lay.insertWidget(self.thread_lay.count() - 1, rb, 0, Qt.AlignmentFlag.AlignHCenter)

    def _later_images(self, tid):
        """The text is already on screen; fetch the pictures and show them as they arrive (the view keeps its place)."""
        lk = self._tlock.get("img:" + tid)
        if tid not in self._tpend and not (lk and lk.locked()):
            hit_ = self._topen.get(tid)
            again = []
            for t_ in (self.__dict__.get("_tall", {}).get(tid) or []):   # a picture that failed before (or was never fetched) is fetched again each time the email is opened
                if "err:" + t_[1] in t_[0] or (t_[1] not in t_[0] and not t_[1].startswith("url:")):
                    t_[0].pop("err:" + t_[1], None)
                    t_[0].pop("_done", None)
                    again.append(t_)
            if not again or not hit_:
                rs = getattr(self, "_rstate", None)                # the pictures may have come in between the drawing and this check: then draw again
                if rs and rs[0] == tid and (rs[1] != self._tprog.get(tid, 0) or rs[2]):
                    self._redraw_images(tid)
                return
            self._tpend[tid] = again

        def done(res, err):
            self._redraw_images(tid)                                 # whatever came back, the screen is drawn once more with what is there now
        rs0 = getattr(self, "_rstate", None)
        seen = [rs0[1] if rs0 and rs0[0] == tid else -1]
        tm = QTimer(self)
        tm.setInterval(300)

        def step():                                                  # each picture is shown as it arrives, not when the slowest one is in
            if tid != self.cur or self.stack.currentIndex() != 1:
                tm.stop()
                return
            n = self._tprog.get(tid, 0)
            if n != seen[0]:
                seen[0] = n
                self._redraw_images(tid)
                wd[0] = _time.time()
            lk2 = self._tlock.get("img:" + tid)
            if self._tpend.get(tid) and not (lk2 and lk2.locked()) and _time.time() - wd[0] > 2.0 and wd[1] < 6:
                wd[0], wd[1] = _time.time(), wd[1] + 1               # pictures are waiting and nothing is fetching them (Gmail was busy a moment ago): they are fetched again, never left on 'Loading pictures...'
                self.run(lambda: self._thread_images(tid), lambda r_, e_: self._redraw_images(tid))
        wd = [_time.time(), 0]
        tm.timeout.connect(step)
        tm.start()

        def done2(res, err):
            tm.stop()
            done(res, err)
        self.run(lambda: self._thread_images(tid), done2)

    def open_thread(self, tid, subject=""):
        if tid != self.cur:
            self._qopen = set()
        self.cur = tid
        self.stack.setCurrentIndex(1)
        self.subject_lbl.setText(subject)
        self._clear_thread()
        hit = self._topen.get(tid)
        if hit and _time.time() - hit[0] < 900:                       # already in memory: shown at once, no waiting and no flicker
            self.thread_view, self.msgs = hit[1]
            self._render_thread()
            self._later_images(tid)
            return
        row_ = next((r for r in (getattr(self, "rows", None) or []) if r.get("id") == tid), None)
        if row_ and (row_.get("snippet") or row_.get("sender")):                # what the list already knows is shown at once while the rest comes
            ph_ = _QL("<b>%s</b><br><span style='color:#8a9099'>%s</span>" % (_html.escape(str(row_.get("sender") or "")), _html.escape(str(row_.get("snippet") or ""))))
            ph_.setTextFormat(Qt.TextFormat.RichText)
            ph_.setWordWrap(True)
            self.thread_lay.addWidget(ph_)
        self.thread_lay.addStretch(1)
        self.thread_lay.addWidget(MailPulse(self._accent()), 0, Qt.AlignmentFlag.AlignHCenter)
        self.thread_lay.addStretch(1)
        QTimer.singleShot(10000, lambda: self._slow_open(tid, subject))

        def work():
            out = self._fetch_thread(tid)
            if len(self._tpend.get(tid) or ()) <= 40:                # the pictures of an ordinary email (a signature, a pasted picture): given a moment to come with the text, so it is drawn once, finished
                _w = _th.Thread(target=lambda: self._thread_images(tid), daemon=True)
                _w.start()
                _w.join(0.5)                                         # slower than that: the text goes first and the pictures follow
            return out

        _t_open = _time.time()

        def done(res, err):
            if tid != self.cur:
                return
            self._clear_thread()
            if err:
                self.thread_lay.addWidget(_QL("Could not open it: " + err))
                n_ = self.__dict__.setdefault("_open_retry", {})
                if ("catching up" in err or "limit" in err) and n_.get(tid, 0) < 8:       # Gmail asked for a moment: it is tried again by itself, the person does not have to click again
                    n_[tid] = n_.get(tid, 0) + 1
                    self.thread_lay.addWidget(_QL("Trying again in a few seconds..."))
                    QTimer.singleShot(3000, lambda: self.cur == tid and self.stack.currentIndex() == 1 and self.open_thread(tid, subject))
                return
            self.__dict__.setdefault("_open_retry", {}).pop(tid, None)
            self.say("Opened in %.1f s (Gmail)" % (_time.time() - _t_open))
            th, msgs = res
            self.thread_view = th
            self.msgs = msgs
            self._render_thread()
            self._later_images(tid)
        self.run(work, done)

    def _clear_thread(self):
        self._cards, self._sigs = {}, {}
        while self.thread_lay.count():
            w = self.thread_lay.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()

    def _render_thread(self, only=None):
        self.thread_host.setUpdatesEnabled(False)                       # the page is drawn once, finished, not piece by piece
        try:
            self._render_thread2(only)
        finally:
            self.thread_host.setUpdatesEnabled(True)
            QTimer.singleShot(0, self._refit_all)
            for ms_ in (30, 250):
                QTimer.singleShot(ms_, self._settle_check)

    def _settle_check(self):
        """The first time a conversation is opened the page may not have its real width yet when the email is drawn (it is laid out a moment later), and the email,
        its pictures and the signature are then made for the wrong width. Once the width is known they are drawn again for it."""
        if self.stack.currentIndex() != 1 or not getattr(self, "msgs", None):
            return
        if abs(self.sa.viewport().width() - getattr(self, "_rw", 0)) > 16:
            sb = self.sa.verticalScrollBar()
            pos = sb.value()
            self._clear_thread()
            self._render_thread()
            QTimer.singleShot(0, lambda: sb.setValue(pos))

    def _show_quote(self, mid):
        self._qopen.add(mid)
        sb = self.sa.verticalScrollBar()
        pos = sb.value()
        tid = self.cur
        mine = [x for x in (self.__dict__.get("_tlazy", {}).get(tid) or []) if x[0] == mid]
        if mine:                                                     # the pictures of the quoted text come now
            self._tlazy[tid] = [x for x in self._tlazy[tid] if x[0] != mid]
            for _mid, job in mine:
                job[0].pop("_done", None)
                self._tpend.setdefault(tid, []).append(job)
                self.__dict__.setdefault("_tall", {}).setdefault(tid, []).append(job)
        self._clear_thread()
        self._render_thread()
        QTimer.singleShot(0, lambda: sb.setValue(pos))
        if mine:
            self._later_images(tid)

    def _refit_all(self):
        for b in self.thread_host.findChildren(_AutoBrowser):
            b._fit()

    def _redraw_images(self, tid):
        """Draw the open email again (same place in the page) with the pictures that have arrived since it was drawn."""
        if tid != self.cur or self.stack.currentIndex() != 1:
            return
        hit = self._topen.get(tid)
        if not hit:
            return
        sb = self.sa.verticalScrollBar()
        pos = sb.value()
        self.thread_view, self.msgs = hit[1]
        cards = self.__dict__.get("_cards") or {}
        if cards and len(cards) == len(self.msgs) and all(self.thread_lay.indexOf(c) >= 0 for c in cards.values()):
            ch = {i for i in range(len(self.msgs)) if self._sigs.get(i) != self._msig(i)}
            if ch:
                self._render_thread(ch)
            self._rstate = (self.cur, self._tprog.get(self.cur, 0), bool(self._tpend.get(self.cur)) or bool((self._tlock.get("img:" + str(self.cur)) or _th.Lock()).locked()))
        else:
            self._clear_thread()
            self._render_thread()
        QTimer.singleShot(0, lambda: sb.setValue(pos))

    def _msig(self, i):
        """What a message is drawn with: when it changes, that message alone is drawn again."""
        inl = self.msgs[i][4]
        return (len(inl), "_done" in inl, tuple(sorted(k for k in inl if k.startswith("err:"))), bool(self._tpend.get(self.cur)))

    def _render_thread2(self, only=None):
        lk_ = self._tlock.get("img:" + str(self.cur))
        self._rstate = (self.cur, self._tprog.get(self.cur, 0), bool(self._tpend.get(self.cur)) or bool(lk_ and lk_.locked()))     # what the screen is drawn with
        self._rw = self.sa.viewport().width()
        bg, fg, mute, line = self.colors()
        n = len(self.msgs)
        if only is None:
            self._cards, self._sigs = {}, {}
        for i, (m, html, plain, atts, inline) in reversed(list(enumerate(self.msgs))):          # the newest reply is on top, the oldest at the bottom
            if only is not None and i not in only:
                continue
            card = _QF()
            fresh = "UNREAD" in (m.get("labelIds") or [])
            card.setStyleSheet("QFrame#mcard{background:%s;border:2px solid #2fb465;border-radius:8px;}" % bg if fresh else "QFrame#mcard{background:%s;border:1px solid %s;border-radius:8px;}" % (bg, line))
            card.setObjectName("mcard")
            cv = _VB(card)
            fr = mail_header(m, "From")
            to = mail_header(m, "To")
            cc = mail_header(m, "Cc")
            bcc = mail_header(m, "Bcc")
            hd = _QL("%s<b>%s</b> &lt;%s&gt; &nbsp; <span style='color:%s'>%s</span><br><span style='color:%s'>to %s%s%s</span>" % (
                "<span style='background:#2fb465;color:#ffffff;font-weight:800;'>&nbsp;NEW&nbsp;</span>&nbsp; " if fresh else "",
                _html.escape(mail_name(fr)), mail_addr_html(_parseaddr(fr)[1]) or _html.escape(_parseaddr(fr)[1]), mute, _html.escape(mail_full_date(m)), mute,
                mail_addr_html(to) if to else "me", ("   cc " + mail_addr_html(cc)) if cc else "", ("   bcc " + mail_addr_html(bcc)) if bcc else ""))
            hd.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse | Qt.TextInteractionFlag.TextSelectableByMouse)
            hd.linkActivated.connect(lambda lk, m=m: self._addr_clicked(lk, m))
            hd.setToolTip("Click an address for options, or right-click to copy it, the subject, or all the addresses.")
            hd._lk = ""
            hd.linkHovered.connect(lambda lk, h=hd: setattr(h, "_lk", lk))
            hd.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            hd.customContextMenuRequested.connect(lambda pos, h=hd, m=m: self._hdr_menu(h, m))
            hd.setTextFormat(Qt.TextFormat.RichText)
            hd.setWordWrap(True)
            hd.setMinimumWidth(0)
            hd.setSizePolicy(_QSP.Policy.Ignored, _QSP.Policy.Preferred)
            cv.addWidget(hd)
            b = _AutoBrowser()
            body = html
            cut_q = False
            if i > 0 and html and m["id"] not in self._qopen:
                _hd, _qt = mail_split_quote(html)
                if _qt:
                    body, cut_q = _hd, True
                    if not re.sub(r"(?is)<[^>]+>|&nbsp;|\s", "", _hd) and not re.search(r"(?i)<img\b", _hd):         # only a picture is not 'no text'
                        body = "<p style='color:#8a9099'>(no new text)</p>"
            page_bg = None
            if body:
                body = mail_strip_active(body)
                if len(body) > 900000:                       # a huge email makes the page layout take many seconds and the whole program wait: shown as plain text instead
                    body = "<p style='color:#8a9099'>(This email is very large, so it is shown as plain text.)</p><pre style='font-family:Arial;white-space:pre-wrap'>%s</pre>" % _html.escape(
                        (plain or re.sub(r"(?is)<style.*?</style>|<[^>]+>", " ", body[:3000000]))[:150000])
            else:
                body = "<pre style='font-family:Arial;white-space:pre-wrap'>%s</pre>" % _html.escape(plain or m.get("snippet", ""))
            # designed emails stay on a soft light page (as the sender made them); simple ones wear the program's dark look
            page_bg, fgc, dark_mail = "#ffffff", "#202124", False
            if not self.is_light() and not self.S.get("mail_white") and mail_plain(html):
                body = mail_lighten(body)
                page_bg, fgc, dark_mail = "#25282d", "#eceef0", True
            b.setStyleSheet("QTextBrowser{background:%s;color:%s;border-radius:6px;padding:6px;}" % (page_bg, fgc))
            b.document().setDefaultStyleSheet("a{color:%s;}" % ("#7cb7f0" if dark_mail else "#1a5fb4"))
            if self.S.get("mail_white"):
                b.setStyleSheet("QTextBrowser{background:#ffffff;color:#202124;border-radius:6px;padding:6px;}")
            body = mail_fix_images(body, b.document(), inline, bool(self.S.get("mail_images")), max(320, self.sa.viewport().width() - 90))
            hidden = [] if self.S.get("mail_images") else [u for u in mail_web_images(html) if not mail_trusted_image(u)]
            if hidden:
                bar = _QPB("Show pictures from the web in this email")
                bar.clicked.connect(self._show_pictures)
                cv.addWidget(bar)
            b.resize(max(300, self.sa.viewport().width() - 60), 40)          # its real width before the text goes in, so it is the right height at once
            b.setHtml(body)
            b._fit()
            cv.addWidget(b)
            if cut_q:
                qb = _QPB("Show quoted text")
                qb.setToolTip("The earlier email this one replies to (it is in the conversation above)")
                qb.clicked.connect(lambda _=False, mid=m["id"]: self._show_quote(mid))
                cv.addWidget(qb, 0, Qt.AlignmentFlag.AlignLeft)
            if any(t_[0] is inline for t_ in (self._tpend.get(self.cur) or ())) or ((lk_ := self._tlock.get("img:" + str(self.cur))) and lk_.locked() and not inline.get("_done")):
                wl = _QL("Loading pictures...")
                wl.setStyleSheet("color:%s;" % mute)
                cv.addWidget(wl)
            elif any(k.startswith("err:") for k in inline):
                rb = _QPB("Some pictures did not load - try again")
                rb.clicked.connect(self._retry_pictures)
                cv.addWidget(rb)
            used = {x.lower() for x in re.findall(r"(?i)cid:([^\"'\s>)]+)", html or "")}
            files = [dict(a, name=a["name"] or ("picture." + (a["mime"].split("/")[-1].replace("jpeg", "jpg") if a["mime"].startswith("image/") else "bin")))
                     for a in atts if (a["name"] or a["mime"].startswith("image/")) and not a.get("_inl") and not (a["cid"] and mail_cid_keys(a, used))]
            if files:
                avail = max(300, self.sa.viewport().width() - 70)
                prev = [a for a in files if self._previewable(a)][:60]
                pids = {id(a) for a in prev}
                others = [a for a in files if id(a) not in pids]
                tools = _HB()
                if len(files) >= 2:
                    sa_ = _QPB("Save all (%d)" % len(files))
                    sa_.setToolTip("Save every attachment of this email into one folder you choose (it remembers the folder)")
                    sa_.clicked.connect(lambda _=False, fl=files, mid=m["id"]: self._save_all(mid, fl))
                    tools.addWidget(sa_)
                tools.addStretch(1)
                cv.addLayout(tools)
                pics = [a for a in prev if self._is_pic(a)]
                docs = [a for a in prev if not self._is_pic(a)]
                if pics:                                               # pictures that came with the email are shown big, inside the email itself
                    cv.addWidget(self._thumb_grid(m["id"], pics, avail, (max(200, min(avail, 560)), 380)))
                if docs:                                               # PDFs: previews that fit the window; click one to open or save it
                    cv.addWidget(self._thumb_grid(m["id"], docs, avail))
                if others:                                             # other files stay buttons, wrapped onto as many rows as the width needs
                    fmb = _QFM(self.font())
                    rows, cur, used_w = [], [], 0
                    for a in others[:60]:
                        nm = a["name"] if len(a["name"]) <= 30 else a["name"][:27] + "..."
                        txt = "%s  (%s)" % (nm, ("%.1f MB" % (a["size"] / 1048576.0)) if a["size"] > 1048576 else ("%d KB" % max(1, a["size"] // 1024)))
                        w_ = fmb.horizontalAdvance(txt) + 44
                        if cur and used_w + w_ > avail:
                            rows.append(cur)
                            cur, used_w = [], 0
                        cur.append((txt, a))
                        used_w += w_ + 6
                    if cur:
                        rows.append(cur)
                    for rw in rows:
                        row = _HB()
                        for txt, a in rw:
                            bt = _QPB(txt)
                            bt.setToolTip(a["name"])
                            bt.clicked.connect(lambda _=False, a=a, mid=m["id"]: self._save_attachment(mid, a))
                            row.addWidget(bt)
                        row.addStretch(1)
                        cv.addLayout(row)
            self._sigs[i] = self._msig(i)
            old = self._cards.get(i)
            if only is not None and old is not None and self.thread_lay.indexOf(old) >= 0:
                ix = self.thread_lay.indexOf(old)                 # the same place in the page: only this email changes, the rest stays as it is
                self.thread_lay.removeWidget(old)
                old.hide()
                old.deleteLater()
                self.thread_lay.insertWidget(ix, card)
            else:
                self.thread_lay.addWidget(card)
            self._cards[i] = card
        if only is None:
            self.thread_lay.addStretch(1)

    @staticmethod
    def _previewable(a):
        mime, nm = a.get("mime", ""), a["name"].lower()
        return (mime in ("image/jpeg", "image/jpg", "image/pjpeg", "image/png", "image/x-png", "image/gif", "image/webp", "image/bmp") or mime.startswith("image/") and not mime.endswith(("svg+xml", "tiff"))
                or nm.endswith((".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp")) or mime == "application/pdf" or nm.endswith(".pdf")) and a["size"] < 25000000

    def _att_bytes(self, mid, a):
        """An attachment's bytes: from memory when it was fetched before (a preview, an earlier open), otherwise from Gmail."""
        key = (mid, a.get("id") or a["name"])
        c = self.__dict__.setdefault("_attc", {})
        hit = c.get(key)
        if hit is not None and hit[0] is not None:
            return hit[0]
        data = mail_b64(a["data"]) if a.get("data") else self.mo.gmail_bytes(self.S, "messages/%s/attachments/%s" % (mid, a["id"]))
        if len(c) > 80:
            c.clear()
        c[key] = (data, hit[1] if hit else None)
        return data

    def _thumb_grid(self, mid, prev, avail, size=None):
        """Previews of the PDFs and pictures, wrapped to the window's width; they load at once, several at a time. Click one: Open or Save."""
        from PySide6.QtWidgets import QGridLayout
        tid = self.cur
        d = _dpr()
        CW, TH = size or (140, 104)
        cols = max(1, (avail + 8) // (CW + 8))
        host = QWidget()
        g = QGridLayout(host)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(8)
        btns = []
        fm = _QFM(self.font())
        for i, a in enumerate(prev):
            cell = QWidget()
            cl = _VB(cell)
            cl.setContentsMargins(0, 0, 0, 0)
            cl.setSpacing(2)
            b = _QPB("...")
            b.setFlat(True)
            b.setFixedSize(CW, TH)
            b.setIconSize(QSize(CW - 8, TH - 8))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(a["name"] + "  (click to open or save)")
            b.clicked.connect(lambda _=False, a=a, b=b: self._thumb_menu(mid, a, b))
            nm = _QL(fm.elidedText(a["name"], Qt.TextElideMode.ElideMiddle, CW))
            nm.setFixedWidth(CW)
            nm.setStyleSheet("font-size:11px;color:#8a9099;")
            cl.addWidget(b)
            cl.addWidget(nm)
            g.addWidget(cell, i // cols, i % cols)
            btns.append(b)
        c = self.__dict__.setdefault("_attc", {})

        def show(b, img):
            pm = QPixmap.fromImage(img)
            pm.setDevicePixelRatio(d)
            b.setText("")
            b.setIcon(_QIcon(pm))
        todo = []
        for a, b in zip(prev, btns):
            hit = c.get((mid, a.get("id") or a["name"]))
            if hit and hit[1] is not None:
                show(b, hit[1])
            else:
                todo.append((a, b))
        if todo:
            q = list(reversed(todo))
            lk = _th.Lock()

            def worker():
                while True:
                    with lk:
                        if not q:
                            return
                        a, b = q.pop()
                    img = QImage()
                    try:
                        data = self._att_bytes(mid, a)
                        isp = a.get("mime") == "application/pdf" or a["name"].lower().endswith(".pdf")
                        img = mail_pdf_image(data, int((TH - 8) * d), int((CW - 8) * d)) if isp else mail_qimage(data)
                        if not img.isNull() and not isp:
                            img = img.scaled(int((CW - 8) * d), int((TH - 8) * d), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                        key = (mid, a.get("id") or a["name"])
                        if not img.isNull() and key in c:
                            c[key] = (c[key][0], img)
                    except Exception:
                        img = QImage()
                    try:
                        self._done.emit(lambda r, e, b=b, img=img: self._thumb_done(tid, b, img, show), None, None)
                    except RuntimeError:
                        return
            for _ in range(min(6, len(q))):
                _th.Thread(target=worker, daemon=True).start()
        return host

    def _thumb_done(self, tid, b, img, show):
        if self.cur != tid or self.stack.currentIndex() != 1:
            return
        try:
            if img.isNull():
                b.setText("preview not available")
            else:
                show(b, img)
        except RuntimeError:
            pass                                                      # the email was closed before the preview arrived

    def _is_pic(self, a):
        nm = (a.get("name") or "").lower()
        return (a.get("mime") or "").startswith("image/") or nm.endswith((".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"))

    def _view_image(self, a, data):
        """A picture attachment opens in a window of the program itself (no other program needed), fitted to the window; click it for full size."""
        from PySide6.QtWidgets import QScrollArea
        img = mail_qimage(data)
        if img.isNull():
            self._open_bytes(a.get("name") or "picture", data)
            return
        d = QDialog(self)
        d.setWindowTitle(a.get("name") or "Picture")
        d.resize(min(1100, max(480, img.width() + 40)), min(800, max(360, img.height() + 90)))
        lay = QVBoxLayout(d)
        sa = QScrollArea()
        sa.setWidgetResizable(False)
        lb = _QL()
        lb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sa.setWidget(lb)
        lay.addWidget(sa, 1)
        full = [False]

        def fit():
            if full[0]:
                pm = QPixmap.fromImage(img)
            else:
                pm = QPixmap.fromImage(img.scaled(max(100, sa.viewport().width() - 4), max(100, sa.viewport().height() - 4), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)) if (img.width() > sa.viewport().width() or img.height() > sa.viewport().height()) else QPixmap.fromImage(img)
            lb.setPixmap(pm)
            lb.resize(pm.size())

        def toggle(_e=None):
            full[0] = not full[0]
            fit()
        lb.mousePressEvent = toggle
        row = _HB()
        sv = _QPB("Save as...")
        sv.clicked.connect(lambda: self._save_attachment(a.get("_mid", ""), a) if a.get("_mid") else self._save_bytes(a.get("name") or "picture", data))
        op = _QPB("Open in another program")
        op.clicked.connect(lambda: self._open_bytes(a.get("name") or "picture", data))
        cl = _QPB("Close")
        cl.clicked.connect(d.accept)
        row.addWidget(_QL("%d x %d   (click the picture for full size)" % (img.width(), img.height())))
        row.addStretch(1)
        for b_ in (sv, op, cl):
            row.addWidget(b_)
        lay.addLayout(row)
        QTimer.singleShot(0, fit)
        d.exec()

    def _save_bytes(self, name, data):
        dest, _ = _QFD.getSaveFileName(self, "Save picture", os.path.join(os.path.expanduser("~"), "Downloads", name))
        if dest:
            with open(dest, "wb") as f:
                f.write(data)
            self.say("Saved " + dest)

    def _thumb_menu(self, mid, a, b):
        from PySide6.QtWidgets import QMenu
        if self._is_pic(a):                                           # one click shows the picture, here in the program
            def got(res, err):
                if err or not res:
                    self.say(err or "The picture could not be loaded", True)
                else:
                    self._view_image(dict(a, _mid=mid), res)
            self.run(lambda: self._att_bytes(mid, a), got)
            return
        m = QMenu(self)
        m.addAction("Open", lambda: self.run(lambda: self._att_bytes(mid, a), lambda res, err: self._open_bytes(a["name"], res) if not err else self.say(err, True)))
        m.addAction("Save as...", lambda: self._save_attachment(mid, a))
        m.exec(b.mapToGlobal(b.rect().bottomLeft()))

    def _thumbs(self, mid, imgs, lay, btn=None):
        """Small previews of picture attachments, fetched in the background; click one to open it."""
        tid = self.cur

        def work():
            out = []
            for a in imgs:
                try:
                    data = mail_b64(a["data"]) if a.get("data") else self.mo.gmail_bytes(self.S, "messages/%s/attachments/%s" % (mid, a["id"]))
                    out.append((a, data))
                except Exception:
                    continue
            return out

        def done(res, err):
            if err or not res or self.cur != tid or self.stack.currentIndex() != 1:
                return
            try:
                for a, data in res:
                    pm = mail_pdf_pixmap(data, int(130 * _dpr())) if (a["mime"] == "application/pdf" or a["name"].lower().endswith(".pdf")) else mail_pixmap(data)
                    if pm.isNull():
                        continue
                    d = _dpr()
                    pm2 = pm.scaledToHeight(int(110 * d), Qt.TransformationMode.SmoothTransformation) if pm.height() != int(110 * d) else pm
                    if pm2.width() > 260 * d:
                        pm2 = pm2.scaledToWidth(int(260 * d), Qt.TransformationMode.SmoothTransformation)
                    pm2.setDevicePixelRatio(d)
                    b = _QPB()
                    b.setIcon(_QIcon(pm2))
                    b.setIconSize(pm2.deviceIndependentSize().toSize())
                    b.setFlat(True)
                    b.setToolTip(a["name"] + "  (click to open)")
                    b.setCursor(Qt.CursorShape.PointingHandCursor)
                    b.clicked.connect(lambda _=False, a=a, data=data: self._open_bytes(a["name"], data))
                    lay.insertWidget(lay.count() - 1, b)
                if btn is not None:
                    btn.hide()
            except RuntimeError:
                pass                                                      # the email was closed before the previews arrived
        self.run(work, done)

    def _pdf_reader(self, name, data):
        """The program's own PDF reader with note tools; 'Reply with this PDF' starts a reply to the open email with the marked-up copy attached."""
        from pdf_reader import PdfReader

        def reply(path, pics=None, attach_file=True):
            try:
                if getattr(self, "msgs", None) and self.stack.currentIndex() != 0:
                    self._reply("reply", attach=[path] if attach_file else None, pics=pics)
                else:
                    self.compose_with([path] if attach_file else [], pics=pics)
            except Exception as ex:
                self.say("Could not start the reply: %s" % ex, True)
        r = PdfReader(data, name, self, on_reply=reply, on_external=lambda d_, n_: self._open_bytes(n_, d_, external=True))
        r.show()
        keep = []
        for w in getattr(self, "_pdf_windows", []):
            try:
                if w.isVisible():
                    keep.append(w)
            except RuntimeError:
                pass                                                  # that window was closed and deleted
        self._pdf_windows = keep + [r]

    def _open_bytes(self, name, data, external=False):
        import tempfile
        if not external and name.lower().endswith(".pdf") and data[:5] == b"%PDF-":
            try:
                return self._pdf_reader(name, data)
            except Exception as ex:
                self.say("The PDF reader could not open it (%s); opening it in another program." % ex, True)
        d = tempfile.mkdtemp(prefix="mailatt_")
        path = os.path.join(d, re.sub(r"[\\/:*?\"<>|]", "_", name) or "attachment")
        with open(path, "wb") as f:
            f.write(data)
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _save_all(self, mid, files):
        if self._proj_save(mid, files):
            return
        start = self.S.get("mail_save_dir") or os.path.join(os.path.expanduser("~"), "Downloads")
        dest = _QFD.getExistingDirectory(self, "Save all attachments to", start)
        if not dest:
            return
        self.S["mail_save_dir"] = dest
        try:
            self.get_M().save_settings()
        except Exception:
            pass
        self.say("Downloading %d attachment%s..." % (len(files), "" if len(files) == 1 else "s"))

        def work():
            names, lock, errs, saved = set(), _th.Lock(), [], []

            def one(a):
                try:
                    data = self._att_bytes(mid, a)
                    base, ext = os.path.splitext(re.sub(r"[\\/:*?\"<>|]", "_", a["name"]) or "attachment")
                    with lock:
                        nm, k = base + ext, 1
                        while nm.lower() in names or os.path.exists(os.path.join(dest, nm)):
                            k += 1
                            nm = "%s (%d)%s" % (base, k, ext)
                        names.add(nm.lower())
                    with open(os.path.join(dest, nm), "wb") as f:
                        f.write(data)
                    saved.append(nm)
                except Exception as e:
                    errs.append(str(e))
            ts = []
            for a in files:
                while len([t for t in ts if t.is_alive()]) >= 4:
                    _time.sleep(0.02)
                t = _th.Thread(target=one, args=(a,), daemon=True)
                t.start()
                ts.append(t)
            for t in ts:
                t.join()
            return len(saved), errs
        def done(res, err):
            if err:
                self.say(err, True)
                return
            n, errs = res
            self.say("Saved %d of %d attachments to %s%s" % (n, len(files), dest, ("  (" + errs[0] + ")") if errs else ""), bool(errs))
            if n and not os.environ.get("MOT_TEST"):
                QDesktopServices.openUrl(QUrl.fromLocalFile(dest))
        self.run(work, done)

    def _proj_save(self, mid, files):
        """When a project is open: save the attachment(s) into one of its document folders. True when handled (saved or menu closed)."""
        try:
            import project_docs as _pd
            r = _pd.pick_folder(self.host, self.get_M(), self, files[0]["name"], len(files))
        except Exception:
            return False
        if r is None or r == "other":
            return False
        if r is False:
            return True
        root, folder, date_on = r
        self.say("Saving into the project documents...")

        def work():
            saved, errs = [], []
            for a in files:
                try:
                    saved.append(_pd.write_bytes(root, folder, a["name"], self._att_bytes(mid, a), date_on))
                except Exception as e:
                    errs.append("%s: %s" % (a["name"], e))
            return saved, errs

        def done(res, err):
            if err:
                self.say(err, True)
                return
            saved, errs = res
            self.say("Saved %d file%s into %s%s" % (len(saved), "" if len(saved) == 1 else "s", folder, ("  (" + errs[0] + ")") if errs else ""), bool(errs))
            if saved:
                try:
                    self.host.toast("Saved into the project documents: " + folder, "Show",
                                    lambda d=os.path.dirname(saved[0]): QDesktopServices.openUrl(QUrl.fromLocalFile(d)))
                except Exception:
                    pass
        self.run(work, done)
        return True

    def compose_with(self, paths, pics=None):
        """A new email with these files attached (from Project documents), and these pictures inside it with a red border."""
        d = MailCompose(self)
        d.files += list(paths)
        try:
            d._att_show()
        except Exception:
            pass
        for im_ in pics or []:
            try:
                d.body.add_picture(im_, border=True)
            except Exception:
                pass
        d.exec()

    def _save_attachment(self, mid, a):
        if self._proj_save(mid, [a]):
            return
        dest, _ = _QFD.getSaveFileName(self, "Save attachment", os.path.join(os.path.expanduser("~"), "Downloads", a["name"]))
        if not dest:
            return
        self.say("Downloading %s..." % a["name"])

        def work():
            data = self._att_bytes(mid, a)
            with open(dest, "wb") as f:
                f.write(data)
            return dest
        self.run(work, lambda res, err: self.say(("Saved " + res) if not err else err, bool(err)))

    def _back(self):
        self.stack.setCurrentIndex(0)
        self.cur = None

    def _read_action(self, key):
        if key in ("archive", "trash", "unread"):
            if self.cur:
                self.act(key, [self.cur])
            self._back()
        elif key == "web":
            self._open_web()
        elif key in ("reply", "replyall", "forward"):
            self._reply(key)

    def _open_web(self):
        if not getattr(self, "msgs", None):
            return
        import tempfile
        import webbrowser
        m, html, plain, atts, inline = self.msgs[-1]
        body = html or "<pre>%s</pre>" % _html.escape(plain)
        for cid, data in inline.items():
            if not isinstance(data, (bytes, bytearray)):
                continue
            body = body.replace("cid:" + cid, "data:image/png;base64," + _b64.b64encode(data).decode())
        p = os.path.join(tempfile.mkdtemp(prefix="mailview_"), "message.html")
        with open(p, "w", encoding="utf-8") as f:
            f.write("<meta charset='utf-8'>" + body)
        webbrowser.open("file:///" + p.replace("\\", "/"))

    def _hdr_menu(self, h, m):
        """Right-click on the From/To/Cc/Bcc lines (or the subject): copy an address, a whole line, all the addresses, or the subject."""
        cb = QApplication.clipboard()
        mn = _QMenu(self)
        lk = str(getattr(h, "_lk", "") or "")
        if lk.startswith("mcpaddr:"):
            ad = lk[8:]
            mn.addAction("Copy %s" % ad, lambda: cb.setText(ad))
            mn.addAction("New email to %s" % ad, lambda: MailCompose(self, ad, "", "", "").exec())
            mn.addSeparator()
        for k in ("From", "To", "Cc", "Bcc"):
            v = mail_header(m, k)
            ads = [a for _n, a in _getaddr([v]) if a]
            if ads:
                mn.addAction("Copy %s: %s" % (k, ", ".join(ads) if len(", ".join(ads)) < 50 else "%d addresses" % len(ads)), (lambda t: (lambda *_: cb.setText(t)))(", ".join(ads)))
        allv = list(dict.fromkeys(a for _n, a in _getaddr([mail_header(m, k) for k in ("From", "To", "Cc", "Bcc")]) if a))
        if len(allv) > 1:
            mn.addAction("Copy all %d addresses" % len(allv), lambda: cb.setText(", ".join(allv)))
        mn.addSeparator()
        sj = mail_header(m, "Subject") or self.subject_lbl.text()
        mn.addAction("Copy subject", lambda: cb.setText(sj))
        mn.exec(QCursor.pos())

    def _subj_menu(self, pos):
        mn = _QMenu(self)
        t = self.subject_lbl.text()
        mn.addAction("Copy subject", lambda: QApplication.clipboard().setText(t))
        mn.exec(QCursor.pos())

    def _addr_clicked(self, link, m):
        """A click on an address of the header: write to it, copy it, or reuse everybody on the email (To, Cc and Bcc)."""
        if not str(link).startswith("mcpaddr:"):
            return
        ad = str(link)[8:]
        me = (self.S.get("mail_address") or self.me or "").lower()
        allv = [a for _n, a in _getaddr([mail_header(m, h) for h in ("To", "Cc", "Bcc")]) if a]
        allv = list(dict.fromkeys(a for a in allv if a.lower() != me))
        ccv = [a for _n, a in _getaddr([mail_header(m, "Cc"), mail_header(m, "Bcc")]) if a and a.lower() != me]
        tov = [a for _n, a in _getaddr([mail_header(m, "To")]) if a and a.lower() != me]
        mn = _QMenu(self)
        mn.addAction("New email to %s" % ad, lambda: MailCompose(self, ad, "", "", "").exec())
        mn.addAction("Copy %s" % ad, lambda: (QApplication.clipboard().setText(ad), self.say("Copied %s" % ad)))
        if len(allv) > 1:
            mn.addSeparator()
            mn.addAction("New email to all %d people on this email (To, Cc and Bcc)" % len(allv), lambda: MailCompose(self, ", ".join(tov), ", ".join(ccv), "", "").exec())
            mn.addAction("Copy all %d addresses" % len(allv), lambda: (QApplication.clipboard().setText(", ".join(allv)), self.say("Copied %d addresses" % len(allv))))
        mn.exec(QCursor.pos())

    def _reply(self, kind, attach=None, pics=None):
        if not getattr(self, "msgs", None):
            return
        m, html, plain, atts, inline = self.msgs[-1]
        subj = mail_header(m, "Subject")
        fr = mail_header(m, "Reply-To") or mail_header(m, "From")
        me = (self.S.get("mail_address") or self.me or "").lower()
        sent_by_me = _parseaddr(mail_header(m, "From"))[1].lower() == me
        to = mail_header(m, "To") if sent_by_me else fr
        cc = ""
        if kind == "replyall":
            others = [a for a in _getaddr([mail_header(m, "To"), mail_header(m, "Cc")]) if a[1] and a[1].lower() != me and a[1].lower() != _parseaddr(fr)[1].lower()]
            cc = ", ".join(_formataddr(a) for a in others)
        pre = "Fwd: " if kind == "forward" else "Re: "
        subj2 = subj if re.match(r"(?i)\s*(re|fwd?):", subj) else pre + subj
        when = mail_date_text(m.get("internalDate", 0))
        quote = html or "<pre style='font-family:Arial;white-space:pre-wrap'>%s</pre>" % _html.escape(plain or "")
        quote = mail_strip_active(quote)
        if kind == "forward":
            hd_ = [("From", mail_header(m, "From")), ("Date", mail_header(m, "Date")), ("Subject", subj), ("To", mail_header(m, "To"))]
            for k_ in ("Cc", "Bcc"):
                if mail_header(m, k_):
                    hd_.append((k_, mail_header(m, k_)))                         # who else was on it travels with the forward
            head_html = "---------- Forwarded message ----------<br>" + "<br>".join(
                "%s: %s" % (k_, (mail_addr_html(v_, "mailto:") or _html.escape(v_)) if k_ in ("From", "To", "Cc", "Bcc") else _html.escape(v_)) for k_, v_ in hd_)
            head_plain = "---------- Forwarded message ----------\n" + "\n".join("%s: %s" % x for x in hd_)
            to = ""
        else:
            head_html = "On %s, %s wrote:" % (_html.escape(when), _html.escape(mail_name(mail_header(m, "From"))))
            head_plain = "On %s, %s wrote:" % (when, mail_name(mail_header(m, "From")))
        quote, plain_q, inline = mail_trim_quote(quote, plain or "", inline, kind == "forward")
        q_ = dict(html=quote, plain=plain_q, inline=inline, head_html=head_html, head_plain=head_plain)
        d = MailCompose(self, to, cc, subj2, "", in_reply_to=mail_header(m, "Message-ID") or mail_header(m, "Message-Id"),
                        references=mail_header(m, "References"), thread_id="" if kind == "forward" else (self.thread_view or {}).get("id", ""), quote=q_)
        if attach:
            d.files += list(attach)
            try:
                d._att_show()
            except Exception:
                pass
        for im_ in pics or []:
            try:
                d.body.add_picture(im_, border=True)
            except Exception:
                pass
        d.exec()

    def compose(self):
        MailCompose(self).exec()

    # ---- send later: the finished email waits on this computer and the program sends it at its time
    def _sched_dir(self):
        d = os.path.join(os.path.dirname(self.get_M().SETTINGS_PATH), "mail_scheduled")
        os.makedirs(d, exist_ok=True)
        return d

    def _sched_save(self):
        try:
            self.get_M().save_settings()
        except Exception:
            pass

    def _sched_add(self, msg, when, thread_id=""):
        import uuid as _uu
        sid = _uu.uuid4().hex[:12]
        with open(os.path.join(self._sched_dir(), sid + ".eml"), "wb") as f:
            f.write(bytes(msg))
        me = str(self._act.get("address") or self.G.get("mail_address") or "").lower() if getattr(self, "_act", None) is not None else str(self.G.get("mail_address") or "").lower()
        self.G.setdefault("mail_scheduled", []).append({"id": sid, "when": float(when), "acct": me, "thread": thread_id or "", "to": str(msg["To"] or ""),
                                                         "subject": str(msg["Subject"] or ""), "state": "waiting", "err": "", "tries": 0, "next": 0})
        self._sched_save()

    def _sched_drop(self, it):
        self.G["mail_scheduled"] = [x for x in (self.G.get("mail_scheduled") or []) if x is not it and x.get("id") != it.get("id")]
        try:
            os.remove(os.path.join(self._sched_dir(), str(it.get("id")) + ".eml"))
        except OSError:
            pass
        self._sched_save()

    def _sched_tick(self):
        """Every few seconds: send what is due. Anything that came due more than an hour ago (the program was closed) waits for your say."""
        lst = self.G.get("mail_scheduled") or []
        if not lst:
            return
        now = _time.time()
        busy = self.__dict__.setdefault("_sched_busy", set())
        for it in list(lst):
            if it.get("state") != "waiting" or it.get("when", 0) > now or now < it.get("next", 0) or it.get("id") in busy:
                continue
            if now - it.get("when", 0) > 3600 and not it.get("tries"):
                it["state"] = "overdue"
                self._sched_save()
                self.say("A scheduled email to %s was due while the program was closed. Open Settings > Scheduled emails to send it or change the time." % str(it.get("to", ""))[:40], True)
                continue
            self._sched_fire(it)

    def _sched_fire(self, it):
        busy = self.__dict__.setdefault("_sched_busy", set())
        acc = self._by_addr(it.get("acct"))
        if acc is None:
            it.update(state="failed", err="the account is not in Mail any more")
            self._sched_save()
            return
        S = MailAcct(self.G, acc)
        if not self._acc_ready(acc):
            it["next"] = _time.time() + 120
            return
        busy.add(it["id"])
        path = os.path.join(self._sched_dir(), it["id"] + ".eml")

        def work():
            import email as _em
            import email.policy as _ep
            with open(path, "rb") as f:
                msg = _em.message_from_bytes(f.read(), policy=_ep.default)
            from register_ext import deliver
            deliver(S, msg, thread_id=it.get("thread") or "")
            return True

        def done(ok, err):
            busy.discard(it["id"])
            if err:
                it["tries"] = int(it.get("tries", 0)) + 1
                it["err"] = err
                it["next"] = _time.time() + 300
                if it["tries"] >= 3:
                    it["state"] = "failed"
                self._sched_save()
                self.say("The scheduled email to %s could not be sent yet (%s). %s" % (str(it.get("to", ""))[:40], err, "It will try again in 5 minutes." if it["tries"] < 3 else "Open Settings > Scheduled emails."), True)
                return
            self._sched_drop(it)
            self.say("Scheduled email to %s was sent." % str(it.get("to", ""))[:50])
            self.after_send()
        self.run(work, done, any_account=True)

    def _scheduled_dialog(self):
        MailScheduledDialog(self).exec()

    def after_send(self):
        self._topen.pop(self.cur, None)
        if self.label == "SENT" or self.label == "INBOX":
            self.load_list(reset=False, quiet=True)
            from PySide6.QtCore import QTimer as _QT                   # once more after Gmail has filed the reply (the Inbox label is checked again then)
            _QT.singleShot(11500, lambda: (self.label in ("SENT", "INBOX") and not self.query) and self.load_list(reset=False, quiet=True))


# ================================================================================================ Projects: a live board shared with a team
"""Projects: a live board shared with the people you invite (To do / In progress / Done), kept in your own Supabase database.
Everyone signs in with their own email; what one person adds or moves shows on the others' screens within a couple of seconds."""
import time as _btime
import urllib.error as _uerr
import urllib.parse as _uparse
import urllib.request as _ureq
from PySide6.QtCore import QDate
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDateEdit, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QStackedWidget, QStyle, QStyledItemDelegate, QTreeWidget, QTreeWidgetItem, QTreeWidgetItemIterator, QVBoxLayout, QWidget)

BROLE = Qt.ItemDataRole.UserRole
DEFAULT_URL = "https://dhofaemjobdlnztcztnd.supabase.co"
DEFAULT_KEY = "sb_publishable_nZN3jKsRsXOGoMVnrE1kbA_D-q0XYgU"          # the public key: what a person can see is decided by the database rules and their own sign-in
BOARD_ACCENT = "#9bc53d"
B_STATUSES = (("todo", "To do", "#8a9099"), ("doing", "In progress", "#e2a93f"), ("done", "Done", "#55b57a"))
B_PRIOS = (("low", "Low", "#6b9bd1"), ("normal", "Normal", "#8a9099"), ("high", "High", "#e2a93f"), ("urgent", "Urgent", "#ff3b4d"))
B_PRIO_COL = {k: c for k, _n, c in B_PRIOS}
B_ST_NAME = {k: n for k, n, _c in B_STATUSES}

class BoardError(Exception):
    pass


# ------------------------------------------------------------------------------------------------ the connection
def board_mails(r):
    """The mails linked to a project: [{tid, subject, from, acct}]."""
    try:
        v = _json.loads((r or {}).get("mails") or "[]")
        return [m for m in v if isinstance(m, dict) and m.get("tid")]
    except Exception:
        return []


# a template: [(group, [to-dos])]
B_TEMPLATES = {
    "House plans (sketch to construction)": [
        ("Site and brief", ["Site visit and measurements", "Get the title deed and zoning certificate", "Confirm the client's brief and budget"]),
        ("Design", ["Sketch plans", "Client approval of the sketch plans", "Working drawings"]),
        ("Council submission", ["Compile the submission pack", "Submit to the municipality", "Follow up on the approval"]),
        ("Construction information", ["Details and schedules", "Energy (XA) and light and ventilation calculations", "Issue the drawings to the contractor"])],
    "Building line departure": [
        ("Application", ["Measure the site and the building lines", "Write the motivation", "Neighbour consent forms", "Submit the application"]),
        ("Follow-up", ["Answer the municipality's comments", "Council decision"])],
    "Council submission": [
        ("Documents", ["Print the drawings", "SANS 10400-XA energy report", "SANS 10400-O light and ventilation", "Application form and fees"]),
        ("Submission", ["Submit", "Collect the receipt", "Track the circulation", "Answer the circulation comments"])],
    "Site development plan": [
        ("Survey and zoning", ["Contours and survey", "Zoning and development parameters", "Building lines and servitudes"]),
        ("Layout", ["Block layout", "Coverage and floor area ratio", "Parking and access"]),
        ("Services", ["Water and sewer", "Electrical", "Stormwater"]),
        ("Submission", ["Compile the council pack", "Submit", "Respond to comments"])],
}


class BoardAPI:
    """Talks to Supabase (sign-in and the two tables) with plain web requests. Safe to call from any thread."""

    def __init__(self, G, save=None):
        self.G, self._save = G, save or (lambda: None)
        self._lock = _th.Lock()

    @property
    def url(self):
        return str(self.G.get("board_url") or DEFAULT_URL).rstrip("/")

    @property
    def key(self):
        return str(self.G.get("board_key") or DEFAULT_KEY)

    def _http(self, method, path, body=None, params=None, bearer=None, extra=None, timeout=15):
        u = self.url + path + (("?" + _uparse.urlencode(params)) if params else "")
        hdr = {"apikey": self.key, "Accept": "application/json", "Accept-Encoding": "identity"}
        if bearer:
            hdr["Authorization"] = "Bearer " + bearer
        if body is not None:
            hdr["Content-Type"] = "application/json"
        hdr.update(extra or {})
        req = _ureq.Request(u, data=_json.dumps(body).encode() if body is not None else None, headers=hdr, method=method)
        try:
            with _ureq.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                code = r.status
        except _uerr.HTTPError as e:
            raw, code = e.read(), e.code
        except Exception as e:
            raise BoardError("No connection to the board (%s)" % (getattr(e, "reason", None) or e))
        try:
            data = _json.loads(raw.decode("utf-8")) if raw else None
        except ValueError:
            data = None
        if code >= 400:
            msg = ""
            if isinstance(data, dict):
                msg = data.get("msg") or data.get("message") or data.get("error_description") or data.get("error") or ""
            low = (str(msg) + " " + (str(data.get("error_code") or "") if isinstance(data, dict) else "")).lower()
            if "not confirmed" in low:
                msg = "Your email address is not confirmed yet. Open the email from Supabase (look in Spam too) and click its link, then press Sign in. If it never arrived, ask Mouton to confirm you."
            elif "rate limit" in low or code == 429:
                msg = "Too many emails were sent just now. Wait a few minutes and try again."
            elif "invalid login" in low or "invalid_credentials" in low:
                msg = "That email and password do not match."
            err = BoardError(str(msg) or ("The board answered with an error (%d)" % code))
            err.code = code
            raise err
        return data

    # ---- sign-in
    def session(self):
        return self.G.get("board_session") or {}

    def me(self):
        return str(self.session().get("email") or "").lower()

    def signed_in(self):
        return bool(self.session().get("refresh"))

    def _store(self, tok):
        em = str(((tok.get("user") or {}).get("email")) or self.session().get("email") or "").lower()
        self.G["board_session"] = {"access": tok.get("access_token"), "refresh": tok.get("refresh_token"),
                                   "exp": _btime.time() + int(tok.get("expires_in") or 3600), "email": em}
        self._save()

    def sign_in(self, email, password):
        tok = self._http("POST", "/auth/v1/token", {"email": email.strip().lower(), "password": password}, {"grant_type": "password"})
        self._store(tok)

    def sign_out(self):
        self.G.pop("board_session", None)
        self._save()

    def _bearer(self, force=False):
        with self._lock:
            s = self.session()
            if not s.get("refresh"):
                raise BoardError("Sign in to the board first.")
            if force or _btime.time() > float(s.get("exp") or 0) - 60:
                try:
                    tok = self._http("POST", "/auth/v1/token", {"refresh_token": s["refresh"]}, {"grant_type": "refresh_token"})
                except BoardError as e:
                    if getattr(e, "code", 0) in (400, 401, 403):
                        self.sign_out()
                        raise BoardError("Your sign-in ran out. Please sign in again.")
                    raise
                self._store(tok)
                s = self.session()
            return s["access"]

    def _rest(self, method, table, body=None, params=None, extra=None):
        for attempt in (0, 1):
            try:
                return self._http(method, "/rest/v1/" + table, body, params, self._bearer(force=bool(attempt)), extra)
            except BoardError as e:
                if attempt == 0 and getattr(e, "code", 0) == 401:
                    continue
                raise

    # ---- the board
    def fetch(self, since=None):
        prm = {"select": "*", "order": "updated_at.asc"}
        if since:
            prm["updated_at"] = "gte." + since
        return self._rest("GET", "board_projects", params=prm) or []

    def add(self, fields):
        r = self._rest("POST", "board_projects", dict(fields), extra={"Prefer": "return=representation"})
        return (r or [None])[0]

    def add_many(self, rows):
        """Many rows in one request; falls back to one by one if the server refuses a list."""
        rows = [dict(r) for r in rows]
        if not rows:
            return []
        try:
            r = self._rest("POST", "board_projects", rows, extra={"Prefer": "return=representation"})
            if isinstance(r, list) and len(r) == len(rows):
                return r
        except Exception:
            pass
        return [self.add(x) for x in rows]

    def change(self, pid, fields):
        r = self._rest("PATCH", "board_projects", dict(fields), {"id": "eq." + pid}, {"Prefer": "return=representation"})
        return (r or [None])[0]

    def members(self):
        return self._rest("GET", "board_members", params={"select": "*", "order": "added_at.asc"}) or []

    def add_member(self, email, name, role):
        self._rest("POST", "board_members", {"email": email.strip().lower(), "name": name.strip(), "role": role})

    def remove_member(self, email):
        self._rest("DELETE", "board_members", params={"email": "eq." + email})


class SuiteBoardAPI(BoardAPI):
    """The board in the suite's own account service: whoever is signed in to the suite and is on the admin's list is in. No second sign-in."""

    def __init__(self, G, get_M, save=None):
        super().__init__(G, save)
        self.get_M = get_M

    @property
    def url(self):
        return (self.get_M().sb_conf() or ("", ""))[0]

    @property
    def key(self):
        return (self.get_M().sb_conf() or ("", ""))[1]

    def me(self):
        return str(self.get_M().SB_LIVE.get("email") or "").lower()

    def signed_in(self):
        M = self.get_M()
        return bool(M.sb_conf() and (M.SB_LIVE.get("refresh") or self.G.get("sb_refresh")))

    def sign_out(self):
        pass                                                                   # the suite's own sign-in is never dropped from here

    def _bearer(self, force=False):
        try:
            return self.get_M().sb_access(force)
        except Exception as e:
            err = BoardError(str(e))
            err.code = getattr(e, "status", 0)
            raise err

    def _rpc(self, name, body=None):
        return self._rest("POST", "rpc/" + name, body or {})

    def state(self):
        return self._rpc("board_state") or {"state": "none"}

    def people(self):
        return self._rpc("board_people") or []

    def add_member(self, email, name, role):
        return self._rpc("board_add", {"p_email": email, "p_name": name, "p_role": role})

    def allow(self, email):
        return self._rpc("board_allow", {"p_email": email})

    def remove_member(self, email):
        r = self._rest("DELETE", "board_members", params={"email": "eq." + email}, extra={"Prefer": "return=representation"})
        if not r:
            raise BoardError("That person could not be removed.")

    def bring_from_old(self):
        """Admin only: live projects still on the old board (its own sign-in, before 1.86.597) and their cover pictures come across. Nothing on the old board changes."""
        if not (self.G.get("board_session") or {}).get("refresh"):
            return 0
        old = BoardAPI(self.G, self._save)
        src = [r for r in old._rest("GET", "board_projects", params={"select": "*", "deleted": "is.false"}) or []]
        have = {r["id"]: r for r in self._rest("GET", "board_projects", params={"select": "id,cover,deleted"}) or []}
        n = 0
        todo = [r for r in src if r["id"] not in have]
        while todo:                                                           # a project before its to-dos
            ready = [r for r in todo if not r.get("parent_id") or r["parent_id"] in have]
            if not ready:
                break
            for r in ready:
                self.add({k: v for k, v in r.items() if v is not None and k not in ("updated_at", "updated_by")})
                have[r["id"]] = r
                n += 1
            todo = [r for r in todo if r["id"] not in have]
        copied = self.G.setdefault("board_covers_copied", [])
        for r in src:
            h = have.get(r["id"]) or {}
            if r.get("cover") and not h.get("cover") and not h.get("deleted") and r["id"] not in copied:
                self.change(r["id"], {"cover": r["cover"]})
                copied.append(r["id"])
                n += 1
        self._save()
        return n


# ------------------------------------------------------------------------------------------------ the cards
def board_kids(rows, pid):
    """live (not deleted) children of a project or to-do, in the order they were added"""
    ks = [r for r in rows.values() if r.get("parent_id") == pid and not r.get("deleted")]
    ks.sort(key=lambda r: (float(r.get("pos") or 0), str(r.get("created_at") or "")))
    return ks


def board_progress(rows, pid):
    """(done, total) over everything below this project, at every depth"""
    d = t = 0
    for k in board_kids(rows, pid):
        d2, t2 = board_progress(rows, k["id"])
        if t2 == 0 and k.get("is_group"):
            continue
        if t2 == 0:
            t += 1
            d += 1 if k.get("status") == "done" else 0
        else:
            t += t2
            d += d2
    return d, t


TODO_H = 27


def board_flat(rows, pid, opened, depth=0):
    """the to-dos shown under an opened card or to-do, indented by depth"""
    out = []
    if pid not in opened:
        return out
    for k in board_kids(rows, pid):
        out.append((k, depth))
        out += board_flat(rows, k["id"], opened, depth + 1)
    return out


def board_lines(rows, pid, opened):
    """every line shown inside an opened card: groups (with their own to-dos and an add line), loose to-dos, then the add lines"""
    out = []

    def walk(par, depth):
        for k in board_kids(rows, par):
            if k.get("is_group"):
                out.append({"t": "group", "r": k, "d": depth})
                if k["id"] in opened:
                    walk(k["id"], depth + 1)
                    out.append({"t": "add", "p": k["id"], "d": depth + 1})
            else:
                out.append({"t": "todo", "r": k, "d": depth})
                if board_kids(rows, k["id"]) and k["id"] in opened:
                    walk(k["id"], depth + 1)
    walk(pid, 0)
    out.append({"t": "add", "p": pid, "d": 0})
    out.append({"t": "addgroup", "p": pid, "d": 0})
    return out


class _BoardCardDelegate(QStyledItemDelegate):
    H = 92
    HC = 168

    def __init__(self, page):
        super().__init__(page)
        self.page = page

    def cover_pm(self, r):
        c = r.get("cover")
        if not c:
            return None
        cache = self.__dict__.setdefault("_cv", {})
        key = (r.get("id"), len(c))
        if key not in cache:
            import base64 as _b64
            pm = QPixmap()
            try:
                pm.loadFromData(_b64.b64decode(c.split(",", 1)[-1]))
            except Exception:
                pass
            cache[key] = None if pm.isNull() else pm
        return cache[key]

    def height_for(self, r):
        if r.get("id") in self.page.open_ids:
            return self.head_h(r) + 6 + TODO_H * len(board_lines(self.page.rows, r["id"], self.page.open_ids))
        return self.head_h(r)

    def sizeHint(self, opt, idx):
        return QSize(opt.rect.width(), self.height_for(idx.data(BROLE) or {}))

    def head_h(self, r):
        """a project with a cover picture gets a thicker card so the picture can be seen"""
        return self.HC if (r or {}).get("cover") else self.H

    def geometry(self, rect, r=None):
        """card rectangle, where its to-do rows start"""
        card = QRectF(rect).adjusted(2, 3, -2, -3)
        return card, card.top() + self.head_h(r) - 6 + 4

    def paint(self, p, opt, idx):
        r = idx.data(BROLE) or {}
        bg, fg, mute, line = self.page.colors()
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        card = QRectF(opt.rect).adjusted(2, 3, -2, -3)
        sel = bool(opt.state & QStyle.StateFlag.State_Selected)
        p.setPen(QPen(QColor(BOARD_ACCENT) if sel else QColor(line), 1.4))
        p.setBrush(QColor(self.page.card_bg()))
        p.drawRoundedRect(card, 9, 9)
        cv = self.cover_pm(r)
        if cv is not None:
            hh_ = self.head_h(r) - 6
            clip = QPainterPath()
            clip.addRoundedRect(card, 9, 9)
            p.save()
            p.setClipPath(clip)
            p.setClipRect(QRectF(card.left(), card.top(), card.width(), hh_), Qt.ClipOperation.IntersectClip)
            sc = cv.scaled(int(card.width()), int(hh_), Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
            p.drawPixmap(QPointF(card.left() + (card.width() - sc.width()) / 2.0, card.top() + (hh_ - sc.height()) / 2.0), sc)
            bgc = QColor(self.page.card_bg())
            lg_ = QLinearGradient(card.left(), 0, card.right(), 0)
            lg_.setColorAt(0, QColor(bgc.red(), bgc.green(), bgc.blue(), 205))
            lg_.setColorAt(0.5, QColor(bgc.red(), bgc.green(), bgc.blue(), 95))
            lg_.setColorAt(1, QColor(bgc.red(), bgc.green(), bgc.blue(), 15))
            p.fillRect(QRectF(card.left(), card.top(), card.width(), hh_), lg_)
            lg2 = QLinearGradient(0, card.top() + hh_ - 26, 0, card.top() + hh_)
            lg2.setColorAt(0, QColor(bgc.red(), bgc.green(), bgc.blue(), 0))
            lg2.setColorAt(1, QColor(bgc.red(), bgc.green(), bgc.blue(), 255))
            p.fillRect(QRectF(card.left(), card.top() + hh_ - 26, card.width(), 26), lg2)
            p.restore()
            p.setPen(QPen(QColor(BOARD_ACCENT) if sel else QColor(line), 1.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(card, 9, 9)
        pc = QColor(B_PRIO_COL.get(r.get("priority"), "#8a9099"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(pc)
        p.drawRoundedRect(QRectF(card.left() + 1, card.top() + 9, 4, card.height() - 18), 2, 2)
        x0 = card.left() + 16
        w = card.width() - 28
        f = QFont(p.font())
        f.setBold(True)
        f.setPixelSize(14)
        p.setFont(f)
        p.setPen(QColor(fg))
        t = QFontMetrics(f).elidedText(str(r.get("title") or ""), Qt.TextElideMode.ElideRight, int(w))
        p.drawText(QPointF(x0, card.top() + 24), t)
        f.setBold(False)
        f.setPixelSize(12)
        p.setFont(f)
        p.setPen(QColor(mute))
        bits = [b for b in (r.get("client"), r.get("location"), ("Zone " + str(r.get("zone"))) if r.get("zone") else "", ("→ " + self.page.who(r.get("owner"))) if r.get("owner") else "", ("\u2709 %d" % len(board_mails(r))) if r.get("mails") and board_mails(r) else "",
                                ("\u23F1 " + __import__("board_hours").fmt(self.page.hours.total(r.get("id")))) if getattr(self.page, "hours", None) is not None and self.page.hours.total(r.get("id")) else "") if b]
        p.drawText(QPointF(x0, card.top() + 43), QFontMetrics(f).elidedText("  ·  ".join(bits), Qt.TextElideMode.ElideRight, int(w)))
        due = str(r.get("due") or "")
        late = bool(due) and due < _btime.strftime("%Y-%m-%d") and r.get("status") != "done"
        if due:
            p.setPen(QColor("#ff5a6a") if late else QColor(mute))
            p.drawText(QPointF(x0, card.top() + 60), ("Overdue · " if late else "Due ") + due)
        dn, tt = board_progress(self.page.rows, r.get("id"))
        if tt:
            by = card.top() + self.head_h(r) - 6 - 12
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(line))
            p.drawRoundedRect(QRectF(x0, by, w - 50, 4), 2, 2)
            p.setBrush(QColor("#55b57a" if dn == tt else BOARD_ACCENT))
            p.drawRoundedRect(QRectF(x0, by, (w - 50) * dn / float(tt), 4), 2, 2)
            p.setPen(QColor(mute))
            p.drawText(QRectF(x0 + w - 44, by - 7, 44, 16), Qt.AlignmentFlag.AlignRight, "%d/%d" % (dn, tt))
        if r.get("priority") in ("high", "urgent"):
            f.setBold(True)
            p.setFont(f)
            p.setPen(pc)
            txt = dict((k, n) for k, n, _c in B_PRIOS)[r["priority"]]
            p.drawText(QRectF(card.right() - 90, card.top() + 44, 80, 16), Qt.AlignmentFlag.AlignRight, txt)
        opened = r.get("id") in self.page.open_ids
        dh = self.page.drop_hint
        if dh and dh[0] == r.get("id") and dh[1] == -1:
            p.setPen(QPen(QColor(BOARD_ACCENT), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(card, 9, 9)
        self._chev(p, card.right() - 20, card.top() + 20, opened, mute)
        if opened:
            y0 = self.geometry(opt.rect, r)[1]
            p.setPen(QPen(QColor(line), 1))
            p.drawLine(QPointF(card.left() + 10, y0 - 3), QPointF(card.right() - 10, y0 - 3))
            fl = board_lines(self.page.rows, r["id"], self.page.open_ids)
            f2 = QFont(p.font())
            f2.setPixelSize(13)
            f2.setBold(False)
            for i, ln in enumerate(fl):
                yy = y0 + i * TODO_H
                x = card.left() + 12 + ln["d"] * 18
                dh = self.page.drop_hint
                if dh and dh[0] == r.get("id") and dh[1] == i:
                    p.setPen(QPen(QColor(BOARD_ACCENT), 1.6))
                    p.setBrush(QColor(155, 197, 61, 40))
                    p.drawRoundedRect(QRectF(x - 4, yy + 1, card.right() - x - 6, TODO_H - 2), 6, 6)
                if ln["t"] in ("add", "addgroup"):
                    p.setFont(f2)
                    p.setPen(QColor(BOARD_ACCENT))
                    p.drawText(QRectF(x + 2, yy, 220, TODO_H), Qt.AlignmentFlag.AlignVCenter, "+  Add a to-do" if ln["t"] == "add" else "+  Add a group")
                    continue
                k, dep = ln["r"], ln["d"]
                done = k.get("status") == "done"
                if ln["t"] == "group":
                    dn_, tt_ = board_progress(self.page.rows, k["id"])
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(255, 255, 255, 14) if not self.page.is_light() else QColor(0, 0, 0, 14))
                    p.drawRoundedRect(QRectF(x - 4, yy + 2, card.right() - x - 6, TODO_H - 4), 6, 6)
                    self._chev(p, x + 6, yy + TODO_H / 2.0, k["id"] in self.page.open_ids, mute, 4)
                    gf = QFont(f2)
                    gf.setBold(True)
                    p.setFont(gf)
                    p.setPen(QColor(fg))
                    cnt = "%d/%d" % (dn_, tt_) if tt_ else "empty"
                    cw = QFontMetrics(f2).horizontalAdvance(cnt) + 8
                    p.drawText(QRectF(x + 18, yy, card.right() - x - 36 - cw, TODO_H), Qt.AlignmentFlag.AlignVCenter,
                               QFontMetrics(gf).elidedText(str(k.get("title") or ""), Qt.TextElideMode.ElideRight, int(max(10, card.right() - x - 40 - cw))))
                    p.setFont(f2)
                    p.setPen(QColor(mute))
                    p.drawText(QRectF(card.right() - 14 - cw, yy, cw, TODO_H), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, cnt)
                    continue
                if k["id"] in self.page.sel_ids:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(155, 197, 61, 46))
                    p.drawRoundedRect(QRectF(x - 4, yy + 1, card.right() - x - 6, TODO_H - 2), 6, 6)
                haskids = bool(board_kids(self.page.rows, k["id"]))
                if haskids:
                    self._chev(p, x + 5, yy + TODO_H / 2.0, k["id"] in self.page.open_ids, mute, 4)
                bx = QRectF(x + 14, yy + TODO_H / 2.0 - 7, 14, 14)
                p.setPen(QPen(QColor("#55b57a" if done else mute), 1.5))
                p.setBrush(QColor("#55b57a") if done else Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(bx, 3, 3)
                if done:
                    p.setPen(QPen(QColor("#12161a"), 1.8))
                    p.drawLine(QPointF(bx.left() + 3, bx.center().y()), QPointF(bx.center().x() - 1, bx.bottom() - 4))
                    p.drawLine(QPointF(bx.center().x() - 1, bx.bottom() - 4), QPointF(bx.right() - 3, bx.top() + 4))
                pcol = QColor(B_PRIO_COL.get(k.get("priority"), "#8a9099"))
                tx = bx.right() + 8
                right = card.right() - 12
                tag = ""
                if k.get("priority") in ("urgent", "high", "low"):
                    tag = dict((a_, b_) for a_, b_, _c in B_PRIOS)[k["priority"]]
                if tag:
                    p.setPen(Qt.PenStyle.NoPen)
                    ff = QFont(f2)
                    ff.setBold(True)
                    ff.setPixelSize(11)
                    p.setFont(ff)
                    tw = QFontMetrics(ff).horizontalAdvance(tag) + 14
                    p.setBrush(QColor(pcol.red(), pcol.green(), pcol.blue(), 46))
                    p.drawRoundedRect(QRectF(right - tw, yy + 5, tw, TODO_H - 10), 8, 8)
                    p.setPen(pcol)
                    p.drawText(QRectF(right - tw, yy + 5, tw, TODO_H - 10), Qt.AlignmentFlag.AlignCenter, tag)
                    right -= tw + 6
                dd = str(k.get("due") or "")
                if dd:
                    late = dd < _btime.strftime("%Y-%m-%d") and not done
                    p.setFont(f2)
                    p.setPen(QColor("#ff5a6a") if late else QColor(mute))
                    dw = QFontMetrics(f2).horizontalAdvance(dd) + 6
                    p.drawText(QRectF(right - dw, yy, dw, TODO_H), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, dd)
                    right -= dw + 6
                ft = QFont(f2)
                ft.setStrikeOut(done)
                p.setFont(ft)
                p.setPen(QColor(mute) if done else QColor(fg))
                p.drawText(QRectF(tx, yy, max(10, right - tx), TODO_H), Qt.AlignmentFlag.AlignVCenter,
                           QFontMetrics(ft).elidedText(str(k.get("title") or ""), Qt.TextElideMode.ElideRight, int(max(10, right - tx))))
        p.restore()

    @staticmethod
    def _chev(p, cx, cy, opened, col, sz=5):
        p.save()
        p.setPen(QPen(QColor(col), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        if opened:
            p.drawPolyline([QPointF(cx - sz, cy - sz / 2.0), QPointF(cx, cy + sz / 2.0), QPointF(cx + sz, cy - sz / 2.0)])
        else:
            p.drawPolyline([QPointF(cx - sz / 2.0, cy - sz), QPointF(cx + sz / 2.0, cy), QPointF(cx - sz / 2.0, cy + sz)])
        p.restore()


class _BoardCol(QListWidget):
    dropped = _Signal(str, str)                      # project id, new status

    def __init__(self, status):
        super().__init__()
        self.status = status
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setSpacing(0)

    def _hit(self, pos):
        """what the mouse is on: ('chev', card id) / ('check', id) / ('open', id) / ('row', id) / ('add', card id) / None"""
        idx = self.indexAt(pos)
        if not idx.isValid() or getattr(self, "page", None) is None:
            return None
        r = idx.data(BROLE) or {}
        pg = self.page
        rect = self.visualRect(idx)
        card, y0 = pg.delegate.geometry(rect, r)
        if pos.x() > card.right() - 40 and pos.y() < card.top() + 36:
            return ("chev", r.get("id"))
        if r.get("id") not in pg.open_ids or pos.y() < y0:
            return None
        fl = board_lines(pg.rows, r["id"], pg.open_ids)
        i = int((pos.y() - y0) // TODO_H)
        if 0 <= i < len(fl):
            ln = fl[i]
            if ln["t"] == "add":
                return ("add", ln["p"])
            if ln["t"] == "addgroup":
                return ("addgroup", ln["p"])
            k = ln["r"]
            x = card.left() + 12 + ln["d"] * 18
            if ln["t"] == "group":
                return ("open", k["id"]) if pos.x() < card.right() - 60 and pos.x() < x + 160 else ("grow", k["id"])
            if pos.x() < x + 13 and board_kids(pg.rows, k["id"]):
                return ("open", k["id"])
            if pos.x() < x + 32:
                return ("check", k["id"])
            return ("row", k["id"])
        return None

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            h = self._hit(e.position().toPoint())
            if h:
                pg = self.page
                if h[0] in ("chev", "open"):
                    pg.toggle_open(h[1])
                elif h[0] == "check":
                    pg.todo_toggle(h[1])
                elif h[0] == "add":
                    pg.todo_prompt_add(h[1])
                elif h[0] == "addgroup":
                    pg.group_prompt_add(h[1])
                elif h[0] == "grow":
                    pg.toggle_open(h[1])
                elif h[0] == "row":
                    if e.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier):
                        pg.sel_ids.symmetric_difference_update({h[1]})
                    elif h[1] not in pg.sel_ids:
                        pg.sel_ids = {h[1]}
                    self._dr = e.position().toPoint() if pg.sel_ids else None        # pick it up: drag it onto a group
                    self._dragging = False
                    self.viewport().update()
                e.accept()
                return
            if self.page.sel_ids:
                self.page.sel_ids = set()
                self.viewport().update()
            ix = self.indexAt(e.position().toPoint())
            self._pc = ((ix.data(BROLE) or {}).get("id"), e.position().toPoint()) if ix.isValid() else None
        super().mousePressEvent(e)

    def _drop_at(self, pos):
        """(new parent id, (card id, line index)) for what is under the mouse, or None"""
        idx = self.indexAt(pos)
        if not idx.isValid():
            return None
        r = idx.data(BROLE) or {}
        pg = self.page
        card, y0 = pg.delegate.geometry(self.visualRect(idx), r)
        if pos.y() < y0:
            return (r["id"], (r["id"], -1))
        fl = board_lines(pg.rows, r["id"], pg.open_ids)
        i = int((pos.y() - y0) // TODO_H)
        if not (0 <= i < len(fl)):
            return (r["id"], (r["id"], -1))
        ln = fl[i]
        if ln["t"] == "group":
            return (ln["r"]["id"], (r["id"], i))
        if ln["t"] == "add":
            return (ln["p"], (r["id"], i))
        if ln["t"] == "addgroup":
            return (r["id"], (r["id"], i))
        return (ln["r"].get("parent_id") or r["id"], (r["id"], i))

    def _make_ghost(self):
        """a see-through copy of the picked-up to-do (or "3 to-dos") that follows the mouse"""
        pg = self.page
        ids = list(pg.sel_ids)
        if not ids:
            return
        bg, fg, mute, line = pg.colors()
        r = pg.rows.get(ids[0]) or {}
        title = str(r.get("title") or "")
        if len(ids) > 1:
            title = "%s  +%d more" % (title, len(ids) - 1)
        w, h = min(380, max(160, self.viewport().width() - 40)), TODO_H + 8
        pm = QPixmap(w * 2, h * 2)
        pm.setDevicePixelRatio(2)
        pm.fill(Qt.GlobalColor.transparent)
        q = QPainter(pm)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.setPen(QPen(QColor(BOARD_ACCENT), 1.6))
        q.setBrush(QColor(pg.card_bg()))
        q.drawRoundedRect(QRectF(2, 2, w - 4, h - 4), 8, 8)
        q.setPen(QPen(QColor(BOARD_ACCENT), 1.6))
        q.setBrush(Qt.BrushStyle.NoBrush)
        q.drawRoundedRect(QRectF(12, h / 2.0 - 7, 14, 14), 3, 3)
        f = QFont(q.font())
        f.setPixelSize(13)
        f.setBold(True)
        q.setFont(f)
        q.setPen(QColor(fg))
        q.drawText(QRectF(34, 0, w - 46, h), Qt.AlignmentFlag.AlignVCenter, QFontMetrics(f).elidedText(title, Qt.TextElideMode.ElideRight, w - 50))
        q.end()
        g = QLabel(self.viewport())
        g.setPixmap(pm)
        g.setFixedSize(w, h)
        g.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        eff = QGraphicsOpacityEffect(g)
        eff.setOpacity(0.78)
        g.setGraphicsEffect(eff)
        g.show()
        self._ghost = g

    def _drop_ghost(self):
        g = getattr(self, "_ghost", None)
        if g is not None:
            g.hide()
            g.deleteLater()
        self._ghost = None

    def mouseMoveEvent(self, e):
        dr = getattr(self, "_dr", None)
        if dr is not None and (e.buttons() & Qt.MouseButton.LeftButton):
            p = e.position().toPoint()
            if not getattr(self, "_dragging", False) and (p - dr).manhattanLength() >= 8:
                self._dragging = True
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                self._make_ghost()
            if getattr(self, "_dragging", False):
                g_ = getattr(self, "_ghost", None)
                if g_ is not None:
                    g_.move(p.x() - 24, p.y() - g_.height() // 2)
                    g_.raise_()
                t = self._drop_at(p)
                self.page.drop_hint = t[1] if t else None
                self.viewport().update()
                e.accept()
                return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if getattr(self, "_dragging", False):
            self._dragging, self._dr, self._pc = False, None, None
            self._drop_ghost()
            self.unsetCursor()
            self.page.drop_hint = None
            t = self._drop_at(e.position().toPoint())
            pg = self.page
            ids = list(pg.sel_ids)
            if t and ids:
                bad = set(ids)
                for i in ids:
                    bad |= pg._below(i)
                if t[0] not in bad:
                    pg.move_to(ids, t[0])
            self.viewport().update()
            e.accept()
            return
        self._dr = None
        pc, self._pc = getattr(self, "_pc", None), None
        super().mouseReleaseEvent(e)
        if pc and pc[0] and e.button() == Qt.MouseButton.LeftButton:
            p = e.position().toPoint()
            ix = self.indexAt(p)
            if ix.isValid() and (ix.data(BROLE) or {}).get("id") == pc[0] and (p - pc[1]).manhattanLength() < 8:
                self.page.toggle_open(pc[0])              # one click on a project opens or closes its to-dos

    def mouseDoubleClickEvent(self, e):
        h = self._hit(e.position().toPoint())
        if h:
            if h[0] == "row":
                self.page.todo_rename(h[1])
            e.accept()
            return
        ix = self.indexAt(e.position().toPoint())
        if ix.isValid():
            self.page.toggle_open((ix.data(BROLE) or {}).get("id"))      # undo the single-click toggle: a double-click opens the details
        super().mouseDoubleClickEvent(e)

    def contextMenuEvent(self, e):
        h = self._hit(e.pos())
        if h and h[0] in ("row", "check", "open", "grow"):
            pg = self.page
            if h[0] == "row" and h[1] not in pg.sel_ids:
                pg.sel_ids = {h[1]}
                self.viewport().update()
            if h[0] == "row" and len(pg.sel_ids) > 1:
                pg.todo_multi_menu(list(pg.sel_ids), e.globalPos(), self)
            else:
                pg.todo_menu(h[1], e.globalPos(), self)
            e.accept()
            return
        ix = self.indexAt(e.pos())
        if ix.isValid() and not h:
            self.page.todo_menu((ix.data(BROLE) or {}).get("id"), e.globalPos(), self, project=True)
            e.accept()
            return
        super().contextMenuEvent(e)

    def dropEvent(self, e):
        src = e.source()
        it = src.currentItem() if isinstance(src, QListWidget) else None
        if it is not None:
            r = it.data(BROLE) or {}
            if r.get("id") and r.get("status") != self.status:
                self.dropped.emit(r["id"], self.status)
        e.setDropAction(Qt.DropAction.IgnoreAction)        # the board redraws itself from the data; nothing is moved by the list
        e.ignore()


# ------------------------------------------------------------------------------------------------ the dialogs
class ProjectDialog(QDialog):
    def __init__(self, page, row=None, status="todo"):
        super().__init__(page)
        self.page, self.row = page, row or {}
        self.deleted = False
        self.setWindowTitle("Project" if row else "New project")
        self.resize(1060, 640)
        outer = QHBoxLayout(self)
        left = QWidget()
        v = QVBoxLayout(left)
        v.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(left, 5)
        self.title = QLineEdit(self.row.get("title", ""))
        self.title.setPlaceholderText("What needs to be done")
        self.status = QComboBox()
        for k, n, _c in B_STATUSES:
            self.status.addItem(n, k)
        self.status.setCurrentIndex([k for k, _n, _c in B_STATUSES].index(self.row.get("status") or status))
        self.prio = QComboBox()
        for k, n, _c in B_PRIOS:
            self.prio.addItem(n, k)
        self.prio.setCurrentIndex([k for k, _n, _c in B_PRIOS].index(self.row.get("priority") or "normal"))
        self.owner = QComboBox()
        self.owner.addItem("Nobody yet", "")
        for em, nm in page.people():
            self.owner.addItem("%s  (%s)" % (nm, em) if nm else em, em)
        i = self.owner.findData(str(self.row.get("owner") or "").lower())
        self.owner.setCurrentIndex(max(0, i))
        self.client = QLineEdit(self.row.get("client", "") or "")
        self.client.setPlaceholderText("Client or house (optional)")
        self.location = QLineEdit(self.row.get("location", "") or "")
        self.location.setPlaceholderText("Where is it? Town, street or erf (optional)")
        self.zone = QLineEdit(self.row.get("zone", "") or "")
        self.zone.setPlaceholderText("Zone, e.g. Residential 1, Heritage, Zone 3 (optional)")
        self.has_due = QCheckBox("Due date")
        self.due = QDateEdit()
        self.due.setCalendarPopup(True)
        self.due.setDisplayFormat("yyyy-MM-dd")
        d = QDate.fromString(str(self.row.get("due") or ""), "yyyy-MM-dd")
        self.has_due.setChecked(d.isValid())
        self.due.setDate(d if d.isValid() else QDate.currentDate())
        self.due.setEnabled(d.isValid())
        self.has_due.toggled.connect(self.due.setEnabled)
        self.link = QLineEdit(self.row.get("link", "") or "")
        self.link.setPlaceholderText("Link to a folder, file or email (optional)")
        self.notes = QPlainTextEdit(self.row.get("notes", "") or "")
        self.notes.setPlaceholderText("Notes")
        for lab, w in (("Title", self.title), ("Status", self.status), ("Priority", self.prio), ("Who does it", self.owner), ("Client / house", self.client), ("Location", self.location), ("Zone", self.zone)):
            v.addWidget(QLabel(lab))
            v.addWidget(w)
        hb = QHBoxLayout()
        hb.addWidget(self.has_due)
        hb.addWidget(self.due, 1)
        v.addLayout(hb)
        v.addWidget(QLabel("Link"))
        v.addWidget(self.link)
        self._cover = self.row.get("cover")
        self._cover_changed = False
        cb = QHBoxLayout()
        self.cover_lab = QLabel("")
        pb_ = QPushButton("Cover picture...")
        pb_.setToolTip("A picture of the house or site, shown behind the project's card")
        pb_.clicked.connect(self._pick_cover)
        pp_ = QPushButton("Paste picture")
        pp_.clicked.connect(self._paste_cover)
        pr_ = QPushButton("Remove")
        pr_.clicked.connect(lambda: self._set_cover(None))
        cb.addWidget(pb_)
        cb.addWidget(pp_)
        cb.addWidget(pr_)
        cb.addWidget(self.cover_lab, 1)
        v.addLayout(cb)
        self._cover_note()
        self._mails = board_mails(self.row)
        self._mails_changed = (not self.row.get("id")) and bool(self._mails)
        v.addWidget(QLabel("Linked mails  (double-click to open, right-click to remove)"))
        self.mail_list = QListWidget()
        self.mail_list.setMaximumHeight(78)
        self.mail_list.itemDoubleClicked.connect(self._open_mail)
        self.mail_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.mail_list.customContextMenuRequested.connect(self._mail_menu)
        self._fill_mails()
        v.addWidget(self.mail_list)
        v.addWidget(QLabel("Notes"))
        v.addWidget(self.notes, 1)
        if self.row.get("id"):
            who = self.page.who(self.row.get("updated_by"))
            v.addWidget(QLabel("<span style='color:#8a9099'>Last changed by %s</span>" % (who or "someone")))
        bar = QHBoxLayout()
        ok = QPushButton("Save")
        ok.setStyleSheet("QPushButton{background:%s;color:#12161a;font-weight:800;padding:8px 26px;border-radius:6px;}" % BOARD_ACCENT)
        ok.clicked.connect(self._ok)
        cx = QPushButton("Cancel")
        cx.clicked.connect(self.reject)
        bar.addWidget(ok)
        bar.addWidget(cx)
        bar.addStretch(1)
        if self.row.get("id"):
            dl = QPushButton("Delete")
            dl.clicked.connect(self._del)
            bar.addWidget(dl)
        v.addLayout(bar)
        right_ = QWidget()
        rv_ = QVBoxLayout(right_)
        rv_.setContentsMargins(0, 0, 0, 0)
        rv_.addWidget(self._subs_panel(), 3)
        self.hours_panel = None
        if self.row.get("id") and not self.row.get("parent_id") and getattr(page, "hours", None) is not None:
            import board_hours as _bh
            self.hours_panel = _bh.HoursPanel(page, self.row)       # time spent on this project
            rv_.addWidget(self.hours_panel, 2)
            self.finished.connect(lambda *_a: self.hours_panel.detach())
        outer.addWidget(right_, 6)
        self.finished.connect(self._unhook)

    def _cover_note(self):
        self.cover_lab.setText("<span style='color:#8a9099'>%s</span>" % ("cover picture set" if self._cover else "no cover picture"))

    def _set_cover(self, data):
        self._cover, self._cover_changed = data, True
        self._cover_note()

    def _from_image(self, img):
        if img is None or img.isNull():
            return
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice
        import base64 as _b64
        sc = img.scaled(900, 300, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
        sc = sc.copy(max(0, (sc.width() - 900) // 2), max(0, (sc.height() - 300) // 2), min(900, sc.width()), min(300, sc.height()))
        ba = QByteArray()
        bf = QBuffer(ba)
        bf.open(QIODevice.OpenModeFlag.WriteOnly)
        sc.save(bf, "JPEG", 72)
        self._set_cover("data:image/jpeg;base64," + _b64.b64encode(bytes(ba)).decode("ascii"))

    def _pick_cover(self):
        from PySide6.QtWidgets import QFileDialog
        f, _ = QFileDialog.getOpenFileName(self, "Cover picture", "", "Pictures (*.png *.jpg *.jpeg *.webp *.bmp)")
        if f:
            self._from_image(QImage(f))

    def _paste_cover(self):
        self._from_image(QApplication.clipboard().image())

    # ---- to-dos inside the project, to any depth
    def _subs_panel(self):
        pn = QWidget()
        v = QVBoxLayout(pn)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(QLabel("<span style='font-size:16px;font-weight:800'>To-dos in this project</span>"))
        self.pid = self.row.get("id")
        if not self.pid:
            lb = QLabel("Save the project first, then open it again to add to-dos and sub-to-dos under it.")
            lb.setWordWrap(True)
            lb.setStyleSheet("color:#8a9099;")
            v.addWidget(lb)
            v.addStretch(1)
            return pn
        self.tree = QTreeWidget()
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["To-do", "Status", "Who", "Due"])
        self.tree.setColumnWidth(0, 330)
        self.tree.setColumnWidth(1, 90)
        self.tree.setColumnWidth(2, 90)
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tmenu)
        self.tree.itemChanged.connect(self._tchanged)
        self.tree.itemSelectionChanged.connect(self._tsel)
        v.addWidget(self.tree, 1)
        self.under = QLabel("")
        self.under.setStyleSheet("color:#8a9099;")
        v.addWidget(self.under)
        hb = QHBoxLayout()
        self.addbox = QLineEdit()
        self.addbox.setPlaceholderText("Add a to-do and press Enter  (select a to-do first to add under it)")
        self.addbox.returnPressed.connect(self._tadd)
        ab = QPushButton("Add")
        ab.clicked.connect(self._tadd)
        nb = QPushButton("Top level")
        nb.setToolTip("Clear the selection so the next to-do goes at the top level")
        nb.clicked.connect(lambda: self.tree.clearSelection())
        gb = QPushButton("New group")
        gb.setToolTip("A named group of to-dos, for example Ground floor electrical")
        gb.clicked.connect(self._gadd)
        hb.addWidget(self.addbox, 1)
        hb.addWidget(ab)
        hb.addWidget(gb)
        hb.addWidget(nb)
        v.addLayout(hb)
        v.addWidget(QLabel("<span style='color:#8a9099'>Tick the box when it is done. Double-click to rename. Right-click for status, who, due date, sub-to-do or delete.</span>"))
        self._building = False
        self.page.tree_hook = self._trefresh
        self._trefresh()
        return pn

    def _unhook(self, *_a):
        if getattr(self.page, "tree_hook", None) == getattr(self, "_trefresh", None):
            self.page.tree_hook = None

    def _trefresh(self):
        if not getattr(self, "pid", None) or self.tree.state() == QAbstractItemView.State.EditingState:
            return
        rows = self.page.rows
        keep_sel = self._tid(self.tree.currentItem()) if self.tree.selectedItems() else None
        opened = set()
        it = QTreeWidgetItemIterator(self.tree)
        while it.value():
            if it.value().isExpanded():
                opened.add(it.value().data(0, BROLE))
            it += 1
        first = not hasattr(self, "_seen")
        self._seen = True
        sv = self.tree.verticalScrollBar().value()
        self._building = True
        self.tree.clear()
        today = _btime.strftime("%Y-%m-%d")
        sel_item = [None]

        def put(parent, r):
            n = QTreeWidgetItem(parent) if parent is not None else QTreeWidgetItem(self.tree)
            n.setData(0, BROLE, r["id"])
            done = r.get("status") == "done"
            n.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEditable)
            n.setCheckState(0, Qt.CheckState.Checked if done else Qt.CheckState.Unchecked)
            dn, tt = board_progress(rows, r["id"])
            n.setText(0, str(r.get("title") or ""))
            n.setText(1, B_ST_NAME.get(r.get("status"), "") + ("  %d/%d" % (dn, tt) if tt else ""))
            n.setForeground(1, QColor(dict((k, c) for k, _n, c in B_STATUSES).get(r.get("status"), "#8a9099")))
            n.setText(2, self.page.who(r.get("owner")) if r.get("owner") else "")
            due = str(r.get("due") or "")
            n.setText(3, due)
            if due and due < today and not done:
                n.setForeground(3, QColor("#ff5a6a"))
            if r.get("is_group"):
                f = n.font(0)
                f.setBold(True)
                n.setFont(0, f)
                n.setText(1, "Group" + ("  %d/%d" % (dn, tt) if tt else ""))
            if done:
                f = n.font(0)
                f.setStrikeOut(True)
                n.setFont(0, f)
                n.setForeground(0, QColor("#8a9099"))
            if r["id"] == keep_sel:
                sel_item[0] = n
            for c in board_kids(rows, r["id"]):
                put(n, c)
            if first or r["id"] in opened:
                n.setExpanded(True)
        for r in board_kids(rows, self.pid):
            put(None, r)
        if sel_item[0] is not None:
            self.tree.setCurrentItem(sel_item[0])
        self._building = False
        self.tree.verticalScrollBar().setValue(sv)
        self._tsel()

    def _tid(self, item):
        return item.data(0, BROLE) if item is not None else None

    def _tsel(self):
        sel = self.tree.selectedItems()
        if sel:
            r = self.page.rows.get(self._tid(sel[0]))
            self.under.setText("Next to-do goes under: <b>%s</b>" % (r.get("title") if r else ""))
        else:
            self.under.setText("Next to-do goes at the top level of this project")

    def _gadd(self):
        t = self.addbox.text().strip()
        if not t:
            self.addbox.setFocus()
            self.addbox.setPlaceholderText("Type the group name here, then press New group")
            return
        sel = self.tree.selectedItems()
        par = self.pid
        if sel:
            r = self.page.rows.get(self._tid(sel[0])) or {}
            par = r.get("parent_id") if r.get("is_group") is False and r.get("parent_id") else (r.get("id") if r.get("is_group") else self.pid)
        self.page._create({"title": t, "status": "todo", "priority": "normal", "parent_id": par or self.pid, "is_group": True})
        self.addbox.clear()

    def _tadd(self):
        t = self.addbox.text().strip()
        if not t:
            return
        sel = self.tree.selectedItems()
        parent = self._tid(sel[0]) if sel else self.pid
        self.page._create({"title": t, "status": "todo", "priority": "normal", "parent_id": parent})
        self.addbox.clear()

    def _tchanged(self, item, col):
        if self._building or col != 0:
            return
        pid = self._tid(item)
        r = self.page.rows.get(pid)
        if not r:
            return
        done = item.checkState(0) == Qt.CheckState.Checked
        if done != (r.get("status") == "done"):
            self.page._apply(pid, {"status": "done" if done else "todo"})
            return
        t = str(item.data(0, Qt.ItemDataRole.EditRole) or "").strip()
        if t and t != r.get("title"):
            self.page._apply(pid, {"title": t})

    def _tmenu(self, pos):
        item = self.tree.itemAt(pos)
        if item is not None:
            self.page.todo_menu(self._tid(item), self.tree.viewport().mapToGlobal(pos), self)

    def _ok(self):
        if not self.title.text().strip():
            self.title.setFocus()
            return
        self.accept()

    def _del(self):
        if QMessageBox.question(self, "Projects", "Delete this project for everybody?") == QMessageBox.StandardButton.Yes:
            self.deleted = True
            self.accept()

    def _fill_mails(self):
        self.mail_list.clear()
        for m in self._mails:
            it = QListWidgetItem("\u2709  %s   (%s)" % (m.get("subject") or "(no subject)", m.get("from") or ""))
            it.setData(Qt.ItemDataRole.UserRole, m)
            self.mail_list.addItem(it)
        if not self._mails:
            self.mail_list.addItem("(none: right-click a mail in the Mail tool > Add to project)")
            self.mail_list.item(0).setFlags(Qt.ItemFlag.NoItemFlags)

    def _open_mail(self, it):
        m = it.data(Qt.ItemDataRole.UserRole)
        if m:
            self.accept()
            QTimer.singleShot(0, lambda: self.page.open_mail(m))

    def _mail_menu(self, pos):
        it = self.mail_list.itemAt(pos)
        if it is None or not it.data(Qt.ItemDataRole.UserRole):
            return
        m = QMenu(self)
        a = m.addAction("Remove this link")
        if m.exec(self.mail_list.viewport().mapToGlobal(pos)) is a:
            self._mails = [x for x in self._mails if x.get("tid") != it.data(Qt.ItemDataRole.UserRole).get("tid")]
            self._mails_changed = True
            self._fill_mails()

    def fields(self):
        return {**({"mails": _json.dumps(self._mails) if self._mails else None} if self._mails_changed else {}),"title": self.title.text().strip(), "status": self.status.currentData(), "priority": self.prio.currentData(),
                "owner": self.owner.currentData() or None, "client": self.client.text().strip() or None,
                "location": self.location.text().strip() or None, "zone": self.zone.text().strip() or None,
                "due": self.due.date().toString("yyyy-MM-dd") if self.has_due.isChecked() else None,
                "link": self.link.text().strip() or None, "notes": self.notes.toPlainText().strip() or None,
                **({"cover": self._cover} if self._cover_changed else {})}


class TeamDialog(QDialog):
    """The admin panel: who may see and change the projects."""
    STATES = {"active": ("On the board", "#55b57a"), "waiting": ("Waiting: press Allow", "#e2a93f"), "invited": ("No suite account yet", "#8a9099")}

    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.setWindowTitle("Projects: users")
        self.resize(720, 480)
        v = QVBoxLayout(self)
        hd = QLabel("Only the people in this list see the Projects tab. They need no extra sign-in: their suite account is enough.")
        hd.setWordWrap(True)
        v.addWidget(hd)
        self.lst = QTreeWidget()
        self.lst.setRootIsDecorated(False)
        self.lst.setHeaderLabels(["Name", "Email", "Role", "Status"])
        for i_, w_ in enumerate((140, 270, 90)):
            self.lst.setColumnWidth(i_, w_)
        self.lst.currentItemChanged.connect(lambda *_a: self._sel())
        v.addWidget(self.lst, 1)
        bar2 = QHBoxLayout()
        self.b_allow = QPushButton("Allow")
        self.b_allow.setStyleSheet("QPushButton:enabled{background:%s;color:#12161a;font-weight:800;}" % BOARD_ACCENT)
        self.b_allow.clicked.connect(self._allow)
        self.b_role = QPushButton("Make admin")
        self.b_role.clicked.connect(self._role)
        self.b_rm = QPushButton("Remove from Projects")
        self.b_rm.clicked.connect(self._rm)
        for w in (self.b_allow, self.b_role, self.b_rm):
            bar2.addWidget(w)
        bar2.addStretch(1)
        v.addLayout(bar2)
        self.em = QLineEdit()
        self.em.setPlaceholderText("Email address of their suite account")
        self.nm = QLineEdit()
        self.nm.setPlaceholderText("Name")
        self.rl = QComboBox()
        self.rl.addItem("Member", "member")
        self.rl.addItem("Admin", "admin")
        self.rl.setToolTip("An admin can also add and remove people")
        a = QPushButton("Add user")
        a.clicked.connect(self._add)
        self.em.returnPressed.connect(self._add)
        row = QHBoxLayout()
        row.addWidget(self.em, 3)
        row.addWidget(self.nm, 2)
        row.addWidget(self.rl)
        row.addWidget(a)
        v.addLayout(row)
        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        v.addWidget(self.msg)
        c = QPushButton("Close")
        c.setAutoDefault(False)
        c.clicked.connect(self.accept)
        bar = QHBoxLayout()
        bar.addStretch(1)
        bar.addWidget(c)
        v.addLayout(bar)
        for b in (a, self.b_allow, self.b_role, self.b_rm):
            b.setAutoDefault(False)
        self._sel()
        self.reload()

    def _cur(self):
        it = self.lst.currentItem()
        return it.data(0, BROLE) if it is not None else None

    def _sel(self):
        m = self._cur()
        own = bool(m) and m["email"] == self.page.api.me()
        self.b_allow.setEnabled(bool(m) and m.get("state") == "waiting")
        self.b_role.setEnabled(bool(m) and not own)
        self.b_role.setText("Make member" if m and m.get("role") == "admin" else "Make admin")
        self.b_rm.setEnabled(bool(m) and not own)

    def reload(self):
        def done(res, err):
            if err:
                self._say(err)
                return
            keep = (self._cur() or {}).get("email")
            self.lst.clear()
            for m in res:
                txt, col = self.STATES.get(m.get("state"), ("", "#8a9099"))
                it = QTreeWidgetItem([m.get("name") or "", m["email"], "Admin" if m.get("role") == "admin" else "Member", txt])
                it.setData(0, BROLE, m)
                it.setForeground(3, QColor(col))
                self.lst.addTopLevelItem(it)
                if m["email"] == keep:
                    self.lst.setCurrentItem(it)
            self._sel()
        self.page.run(self.page.api.people, done)

    def _say(self, text):
        try:
            self.msg.setText(text)
        except RuntimeError:                                                   # the window was closed meanwhile
            pass

    def _do(self, fn, ok):
        def done(res, err):
            self._say(err or (ok(res) if callable(ok) else ok))
            self.page.load_people()
            try:
                self.reload()
            except RuntimeError:
                pass
            return not err
        self.page.run(fn, done)

    def _add(self):
        em, nm, rl = self.em.text().strip().lower(), self.nm.text().strip(), self.rl.currentData()
        if "@" not in em:
            self._say("Type their email address.")
            return

        def ok(res):
            self.em.clear()
            self.nm.clear()
            return {"active": "%s is on the board. Projects opens for them by itself." % em,
                    "invited": "%s is on the list, but has no suite account yet. When they have made one, press Allow here." % em}.get(res, "Saved.")
        self._do(lambda: self.page.api.add_member(em, nm, rl), ok)

    def _allow(self):
        m = self._cur()
        if m and QMessageBox.question(self, "Projects", "A suite account was made with %s.\n\nOnly allow it if you know this person made it themselves. Allow it to see the projects?" % m["email"]) == QMessageBox.StandardButton.Yes:
            self._do(lambda: self.page.api.allow(m["email"]), "%s is on the board." % m["email"])

    def _role(self):
        m = self._cur()
        if m:
            rl = "member" if m.get("role") == "admin" else "admin"
            self._do(lambda: self.page.api.add_member(m["email"], m.get("name") or "", rl), "%s is now %s." % (m["email"], "an admin" if rl == "admin" else "a member"))

    def _rm(self):
        m = self._cur()
        if m and QMessageBox.question(self, "Projects", "Remove %s from Projects?\n\nThey no longer see any project. Their suite account and what they added stay." % (m.get("name") or m["email"])) == QMessageBox.StandardButton.Yes:
            self._do(lambda: self.page.api.remove_member(m["email"]), "%s was removed." % m["email"])


# ------------------------------------------------------------------------------------------------ the page
class BoardPage(QWidget):
    _done = _Signal(object, object, object)

    def __init__(self, host, G, is_light, get_M):
        self.open_ids = set()
        self.sel_ids = set()
        self.drop_hint = None
        self.tree_hook = None
        super().__init__()
        self.host, self.G, self.is_light, self.get_M = host, G, is_light, get_M
        self.setObjectName("boardpage")
        self.api = SuiteBoardAPI(G, get_M, lambda: self._save())
        self._old_done = False
        import board_hours as _bh
        self.hours = _bh.HoursStore(self)     # hours per project (board_hours.py)
        self.hours.listeners.append(lambda: self.render() if self.loaded else None)
        self.rows = {}                  # id -> row
        self.team = []                  # [{email, name, role}]
        self.since = None
        self.loaded = False
        self.busy = False
        self.unseen = 0
        self.last_ok = 0.0
        self.is_admin = False
        self._tick_n = 0
        self._done.connect(lambda cb, res, err: cb(res, err))
        self._build()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(2000)
        self.restyle()
        QTimer.singleShot(800, self._start)

    # ---- helpers
    def _save(self):
        try:
            self.get_M().save_settings()
        except Exception:
            pass

    def run(self, fn, cb):
        def work():
            try:
                res, err = fn(), None
            except BoardError as e:
                res, err = None, str(e)
            except Exception as e:
                res, err = None, "Something went wrong (%s)" % e
            try:
                self._done.emit(cb, res, err)
            except RuntimeError:
                pass
        _th.Thread(target=work, daemon=True).start()

    def update_timer_btn(self):
        """the running timer on the toolbar: time so far and the project; click to stop and log it"""
        import board_hours as _bh
        b = getattr(self, "timer_btn", None)
        if b is None:
            return
        cur = _bh.timer_get(self)
        if cur:
            b.setText("\u23F1 %s  %s  \u25A0" % (_bh.fmt((_btime.time() - float(cur["start"])) / 60.0), str(cur.get("title") or "")[:28]))
        b.setVisible(bool(cur))

    def colors(self):
        return ("#ffffff", "#1c1f23", "#6b727b", "#d9dde2") if self.is_light() else ("#1f2125", "#eceef0", "#8a9099", "#30353b")

    def card_bg(self):
        return "#f6f7f9" if self.is_light() else "#272a30"

    def people(self):
        return [(m["email"], m.get("name") or "") for m in self.team]

    def who(self, email):
        email = str(email or "").lower()
        for m in self.team:
            if m["email"].lower() == email:
                return m.get("name") or email.split("@")[0]
        return email.split("@")[0] if email else ""

    # ---- layout
    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        top = QHBoxLayout()
        home = QPushButton("‹  Home")
        home.clicked.connect(lambda: self.host.main_tabs.setCurrentIndex(self.host.launcher_idx[0]))
        sw = QPushButton("Switch tool  ▾")
        sw.clicked.connect(lambda _=False, b=sw: getattr(self.host, "shell_rail")._switch_menu(b) if getattr(self.host, "shell_rail", None) is not None else None)
        top.addWidget(home)
        top.addWidget(sw)
        self.title = QLabel("<span style='font-size:20px;font-weight:800;'>Projects</span>")
        top.addWidget(self.title)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search projects")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _t: self.render())
        top.addWidget(self.search, 1)
        self.mine = QCheckBox("Only mine")
        self.mine.toggled.connect(lambda _b: self.render())
        top.addWidget(self.mine)
        self.live = QLabel("")
        top.addWidget(self.live)
        self.new_btn = QPushButton("+  New project")
        self.new_btn.setStyleSheet("QPushButton{background:%s;color:#12161a;font-weight:800;padding:7px 18px;border-radius:6px;}" % BOARD_ACCENT)
        self.new_btn.clicked.connect(lambda: self.edit(None))
        top.addWidget(self.new_btn)
        self.tpl_btn = QPushButton("From template  \u25be")
        self.tpl_btn.setToolTip("Start a project with its groups and to-dos already in place")
        self.tpl_btn.clicked.connect(self.template_menu)
        top.addWidget(self.tpl_btn)
        self.today_btn = QPushButton("Today")
        self.today_btn.setToolTip("Everything of yours that is overdue, due today or urgent")
        self.today_btn.clicked.connect(self.today_dialog)
        top.insertWidget(top.indexOf(self.new_btn), self.today_btn)
        self.hours_btn = QPushButton("Hours")
        self.hours_btn.setToolTip("Time spent per project and per person: this week, this month, this year (save it for Excel)")
        self.hours_btn.clicked.connect(lambda: __import__("board_hours").HoursReport(self).exec())
        top.insertWidget(top.indexOf(self.new_btn), self.hours_btn)
        self.timer_btn = QPushButton("")
        self.timer_btn.setToolTip("The timer is running: click to stop it and log the time")
        self.timer_btn.setStyleSheet("QPushButton{color:#ff9f43;font-weight:800;}")
        self.timer_btn.clicked.connect(lambda: (__import__("board_hours").timer_stop(self), self.update_timer_btn()))
        self.timer_btn.hide()
        top.insertWidget(top.indexOf(self.hours_btn), self.timer_btn)
        self.team_btn = QPushButton("Users")
        self.team_btn.setToolTip("Admin: add people to the projects or remove them")
        self.team_btn.clicked.connect(lambda: TeamDialog(self).exec())
        top.addWidget(self.team_btn)
        self.who_btn = QPushButton("")
        self.who_btn.setToolTip("You are here with your suite account")
        self.who_btn.setFlat(True)
        top.addWidget(self.who_btn)
        from PySide6.QtWidgets import QSizePolicy as _QSP
        for i_ in range(top.count()):                               # buttons keep their own width (they stretched across the page while signed out)
            w_ = top.itemAt(i_).widget()
            if isinstance(w_, QPushButton):
                w_.setSizePolicy(_QSP.Policy.Maximum, _QSP.Policy.Fixed)
        top.insertStretch(top.indexOf(self.search) + 1, 0)            # takes the empty width while the search box is hidden (signed out)
        root.addLayout(top)
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)
        # sign-in
        lg = QWidget()
        lv = QVBoxLayout(lg)
        lv.addStretch(1)
        self.lmsg = QLabel("")
        self.lmsg.setWordWrap(True)
        self.lmsg.setTextFormat(Qt.TextFormat.RichText)
        self.lmsg.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lmsg.setFixedWidth(520)
        self.lmsg.setMinimumHeight(70)
        lv.addWidget(self.lmsg, 0, Qt.AlignmentFlag.AlignHCenter)
        s1 = QPushButton("Try again")
        s1.setStyleSheet("QPushButton{background:%s;color:#12161a;font-weight:800;padding:9px 28px;border-radius:6px;}" % BOARD_ACCENT)
        s1.clicked.connect(self._start)
        lv.addWidget(s1, 0, Qt.AlignmentFlag.AlignHCenter)
        lv.addStretch(2)
        self.stack.addWidget(lg)
        # board
        bd = QWidget()
        bh = QHBoxLayout(bd)
        bh.setContentsMargins(0, 6, 0, 0)
        bh.setSpacing(14)
        self.cols, self.heads = {}, {}
        self.delegate = _BoardCardDelegate(self)
        for k, n, c in B_STATUSES:
            box = QFrame()
            box.setObjectName("bcol")
            cv = QVBoxLayout(box)
            cv.setContentsMargins(10, 10, 10, 10)
            h = QLabel("")
            h.setTextFormat(Qt.TextFormat.RichText)
            col = _BoardCol(k)
            col.setItemDelegate(self.delegate)
            col.page = self
            col.itemDoubleClicked.connect(lambda it: self.edit(it.data(BROLE)))
            col.dropped.connect(self.move)
            ad = QPushButton("+  Add")
            ad.setFlat(True)
            ad.setStyleSheet("QPushButton{color:#8a9099;border:none;padding:7px;font-weight:700;} QPushButton:hover{color:%s;}" % BOARD_ACCENT)
            ad.setCursor(Qt.CursorShape.PointingHandCursor)
            ad.clicked.connect(lambda _=False, kk=k: self.edit(None, kk))
            cv.addWidget(h)
            cv.addWidget(col, 1)
            cv.addWidget(ad)
            bh.addWidget(box, 1)
            self.cols[k], self.heads[k] = col, h
        self.stack.addWidget(bd)
        self.status = QLabel("")
        root.addWidget(self.status)

    def restyle(self):
        bg, fg, mute, line = self.colors()
        self.setStyleSheet(
            "#boardpage{background:%(bg)s;} #boardpage QLabel{color:%(fg)s;background:transparent;} #boardpage QCheckBox{color:%(fg)s;} "
            "#boardpage QFrame#bcol{background:%(col)s;border:1px solid %(line)s;border-radius:12px;} "
            "#boardpage QListWidget{background:transparent;border:none;outline:none;} "
            "#boardpage QLineEdit{background:%(inp)s;color:%(fg)s;border:1px solid %(line)s;border-radius:6px;padding:6px 9px;}"
            % {"bg": bg, "fg": fg, "line": line, "col": "#f0f2f5" if self.is_light() else "#1a1c20", "inp": "#ffffff" if self.is_light() else "#16181b"})
        self.render()

    # ---- who may see the board (the suite's own sign-in decides)
    def _start(self):
        if self.api.signed_in():
            if self.stack.currentIndex() == 0:
                self._wait_screen("Opening the projects...")
            self.load_people(first=True)
        else:
            self._wait_screen("Projects opens with your suite account.<br><span style='color:#8a9099'>You are working without an online sign-in now. Sign out of the suite and sign in again while you have internet.</span>")

    def _wait_screen(self, msg):
        self.stack.setCurrentIndex(0)
        self.lmsg.setText("<div style='font-size:15px'>%s</div>" % msg)
        for w in (self.new_btn, self.tpl_btn, self.today_btn, self.hours_btn, self.team_btn, self.who_btn, self.search, self.mine):
            w.setVisible(False)
        self.live.setText("")

    def _shut_out(self, msg):
        """not on the list (any more): nothing of the board stays on the screen or in memory"""
        self.rows.clear()
        self.hours.rows.clear()
        self.hours.since = None
        self.team = []
        self.since = None
        self.loaded = False
        self.is_admin = False
        self.render()
        self._wait_screen(msg)

    # ---- loading
    def load_people(self, first=False):
        def work():
            st = self.api.state()
            return st, (self.api.members() if st.get("state") == "member" else [])

        def done(res, err):
            if err:
                if self.stack.currentIndex() == 0:
                    self._wait_screen("<span style='color:#ff5a6a'>%s</span>" % err)
                return
            st, team = res
            me = self.api.me()
            if st.get("state") != "member":
                self._shut_out("You are signed in as <b>%s</b>.<br>%s" % (me, "You were added to Projects; Mouton still has to press <b>Allow</b> under Users. This page then opens by itself." if st.get("state") == "waiting"
                                                                        else "This account is not on the Projects list. Ask Mouton to add it under Projects > Users. This page then opens by itself."))
                return
            fresh = first or not self.loaded
            self.team = team
            self.is_admin = st.get("role") == "admin"
            self.stack.setCurrentIndex(1)
            for w in (self.new_btn, self.tpl_btn, self.today_btn, self.hours_btn, self.who_btn, self.search, self.mine):
                w.setVisible(True)
            self.team_btn.setVisible(self.is_admin)
            self.who_btn.setText(self.who(me) or me)
            if self.is_admin and not self._old_done:
                self._old_done = True
                self.run(self.api.bring_from_old, lambda n, e: self.poll() if n else None)      # what is still on the old board comes across
            if fresh:
                self.since = None
                self.poll()
            else:
                self.render()
        self.run(work, done)

    def poll(self):
        if self.busy or not self.api.signed_in() or self.stack.currentIndex() != 1:
            return
        self.busy = True
        since = self.since

        def done(res, err):
            self.busy = False
            if err:
                self.live.setText("<span style='color:#ff5a6a'>● Offline</span>")
                return
            self.last_ok = _btime.time()
            self.live.setText("<span style='color:%s'>● Live</span>" % BOARD_ACCENT)
            self.merge(res or [])
        self.run(lambda: self.api.fetch(since), done)

    def _tick(self):
        self._tick_n += 1
        if self._tick_n % 450 == 0 or (self._tick_n % 15 == 0 and not getattr(self, "_due_first", False) and self.loaded):
            self._due_first = True
            try:
                self.due_check()                     # at the first look after loading, then every 15 minutes
            except Exception:
                pass
        if self._tick_n % 15 == 7 and self.api.signed_in():          # every 30 s: added, allowed or removed by the admin meanwhile?
            self.load_people()
        if self.isVisible() or self._tick_n % 3 == 0:                # every 2 s while you look at it, every 6 s in the background
            self.poll()
        if self.loaded and self._tick_n % 15 == 1:                  # hours: every 30 s
            self.hours.refresh()
        if self._tick_n % 5 == 0:
            self.update_timer_btn()

    def merge(self, rows):
        me = self.api.me()
        first = not self.loaded
        changed = False
        notes, kinds = [], []
        for r in rows:
            old = self.rows.get(r["id"])
            if old is not None and old.get("updated_at") == r.get("updated_at") and old.get("deleted") == r.get("deleted"):
                continue
            changed = True
            self.rows[r["id"]] = r
            by = str(r.get("updated_by") or "").lower()
            if not first and by and by != me:
                nm = self.who(by) or "Someone"
                t = r.get("title")
                own = str(r.get("owner") or "").lower()
                oldown = str((old or {}).get("owner") or "").lower()
                sub = " (a to-do in “%s”)" % ((self.rows.get(r.get("parent_id")) or {}).get("title") or "a project") if r.get("parent_id") else ""
                if r.get("deleted"):
                    kinds.append("removed"); notes.append("%s removed “%s”" % (nm, t))
                elif own == me and own != oldown:
                    kinds.append("assigned"); notes.append("%s gave you “%s”%s" % (nm, t, sub))
                elif old is None:
                    kinds.append("new"); notes.append("%s added “%s”%s" % (nm, t, sub))
                elif old.get("status") != r.get("status"):
                    if r.get("status") == "done":
                        kinds.append("done"); notes.append("%s finished “%s”%s" % (nm, t, sub))
                    else:
                        kinds.append("moved"); notes.append("%s moved “%s” to %s" % (nm, t, B_ST_NAME.get(r.get("status"), "")))
                elif own and own != oldown:
                    kinds.append("assigned_other"); notes.append("%s gave “%s” to %s" % (nm, t, self.who(own) or own))
                elif old.get("priority") != r.get("priority") and r.get("priority") == "urgent":
                    kinds.append("urgent"); notes.append("%s marked “%s” urgent" % (nm, t))
                else:
                    kinds.append("changed"); notes.append("%s changed “%s”" % (nm, t))
        if rows:
            self.since = max(str(r.get("updated_at") or "") for r in rows)
        self.loaded = True
        if changed:
            self.render()
        self.update_today_btn()
        if notes:
            if not (self.isVisible() and self.host.isActiveWindow()):
                self.unseen += len(notes)
            away = not (self.isVisible() and self.host.isActiveWindow())
            if away:
                try:
                    self._popup(notes, kinds)
                except Exception:
                    pass
            if True:
                try:
                    self.host.toast(notes[0] if len(notes) == 1 else "%s, and %d more on the board" % (notes[0], len(notes) - 1), "Open",
                                    lambda: self.host.main_tabs.setCurrentWidget(self), 8000)
                except Exception:
                    pass

    def _popup(self, notes, kinds, head=None):
        """The corner pop-up (works with the window closed to the tray): its own animated picture, red when something is urgent."""
        old = getattr(self, "_ptoast", None)
        if old is not None:
            try:
                old.close()
            except Exception:
                pass
        t = ProjectToast(notes, kinds, self._popup_open, self.is_light(), head=head)
        self._ptoast = t
        ag = (self.screen() or QApplication.primaryScreen()).availableGeometry()
        t.move(ag.right() - t.width() - 14, ag.bottom() - t.height() - 14)
        t.show()
        try:
            QApplication.alert(self.host, 0)
        except Exception:
            pass

    def _popup_open(self):
        h = self.host
        try:
            h.showNormal()
            h.raise_()
            h.activateWindow()
            h.main_tabs.setCurrentWidget(self)
        except Exception:
            pass

    def showEvent(self, e):
        super().showEvent(e)
        self.unseen = 0
        QTimer.singleShot(0, self.poll)

    # ---- drawing the board
    def render(self):
        q = self.search.text().strip().lower()
        me = self.api.me()
        only = self.mine.isChecked()
        for k, n, c in B_STATUSES:
            col = self.cols[k]
            keep = col.verticalScrollBar().value()
            col.blockSignals(True)
            col.clear()
            rs = [r for r in self.rows.values() if not r.get("deleted") and not r.get("parent_id") and r.get("status") == k]
            if q:
                def _hit(r):
                    if q in " ".join(str(r.get(x) or "") for x in ("title", "client", "location", "zone", "notes", "owner")).lower():
                        return True
                    return any(_hit(c) for c in board_kids(self.rows, r["id"]))
                rs = [r for r in rs if _hit(r)]
            if only:
                rs = [r for r in rs if str(r.get("owner") or "").lower() == me]
            rank = {"urgent": 0, "high": 1, "normal": 2, "low": 3}
            rs.sort(key=lambda r: (rank.get(r.get("priority"), 2), str(r.get("due") or "9999"), str(r.get("created_at") or "")))
            for r in rs:
                it = QListWidgetItem()
                it.setData(BROLE, r)
                it.setSizeHint(QSize(100, self.delegate.height_for(r)))
                col.addItem(it)
            col.blockSignals(False)
            col.verticalScrollBar().setValue(keep)
            self.heads[k].setText("<span style='font-size:15px;font-weight:800;color:%s'>●</span> <span style='font-size:15px;font-weight:800'>%s</span>"
                                  " <span style='color:#8a9099'>%d</span>" % (c, n, len(rs)))
        try:
            if getattr(self, "tree_hook", None):
                self.tree_hook()
        except Exception:
            pass

    # ---- changing things (the screen follows at once, the database after)
    def edit(self, row, status="todo"):
        dlg = ProjectDialog(self, row, status)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        f = dlg.fields()
        if row and row.get("id"):
            if dlg.deleted:
                self._apply(row["id"], {"deleted": True})
            else:
                self._apply(row["id"], f)
        else:
            self._create(f)

    def _apply(self, pid, fields):
        r = self.rows.get(pid)
        if r is None:
            return
        self.rows[pid] = dict(r, **fields)
        self.render()

        def done(res, err):
            if err:
                self.status.setText("The board did not accept the change (%s)" % err)
                self.since = None
            elif res:
                self.rows[pid] = res
                self.since = max(self.since or "", str(res.get("updated_at") or ""))
                self.render()
        self.run(lambda: self.api.change(pid, fields), done)

    def _create(self, fields):
        fields = dict(fields, pos=_btime.time())

        def done(res, err):
            if err:
                self.status.setText("The board did not accept the project (%s)" % err)
            elif res:
                self.rows[res["id"]] = res
                if res.get("is_group"):
                    self.open_ids.add(res["id"])               # a new group opens, ready for its first to-do
                self.since = max(self.since or "", str(res.get("updated_at") or ""))
                self.render()
        self.run(lambda: self.api.add(fields), done)

    # ---- linked mails
    def link_mail(self, pid, mail):
        r = self.rows.get(pid)
        if r is None:
            return False
        cur = board_mails(r)
        if any(x.get("tid") == mail.get("tid") for x in cur):
            return False
        cur.append({"tid": mail.get("tid"), "subject": str(mail.get("subject") or "")[:140], "from": str(mail.get("from") or "")[:80], "acct": mail.get("acct") or ""})
        self._apply(pid, {"mails": _json.dumps(cur)})
        return True

    def open_mail(self, m):
        mp = getattr(self.host, "mail_page", None)
        if mp is not None:
            mp._toast_open({"tid": m.get("tid"), "subject": m.get("subject"), "acct": m.get("acct") or ""})

    def project_choices(self):
        rs = [r for r in self.rows.values() if not r.get("deleted") and not r.get("parent_id") and r.get("status") != "done"]
        rs.sort(key=lambda r: str(r.get("title") or "").lower())
        return rs

    # ---- today / my work
    def my_work(self):
        """What is mine and not done: overdue, due today, due tomorrow, and urgent. Each item: (row, project title)."""
        me = self.api.me()
        today = _btime.strftime("%Y-%m-%d")
        tom = QDate.currentDate().addDays(1).toString("yyyy-MM-dd")
        out = {"overdue": [], "today": [], "tomorrow": [], "urgent": []}
        for r in self.rows.values():
            if r.get("deleted") or r.get("is_group") or r.get("status") == "done":
                continue
            if str(r.get("owner") or "").lower() != me:
                continue
            due = str(r.get("due") or "")
            if due and due < today:
                out["overdue"].append(r)
            elif due == today:
                out["today"].append(r)
            elif due == tom:
                out["tomorrow"].append(r)
            elif r.get("priority") == "urgent":
                out["urgent"].append(r)
        for k in out:
            out[k].sort(key=lambda r: (str(r.get("due") or "9999"), str(r.get("title") or "")))
        return out

    def _project_name(self, r):
        root = self.rows.get(self.root_of(r["id"])) if r.get("parent_id") else None
        return (root or {}).get("title") or ""

    def update_today_btn(self):
        try:
            w = self.my_work()
            n = len(w["overdue"]) + len(w["today"])
            self.today_btn.setText("Today  (%d)" % n if n else "Today")
        except Exception:
            pass

    def today_dialog(self):
        w = self.my_work()
        d = QDialog(self)
        d.setWindowTitle("Today: my work")
        d.resize(560, 520)
        v = QVBoxLayout(d)
        lst = QListWidget()
        v.addWidget(lst, 1)
        n = 0
        for key, head, col in (("overdue", "Overdue", "#ff5a6a"), ("today", "Due today", "#f0a020"), ("tomorrow", "Due tomorrow", "#4aa3df"), ("urgent", "Urgent", "#ff3b4d")):
            if not w[key]:
                continue
            h = QListWidgetItem("%s  (%d)" % (head, len(w[key])))
            f = h.font()
            f.setBold(True)
            h.setFont(f)
            h.setForeground(QColor(col))
            h.setFlags(Qt.ItemFlag.NoItemFlags)
            lst.addItem(h)
            for r in w[key]:
                pn = self._project_name(r)
                it = QListWidgetItem("    %s%s%s" % (r.get("title") or "", ("   \u2014 " + pn) if pn else "", ("   \u00b7 " + str(r.get("due"))) if r.get("due") else ""))
                it.setData(Qt.ItemDataRole.UserRole, r["id"])
                lst.addItem(it)
                n += 1
        if not n:
            lst.addItem("Nothing overdue, due today or urgent. Well done.")
            lst.item(0).setFlags(Qt.ItemFlag.NoItemFlags)

        def open_(it):
            pid = it.data(Qt.ItemDataRole.UserRole)
            if pid:
                d.accept()
                r = self.rows.get(self.root_of(pid)) if self.root_of(pid) else self.rows.get(pid)
                QTimer.singleShot(0, lambda: self.edit(r))
        lst.itemDoubleClicked.connect(open_)
        v.addWidget(QLabel("<span style='color:#8a9099'>Double-click one to open its project.</span>"))
        b = QPushButton("Close")
        b.clicked.connect(d.accept)
        v.addWidget(b)
        d.exec()

    # ---- the morning summary and due-date reminders
    def due_check(self):
        """Once a day (from 07:00): a pop-up with what is overdue, due today, due tomorrow and urgent. Works with the window closed to the tray."""
        if not self.loaded or not self.api.signed_in():
            return
        me = self.api.me()
        today = _btime.strftime("%Y-%m-%d")
        done = self.G.get("board_daily") or {}
        if not isinstance(done, dict):
            done = {}
        if done.get(me) == today or _btime.localtime().tm_hour < 7:
            return
        w = self.my_work()
        if not any(w.values()):
            done[me] = today
            self.G["board_daily"] = done
            self._save()
            return
        notes, kinds = [], []
        for key, lab, kind in (("overdue", "Overdue", "overdue"), ("today", "Due today", "due"), ("tomorrow", "Due tomorrow", "due"), ("urgent", "Urgent", "urgent")):
            for r in w[key][:3]:
                pn = self._project_name(r)
                notes.append("%s: %s%s" % (lab, r.get("title"), (" (" + pn + ")") if pn else ""))
                kinds.append(kind)
            if len(w[key]) > 3:
                notes.append("%s: and %d more" % (lab, len(w[key]) - 3))
                kinds.append(kind)
        try:
            self._popup(notes, kinds, head="Your day on the board")
        except Exception:
            pass
        done[me] = today
        self.G["board_daily"] = done
        self._save()

    # ---- templates
    def template_menu(self):
        import board_templates as bt
        m = QMenu(self)
        for t in bt.TEMPLATES:
            act = m.addAction(t["name"] + ("  \u2026" if t["options"] else ""))
            if t["about"]:
                act.setToolTip(t["about"])
            act.triggered.connect(lambda _=False, n=t["name"]: self.from_template(n))
        m.setToolTipsVisible(True)
        m.exec(self.tpl_btn.mapToGlobal(self.tpl_btn.rect().bottomLeft()))

    def _template_dialog(self, t):
        """Name plus the tick boxes of a template. Returns (name, options) or None."""
        from PySide6.QtWidgets import QDialog, QVBoxLayout, QLineEdit, QCheckBox, QSpinBox, QDialogButtonBox, QLabel, QHBoxLayout
        d = QDialog(self)
        d.setWindowTitle("New project: " + t["name"])
        lay = QVBoxLayout(d)
        if t["about"]:
            lay.addWidget(QLabel(t["about"]))
        ed = QLineEdit()
        ed.setPlaceholderText("Name of the project (client or erf)")
        lay.addWidget(ed)
        w = {}
        for key, label, default in t["options"]:
            if isinstance(default, bool):
                c = QCheckBox(label)
                c.setChecked(default)
                lay.addWidget(c)
                w[key] = c
            else:
                row = QHBoxLayout()
                row.addWidget(QLabel(label))
                sp = QSpinBox()
                sp.setRange(2, 4)
                sp.setValue(int(default))
                row.addWidget(sp)
                row.addStretch(1)
                lay.addLayout(row)
                w[key] = sp
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        lay.addWidget(bb)
        self._tpl_dlg = d
        if not d.exec() or not ed.text().strip():
            return None
        return ed.text().strip(), {k: (x.isChecked() if isinstance(x, QCheckBox) else x.value()) for k, x in w.items()}

    def from_template(self, name, options=None, title=None):
        import board_templates as bt
        from PySide6.QtWidgets import QInputDialog
        t = bt.BY_NAME.get(name)
        if not t:
            return
        if title is None:
            if t["options"]:
                r = self._template_dialog(t)
                if not r:
                    return
                title, options = r
            else:
                title, ok = QInputDialog.getText(self, "New project from a template", "Name of the project (for example the client or erf):")
                if not ok or not title.strip():
                    return
        spec = bt.groups(name, options)
        t = title
        me = self.api.me()

        def build():
            p = self.api.add({"title": t.strip()[:140], "status": "todo", "priority": "normal", "owner": me or None, "pos": _btime.time()})
            base = _btime.time()
            gs = self.api.add_many([{"title": gt, "status": "todo", "priority": "normal", "parent_id": p["id"], "is_group": True, "pos": base + gi}
                                    for gi, (gt, _td) in enumerate(spec)])
            rows = []
            for g, (_gt, todos) in zip(gs, spec):
                for ti, td in enumerate(todos):
                    rows.append({"title": td, "status": "todo", "priority": "normal", "parent_id": g["id"], "is_group": False, "pos": base + ti})
            return [p] + list(gs) + self.api.add_many(rows)

        def done(res, err):
            if err:
                self.status.setText("The template could not be made (%s)" % err)
                return
            for r in res or []:
                self.rows[r["id"]] = r
                self.since = max(self.since or "", str(r.get("updated_at") or ""))
            if res:
                self.open_ids.add(res[0]["id"])
                for r in res[1:]:
                    if r.get("is_group"):
                        self.open_ids.add(r["id"])
            self.render()
        self.run(build, done)

    # ---- to-dos on the cards
    def toggle_open(self, pid):
        if pid in self.open_ids:
            self.open_ids.discard(pid)
        else:
            self.open_ids.add(pid)
        self.render()

    def todo_toggle(self, pid):
        r = self.rows.get(pid)
        if r:
            self._apply(pid, {"status": "todo" if r.get("status") == "done" else "done"})

    def todo_prompt_add(self, parent_id):
        from PySide6.QtWidgets import QInputDialog
        t, ok = QInputDialog.getText(self, "New to-do", "What needs to be done:")
        if ok and t.strip():
            self.open_ids.add(parent_id)
            self._create({"title": t.strip(), "status": "todo", "priority": "normal", "parent_id": parent_id})

    def root_of(self, pid):
        seen = 0
        r = self.rows.get(pid)
        while r is not None and r.get("parent_id") and seen < 20:
            r = self.rows.get(r.get("parent_id"))
            seen += 1
        return r["id"] if r else None

    def _below(self, pid, out=None):
        out = set() if out is None else out
        for k in board_kids(self.rows, pid):
            out.add(k["id"])
            self._below(k["id"], out)
        return out

    def groups_for(self, ids):
        """groups of the same project the given to-dos could move into (not into themselves or what is under them)"""
        root = self.root_of(ids[0])
        bad = set(ids)
        for i in ids:
            bad |= self._below(i)
        gs = [r for r in self.rows.values() if not r.get("deleted") and r.get("is_group") and self.root_of(r["id"]) == root and r["id"] not in bad]
        gs.sort(key=lambda r: str(r.get("created_at") or ""))
        return root, gs

    def move_to(self, ids, parent_id):
        for i in ids:
            if i != parent_id:
                self._apply(i, {"parent_id": parent_id})
        self.open_ids.add(parent_id)
        self.sel_ids = set()
        self.render()

    def make_group_from(self, ids, parent=None):
        from PySide6.QtWidgets import QInputDialog
        t, ok = QInputDialog.getText(parent or self, "New group", "Name of the group:")
        if not ok or not t.strip():
            return
        pars = {(self.rows.get(i) or {}).get("parent_id") for i in ids}
        par = pars.pop() if len(pars) == 1 else self.root_of(ids[0])
        fields = {"title": t.strip(), "status": "todo", "priority": "normal", "parent_id": par, "is_group": True, "pos": _btime.time()}

        def done(res, err):
            if err or not res:
                self.status.setText("The board did not accept the group (%s)" % err)
                return
            self.rows[res["id"]] = res
            self.since = max(self.since or "", str(res.get("updated_at") or ""))
            self.move_to(ids, res["id"])
        self.run(lambda: self.api.add(fields), done)

    def _move_menu(self, m, ids):
        root, gs = self.groups_for(ids)
        mm = m.addMenu("Move to group")
        for g in gs:
            mm.addAction(str(g.get("title") or "")).triggered.connect(lambda _=False, gid=g["id"]: self.move_to(ids, gid))
        if gs:
            mm.addSeparator()
        mm.addAction("Top level of the project").triggered.connect(lambda _=False: self.move_to(ids, root))
        mm.addAction("New group...").triggered.connect(lambda _=False: self.make_group_from(ids))

    def todo_multi_menu(self, ids, gpos, parent=None):
        m = QMenu(parent or self)
        n = len(ids)
        m.addAction("Make a group from these %d to-dos..." % n).triggered.connect(lambda _=False: self.make_group_from(ids, parent))
        self._move_menu(m, ids)
        m.addSeparator()
        m.addAction("Mark all as done").triggered.connect(lambda _=False: [self._apply(i, {"status": "done"}) for i in ids])
        m.addAction("Mark all as to do").triggered.connect(lambda _=False: [self._apply(i, {"status": "todo"}) for i in ids])
        pm = m.addMenu("Priority")
        for k, nm, _c in reversed(B_PRIOS):
            pm.addAction(nm).triggered.connect(lambda _=False, k=k: [self._apply(i, {"priority": k}) for i in ids])
        m.addSeparator()
        m.addAction("Delete these %d to-dos" % n).triggered.connect(
            lambda _=False: (QMessageBox.question(parent or self, "Projects", "Delete these %d to-dos (and what is under them) for everybody?" % n) == QMessageBox.StandardButton.Yes)
            and [self._apply(i, {"deleted": True}) for i in ids])
        m.exec(gpos)

    def _siblings(self, pid):
        r = self.rows.get(pid) or {}
        return board_kids(self.rows, r.get("parent_id"))

    def move_pos(self, pid, delta):
        sib = self._siblings(pid)
        ids = [k["id"] for k in sib]
        if pid not in ids:
            return
        i = ids.index(pid)
        j = i + delta
        if not (0 <= j < len(ids)):
            return
        a, b = sib[i], sib[j]
        pa_, pb_ = float(a.get("pos") or 0), float(b.get("pos") or 0)
        if pa_ == pb_:
            pa_ += 0.001 * (1 if delta > 0 else -1)
        self._apply(a["id"], {"pos": pb_})
        self._apply(b["id"], {"pos": pa_})

    def edit_notes(self, pid, parent=None):
        from PySide6.QtWidgets import QInputDialog
        r = self.rows.get(pid) or {}
        t, ok = QInputDialog.getMultiLineText(parent or self, "Notes", "Notes for “%s”:" % (r.get("title") or ""), str(r.get("notes") or ""))
        if ok:
            self._apply(pid, {"notes": t.strip() or None})

    def convert(self, pid):
        r = self.rows.get(pid) or {}
        self._apply(pid, {"is_group": not r.get("is_group")})

    def mark_all(self, pid, status):
        for i in self._below(pid):
            r = self.rows.get(i) or {}
            if not r.get("is_group"):
                self._apply(i, {"status": status})

    def sort_kids(self, pid):
        rank = {"urgent": 0, "high": 1, "normal": 2, "low": 3}
        ks = sorted(board_kids(self.rows, pid), key=lambda r: (r.get("status") == "done", rank.get(r.get("priority"), 2), str(r.get("due") or "9999")))
        base = _btime.time()
        for n, k in enumerate(ks):
            self._apply(k["id"], {"pos": base + n * 0.001})

    def set_open_all(self, pid, opened):
        ids = {pid} | {i for i in self._below(pid) if (self.rows.get(i) or {}).get("is_group") or board_kids(self.rows, i)}
        if opened:
            self.open_ids |= ids
        else:
            self.open_ids -= ids - {pid}
        self.render()

    def checklist(self, pid):
        out = []

        def walk(par, d):
            for k in board_kids(self.rows, par):
                if k.get("is_group"):
                    out.append("%s%s" % ("  " * d, str(k.get("title") or "").upper()))
                    walk(k["id"], d + 1)
                else:
                    out.append("%s[%s] %s" % ("  " * d, "x" if k.get("status") == "done" else " ", k.get("title")))
                    walk(k["id"], d + 1)
        out.append(str((self.rows.get(pid) or {}).get("title") or ""))
        walk(pid, 1)
        return "\n".join(out)

    def copy_checklist(self, pid):
        QApplication.clipboard().setText(self.checklist(pid))
        try:
            self.host.toast("Copied the to-do list as text", "", None, 3000)
        except Exception:
            pass

    def duplicate(self, pid, new_parent=None, top=True):
        """a copy of this project, group or to-do with everything under it"""
        src = self.rows.get(pid)
        if not src:
            return
        f = {k: src.get(k) for k in ("title", "status", "priority", "owner", "client", "location", "zone", "due", "link", "notes", "is_group", "cover") if src.get(k) is not None}
        f["parent_id"] = new_parent if new_parent is not None else src.get("parent_id")
        f["pos"] = _btime.time() if top else float(src.get("pos") or 0)
        if top:
            f["title"] = str(src.get("title") or "") + " (copy)"
        kids = board_kids(self.rows, pid)

        def done(res, err):
            if err or not res:
                self.status.setText("The board did not accept the copy (%s)" % err)
                return
            self.rows[res["id"]] = res
            self.since = max(self.since or "", str(res.get("updated_at") or ""))
            for k in kids:
                self.duplicate(k["id"], res["id"], False)
            self.render()
        self.run(lambda: self.api.add(f), done)

    def move_to_project_menu(self, m, ids):
        tops = [r for r in self.rows.values() if not r.get("deleted") and not r.get("parent_id") and r["id"] != self.root_of(ids[0])]
        if not tops:
            return
        mm = m.addMenu("Move to another project")
        for r in sorted(tops, key=lambda r: str(r.get("title") or "").lower())[:30]:
            mm.addAction(str(r.get("title") or "")).triggered.connect(lambda _=False, pid=r["id"]: self.move_to(ids, pid))

    def group_prompt_add(self, parent_id):
        from PySide6.QtWidgets import QInputDialog
        t, ok = QInputDialog.getText(self, "New group", "Name of the group (for example: Ground floor electrical):")
        if ok and t.strip():
            self.open_ids.add(parent_id)
            self._create({"title": t.strip(), "status": "todo", "priority": "normal", "parent_id": parent_id, "is_group": True})

    def todo_rename(self, pid):
        from PySide6.QtWidgets import QInputDialog
        r = self.rows.get(pid) or {}
        t, ok = QInputDialog.getText(self, "Rename", "To-do:", text=str(r.get("title") or ""))
        if ok and t.strip() and t.strip() != r.get("title"):
            self._apply(pid, {"title": t.strip()})

    def todo_delete(self, pid, parent=None):
        if QMessageBox.question(parent or self, "Projects", "Delete this to-do and everything under it for everybody?") == QMessageBox.StandardButton.Yes:
            def walk(i):
                for c in board_kids(self.rows, i):
                    walk(c["id"])
                    self._apply(c["id"], {"deleted": True})
            walk(pid)
            self._apply(pid, {"deleted": True})

    def todo_menu(self, pid, gpos, parent=None, project=False):
        m = QMenu(parent or self)
        grp = bool((self.rows.get(pid) or {}).get("is_group"))
        if grp:
            m.addAction("Add a to-do to this group").triggered.connect(lambda _=False: self.todo_prompt_add(pid))
            m.addAction("Show / hide this group").triggered.connect(lambda _=False: self.toggle_open(pid))
            m.addSeparator()
            m.addAction("Mark everything in it as done").triggered.connect(lambda _=False: self.mark_all(pid, "done"))
            m.addAction("Mark everything in it as to do").triggered.connect(lambda _=False: self.mark_all(pid, "todo"))
            m.addAction("Sort its to-dos (priority, then due date)").triggered.connect(lambda _=False: self.sort_kids(pid))
            m.addSeparator()
            m.addAction("Move the group up").triggered.connect(lambda _=False: self.move_pos(pid, -1))
            m.addAction("Move the group down").triggered.connect(lambda _=False: self.move_pos(pid, 1))
            self.move_to_project_menu(m, [pid])
            m.addAction("Duplicate the group").triggered.connect(lambda _=False: self.duplicate(pid))
            m.addAction("Copy it as a checklist").triggered.connect(lambda _=False: self.copy_checklist(pid))
            m.addAction("Turn it into a normal to-do").triggered.connect(lambda _=False: self.convert(pid))
            m.addSeparator()
            m.addAction("Rename the group").triggered.connect(lambda _=False: self.todo_rename(pid))
            m.addAction("Delete the group (with its to-dos)").triggered.connect(lambda _=False: self.todo_delete(pid, parent))
            m.exec(gpos)
            return
        if project:
            m.addAction("Add a to-do to this project").triggered.connect(lambda _=False: self.todo_prompt_add(pid))
            m.addAction("Add a group to this project").triggered.connect(lambda _=False: self.group_prompt_add(pid))
            m.addAction("Open the project details").triggered.connect(lambda _=False: self.edit(self.rows.get(pid)))
            lm_ = board_mails(self.rows.get(pid))
            if lm_:
                mm_ = m.addMenu("Linked mails (%d)" % len(lm_))
                for x_ in lm_[:15]:
                    mm_.addAction("\u2709  " + str(x_.get("subject") or "(no subject)")[:60]).triggered.connect(lambda _=False, x_=x_: self.open_mail(x_))
            m.addAction("Show / hide its to-dos").triggered.connect(lambda _=False: self.toggle_open(pid))
            m.addAction("Open every group").triggered.connect(lambda _=False: self.set_open_all(pid, True))
            m.addAction("Close every group").triggered.connect(lambda _=False: self.set_open_all(pid, False))
            m.addAction("Mark everything as done").triggered.connect(lambda _=False: self.mark_all(pid, "done"))
            m.addAction("Sort its to-dos (priority, then due date)").triggered.connect(lambda _=False: self.sort_kids(pid))
            m.addAction("Duplicate the project").triggered.connect(lambda _=False: self.duplicate(pid))
            m.addAction("Copy it as a checklist").triggered.connect(lambda _=False: self.copy_checklist(pid))
            m.addSeparator()
        pm = m.addMenu("Priority")
        for k, n, _c in reversed(B_PRIOS):
            pm.addAction(n).triggered.connect(lambda _=False, k=k: self._apply(pid, {"priority": k}))
        for k, n, _c in B_STATUSES:
            m.addAction("Mark as " + n).triggered.connect(lambda _=False, k=k: self._apply(pid, {"status": k}))
        m.addSeparator()
        wm = m.addMenu("Who does it")
        wm.addAction("Nobody").triggered.connect(lambda _=False: self._apply(pid, {"owner": None}))
        for em, nm in self.people():
            wm.addAction(nm or em).triggered.connect(lambda _=False, em=em: self._apply(pid, {"owner": em}))
        dm = m.addMenu("Due date")
        for lab, days in (("Today", 0), ("Tomorrow", 1), ("In a week", 7)):
            dm.addAction(lab).triggered.connect(lambda _=False, d=days: self._apply(pid, {"due": QDate.currentDate().addDays(d).toString("yyyy-MM-dd")}))
        dm.addAction("Pick a date…").triggered.connect(lambda _=False: self._pick_due(pid))
        dm.addAction("No date").triggered.connect(lambda _=False: self._apply(pid, {"due": None}))
        m.addSeparator()
        if not project:
            m.addAction("Add a sub-to-do under this").triggered.connect(lambda _=False: self.todo_prompt_add(pid))
            self._move_menu(m, [pid])
            self.move_to_project_menu(m, [pid])
            m.addAction("Make a group from this to-do...").triggered.connect(lambda _=False: self.make_group_from([pid], parent))
            m.addAction("Move up").triggered.connect(lambda _=False: self.move_pos(pid, -1))
            m.addAction("Move down").triggered.connect(lambda _=False: self.move_pos(pid, 1))
            m.addAction("Edit the notes...").triggered.connect(lambda _=False: self.edit_notes(pid, parent))
            m.addAction("Duplicate").triggered.connect(lambda _=False: self.duplicate(pid))
            m.addAction("Copy the title").triggered.connect(lambda _=False: QApplication.clipboard().setText(str((self.rows.get(pid) or {}).get("title") or "")))
            m.addAction("Turn it into a group").triggered.connect(lambda _=False: self.convert(pid))
        m.addAction("Rename").triggered.connect(lambda _=False: self.todo_rename(pid))
        m.addSeparator()
        m.addAction("Delete the project (with all its to-dos)" if project else "Delete (with everything under it)").triggered.connect(lambda _=False: self.todo_delete(pid, parent))
        m.exec(gpos)

    def _pick_due(self, pid):
        from PySide6.QtWidgets import QInputDialog
        r = self.rows.get(pid) or {}
        t, ok = QInputDialog.getText(self, "Due date", "Date (yyyy-mm-dd):", text=str(r.get("due") or QDate.currentDate().toString("yyyy-MM-dd")))
        if ok and QDate.fromString(t.strip(), "yyyy-MM-dd").isValid():
            self._apply(pid, {"due": t.strip()})

    def move(self, pid, status):
        self._apply(pid, {"status": status})
