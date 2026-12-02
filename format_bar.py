"""A Gmail-style formatting bar for the message box: font, size, bold, italic, underline, colour, highlight, alignment,
numbered and bullet lists, indent, quote, strike-through, link, emoji and clear formatting."""
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QColor, QFont, QTextCharFormat, QTextCursor, QTextListFormat, QTextBlockFormat, QPixmap, QIcon
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QToolButton, QFontComboBox, QComboBox, QMenu, QInputDialog, QFrame,
                               QGridLayout, QWidgetAction, QColorDialog, QApplication)

COLORS = [("Black", "#202124"), ("Red", "#d93025"), ("Orange", "#e8710a"), ("Green", "#188038"), ("Blue", "#1a73e8"),
          ("Purple", "#9334e6"), ("Grey", "#5f6368")]
MARKS = [("Yellow", "#fff475"), ("Green", "#ccff90"), ("Blue", "#a7ffeb"), ("Pink", "#fdcfe8"), ("Orange", "#ffd180"), ("No highlight", "")]
EMOJI = ("😀 😁 😂 🤣 😊 😍 😘 😎 🤔 😅 😉 🙂 🙏 👍 👎 👏 🙌 💪 👌 ✌️ 🤝 👋 ❤️ 🔥 ⭐ ✅ ❌ ⚠️ ❗ ❓ 📎 📅 📞 📧 📐 🏠 🏗️ 🔑 💡 🎉 "
         "🌞 ☕ 🚀 📌 📝 📁 🕒 ✔️ ➡️ 🙈 😢 😮 😴 🤗 😬 🙄").split()
SIZES = ["8", "9", "10", "11", "12", "14", "16", "18", "20", "24", "28", "36"]


def _btn(text, tip, fn, checkable=False, bold=False, italic=False, underline=False, strike=False):
    b = QToolButton()
    b.setText(text)
    b.setToolTip(tip)
    b.setCheckable(checkable)
    b.setAutoRaise(True)
    b.setFocusPolicy(Qt.FocusPolicy.NoFocus)                 # keep the cursor in the message while clicking
    f = b.font()
    f.setBold(bold)
    f.setItalic(italic)
    f.setUnderline(underline)
    f.setStrikeOut(strike)
    if f.pointSizeF() > 0:
        f.setPointSizeF(f.pointSizeF() + 3)                  # larger, easier to see and hit
    b.setFont(f)
    b.setMinimumSize(38, 36)
    b.clicked.connect(lambda *_: fn())
    return b


class FormatBar(QWidget):
    def __init__(self, editor, parent=None):
        super().__init__(parent)
        self.ed = editor
        h = QHBoxLayout(self)
        h.setContentsMargins(4, 2, 4, 2)
        h.setSpacing(3)
        self.font_box = QFontComboBox()
        self.font_box.setMaximumWidth(150)
        self.font_box.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.font_box.setToolTip("Font")
        self.font_box.setMinimumHeight(36)
        self.font_box.textActivated.connect(self._font)
        h.addWidget(self.font_box)
        self.size_box = QComboBox()
        self.size_box.addItems(SIZES)
        self.size_box.setToolTip("Text size")
        self.size_box.setMinimumHeight(36)
        self.size_box.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.size_box.textActivated.connect(self._size)
        h.addWidget(self.size_box)
        self.b_bold = _btn("B", "Bold (Ctrl+B)", self.bold, True, bold=True)
        self.b_ital = _btn("I", "Italic (Ctrl+I)", self.italic, True, italic=True)
        self.b_und = _btn("U", "Underline (Ctrl+U)", self.underline, True, underline=True)
        self.b_strike = _btn("S", "Strike-through", self.strike, True, strike=True)
        for b in (self.b_bold, self.b_ital, self.b_und, self.b_strike):
            h.addWidget(b)
        self.b_col = _btn("A", "Text colour", lambda: None)
        self.b_col.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.b_col.setMenu(self._palette_menu(COLORS, self.color, True))
        self.b_col.setStyleSheet("QToolButton{font-weight:700;border-bottom:3px solid #d93025;}QToolButton::menu-indicator{image:none;}")
        h.addWidget(self.b_col)
        self.b_mark = _btn("🖍", "Highlight: marks the text as important", lambda: None)
        self.b_mark.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.b_mark.setMenu(self._palette_menu(MARKS, self.mark, False))
        self.b_mark.setStyleSheet("QToolButton::menu-indicator{image:none;}")
        h.addWidget(self.b_mark)
        h.addWidget(self._sep())
        self.b_left = _btn("⯇", "Align left", lambda: self.align(Qt.AlignmentFlag.AlignLeft))
        self.b_mid = _btn("≡", "Centre", lambda: self.align(Qt.AlignmentFlag.AlignHCenter))
        self.b_right = _btn("⯈", "Align right", lambda: self.align(Qt.AlignmentFlag.AlignRight))
        for b in (self.b_left, self.b_mid, self.b_right):
            h.addWidget(b)
        h.addWidget(self._sep())
        self.b_num = _btn("1 2 3", "Numbered list: 1, 2, 3 (press Enter for the next number)", lambda: self.list(QTextListFormat.Style.ListDecimal))
        self.b_bul = _btn("• • •", "Bullet points (press Enter for the next bullet)", lambda: self.list(QTextListFormat.Style.ListDisc))
        self.b_out = _btn("⇤", "Decrease indent", lambda: self.indent(-1))
        self.b_in = _btn("⇥", "Increase indent (also makes a sub-point in a list)", lambda: self.indent(1))
        self.b_quote = _btn("❝", "Quote", self.quote)
        for b in (self.b_num, self.b_bul, self.b_out, self.b_in, self.b_quote):
            h.addWidget(b)
        h.addWidget(self._sep())
        h.addWidget(_btn("🔗", "Add a link to the selected text", self.link))
        self.b_emo = _btn("😊", "Emoji", lambda: None)
        self.b_emo.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.b_emo.setMenu(self._emoji_menu())
        self.b_emo.setStyleSheet("QToolButton::menu-indicator{image:none;}")
        h.addWidget(self.b_emo)
        h.addWidget(_btn("Tx", "Clear formatting", self.clear))
        h.addStretch(1)
        editor.currentCharFormatChanged.connect(self._sync)
        editor.cursorPositionChanged.connect(self._sync)
        self._sync()

    # ---- helpers
    def _sep(self):
        f = QFrame()
        f.setFrameShape(QFrame.Shape.VLine)
        f.setStyleSheet("color:#8a9099;")
        return f

    def _merge(self, fmt):
        c = self.ed.textCursor()
        if not c.hasSelection():
            c.select(QTextCursor.SelectionType.WordUnderCursor) if False else None
        c.mergeCharFormat(fmt)
        self.ed.mergeCurrentCharFormat(fmt)
        self.ed.setFocus()

    def _palette_menu(self, items, fn, with_custom):
        m = QMenu(self)
        for name, col in items:
            a = m.addAction(name)
            if col:
                pm = QPixmap(14, 14)
                pm.fill(QColor(col))
                a.setIcon(QIcon(pm))
            a.triggered.connect(lambda _=False, c=col: fn(c))
        if with_custom:
            m.addSeparator()
            m.addAction("More colours...").triggered.connect(lambda: self._custom(fn))
        return m

    def _custom(self, fn):
        c = QColorDialog.getColor(QColor("#202124"), self, "Choose a colour")
        if c.isValid():
            fn(c.name())

    def _emoji_menu(self):
        m = QMenu(self)
        w = QWidget()
        g = QGridLayout(w)
        g.setContentsMargins(6, 6, 6, 6)
        g.setSpacing(0)
        for i, e in enumerate(EMOJI):
            b = QToolButton()
            b.setText(e)
            b.setAutoRaise(True)
            f = b.font()
            f.setPointSize(15)
            b.setFont(f)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda _=False, t=e, mm=m: (self.emoji(t), mm.close()))
            g.addWidget(b, i // 10, i % 10)
        wa = QWidgetAction(m)
        wa.setDefaultWidget(w)
        m.addAction(wa)
        return m

    # ---- actions
    def bold(self):
        f = QTextCharFormat()
        f.setFontWeight(QFont.Weight.Normal if self.ed.fontWeight() > 500 else QFont.Weight.Bold)
        self._merge(f)

    def italic(self):
        f = QTextCharFormat()
        f.setFontItalic(not self.ed.fontItalic())
        self._merge(f)

    def underline(self):
        f = QTextCharFormat()
        f.setFontUnderline(not self.ed.fontUnderline())
        self._merge(f)

    def strike(self):
        f = QTextCharFormat()
        f.setFontStrikeOut(not self.ed.currentCharFormat().fontStrikeOut())
        self._merge(f)

    def _font(self, name):
        f = QTextCharFormat()
        f.setFontFamilies([name])
        self._merge(f)

    def _size(self, txt):
        try:
            f = QTextCharFormat()
            f.setFontPointSize(float(txt))
            self._merge(f)
        except ValueError:
            pass

    def color(self, col):
        f = QTextCharFormat()
        f.setForeground(QColor(col))
        self._merge(f)
        self.b_col.setStyleSheet("QToolButton{font-weight:700;border-bottom:3px solid %s;}QToolButton::menu-indicator{image:none;}" % col)

    def mark(self, col):
        f = QTextCharFormat()
        if col:
            f.setBackground(QColor(col))
            f.setForeground(QColor("#202124"))               # dark letters stay readable on the marker colour
        else:
            f.setBackground(Qt.GlobalColor.transparent)
            f.clearBackground()
        self._merge(f)

    def align(self, a):
        self.ed.setAlignment(a)
        self.ed.setFocus()

    def list(self, style):
        c = self.ed.textCursor()
        cur = c.currentList()
        c.beginEditBlock()
        if cur is not None and cur.format().style() == style:
            bf = QTextBlockFormat()
            bf.setIndent(0)
            blk = c.block()
            cur.remove(blk)
            c.setBlockFormat(bf)
        else:
            lf = QTextListFormat()
            lf.setStyle(style)
            lf.setIndent(max(1, cur.format().indent() if cur is not None else 1))
            c.createList(lf)
        c.endEditBlock()
        self.ed.setTextCursor(c)
        self.ed.setFocus()

    def indent(self, d):
        c = self.ed.textCursor()
        cur = c.currentList()
        c.beginEditBlock()
        if cur is not None:
            lf = cur.format()
            n = max(1, lf.indent() + d)
            if d > 0 or lf.indent() > 1:
                nf = QTextListFormat(lf)
                nf.setIndent(n)
                if d > 0:
                    nf.setStyle(QTextListFormat.Style.ListCircle if lf.style() == QTextListFormat.Style.ListDisc else
                                (QTextListFormat.Style.ListLowerAlpha if lf.style() == QTextListFormat.Style.ListDecimal else lf.style()))
                else:
                    nf.setStyle(QTextListFormat.Style.ListDisc if lf.style() in (QTextListFormat.Style.ListCircle, QTextListFormat.Style.ListSquare) else
                                (QTextListFormat.Style.ListDecimal if lf.style() == QTextListFormat.Style.ListLowerAlpha else lf.style()))
                c.createList(nf)                              # moves just this point to the deeper (or shallower) level
        else:
            bf = c.blockFormat()
            bf.setIndent(max(0, bf.indent() + d))
            c.setBlockFormat(bf)
        c.endEditBlock()
        self.ed.setTextCursor(c)
        self.ed.setFocus()

    def quote(self):
        c = self.ed.textCursor()
        bf = c.blockFormat()
        on = bf.leftMargin() > 0
        bf.setLeftMargin(0 if on else 24)
        bf.setProperty(QTextBlockFormat.Property.BlockQuoteLevel if hasattr(QTextBlockFormat.Property, "BlockQuoteLevel") else 0x1070, 0 if on else 1)
        c.setBlockFormat(bf)
        self.ed.setFocus()

    def link(self):
        c = self.ed.textCursor()
        url, ok = QInputDialog.getText(self, "Add a link", "Web address:", text="https://")
        if not ok or not url.strip() or url.strip() == "https://":
            return
        url = url.strip()
        f = QTextCharFormat()
        f.setAnchor(True)
        f.setAnchorHref(url)
        f.setForeground(QColor("#1a73e8"))
        f.setFontUnderline(True)
        if c.hasSelection():
            c.mergeCharFormat(f)
        else:
            c.insertText(url, f)
        self.ed.setTextCursor(c)
        self.ed.setFocus()

    def emoji(self, t):
        self.ed.textCursor().insertText(t)
        self.ed.setFocus()

    def clear(self):
        c = self.ed.textCursor()
        if c.hasSelection():
            f = QTextCharFormat()
            f.setFontWeight(QFont.Weight.Normal)
            f.setFontItalic(False)
            f.setFontUnderline(False)
            f.setFontStrikeOut(False)
            f.clearBackground()
            f.clearForeground()
            c.setCharFormat(f)
        self.ed.setFocus()

    def _sync(self, *_):
        e = self.ed
        for b, on in ((self.b_bold, e.fontWeight() > 500), (self.b_ital, e.fontItalic()), (self.b_und, e.fontUnderline()),
                      (self.b_strike, e.currentCharFormat().fontStrikeOut())):
            b.blockSignals(True)
            b.setChecked(bool(on))
            b.blockSignals(False)
        ps = e.fontPointSize()
        if ps > 0:
            self.size_box.blockSignals(True)
            self.size_box.setCurrentText(str(int(ps)) if ps == int(ps) else str(ps))
            self.size_box.blockSignals(False)
        cl = e.textCursor().currentList()
        self.b_num.setChecked(bool(cl and cl.format().style() == QTextListFormat.Style.ListDecimal))
        self.b_bul.setChecked(bool(cl and cl.format().style() == QTextListFormat.Style.ListDisc))
