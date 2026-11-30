"""Simple view: for a first-time user the tools show what to DO (the buttons and the plan) and tuck the technical settings behind a 'More settings' button in each section.
Nothing is removed or reset: the settings still exist and keep their values, they are just out of sight until asked for. One switch in the Appearance menu turns it off for everyone who knows the program.
Also a right-click 'What is this?' on buttons and tick boxes, with a shortcut to ask the guide."""
import re
import sys

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import (QAbstractButton, QAbstractItemView, QAbstractSpinBox, QCheckBox, QComboBox, QDoubleSpinBox, QGroupBox, QLabel, QLayout, QLineEdit, QMenu, QPushButton, QRadioButton,
                               QSlider, QSpinBox, QTextEdit, QVBoxLayout, QWidget, QApplication)

_INPUTS = (QSpinBox, QDoubleSpinBox, QComboBox, QCheckBox, QLineEdit, QSlider, QRadioButton)


def _mod():
    return sys.modules.get("mot_xa_energy") or sys.modules.get("__main__")


def on():
    try:
        return bool(_mod().SETTINGS.get("simple_view", True))
    except Exception:
        return True


def _walk(item):
    """Every widget inside a layout item (a widget, or a layout and everything in it)."""
    out = []
    w = item.widget()
    if w is not None:
        out.append(w)
        for c in w.findChildren(QWidget):
            out.append(c)
    lay = item.layout()
    if lay is not None:
        for i in range(lay.count()):
            out += _walk(lay.itemAt(i))
    return out


def _is_button(w):
    return isinstance(w, QAbstractButton) and not isinstance(w, (QCheckBox, QRadioButton))


def _in_combo(w):
    """A drop-down list carries its own hidden list view: that is not a table on the page."""
    p = w.parent()
    while p is not None:
        if isinstance(p, (QComboBox, QAbstractSpinBox)):
            return True
        p = p.parent()
    return False


_ADV_BUTTONS = ("contour", "snap ")                    # terrain tuning: not for a first plan


def is_advanced(item):
    """A row of settings (labels with number boxes, lists and ticks) and nothing to press: advanced. Buttons, plans, tables and plain text stay."""
    ws = _walk(item)
    if not ws:
        return False
    if any(w.property("simple_keep") for w in ws):
        return False
    w0 = item.widget()
    if isinstance(w0, QPushButton) and any(k in (w0.text() or "").lower() for k in _ADV_BUTTONS):
        return True
    if any(_is_button(w) or (isinstance(w, (QAbstractItemView, QTextEdit)) and not _in_combo(w)) for w in ws):
        return False
    if item.widget() is not None and type(item.widget()).__name__ in ("PlanView", "ParkView", "ServicesView"):
        return False
    return any(isinstance(w, _INPUTS) for w in ws)


def _hide(item, hide, rec):
    for w in _walk(item):
        if hide:
            w.__dict__["_sv_hold"] = True                   # if the tool shows it again by itself, the filter below hides it again
            if w.isVisible() or not w.isHidden():
                if w not in rec:
                    rec.append(w)
                w.setVisible(False)
        else:
            w.__dict__["_sv_hold"] = False
            if w in rec:
                w.setVisible(True)


class _Group:
    def __init__(self, box, adv):
        self.box, self.adv, self.hidden = box, adv, []
        self.open = False
        self.btn = QPushButton()
        self.btn.setFlat(True)
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.setProperty("simple_keep", True)
        self.btn.setStyleSheet("QPushButton{text-align:left;padding:4px 2px;font-weight:600;border:none;background:transparent;}QPushButton:hover{text-decoration:underline;}")
        self.btn.clicked.connect(self.toggle)
        box.layout().addWidget(self.btn)
        self.snap = self._snapshot()                       # the values as the tool first built them: its recommended settings
        self.rst = QPushButton("↺ Use the recommended settings")
        self.rst.setFlat(True)
        self.rst.setCursor(Qt.CursorShape.PointingHandCursor)
        self.rst.setProperty("simple_keep", True)
        self.rst.setStyleSheet("QPushButton{text-align:left;padding:4px 2px;border:none;background:transparent;}QPushButton:hover{text-decoration:underline;}")
        self.rst.setToolTip("Puts every technical setting of this section back to the value the program recommends.")
        self.rst.clicked.connect(self.reset)
        box.layout().addWidget(self.rst)
        self.refresh()

    def _inputs(self):
        out = []
        for it in self.adv:
            out += [w for w in _walk(it) if isinstance(w, _INPUTS) and not _in_combo(w)]
        return out

    def _snapshot(self):
        snap = []
        for w in self._inputs():
            try:
                if isinstance(w, QCheckBox) or isinstance(w, QRadioButton):
                    snap.append((w, w.isChecked()))
                elif isinstance(w, QComboBox):
                    snap.append((w, w.currentIndex()))
                elif isinstance(w, QLineEdit):
                    snap.append((w, w.text()))
                else:
                    snap.append((w, w.value()))
            except Exception:
                pass
        return snap

    def reset(self):
        for w, v in self.snap:
            try:
                if isinstance(w, (QCheckBox, QRadioButton)):
                    w.setChecked(v)
                elif isinstance(w, QComboBox):
                    w.setCurrentIndex(v)
                elif isinstance(w, QLineEdit):
                    w.setText(v)
                else:
                    w.setValue(v)
            except Exception:
                pass

    def key(self):
        return "%s|%s" % (type(self.box.window()).__name__, self.box.title())

    def toggle(self):
        self.open = not self.open
        self.refresh()

    def refresh(self):
        simple = on()
        show_adv = (not simple) or self.open
        for it in self.adv:
            _hide(it, not show_adv, self.hidden)
        if show_adv:
            self.hidden.clear()
        self.btn.setVisible(simple)
        self.rst.setVisible(simple and self.open and bool(self.snap))
        self.btn.setText(("▾ Fewer settings" if self.open else "▸ More settings (%d)" % len(self.adv)))
        self.btn.setToolTip("These are the technical settings of this section. The program works with sensible values if you never open them.")


def _leaves(lay, out):
    """The separate pieces of a section, going into nested rows: a piece is a widget, or a row that holds only one kind of thing."""
    for i in range(lay.count()):
        it = lay.itemAt(i)
        sub = it.layout()
        if sub is None:
            out.append(it)
            continue
        ws = _walk(it)
        has_btn = any(_is_button(w) for w in ws)
        has_in = any(isinstance(w, _INPUTS) for w in ws)
        if has_btn and has_in:                            # a row of buttons and settings mixed: look at each piece
            inner = []
            _leaves(sub, inner)
            out += inner
        else:
            out.append(it)
    return out


def _scan(box):
    lay = box.layout()
    if not isinstance(lay, QVBoxLayout):
        return []
    return [it for it in _leaves(lay, []) if is_advanced(it)]


def _eligible(box):
    p = box.parent()
    while p is not None:
        if getattr(p, "SIMPLE_VIEW", False):
            return True
        p = p.parent()
    return False


def apply(root):
    """Dress every section of the simple-view tools under root (safe to call again and again)."""
    for box in root.findChildren(QGroupBox):
        if box.objectName() != "xaGroup" or not _eligible(box):
            continue
        g = box.__dict__.get("_sv")
        if g is None:
            adv = _scan(box)
            if len(adv) < 2:                              # one lone setting is not worth a button
                box._sv = False
                continue
            box._sv = _Group(box, adv)
        elif g is not False:
            g.refresh()


def set_simple(win, value):
    m = _mod()
    m.SETTINGS["simple_view"] = bool(value)
    m.save_settings()
    apply(win)


# ---------------------------------------------------------------- right-click: what is this?
def _plain(t):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t or "")).strip()


def _wrap(t, n=64):
    words, line, out = t.split(), "", []
    for w in words:
        if len(line) + len(w) + 1 > n and line:
            out.append(line)
            line = w
        else:
            line = (line + " " + w).strip()
    return out + ([line] if line else [])


class ContextHelp(QObject):
    """Right-click a button, tick box or section title: what it does, and a shortcut to the guide."""

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.Type.Show:
            if obj.__dict__.get("_sv_hold") and on():
                QTimer.singleShot(0, obj.hide)
            return False
        if t != QEvent.Type.ContextMenu:
            return False
        if not isinstance(obj, (QPushButton, QCheckBox, QRadioButton, QGroupBox)):
            return False
        try:
            if obj.contextMenuPolicy() not in (Qt.ContextMenuPolicy.DefaultContextMenu, Qt.ContextMenuPolicy.NoContextMenu) or obj.actions():
                return False
            if type(obj).contextMenuEvent is not QWidget.contextMenuEvent and type(obj).contextMenuEvent is not QPushButton.contextMenuEvent:
                return False
            if obj.window().__class__.__name__ in ("QMenu",):
                return False
        except Exception:
            return False
        label = _plain(obj.title() if isinstance(obj, QGroupBox) else obj.text()).replace("&&", "&").replace("&", "")
        tip = _plain(obj.toolTip())
        if not label and not tip:
            return False
        m = QMenu(obj)
        head = m.addAction(label or "This control")
        head.setEnabled(False)
        for ln in _wrap(tip or "No description yet. Ask the guide: it can look it up."):
            a = m.addAction(ln)
            a.setEnabled(False)
        m.addSeparator()
        ask = m.addAction("Ask the guide about this")
        box = obj if isinstance(obj, QGroupBox) else None
        p = obj.parent()
        while box is None and p is not None:
            if isinstance(p, QGroupBox) and p.objectName() == "xaGroup":
                box = p
            p = p.parent()
        g = box.__dict__.get("_sv") if box is not None else None
        tog = None
        if g:
            tog = m.addAction("Hide the technical settings of this section" if (g.open or not on()) else "Show the technical settings of this section")
        sv = m.addAction("Simple view is on: switch it off (show everything)" if on() else "Switch Simple view on (hide technical settings)")
        pick = _run_menu(m, ev.globalPos())
        if pick is None:
            return True
        if pick is ask:
            try:
                win = obj.window()
                hb = getattr(win, "_help", None)
                if hb is not None:
                    hb.panel.show()
                    hb.place()
                    hb.panel.raise_()
                    hb.panel.ask("what does %s do" % (label or "this"))
            except Exception:
                pass
        elif pick is tog and g:
            if not on():
                set_simple(obj.window(), True)
            else:
                g.toggle()
        elif pick is sv:
            set_simple(obj.window(), not on())
        return True


def _run_menu(m, pos):
    return m.exec(pos)


_FILTER = []


# Tabs that are set-and-go tools (settings can run quietly behind the scenes). Form-filling tabs
# (Invoicing, Orders, Mail, Projects, Costing, Drawing register) keep every field in view.
_TOOL_TABS = ("energy", "coverage", "detail", "sans", "site and areas", "light", "start")


def _mark_tools(win):
    tabs = getattr(win, "main_tabs", None)
    if tabs is None:
        return
    for i in range(tabs.count()):
        t = tabs.tabText(i).replace("&&", "&").lower()
        pg = tabs.widget(i)
        if pg is not None and any(k in t for k in _TOOL_TABS):
            pg.SIMPLE_VIEW = True


def install(win):
    """Once, at start: the right-click help, and the simple view on every page as it opens."""
    app = QApplication.instance()
    if not _FILTER:
        f = ContextHelp(app)
        app.installEventFilter(f)
        _FILTER.append(f)
    _mark_tools(win)
    apply(win)
    try:
        win.main_tabs.currentChanged.connect(lambda _i: QTimer.singleShot(0, lambda: apply(win)))
    except Exception:
        pass
