"""Email address boxes with 'pebbles' (chips), like Gmail: every address becomes a rounded pebble with a round initial and an x to remove it.

Type an address and press comma, semicolon, Enter or Tab (or click elsewhere) and it becomes a pebble; pasting several at once makes several.
Backspace in the empty box removes the last pebble; double-click a pebble to change it. A pebble that is not a valid address has a red edge.
AddressChips behaves like the QLineEdit it replaces: text() gives 'a@b.com, c@d.com', setText() fills it, textChanged fires."""
import hashlib
import re

from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QFrame, QLabel, QLayout, QLineEdit, QSizePolicy, QToolButton, QWidget, QHBoxLayout

_EMAIL = re.compile(r"^[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]{2,}$")
_COLS = ["#d8132b", "#2e86de", "#16a085", "#8e44ad", "#d35400", "#2c3e50", "#c0392b", "#27ae60", "#7f8c8d", "#b9770e"]


def split_addresses(t):
    return [a.strip() for a in re.split(r"[;,\n]", t or "") if a.strip()]


def bare(addr):
    m = re.search(r"<([^>]+)>", addr or "")
    return (m.group(1) if m else (addr or "")).strip()


def name_of(addr):
    """the name to show: 'Name <a@b>' -> Name; a known contact -> its name; else the address"""
    m = re.match(r'^\s*"?([^"<]+?)"?\s*<[^>]+>\s*$', addr or "")
    if m and m.group(1).strip():
        return m.group(1).strip()
    a = bare(addr).lower()
    try:
        import contacts
        for n, ad in list(contacts._state.get("google") or []) + list(contacts._state.get("local") or []):
            if ad and ad.lower() == a and n and n.strip() and n.strip().lower() != a:
                return n.strip()
    except Exception:
        pass
    return bare(addr)


def valid(addr):
    return bool(_EMAIL.match(bare(addr)))


class _Flow(QLayout):
    """Items left to right, wrapping onto the next line (the Qt flow layout)."""

    def __init__(self, parent=None, sp=4):
        super().__init__(parent)
        self.items, self.sp = [], sp
        self.setContentsMargins(4, 3, 4, 3)

    def addItem(self, it):
        self.items.append(it)

    def count(self):
        return len(self.items)

    def itemAt(self, i):
        return self.items[i] if 0 <= i < len(self.items) else None

    def takeAt(self, i):
        return self.items.pop(i) if 0 <= i < len(self.items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._do(QRect(0, 0, w, 0), True)

    def setGeometry(self, r):
        super().setGeometry(r)
        self._do(r, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        s = QSize()
        for it in self.items:
            s = s.expandedTo(it.minimumSize())
        m = self.contentsMargins()
        return s + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _do(self, r, test):
        m = self.contentsMargins()
        x, y, lh = r.x() + m.left(), r.y() + m.top(), 0
        right = r.right() - m.right()
        for i, it in enumerate(self.items):
            hint = it.sizeHint()
            last = i == len(self.items) - 1
            w = hint.width()
            if last:                                                   # the typing box takes the rest of the line (at least 120 px)
                w = max(80, right - x + 1)
                if right - x + 1 < 80 and x > r.x() + m.left():
                    x, y, lh = r.x() + m.left(), y + lh + self.sp, 0
                    w = right - x + 1
            elif x + w - 1 > right and x > r.x() + m.left():
                x, y, lh = r.x() + m.left(), y + lh + self.sp, 0
            if not test:
                it.setGeometry(QRect(QPoint(x, y), QSize(w, hint.height())))
            x += w + self.sp
            lh = max(lh, hint.height())
        return y + lh - r.y() + m.bottom()


class Chip(QFrame):
    removed = Signal(object)
    edit_me = Signal(object)

    def __init__(self, addr, dark, parent=None):
        super().__init__(parent)
        self.addr = addr.strip()
        ok = valid(self.addr)
        nm = name_of(self.addr)
        h = QHBoxLayout(self)
        h.setContentsMargins(3, 2, 4, 2)
        h.setSpacing(5)
        av = QLabel((nm[:1] or "?").upper())
        av.setFixedSize(20, 20)
        av.setAlignment(Qt.AlignmentFlag.AlignCenter)
        col = _COLS[int(hashlib.md5(bare(self.addr).lower().encode()).hexdigest(), 16) % len(_COLS)]
        av.setStyleSheet("background:%s;color:#ffffff;border-radius:10px;font-weight:700;font-size:11px;" % col)
        h.addWidget(av)
        lab = QLabel(nm)
        lab.setStyleSheet("background:transparent;border:none;")
        h.addWidget(lab)
        x = QToolButton()
        x.setText("✕")
        x.setCursor(Qt.CursorShape.PointingHandCursor)
        x.setToolTip("Remove " + bare(self.addr))
        x.setAutoRaise(True)
        x.setFixedSize(18, 18)
        x.clicked.connect(lambda: self.removed.emit(self))
        h.addWidget(x)
        fg = "#eceef0" if dark else "#1c1f23"
        bg = "#2a2e34" if dark else "#ffffff"
        edge = "#e0243a" if not ok else ("#4a4f57" if dark else "#9aa0a8")
        self.setObjectName("chip")
        self.setStyleSheet("#chip{background:%s;border:1px solid %s;border-radius:13px;} QLabel{color:%s;} QToolButton{color:%s;border:none;background:transparent;font-size:11px;}"
                           "QToolButton:hover{color:#e0243a;}" % (bg, edge, fg, fg))
        self.setToolTip(self.addr if ok else "%s - this does not look like an email address (double-click to change it)" % self.addr)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def mouseDoubleClickEvent(self, e):
        self.edit_me.emit(self)


class _Edit(QLineEdit):
    back_empty = Signal()
    commit = Signal()

    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key.Key_Backspace and not self.text() and not self.hasSelectedText():
            self.back_empty.emit()
            return
        c = self.completer()
        popup_on = c is not None and c.popup() is not None and c.popup().isVisible()
        if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not popup_on and self.text().strip():
            self.commit.emit()
            return
        if k == Qt.Key.Key_Tab and self.text().strip() and not popup_on:
            self.commit.emit()
        super().keyPressEvent(e)

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        c = self.completer()
        if c is not None and c.popup() is not None and c.popup().isVisible():
            return
        QTimer.singleShot(0, self.commit.emit)


class AddressChips(QFrame):
    """A To / Cc / Bcc box with pebbles. Same use as a QLineEdit: text(), setText(), textChanged, setPlaceholderText()."""
    textChanged = Signal(str)
    editingFinished = Signal()

    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self.chips = []
        self._busy = False
        self._min_rows_h = 0
        self.setObjectName("chipbox")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.flow = _Flow(self)
        self.edit = _Edit(self)
        self.edit.setFrame(False)
        self.edit.setStyleSheet("background:transparent;border:none;")
        self.edit.setMinimumHeight(24)
        self.flow.addWidget(self.edit)
        self.edit.textChanged.connect(self._typed)
        self.edit.commit.connect(self._commit)
        self.edit.back_empty.connect(self._back)
        self.edit.editingFinished.connect(self.editingFinished.emit)
        self._restyle()
        if text:
            self.setText(text)

    # ---- look
    def _dark(self):
        return self.palette().color(QPalette.ColorRole.Window).lightness() < 128

    def _restyle(self):
        d = self._dark()
        if getattr(self, "_was", None) == d:
            return
        self._was = d
        self.setStyleSheet("#chipbox{background:%s;border:1px solid %s;border-radius:6px;}" % (("#1b1d21", "#3a3f46") if d else ("#ffffff", "#c9ccd2")))

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == e.Type.PaletteChange:                           # light / dark switched
            self._restyle()

    def mousePressEvent(self, e):
        self.edit.setFocus()
        super().mousePressEvent(e)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self.flow.heightForWidth(w)

    def _grow(self):
        """The box opens downwards as pebbles are added (never sideways): it always reserves the height of its rows."""
        try:
            h = max(self._min_rows_h, self.flow.heightForWidth(max(200, self.width())))
            if self.minimumHeight() != h:
                self.setMinimumHeight(h)
            self.updateGeometry()
            p = self.parentWidget()
            if p is not None and p.layout() is not None:
                p.layout().invalidate()
                p.layout().activate()
        except Exception:
            pass

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._grow()

    def set_min_rows(self, n):
        """At least n rows tall from the start (room to paste a list of people)."""
        self._min_rows_h = 30 * max(1, n) + 4
        self._grow()

    def sizeHint(self):
        return QSize(300, self.flow.heightForWidth(max(200, self.width())))

    def minimumSizeHint(self):
        return QSize(120, 30)

    # ---- the QLineEdit-like part
    def text(self):
        out = [c.addr for c in self.chips]
        t = self.edit.text().strip()
        if t:
            out += split_addresses(t)
        return ", ".join(out)

    def addresses(self):
        return split_addresses(self.text())

    def setText(self, t):
        self._busy = True
        try:
            for c in list(self.chips):
                self._remove(c, quiet=True)
            self.edit.clear()
            for a in split_addresses(t):
                self._add(a)
        finally:
            self._busy = False
        self._changed()

    def clear(self):
        self.setText("")

    def setPlaceholderText(self, t):
        self.edit.setPlaceholderText(t)

    def placeholderText(self):
        return self.edit.placeholderText()

    def setFocus(self, *a):
        self.edit.setFocus(*a)

    def setReadOnly(self, on):
        self.edit.setReadOnly(on)

    def setToolTip(self, t):
        super().setToolTip(t)
        self.edit.setToolTip(t)

    def setCompleter(self, c):
        self.edit.setCompleter(c)

    def completer(self):
        return self.edit.completer()

    def contacts(self, get_M):
        """the contact autocomplete (a picked contact becomes a pebble at once)"""
        try:
            import contacts
            contacts.attach(self.edit, get_M)
            c = self.edit.completer()
            if c is not None:
                c.activated.connect(lambda *_: QTimer.singleShot(0, self._commit))
        except Exception:
            pass

    # ---- pebbles
    def _add(self, addr):
        addr = addr.strip()
        if not addr:
            return
        if any(bare(c.addr).lower() == bare(addr).lower() for c in self.chips):
            return                                                     # already there
        c = Chip(addr, self._dark(), self)
        c.removed.connect(lambda ch: (self._remove(ch), self.edit.setFocus()))
        c.edit_me.connect(self._edit_chip)
        # the pebble goes in front of the typing box
        self.flow.takeAt(self.flow.count() - 1)
        self.flow.addWidget(c)
        self.flow.addWidget(self.edit)
        c.show()
        self.chips.append(c)
        self.updateGeometry()
        self._grow()

    def _remove(self, c, quiet=False):
        if c in self.chips:
            self.chips.remove(c)
            for i in range(self.flow.count()):
                it = self.flow.itemAt(i)
                if it is not None and it.widget() is c:
                    self.flow.takeAt(i)
                    break
            c.hide()
            c.deleteLater()
            self.updateGeometry()
            self._grow()
            if not quiet:
                self._changed()

    def _edit_chip(self, c):
        a = c.addr
        self._remove(c, quiet=True)
        self._commit()
        self.edit.setText(a)
        self.edit.setFocus()
        self.edit.selectAll()

    def _back(self):
        if self.chips:
            self._remove(self.chips[-1])

    def _commit(self):
        t = self.edit.text()
        parts = split_addresses(t)
        if not parts:
            return
        self._busy = True
        try:
            self.edit.clear()
            for a in parts:
                self._add(a)
        finally:
            self._busy = False
        self._changed()

    def _typed(self, t):
        if self._busy:
            return
        if "@" in t and len(re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", t)) >= 2 and not re.search(r"[;,\n]", t):
            t = "; ".join(re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", t)) + ";"         # several addresses pasted with spaces or tabs between them
        if re.search(r"[;,\n]", t):                                     # a separator typed or several addresses pasted
            parts = re.split(r"[;,\n]", t)
            rest = parts[-1]
            self._busy = True
            try:
                for a in parts[:-1]:
                    if a.strip():
                        self._add(a)
                self.edit.setText(rest.lstrip())
            finally:
                self._busy = False
        self._changed()

    def _changed(self):
        if not self._busy:
            self.textChanged.emit(self.text())
