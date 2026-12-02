"""The program's own PDF reader with note tools: read a PDF from an email (or any PDF), mark it up (pen, marker, box, circle, arrow, text), save the marked-up copy
and send it back. The marks are written into the PDF as real annotations, so the copy opens in any PDF reader. No Adobe needed.

Uses PyMuPDF (already in the program) and the program's picture mark-up canvas (register_ext.MarkupCanvas), one page at a time."""
import os
import re

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QScrollArea,
                               QSpinBox, QVBoxLayout, QWidget)

RENDER_LONG = 5200          # the page is drawn up to this many pixels on its long side (zooming in stays sharp on an A1 sheet)
THUMB_MAX_PAGES = 80


def _fitz():
    try:
        import pymupdf as f
    except ImportError:
        import fitz as f
    return f


def _qimage(pix):
    fmt = QImage.Format.Format_RGBA8888 if pix.alpha else QImage.Format.Format_RGB888
    return QImage(pix.samples, pix.width, pix.height, pix.stride, fmt).copy()


def render_page(doc, i, long_side=RENDER_LONG):
    """(QImage of page i, scale used)."""
    f = _fitz()
    pg = doc[i]
    r = pg.rect
    sc = max(0.5, min(3.0, long_side / float(max(r.width, r.height) or 1)))
    return _qimage(pg.get_pixmap(matrix=f.Matrix(sc, sc), alpha=False)), sc


def export_marked(data, marks):
    """The PDF with the marks written into it as annotations. marks: {page index: (image width px, image height px, [shapes])} (shapes as the mark-up canvas keeps them).
    Returns the new PDF as bytes."""
    f = _fitz()
    doc = f.open(stream=data, filetype="pdf")
    try:
        for pi, (iw, ih, shapes) in marks.items():
            if not shapes or pi >= len(doc):
                continue
            pg = doc[pi]
            sx, sy = pg.rect.width / float(iw), pg.rect.height / float(ih)
            dm = pg.derotation_matrix                                   # annotation coordinates are those of the unrotated page
            unit = max(2.0, iw / 450.0)

            def P(x, y):
                return f.Point(x * sx, y * sy) * dm
            for sh in shapes:
                col = QColor(sh["color"])
                rgb = (col.redF(), col.greenF(), col.blueF())
                k, pts = sh["kind"], sh["pts"]
                w_pt = max(0.4, unit * float(sh["w"]) * sx)
                try:
                    if k in ("pen", "marker") and len(pts) > 1:
                        a = pg.add_ink_annot([[P(*q) for q in pts]])
                        a.set_colors(stroke=rgb)
                        if k == "marker":
                            a.set_border(width=w_pt * 5)
                            a.set_opacity(0.43)
                        else:
                            a.set_border(width=w_pt)
                        a.update()
                    elif k in ("rect", "ellipse") and len(pts) > 1:
                        r = f.Rect(P(*pts[0]), P(*pts[-1])).normalize()
                        a = pg.add_rect_annot(r) if k == "rect" else pg.add_circle_annot(r)
                        a.set_colors(stroke=rgb)
                        a.set_border(width=w_pt)
                        a.update()
                    elif k == "arrow" and len(pts) > 1:
                        a = pg.add_line_annot(P(*pts[0]), P(*pts[-1]))
                        a.set_colors(stroke=rgb, fill=rgb)
                        a.set_border(width=w_pt)
                        try:
                            a.set_line_ends(f.PDF_ANNOT_LE_NONE, f.PDF_ANNOT_LE_CLOSED_ARROW)
                        except Exception:
                            pass
                        a.update()
                    elif k == "text" and sh.get("text"):
                        fs = float(sh.get("fs") or (unit * 7 * sh["w"] / 2 + 8)) * sx
                        x, y = pts[0]
                        width = max(40.0, len(sh["text"]) * fs * 0.62 + 8)
                        r = f.Rect(P(x, y - fs / sx * 1.15), P(x, y - fs / sx * 1.15)) if False else None
                        p0 = P(x, y)
                        rect = f.Rect(p0.x, p0.y - fs * 1.2, p0.x + width, p0.y + fs * 0.4)
                        if pg.rotation:
                            rect = f.Rect(*P(x, y - fs / sx * 1.2), *P(x + width / sx, y + fs / sx * 0.4)).normalize()
                        a = pg.add_freetext_annot(rect, sh["text"], fontsize=fs, fontname="helv", text_color=rgb, fill_color=None, border_color=None, rotate=pg.rotation)
                        a.update()
                except Exception:
                    continue
        return doc.tobytes(garbage=3, deflate=True)
    finally:
        doc.close()


class PdfReader(QDialog):
    def __init__(self, data, name="document.pdf", parent=None, on_reply=None, on_external=None):
        super().__init__(parent)
        f = _fitz()
        self.data, self.name = bytes(data), name
        self.doc = f.open(stream=self.data, filetype="pdf")
        self.on_reply, self.on_external = on_reply, on_external
        self.marks = {}                                   # page -> (width px, height px, shapes)
        self.page = -1
        self.cv = None
        self.tool, self.color, self.thick = "hand", "#E01E37", 4
        self.setWindowTitle("PDF reader: " + name)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.resize(1250, 860)
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 8, 8, 8)
        v.setSpacing(6)
        # ---- tools
        tb = QHBoxLayout()
        self.tool_btns = {}
        for key, lab, tip in (("hand", "✋ Read", "Move around the page (drag) and read"), ("pen", "✎ Pen", "Draw freehand"), ("marker", "Marker", "Highlight with a see-through marker"),
                              ("rect", "Box", "Draw a box"), ("ellipse", "Circle", "Draw a circle"), ("arrow", "Arrow", "Draw an arrow"), ("text", "Text", "Click on the page and type a note"),
                              ("select", "✥ Move", "Pick up a mark to move, resize or delete it")):
            b = QPushButton(lab)
            b.setCheckable(True)
            b.setToolTip(tip)
            b.setMinimumHeight(30)
            b.clicked.connect(lambda _c=False, k=key: self._tool(k))
            self.tool_btns[key] = b
            tb.addWidget(b)
        tb.addSpacing(8)
        for col in ("#E01E37", "#1E6FE0", "#18A058", "#F2C200", "#111111", "#FFFFFF"):
            c = QPushButton("")
            c.setFixedSize(26, 26)
            c.setStyleSheet("background:%s;border:2px solid #888;border-radius:13px;" % col)
            c.clicked.connect(lambda _c=False, k=col: self._color(k))
            tb.addWidget(c)
        self.tk = QComboBox()
        for lab, w in (("Thin", 2), ("Normal", 4), ("Thick", 8), ("Extra thick", 14)):
            self.tk.addItem(lab, w)
        self.tk.setCurrentIndex(1)
        self.tk.activated.connect(lambda *_: self._thick(self.tk.currentData()))
        tb.addWidget(self.tk)
        tb.addStretch(1)
        for lab, fn, tip in (("Undo", lambda: self.cv and self.cv.undo(), "Undo the last mark on this page"), ("Delete mark", lambda: self.cv and self.cv.delete_selected(), "Delete the picked-up mark"),
                             ("Clear page", self._clear, "Remove all marks from this page")):
            b = QPushButton(lab)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            tb.addWidget(b)
        v.addLayout(tb)
        # ---- pages and zoom
        nb = QHBoxLayout()
        self.b_prev = QPushButton("◀")
        self.b_next = QPushButton("▶")
        self.spin = QSpinBox()
        self.spin.setRange(1, max(1, len(self.doc)))
        self.of = QLabel("of %d" % len(self.doc))
        for b in (self.b_prev, self.b_next):
            b.setFixedWidth(40)
        self.b_prev.clicked.connect(lambda: self.goto(self.page - 1))
        self.b_next.clicked.connect(lambda: self.goto(self.page + 1))
        self.spin.editingFinished.connect(lambda: self.goto(self.spin.value() - 1))
        nb.addWidget(QLabel("Page"))
        nb.addWidget(self.b_prev)
        nb.addWidget(self.spin)
        nb.addWidget(self.of)
        nb.addWidget(self.b_next)
        nb.addSpacing(14)
        for lab, fn in (("−", lambda: self._zoom(1 / 1.25)), ("+", lambda: self._zoom(1.25)), ("Fit width", self._fit_width), ("Fit page", self._fit_page)):
            b = QPushButton(lab)
            b.clicked.connect(fn)
            nb.addWidget(b)
        self.zl = QLabel("")
        nb.addWidget(self.zl)
        nb.addStretch(1)
        self.b_save = QPushButton("Save a copy...")
        self.b_save.setToolTip("Save the PDF with your marks in it")
        self.b_save.clicked.connect(self.save_copy)
        nb.addWidget(self.b_save)
        if on_reply:
            self.b_reply = QPushButton("Reply with this PDF")
            self.b_reply.setToolTip("Starts a reply (or a new email) with the marked-up PDF attached")
            self.b_reply.setStyleSheet("font-weight:700;")
            self.b_reply.clicked.connect(self.reply)
            nb.addWidget(self.b_reply)
        if on_external:
            b = QPushButton("Open in another program")
            b.clicked.connect(lambda: on_external(self.data, self.name))
            nb.addWidget(b)
        v.addLayout(nb)
        # ---- the page (thumbnails on the left for a short PDF)
        body = QHBoxLayout()
        self.thumbs = None
        if 1 < len(self.doc) <= THUMB_MAX_PAGES:
            self.thumbs = QListWidget()
            self.thumbs.setFixedWidth(130)
            self.thumbs.setIconSize(self._thumb_size())
            self.thumbs.setSpacing(4)
            for i in range(len(self.doc)):
                it = QListWidgetItem(str(i + 1))
                it.setTextAlignment(Qt.AlignmentFlag.AlignHCenter)
                self.thumbs.addItem(it)
            self.thumbs.currentRowChanged.connect(lambda r: r >= 0 and r != self.page and self.goto(r))
            body.addWidget(self.thumbs)
        self.sa = QScrollArea()
        self.sa.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.sa.setStyleSheet("QScrollArea{background:#5a5f66;}")
        self.sa.viewport().installEventFilter(self)
        body.addWidget(self.sa, 1)
        v.addLayout(body, 1)
        self.status = QLabel("")
        self.status.setStyleSheet("color:gray;")
        v.addWidget(self.status)
        QShortcut(QKeySequence("PgDown"), self, activated=lambda: self.goto(self.page + 1))
        QShortcut(QKeySequence("PgUp"), self, activated=lambda: self.goto(self.page - 1))
        QShortcut(QKeySequence("Ctrl++"), self, activated=lambda: self._zoom(1.25))
        QShortcut(QKeySequence("Ctrl+="), self, activated=lambda: self._zoom(1.25))
        QShortcut(QKeySequence("Ctrl+-"), self, activated=lambda: self._zoom(1 / 1.25))
        QShortcut(QKeySequence("Ctrl+S"), self, activated=self.save_copy)
        self._tool("hand")
        self._thumb_i = 0
        self.goto(0)
        from PySide6.QtCore import QTimer
        QTimer.singleShot(60, self._fit_width)
        QTimer.singleShot(200, self._next_thumb)

    # ---- thumbnails
    def _thumb_size(self):
        from PySide6.QtCore import QSize
        return QSize(100, 100)

    def _next_thumb(self):
        """The little page pictures are drawn one by one, so the reader opens at once."""
        if self.thumbs is None or self._thumb_i >= len(self.doc):
            return
        try:
            f = _fitz()
            pg = self.doc[self._thumb_i]
            sc = 100.0 / float(max(pg.rect.width, pg.rect.height) or 1)
            self.thumbs.item(self._thumb_i).setIcon(QIcon(QPixmap.fromImage(_qimage(pg.get_pixmap(matrix=f.Matrix(sc, sc), alpha=False)))))
        except Exception:
            pass
        self._thumb_i += 1
        from PySide6.QtCore import QTimer
        QTimer.singleShot(15, self._next_thumb)

    # ---- pages
    def _stash(self):
        if self.cv is not None and self.page >= 0:
            self.marks[self.page] = (self.cv.img.width(), self.cv.img.height(), [dict(s) for s in self.cv.shapes])

    def goto(self, i):
        if not (0 <= i < len(self.doc)):
            self.spin.setValue(self.page + 1)
            return
        if i == self.page and self.cv is not None:
            return
        self._stash()
        try:
            img, _sc = render_page(self.doc, i)
        except Exception as ex:
            self.status.setText("This page could not be drawn: %s" % ex)
            return
        from register_ext import MarkupCanvas

        class _Canvas(MarkupCanvas):
            """A page: in the Read tool a drag moves the page instead of drawing."""

            def mousePressEvent(s, e):
                if s.tool == "hand":
                    s._pan = e.globalPosition().toPoint()
                    s.setCursor(Qt.CursorShape.ClosedHandCursor)
                    return
                super().mousePressEvent(e)

            def mouseMoveEvent(s, e):
                if s.tool == "hand":
                    if getattr(s, "_pan", None) is not None:
                        d = e.globalPosition().toPoint() - s._pan
                        s._pan = e.globalPosition().toPoint()
                        sa = s.parent().parent().parent()
                        sa.horizontalScrollBar().setValue(sa.horizontalScrollBar().value() - d.x())
                        sa.verticalScrollBar().setValue(sa.verticalScrollBar().value() - d.y())
                    return
                super().mouseMoveEvent(e)

            def mouseReleaseEvent(s, e):
                if s.tool == "hand":
                    s._pan = None
                    s.setCursor(Qt.CursorShape.OpenHandCursor)
                    return
                super().mouseReleaseEvent(e)
        cv = _Canvas(img)
        self.page = i
        self.cv = cv
        old = self.marks.get(i)
        if old and old[0] == img.width() and old[1] == img.height():
            cv.shapes = [dict(s) for s in old[2]]
        cv.tool, cv.color, cv.thick = self.tool, self.color, self.thick
        if self.tool == "hand":
            cv.setCursor(Qt.CursorShape.OpenHandCursor)
        self.sa.setWidget(cv)
        self.spin.setValue(i + 1)
        self.b_prev.setEnabled(i > 0)
        self.b_next.setEnabled(i < len(self.doc) - 1)
        if self.thumbs is not None and self.thumbs.currentRow() != i:
            self.thumbs.blockSignals(True)
            self.thumbs.setCurrentRow(i)
            self.thumbs.blockSignals(False)
        self._fit_width()

    # ---- tools
    def _tool(self, k):
        self.tool = k
        for kk, b in self.tool_btns.items():
            b.setChecked(kk == k)
        if self.cv is not None:
            self.cv.tool = k
            self.cv.sel = None
            self.cv.setCursor(Qt.CursorShape.OpenHandCursor if k == "hand" else Qt.CursorShape.CrossCursor)
            self.cv.update()

    def _color(self, c):
        self.color = c
        if self.cv is not None:
            self.cv.color = c
            if self.cv.sel is not None and 0 <= self.cv.sel < len(self.cv.shapes):
                self.cv._snap()
                self.cv.shapes[self.cv.sel]["color"] = c
                self.cv.update()

    def _thick(self, w):
        self.thick = int(w)
        if self.cv is not None:
            self.cv.thick = self.thick

    def _clear(self):
        if self.cv is not None and self.cv.shapes and QMessageBox.question(self, "Clear page", "Remove all the marks on this page?") == QMessageBox.StandardButton.Yes:
            self.cv.clear()

    # ---- zoom
    def _zoom(self, f):
        if self.cv is not None:
            self.cv.set_zoom(self.cv.zoom * f)
            self._zoom_label()

    def _fit_width(self):
        if self.cv is not None:
            self.cv._fit(max(200, self.sa.viewport().width() - 24))
            self._zoom_label()

    def _fit_page(self):
        if self.cv is not None:
            z = min((self.sa.viewport().width() - 24) / max(1, self.cv.img.width()), (self.sa.viewport().height() - 24) / max(1, self.cv.img.height()))
            self.cv.set_zoom(z)
            self._zoom_label()

    def _zoom_label(self):
        pg = self.doc[self.page]
        pts = max(1.0, self.cv.img.width() / max(1.0, pg.rect.width))
        self.zl.setText("%d%%" % round(self.cv.zoom / pts * 72 / 0.72 * 0.01 * 100 / 100 * 100 / 100 * 100)) if False else self.zl.setText("%d%%" % round(self.cv.zoom * 100))

    def eventFilter(self, o, e):
        from PySide6.QtCore import QEvent
        try:
            vp = self.sa.viewport()
        except RuntimeError:
            return False
        if o is vp and e.type() == QEvent.Type.Wheel and self.cv is not None:
            if e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                return False                                            # Shift + wheel: scroll sideways as usual
            self._zoom_at(1.15 if e.angleDelta().y() > 0 else 1 / 1.15, e.position())
            return True                                                 # the wheel zooms in and out, around the pointer
        return super().eventFilter(o, e)

    def _zoom_at(self, f, pos):
        """Zoom by f keeping the point under the pointer where it is."""
        cv = self.cv
        hb, vb = self.sa.horizontalScrollBar(), self.sa.verticalScrollBar()
        old = cv.zoom
        px, py = (hb.value() + pos.x()) / old, (vb.value() + pos.y()) / old        # that point in page pixels
        cv.set_zoom(old * f)
        nz = cv.zoom
        hb.setValue(int(px * nz - pos.x()))
        vb.setValue(int(py * nz - pos.y()))
        self._zoom_label()

    # ---- the marked-up copy
    def has_marks(self):
        self._stash()
        return any(m[2] for m in self.marks.values())

    def pdf_bytes(self):
        self._stash()
        return export_marked(self.data, self.marks) if self.has_marks() else self.data

    def _marked_name(self):
        base = re.sub(r"(?i)\.pdf$", "", self.name)
        return base + (" - marked.pdf" if self.has_marks() else ".pdf")

    def save_copy(self):
        dest, _ = QFileDialog.getSaveFileName(self, "Save the PDF", os.path.join(os.path.expanduser("~"), "Downloads", self._marked_name()), "PDF (*.pdf)")
        if not dest:
            return
        try:
            with open(dest, "wb") as fh:
                fh.write(self.pdf_bytes())
            self.status.setText("Saved " + dest)
        except Exception as ex:
            QMessageBox.warning(self, "Save", "Could not save it: %s" % ex)

    def reply(self):
        import tempfile
        try:
            d = tempfile.mkdtemp(prefix="pdfreply_")
            path = os.path.join(d, re.sub(r"[\\/:*?\"<>|]", "_", self._marked_name()))
            with open(path, "wb") as fh:
                fh.write(self.pdf_bytes())
        except Exception as ex:
            QMessageBox.warning(self, "Reply", "Could not prepare the PDF: %s" % ex)
            return
        self.on_reply(path)

    def closeEvent(self, ev):
        if self.has_marks():
            r = QMessageBox.question(self, "Close the PDF", "Your marks have not been saved or sent. Close anyway?")
            if r != QMessageBox.StandardButton.Yes:
                ev.ignore()
                return
        try:
            self.doc.close()
        except Exception:
            pass
        super().closeEvent(ev)
