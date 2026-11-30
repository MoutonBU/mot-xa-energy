"""The little guide in the corner of the window: a round ? button that opens a small chat. Offline notes answer first; Claude answers the rest when Online is on."""
import threading

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget)

import ai_helper
import help_topics

SUGGEST = ("Change the colours", "Send an email later", "Spell check")


class _Bridge(QObject):
    got = Signal(str, bool)


class HelpPanel(QFrame):
    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("helpPanel")
        self.setFixedSize(340, 430)
        self.setStyleSheet("#helpPanel{background:#1b1d21;border:1px solid #d8132b;border-radius:12px;}QLabel{color:#e8e8ea;}"
                           "QLineEdit{background:#121316;color:#ffffff;border:1px solid #3a3f46;border-radius:8px;padding:6px;}"
                           "QPushButton{background:#2a2e34;color:#ffffff;border:1px solid #3a3f46;border-radius:8px;padding:5px 10px;}QPushButton:hover{border-color:#d8132b;}")
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 10, 10, 10)
        top = QHBoxLayout()
        t = QLabel("<b>Guide</b>  <span style='color:#9aa0a6'>how things work</span>")
        x = QPushButton("×")
        x.setFixedWidth(30)
        x.clicked.connect(self.hide)
        top.addWidget(t, 1)
        top.addWidget(x)
        v.addLayout(top)
        self.sa = QScrollArea()
        self.sa.setWidgetResizable(True)
        self.sa.setFrameShape(QFrame.Shape.NoFrame)
        self.box = QWidget()
        self.lay = QVBoxLayout(self.box)
        self.lay.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.sa.setWidget(self.box)
        v.addWidget(self.sa, 1)
        sg = QHBoxLayout()
        for s in SUGGEST:
            b = QPushButton(s)
            b.setStyleSheet("font-size:11px;padding:3px 6px;")
            b.clicked.connect(lambda _=False, s=s: self.ask(s))
            sg.addWidget(b)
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
        self._say("Hi! Ask me how anything in the suite works.", False)

    def _say(self, text, me):
        l = QLabel(text)
        l.setWordWrap(True)
        l.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        l.setStyleSheet("background:%s;border-radius:8px;padding:7px;" % ("#3a1217" if me else "#262a2f"))
        self.lay.addWidget(l)
        self.sa.verticalScrollBar().setValue(self.sa.verticalScrollBar().maximum() + 200)
        return l

    def ask(self, q):
        q = (q or "").strip()
        if not q or self.busy is not None:
            return
        self.inp.clear()
        self._say(q, True)
        hit = help_topics.find(q)
        if hit:
            self._say("%s\n\n%s" % hit[0], False)
            return
        if not ai_helper.available():
            self._say("I do not have a note on that. Try other words, or turn Online on in Settings so I can think about it with Claude.", False)
            return
        self.busy = self._say("Thinking...", False)
        hist = list(self.hist[-6:])
        self.hist += [("user", q)]

        def work():
            try:
                self.br.got.emit(ai_helper.ask(q, hist, help_topics.all_text()), True)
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
        self.btn = QPushButton("?", win)
        self.btn.setFixedSize(40, 40)
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.setToolTip("Guide: ask how things work")
        self.btn.setStyleSheet("QPushButton{background:#d8132b;color:#ffffff;font-size:20px;font-weight:700;border-radius:20px;border:2px solid #ffffff;}QPushButton:hover{background:#ee1d36;}")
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
        self.btn.move(w - 56, h - 56)
        self.panel.move(max(8, w - 356), max(8, h - 62 - self.panel.height()))
        self.btn.raise_()

    def eventFilter(self, o, e):
        if o is self.win and e.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self.place()
        return False
