"""The little guide in the corner of the window: a round ? button that opens a small chat. Offline notes answer first; Claude answers the rest when Online is on."""
import threading

from PySide6.QtCore import QEvent, QObject, QSize, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget)

import re
import sys

import ai_helper
import help_kb
import help_topics
import help_write

SUGGEST = ("Change the colours", "Send an email later", "Spell check", "Where is Costing?")


def _icon(name, color, size):
    try:
        m = sys.modules.get("mot_xa_energy") or sys.modules.get("__main__")
        return m.icon_pixmap(name, color, size)
    except Exception:
        from PySide6.QtGui import QPixmap
        return QPixmap()


class _Bridge(QObject):
    got = Signal(str, bool)


class HelpPanel(QFrame):
    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("helpPanel")
        self.setFixedSize(360, 480)
        self.setStyleSheet("#helpPanel{background:#1b1d21;border:1px solid #d8132b;border-radius:12px;}QLabel{color:#e8e8ea;}"
                           "QLineEdit{background:#121316;color:#ffffff;border:1px solid #3a3f46;border-radius:8px;padding:6px;}"
                           "QPushButton{background:#2a2e34;color:#ffffff;border:1px solid #3a3f46;border-radius:8px;padding:5px 10px;}QPushButton:hover{border-color:#d8132b;}")
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 10, 10, 10)
        top = QHBoxLayout()
        ic = QLabel()
        ic.setPixmap(_icon("chat", "#d8132b", 22))
        t = QLabel("<b>Guide</b>  <span style='color:#9aa0a6'>works offline too</span>")
        clr = QPushButton("Clear")
        clr.setToolTip("Clear the whole chat")
        clr.clicked.connect(self.clear)
        x = QPushButton("\u00d7")
        x.setFixedWidth(30)
        x.clicked.connect(self.hide)
        top.addWidget(ic)
        top.addWidget(t, 1)
        top.addWidget(clr)
        top.addWidget(x)
        v.addLayout(top)
        self.sa = QScrollArea()
        self.sa.setWidgetResizable(True)
        self.sa.setFrameShape(QFrame.Shape.NoFrame)
        self.sa.setStyleSheet("QScrollArea{background:transparent;border:none;}")
        self.sa.viewport().setStyleSheet("background:transparent;")
        self.box = QWidget()
        self.box.setStyleSheet("background:transparent;")
        self.lay = QVBoxLayout(self.box)
        self.lay.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.sa.setWidget(self.box)
        v.addWidget(self.sa, 1)
        sg = QGridLayout()
        for i_, s in enumerate(SUGGEST):
            b = QPushButton(s)
            b.setStyleSheet("font-size:11px;padding:3px 6px;")
            b.clicked.connect(lambda _=False, s=s: self.ask(s))
            sg.addWidget(b, i_ // 2, i_ % 2)
        v.addLayout(sg)
        row = QHBoxLayout()
        self.inp = QLineEdit()
        self.inp.setPlaceholderText("Ask how something works...")
        self.inp.returnPressed.connect(lambda: self.ask(self.inp.text()))
        go = QPushButton("Ask")
        go.clicked.connect(lambda: self.ask(self.inp.text()))
        row.addWidget(self.inp, 1)
        row.addWidget(go)
        v.addLayout(row)
        self.hist = []
        self.br = _Bridge()
        self.br.got.connect(self._reply)
        self.busy = None
        self.clear()

    def _say(self, text, me):
        l = QLabel(text)
        l.setWordWrap(True)
        l.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        l.setStyleSheet("background:%s;border-radius:8px;padding:7px;" % ("#3a1217" if me else "#262a2f"))
        self.lay.addWidget(l)
        self.sa.verticalScrollBar().setValue(self.sa.verticalScrollBar().maximum() + 200)
        return l

    def clear(self):
        """Empty the chat (and what the guide remembers of it) and start again."""
        while self.lay.count():
            it = self.lay.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()
        self.hist = []
        self.busy = None
        self._say("Hi! Ask me how anything in the suite works, or where a button is. I also work without the internet. "
                  "To write: type  translate to Afrikaans: your text  or  less AI: your text.", False)

    _TR = re.compile(r"^\s*(?:translate(?: this| it)?(?: in)?\s*to|vertaal(?: dit)?\s*(?:na|in))\s+(afrikaans|english|engels)\s*[:\-]\s*(.+)$", re.I | re.S)
    _HU = re.compile(r"^\s*(?:(?:make (?:this|it) )?(?:sound )?less (?:like )?(?:ai|chatgpt)|humani[sz]e)\s*[:\-]\s*(.+)$", re.I | re.S)

    def _writing(self, q):
        """'translate to Afrikaans: ...' and 'less AI: ...' typed into the guide."""
        m = self._TR.match(q)
        if m:
            mode, body = ("af" if m.group(1).lower() == "afrikaans" else "en"), m.group(2).strip()
        else:
            m = self._HU.match(q)
            if not m:
                return None
            mode, body = "human", m.group(1).strip()
        if ai_helper.available():
            self.busy = self._say("Working on it...", False)

            def work():
                try:
                    self.br.got.emit(ai_helper.run(mode, body), False)
                except Exception as e:
                    self.br.got.emit("I could not reach the AI: %s" % e, False)
            import threading as _t
            _t.Thread(target=work, daemon=True).start()
            return True
        out, note = ai_helper.run_offline(mode, body)
        self._say("%s\n\n(%s)" % (out, note), False)
        return True

    def ask(self, q):
        q = (q or "").strip()
        if not q or self.busy is not None:
            return
        self.inp.clear()
        self._say(q, True)
        if self._writing(q):
            return
        win = self.window()
        low = q.lower()
        if re.match(r"^(where|waar|find|how do i (?:find|open|get to))\b", low):                # "where is ...": the buttons and menus that are on screen
            hits = help_kb.where_is(win, q)
            if hits:
                self._say("Found:\n" + "\n".join("%s  >  %s" % (w, l) for _s, w, l in hits), False)
                return
        top = help_topics.find(q, 1, scored_out=True)
        if top and top[0][0] >= 2:
            self._say("%s\n\n%s" % (top[0][1], top[0][2]), False)
            return
        notes = help_kb.search(q, 1)
        if top and not notes:
            self._say("%s\n\n%s" % (top[0][1], top[0][2]), False)
            return
        if notes and (not ai_helper.available() or notes[0][0] >= 7):
            sc, ver, title, text = notes[0]
            self._say("%s%s\n\n%s" % (title, (" (version %s)" % ver) if ver else "", help_kb.excerpt(text, q)), False)
            return
        hits = help_kb.where_is(win, q)
        if hits and not ai_helper.available():
            self._say("These buttons look related:\n" + "\n".join("%s  >  %s" % (w, l) for _s, w, l in hits), False)
            return
        if not ai_helper.available():
            self._say("I do not have a note on that. Try other words (for example the name of the tool or the button), or turn Online on in Tools > Online mode so I can ask Claude.", False)
            return
        self.busy = self._say("Thinking...", False)
        hist = list(self.hist[-6:])
        self.hist += [("user", q)]
        extra = "\n".join("- %s (%s)" % (t_, v_) for _s, v_, t_, _x in notes) if notes else ""

        def work():
            try:
                ctx = help_topics.all_text() + ("\nRELATED RELEASE NOTES:\n" + extra if extra else "")
                self.br.got.emit(ai_helper.ask(q, hist, ctx), True)
            except Exception as e:
                self.br.got.emit("I could not reach the AI: %s" % e, False)
        threading.Thread(target=work, daemon=True).start()

    def _reply(self, text, ok):
        if self.busy is not None:
            self.busy.setText(text)
            self.busy = None
        if ok:
            self.hist.append(("assistant", text))
        else:
            self.hist = self.hist[:-1]


class HelpBubble(QObject):
    """Sits at the bottom-right of its window and follows it when resized."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.btn = QPushButton("", win)
        from PySide6.QtGui import QIcon
        self.btn.setIcon(QIcon(_icon("chat", "#ffffff", 24)))
        self.btn.setIconSize(QSize(24, 24))
        self.btn.setFixedSize(44, 44)
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.setToolTip("Guide: ask how things work")
        self.btn.setStyleSheet("QPushButton{background:#d8132b;color:#ffffff;font-size:20px;font-weight:700;border-radius:22px;border:2px solid #ffffff;}QPushButton:hover{background:#ee1d36;}")
        self.btn.clicked.connect(self.toggle)
        self.panel = HelpPanel(win)
        self.panel.hide()
        win.installEventFilter(self)
        self.place()
        self.btn.show()
        self.btn.raise_()

    def toggle(self):
        self.panel.setVisible(not self.panel.isVisible())
        self.place()
        if self.panel.isVisible():
            self.panel.raise_()
            self.panel.inp.setFocus()

    def place(self):
        w, h = self.win.width(), self.win.height()
        self.btn.move(w - 60, h - 60)
        self.panel.move(max(8, w - 376), max(8, h - 68 - self.panel.height()))
        self.btn.raise_()

    def eventFilter(self, o, e):
        if o is self.win and e.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self.place()
        return False
