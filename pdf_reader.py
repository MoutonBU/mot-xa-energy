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
                    # the marks are drawn INTO the page (not as annotations), so every viewer, Gmail's preview and the client's phone included, shows them
                    sp = pg.new_shape()
                    if k in ("pen", "marker") and len(pts) > 1:
                        sp.draw_polyline([P(*q) for q in pts])
                        if k == "marker":
                            sp.finish(color=rgb, fill=None, width=w_pt * 5, stroke_opacity=0.43, closePath=False, lineCap=1, lineJoin=1)
                        else:
                            sp.finish(color=rgb, fill=None, width=w_pt, closePath=False, lineCap=1, lineJoin=1)
                        sp.commit()
                    elif k in ("rect", "ellipse") and len(pts) > 1:
                        r = f.Rect(P(*pts[0]), P(*pts[-1])).normalize()
                        sp.draw_rect(r) if k == "rect" else sp.draw_oval(r)
                        sp.finish(color=rgb, fill=None, width=w_pt)
                        sp.commit()
                    elif k == "arrow" and len(pts) > 1:
                        p0, p1 = P(*pts[0]), P(*pts[-1])
                        sp.draw_line(p0, p1)
                        sp.finish(color=rgb, width=w_pt, lineCap=1)
                        sp.commit()
                        import math
                        ang = math.atan2(p1.y - p0.y, p1.x - p0.x)
                        hl = max(6.0, w_pt * 4.5)
                        tri = [p1, f.Point(p1.x - hl * math.cos(ang - 0.45), p1.y - hl * math.sin(ang - 0.45)), f.Point(p1.x - hl * math.cos(ang + 0.45), p1.y - hl * math.sin(ang + 0.45))]
                        sp2 = pg.new_shape()
                        sp2.draw_polyline(tri + [tri[0]])
                        sp2.finish(color=rgb, fill=rgb, width=0.2, closePath=True)
                        sp2.commit()
                    elif k == "text" and sh.get("text"):
                        fs = float(sh.get("fs") or (unit * 7 * sh["w"] / 2 + 8)) * sx
                        x, y = pts[0]
                        pg.insert_text(P(x, y), sh["text"], fontsize=fs, fontname="helv", color=rgb, rotate=(pg.rotation % 360))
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
        self._style()
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 10, 10, 8)
        v.setSpacing(8)
        # ---- one clean bar: tools, colours, then the actions
        tb = QHBoxLayout()
        tb.setSpacing(6)
        self.tool_btns = {}
        for key, lab, tip in (("hand", "Read", "Move the page by dragging it (the middle mouse button does this in every tool)"), ("pen", "Pen", "Draw freehand"),
                              ("marker", "Marker", "Highlight with a see-through marker"), ("rect", "Box", "Draw a box"), ("ellipse", "Circle", "Draw a circle"),
                              ("arrow", "Arrow", "Draw an arrow"), ("text", "Text", "Click on the page and type a note"),
                              ("crop", "Crop", "Drag a frame around the part you want; then copy it or send it in a reply, with your marks on it"),
                              ("select", "Move", "Pick up a mark to move, resize or delete it")):
            b = QPushButton(lab)
            b.setCheckable(True)
            b.setToolTip(tip)
            b.clicked.connect(lambda _c=False, k=key: self._tool(k))
            self.tool_btns[key] = b
            tb.addWidget(b)
        tb.addSpacing(6)
        for col in ("#E01E37", "#1E6FE0", "#18A058", "#F2C200", "#111111", "#FFFFFF"):
            c = QPushButton("")
            c.setFixedSize(22, 22)
            c.setStyleSheet("QPushButton{background:%s;border:2px solid #7a808a;border-radius:11px;padding:0;min-height:0;}QPushButton:hover{border:2px solid #ffffff;}" % col)
            c.clicked.connect(lambda _c=False, k=col: self._color(k))
            tb.addWidget(c)
        tb.addStretch(1)
        self.b_undo = QPushButton("Undo")
        self.b_undo.clicked.connect(lambda: self.cv and self.cv.undo())
        tb.addWidget(self.b_undo)
        more = QPushButton("More  \u25be")
        more.setMenu(self._more_menu())
        tb.addWidget(more)
        v.addLayout(tb)
        # ---- pages, zoom, and what to do with it
        nb = QHBoxLayout()
        nb.setSpacing(6)
        self.b_prev = QPushButton("\u25c0")
        self.b_next = QPushButton("\u25b6")
        self.spin = QSpinBox()
        self.spin.setRange(1, max(1, len(self.doc)))
        self.of = QLabel("of %d" % len(self.doc))
        for b in (self.b_prev, self.b_next):
            b.setFixedWidth(40)
        self.b_prev.clicked.connect(lambda: self.goto(self.page - 1))
        self.b_next.clicked.connect(lambda: self.goto(self.page + 1))
        self.spin.editingFinished.connect(lambda: self.goto(self.spin.value() - 1))
        nb.addWidget(self.b_prev)
        nb.addWidget(self.spin)
        nb.addWidget(self.of)
        nb.addWidget(self.b_next)
        nb.addSpacing(10)
        for lab, fn in (("\u2212", lambda: self._zoom(1 / 1.25)), ("+", lambda: self._zoom(1.25)), ("Fit", self._fit_toggle)):
            b = QPushButton(lab)
            b.clicked.connect(fn)
            nb.addWidget(b)
        self.zl = QLabel("")
        self.zl.setMinimumWidth(44)
        nb.addWidget(self.zl)
        nb.addStretch(1)
        self.b_save = QPushButton("Save a copy...")
        self.b_save.setToolTip("Save the PDF with your marks in it")
        self.b_save.clicked.connect(self.save_copy)
        nb.addWidget(self.b_save)
        if on_reply:
            self.b_reply = QPushButton("Reply with this PDF")
            self.b_reply.setToolTip("Starts a reply with the marked-up PDF attached")
            self.b_reply.setObjectName("primary")
            self.b_reply.clicked.connect(self.reply)
            nb.addWidget(self.b_reply)
        v.addLayout(nb)
        # ---- the crop bar: only while there is a crop frame
        self.cropbar = QWidget()
        cb = QHBoxLayout(self.cropbar)
        cb.setContentsMargins(0, 0, 0, 0)
        cb.addWidget(QLabel("Crop frame ready:"))
        for lab, fn in (("Copy picture", self.crop_copy), ("Reply with this picture", self.crop_reply), ("Save picture...", self.crop_save), ("Remove frame", self.crop_clear)):
            b = QPushButton(lab)
            b.clicked.connect(fn)
            if lab.startswith("Reply"):
                b.setObjectName("primary")
            cb.addWidget(b)
        cb.addStretch(1)
        self.cropbar.setVisible(False)
        v.addWidget(self.cropbar)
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
        self.sa.setStyleSheet("QScrollArea{background:%s;border:none;border-radius:10px;}" % self._pal[4])
        self.sa.viewport().installEventFilter(self)
        body.addWidget(self.sa, 1)
        v.addLayout(body, 1)
        self.status = QLabel("")
        self.status.setStyleSheet("color:gray;")
        v.addWidget(self.status)
        for key, fn in (("PgDown", lambda: self.goto(self.page + 1)), ("PgUp", lambda: self.goto(self.page - 1)), ("Ctrl+S", self.save_copy), ("Ctrl+Z", lambda: self.cv and self.cv.undo()),
                        ("Esc", self.crop_clear)):
            QShortcut(QKeySequence(key), self, activated=fn)
        self._fit_mode = "width"
        self._tool("hand")
        self._thumb_i = 0
        self.goto(0)
        from PySide6.QtCore import QTimer
        QTimer.singleShot(60, self._fit_width)
        QTimer.singleShot(200, self._next_thumb)

    # ---- look: the same colours and rounded buttons as the mail tool
    def _style(self):
        try:
            import ui_extras as U
            light = bool(self.parent().is_light())
            bg, tx, mu, bd = U.palette_for(light)
        except Exception:
            light, bg, tx, mu, bd = False, "#1b1f26", "#e8eaed", "#8a9099", "#3a4150"
        rail = "#eef1f5" if light else "#262b33"
        hover = "#dfe4ea" if light else "#313845"
        sel = "#ffd9de" if light else "#4a1a22"
        canvas = "#c9ced6" if light else "#14171c"
        self._pal = (bg, tx, mu, bd, canvas)
        self.setStyleSheet(
            "QDialog{background:%(bg)s;} QLabel{color:%(tx)s;background:transparent;} "
            "QPushButton{background:%(rail)s;color:%(tx)s;border:1px solid %(bd)s;border-radius:10px;padding:5px 12px;min-height:20px;} "
            "QPushButton:hover{background:%(hover)s;} QPushButton:checked{background:%(sel)s;border:1px solid #e0243a;font-weight:700;} "
            "QPushButton#primary{background:#c0182c;color:#ffffff;font-weight:700;border:1px solid #e0243a;} QPushButton#primary:hover{background:#d91e34;} "
            "QPushButton::menu-indicator{width:0px;} QSpinBox{background:%(rail)s;color:%(tx)s;border:1px solid %(bd)s;border-radius:8px;padding:4px 6px;} "
            "QListWidget{background:%(rail)s;border:1px solid %(bd)s;border-radius:10px;color:%(tx)s;} QListWidget::item:selected{background:#c0182c;color:#ffffff;border-radius:6px;} "
            "QMenu{background:%(rail)s;color:%(tx)s;border:1px solid %(bd)s;padding:4px;} QMenu::item{padding:6px 22px;border-radius:6px;} QMenu::item:selected{background:%(sel)s;}"
            % dict(bg=bg, tx=tx, rail=rail, bd=bd, hover=hover, sel=sel))

    def _more_menu(self):
        from PySide6.QtWidgets import QMenu
        m = QMenu(self)
        tk = m.addMenu("Line thickness")
        for lab, w in (("Thin", 2), ("Normal", 4), ("Thick", 8), ("Extra thick", 14)):
            tk.addAction(lab, lambda w=w: self._thick(w))
        m.addAction("Delete the picked-up mark", lambda: self.cv and self.cv.delete_selected())
        m.addAction("Clear this page", self._clear)
        m.addSeparator()
        m.addAction("Fit width", self._fit_width)
        m.addAction("Fit page", self._fit_page)
        if self.on_external:
            m.addSeparator()
            m.addAction("Open in another program", lambda: self.on_external(self.data, self.name))
        return m

    def _context_menu(self, gpos):
        """Right-click on the page: the quick tools."""
        from PySide6.QtWidgets import QMenu
        m = QMenu(self)
        acts = {}
        for key, lab in (("hand", "Read (move the page)"), ("pen", "Pen"), ("marker", "Marker"), ("rect", "Box"), ("ellipse", "Circle"), ("arrow", "Arrow"), ("text", "Text"), ("crop", "Crop"), ("select", "Move / resize")):
            a = m.addAction(("\u2022  " if key == self.tool else "     ") + lab)
            acts[a] = key
        m.addSeparator()
        cm = m.addMenu("Colour")
        for nm, col in (("Red", "#E01E37"), ("Blue", "#1E6FE0"), ("Green", "#18A058"), ("Yellow", "#F2C200"), ("Black", "#111111"), ("White", "#FFFFFF")):
            cm.addAction(nm, lambda col=col: self._color(col))
        tk = m.addMenu("Line thickness")
        for lab, w in (("Thin", 2), ("Normal", 4), ("Thick", 8), ("Extra thick", 14)):
            tk.addAction(lab, lambda w=w: self._thick(w))
        m.addSeparator()
        m.addAction("Undo", lambda: self.cv and self.cv.undo())
        m.addAction("Delete the picked-up mark", lambda: self.cv and self.cv.delete_selected())
        if self._crop_rect() is not None:
            m.addSeparator()
            m.addAction("Copy the cropped picture", self.crop_copy)
            m.addAction("Reply with the cropped picture", self.crop_reply)
            m.addAction("Remove the crop frame", self.crop_clear)
        m.addSeparator()
        m.addAction("Fit width", self._fit_width)
        m.addAction("Fit page", self._fit_page)
        m.addAction("Save a copy...", self.save_copy)
        if self.on_reply:
            m.addAction("Reply with this PDF", self.reply)
        a = m.exec(gpos)
        if a in acts:
            self._tool(acts[a])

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
        self.cropbar.setVisible(False)
        try:
            img, _sc = render_page(self.doc, i)
        except Exception as ex:
            self.status.setText("This page could not be drawn: %s" % ex)
            return
        from register_ext import MarkupCanvas

        rd = self

        class _Canvas(MarkupCanvas):
            """A page: the Read tool (and the middle mouse button in any tool) drags the page; right-click gives the quick tools."""

            def _pan_by(s, e):
                d = e.globalPosition().toPoint() - s._pan
                s._pan = e.globalPosition().toPoint()
                hb, vb = rd.sa.horizontalScrollBar(), rd.sa.verticalScrollBar()
                hb.setValue(hb.value() - d.x())
                vb.setValue(vb.value() - d.y())

            def mousePressEvent(s, e):
                if e.button() == Qt.MouseButton.RightButton:
                    rd._context_menu(e.globalPosition().toPoint())
                    return
                if s.tool == "hand" or e.button() == Qt.MouseButton.MiddleButton:
                    s._pan = e.globalPosition().toPoint()
                    s.setCursor(Qt.CursorShape.ClosedHandCursor)
                    return
                super().mousePressEvent(e)

            def mouseMoveEvent(s, e):
                if getattr(s, "_pan", None) is not None:
                    s._pan_by(e)
                    return
                if s.tool == "hand":
                    return
                super().mouseMoveEvent(e)

            def mouseReleaseEvent(s, e):
                if getattr(s, "_pan", None) is not None:
                    s._pan = None
                    s.setCursor(Qt.CursorShape.OpenHandCursor if s.tool == "hand" else Qt.CursorShape.CrossCursor)
                    return
                if s.tool == "hand":
                    return
                super().mouseReleaseEvent(e)
                rd._crop_ui()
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
        try:
            self.zl.setText("%d%%" % round(self.cv.zoom * 100))
        except Exception:
            pass

    def _fit_toggle(self):
        if getattr(self, "_fit_mode", "width") == "width":
            self._fit_mode = "page"
            self._fit_page()
        else:
            self._fit_mode = "width"
            self._fit_width()

    # ---- crop: a frame on the page (dotted blue line, the rest dimmed), then copy it, reply with it or save it, marks included
    def _crop_rect(self):
        try:
            r = self.cv.crop
            return r if r is not None and r.width() > 4 and r.height() > 4 else None
        except Exception:
            return None

    def _crop_ui(self):
        self.cropbar.setVisible(self._crop_rect() is not None)

    def crop_clear(self):
        if self.cv is not None and self.cv.crop is not None:
            self.cv.crop = None
            self.cv.update()
        self._crop_ui()

    def _crop_png(self):
        if self._crop_rect() is None:
            return None
        data, fmt = self.cv.result(max_w=3000)
        return data, fmt

    def crop_copy(self):
        got = self._crop_png()
        if not got:
            return
        from PySide6.QtWidgets import QApplication
        QApplication.clipboard().setImage(QImage.fromData(got[0]))
        self.status.setText("Picture copied: paste it into an email with Ctrl+V")

    def crop_save(self):
        got = self._crop_png()
        if not got:
            return
        base = re.sub(r"(?i)\.pdf$", "", self.name)
        dest, _ = QFileDialog.getSaveFileName(self, "Save the picture", os.path.join(os.path.expanduser("~"), "Downloads", "%s - page %d.%s" % (base, self.page + 1, "png" if got[1] == "png" else "jpg")),
                                              "Picture (*.png *.jpg)")
        if dest:
            with open(dest, "wb") as fh:
                fh.write(got[0])
            self.status.setText("Saved " + dest)

    def crop_reply(self):
        got = self._crop_png()
        if not got or not self.on_reply:
            return
        import tempfile
        base = re.sub(r"(?i)\.pdf$", "", self.name)
        path = os.path.join(tempfile.mkdtemp(prefix="pdfcrop_"), re.sub(r"[\\/:*?\"<>|]", "_", "%s - page %d.%s" % (base, self.page + 1, "png" if got[1] == "png" else "jpg")))
        with open(path, "wb") as fh:
            fh.write(got[0])
        try:
            self.on_reply(path, [QImage.fromData(got[0])], False)      # the cut-out sits inside the email with a red border (not only as a file)
        except TypeError:
            self.on_reply(path)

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
        imgs = []
        try:                                                           # the marked pages are also pictures inside the email, with a red border
            f = _fitz()
            out = f.open(stream=self.pdf_bytes(), filetype="pdf")
            try:
                pages = sorted(pi for pi, m in self.marks.items() if m[2]) or [max(0, self.page)]
                for pi in pages[:6]:
                    img, _sc = render_page(out, pi, 1600)
                    imgs.append(img)
            finally:
                out.close()
        except Exception:
            imgs = []
        try:
            self.on_reply(path, imgs, True)
        except TypeError:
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
