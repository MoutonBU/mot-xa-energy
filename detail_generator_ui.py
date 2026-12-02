"""The Detail tool's request panel: type or dictate the detail you want, Claude draws it into the Detail notes workspace below it."""
import os
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QComboBox, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)

import detail_generator as gen
from flow_layout import FlowLayout

HINT = ("Say what you want, with sizes if you have them. For example:\n"
        "  Cavity wall on a 600 x 300 strip footing, 110 brick both leaves, 50 mm cavity, 170 slab on DPM and hardcore.\n"
        "  Parapet wall with concrete coping, 150 mm fall to the roof, waterproofing turned up 300 mm.")


class _Job(QThread):
    done = Signal(object)
    fail = Signal(str)
    prog = Signal(str)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn())
        except Exception as ex:
            self.fail.emit(str(ex))


def start_dictation():
    """Windows' own voice typing (the Win+H panel) types into the box that has the cursor. No other system has this."""
    if not sys.platform.startswith("win"):
        return False
    import ctypes
    u = ctypes.windll.user32
    for vk, up in ((0x5B, 0), (0x48, 0), (0x48, 2), (0x5B, 2)):
        u.keybd_event(vk, 0, up, 0)
    return True


class Fold(QWidget):
    """A heading you click to open or close what is under it, so the drawing below gets the room."""

    def __init__(self, title, body, open_=True):
        super().__init__()
        self.title = title
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        self.head = QPushButton()
        self.head.setFlat(True)
        self.head.setCursor(Qt.CursorShape.PointingHandCursor)
        self.head.setStyleSheet("QPushButton{text-align:left;font-weight:700;padding:4px 2px;border:none;background:transparent;}QPushButton:hover{text-decoration:underline;}")
        self.head.clicked.connect(lambda: self.set_open(not self.body.isVisibleTo(self)))
        self.body = body
        v.addWidget(self.head)
        v.addWidget(body)
        self.set_open(open_)

    def set_open(self, on, title=None):
        if title:
            self.title = title
        self.body.setVisible(on)
        self.head.setText(("\u25be " if on else "\u25b8 ") + self.title)


class GeneratorPage(QWidget):
    """Request box on top, and below it the whole Detail notes workspace (same tools, catalog, templates, auto note, outputs):
    the generated detail is opened in it with Claude's notes already in the list."""

    def __init__(self, notes_win):
        super().__init__()
        self.win = notes_win
        self._job = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 6, 0, 0)
        v.setSpacing(6)
        top = QWidget()
        tl = QVBoxLayout(top)
        tl.setContentsMargins(18, 6, 18, 0)
        tl.setSpacing(4)
        req_body = QWidget()
        rl = QVBoxLayout(req_body)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(6)
        head = QLabel("Describe the detail you need. Claude draws it below and writes its notes; then use the tools below as always "
                      "(click a part to change its spec, the catalog, templates, auto note, outputs).")
        head.setWordWrap(True)
        rl.addWidget(head)
        self.box = QPlainTextEdit()
        self.box.setPlaceholderText(HINT)
        self.box.setFixedHeight(84)
        rl.addWidget(self.box)
        row = FlowLayout(None, 8, 6)
        self.b_dict = QPushButton("Dictate (voice)")
        self.b_dict.setToolTip("Opens Windows voice typing. Speak, and the words appear in the box above.")
        self.b_go = QPushButton("Draw with notes")
        self.b_go.setObjectName("accent")
        self.b_go.setToolTip("Draws the detail and writes its notes as well.")
        self.b_plain = QPushButton("Draw detail only")
        self.b_plain.setToolTip("Draws just the detail, without notes. Click a part afterwards to choose what to note, or press 'Add the notes' / 'Auto note everything'.")
        self.b_res = QPushButton("Research and draw (offline AI) - work in progress")
        self.b_res.setToolTip("No Claude key needed. The program searches the internet and your library, the offline AI (Gemma) reads what it found and writes the notes, and the detail is drawn. "
                              "First version: cavity walls. Check every size and note before issuing.")
        self.b_notes = QPushButton("Add the notes")
        self.b_notes.setToolTip("Puts the notes that were written for this detail onto the drawing you have now.")
        self.b_notes.setEnabled(False)
        self.b_sample = QPushButton("Show a sample")
        self.b_sample.setToolTip("A cavity wall on a strip footing, drawn without the internet or a key.")
        for b in (self.b_dict, self.b_go, self.b_plain, self.b_res, self.b_notes, self.b_sample):
            row.addWidget(b)
        rl.addLayout(row)
        row2 = FlowLayout(None, 8, 6)                       # the designer's own details: saved ones teach the generator their style
        self.mine = QComboBox()
        self.mine.setMinimumWidth(240)
        self.b_save = QPushButton("Save as my detail")
        self.b_save.setToolTip("Keeps this detail. When you ask for a new one, the generator is shown your saved details that are closest to the request, so new details are drawn the way you draw them.")
        self.b_save.setEnabled(False)
        self.b_open = QPushButton("Open my detail")
        self.b_del = QPushButton("Delete it")
        for w in (self.b_save, QLabel("My details"), self.mine, self.b_open, self.b_del):
            row2.addWidget(w)
        mine_body = QWidget()
        ml = QVBoxLayout(mine_body)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.addLayout(row2)
        self.mine_hint = QLabel("Nothing saved yet. Draw a detail you like and press \"Save as my detail\": the generator then learns to draw like you.")
        self.mine_hint.setWordWrap(True)
        ml.addWidget(self.mine_hint)
        self.fold_mine = Fold("My saved details", mine_body, False)
        self._last = None
        self.refresh_mine()
        self.fold_req = Fold("\u2728 Draw a detail from words: type or dictate it (click to open)", req_body, False)
        tl.addWidget(self.fold_req)
        tl.addWidget(self.fold_mine)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setMaximumHeight(46)
        tl.addWidget(self.status)
        v.addWidget(top)
        v.addWidget(notes_win, 1)
        self.b_dict.clicked.connect(self.dictate)
        self.b_go.clicked.connect(lambda: self.draw(True))
        self.b_plain.clicked.connect(lambda: self.draw(False))
        self.b_res.clicked.connect(self.research_draw)
        self.b_notes.clicked.connect(self.add_notes)
        self.b_sample.clicked.connect(self.sample)
        self.b_save.clicked.connect(self.save_mine)
        self.b_open.clicked.connect(self.open_mine)
        self.b_del.clicked.connect(self.delete_mine)

    # ---- my details
    def refresh_mine(self, pick=None):
        lib = gen.load_library()
        self.mine.clear()
        for d in lib:
            self.mine.addItem(d["title"])
        if pick:
            i = self.mine.findText(pick)
            if i >= 0:
                self.mine.setCurrentIndex(i)
        if hasattr(self, "mine_hint"):
            self.mine_hint.setVisible(not lib)
            self.fold_mine.set_open(self.fold_mine.body.isVisibleTo(self), "My saved details (%d)" % len(lib))
        self.b_open.setEnabled(bool(lib))
        self.b_del.setEnabled(bool(lib))
        return lib

    def save_mine(self):
        if not self._last:
            self.say("Draw a detail first, then save it.")
            return
        req, spec = self._last
        n = gen.save_detail(req or self.box.toPlainText(), spec)
        self.refresh_mine(spec.get("title"))
        self.say("Saved \"%s\" (%d saved). The generator now draws new details with your saved ones as examples of your style." % (spec.get("title"), n))

    def open_mine(self):
        t = self.mine.currentText()
        for d in gen.load_library():
            if d["title"] == t:
                self.box.setPlainText(d.get("request", ""))
                self._drawn((gen.clean_spec(d["spec"])[0], []), d.get("request", ""))
                return

    def delete_mine(self):
        t = self.mine.currentText()
        if t and QMessageBox.question(self, "My details", "Delete \"%s\" from your saved details?" % t) == QMessageBox.StandardButton.Yes:
            gen.delete_detail(t)
            self.refresh_mine()
            self.say("Deleted.")

    # ---- actions
    def dictate(self):
        self.box.setFocus()
        if not start_dictation():
            QMessageBox.information(self, "Dictate", "Voice typing is built into Windows (press the Windows key + H). "
                                    "On this computer, type the request instead.")

    def say(self, t):
        self.status.setText(t)

    def draw(self, notes=True):
        txt = self.box.toPlainText().strip()
        if not txt:
            self.say("Type or dictate what you want drawn first.")
            return
        key = gen.api_key()
        if not key:
            QMessageBox.information(self, "Detail generator",
                                    "Drawing from words needs an Anthropic API key. Save one under Settings in the Detail "
                                    "notes tab. A Claude Pro subscription does not give the program a key; the key comes "
                                    "from console.anthropic.com and is billed by use (a detail costs a few cents).\n\n"
                                    "'Show a sample' works without it.")
            return
        model = gen.api_model()
        self.b_go.setEnabled(False)
        self.b_plain.setEnabled(False)
        self.say("Drawing...")
        self._job = _Job(lambda: gen.generate(txt, key, model))
        self._job.done.connect(lambda res, t=txt, n=notes: self._drawn(res, t, n))
        self._job.fail.connect(self._failed)
        self._job.start()

    def research_draw(self):
        """Work in progress: the internet + your library + the offline AI (Gemma), no Claude key."""
        txt = self.box.toPlainText().strip()
        if not txt:
            self.say("Type or dictate what you want drawn first, for example: 280 cavity wall with 60 mm insulation to South African standards.")
            return
        import detail_research as dr
        try:
            import local_ai
            if not local_ai.installed():
                QMessageBox.information(self, "Research and draw", "This needs the offline AI (Gemma). Set it up under Models > Offline AI, then try again.")
                return
        except Exception:
            pass
        folder = ""
        try:
            m = gen._main()
            folder = (m.SETTINGS.get("library_dir") if m else "") or __import__("library").default_dir()
        except Exception:
            pass
        for b in (self.b_go, self.b_plain, self.b_res):
            b.setEnabled(False)
        self.say("Researching... (this takes a minute or two the first time)")
        job = _Job(lambda: dr.generate(txt, folder, lambda t: job.prog.emit(t)))
        job.prog.connect(self.say)
        job.done.connect(lambda res, t=txt: (self.b_res.setEnabled(True), self._drawn(res, t, True)))
        job.fail.connect(lambda msg: (self.b_res.setEnabled(True), self._failed(msg)))
        self._job = job
        job.start()

    def sample(self):
        self._drawn(gen.clean_spec(gen.SAMPLE_SPEC), "", True)

    def _failed(self, msg):
        self.b_go.setEnabled(True)
        self.b_plain.setEnabled(True)
        self.say(msg)

    def _drawn(self, res, request="", notes=True):
        import re
        import time
        import json
        import mot_detail_notes_app as dn
        self.b_go.setEnabled(True)
        self.b_plain.setEnabled(True)
        spec, problems = res
        self._last = (request, spec)
        self.b_save.setEnabled(True)
        slug = re.sub(r"[^A-Za-z0-9]+", "_", spec["title"]).strip("_")[:40] or "detail"
        dxf = Path(dn.OUT_DIR) / ("generated_%s_%s.dxf" % (slug, time.strftime("%H%M%S")))
        try:
            dn.OUT_DIR.mkdir(parents=True, exist_ok=True)
            specs = gen.geometry_for_notes(spec, str(dxf))
            self.win.src = dxf
            self._held = (str(dxf), specs)
            Path(self.win.edits_path()).write_text(json.dumps({"elements": [], "overrides": {}, "specs": specs if notes else {}}), encoding="utf-8")
            self.win.open_file(str(dxf))
            self.b_notes.setEnabled(not notes and bool(specs))
        except Exception as ex:
            self.say("The drawing could not be made: %s" % ex)
            return
        msg = "%s: %d shapes, %s (open in the workspace below)." % (spec["title"], len(spec["shapes"]), ("%d notes" % len(specs)) if notes else "drawn without notes. Click a part to choose what to note, or press 'Add the notes'")
        if spec["assumptions"]:
            msg += "  Assumed: " + " ".join(spec["assumptions"])
        if problems:
            msg += "  Left out: " + "; ".join(problems)
        msg += "  Check every size and note against SANS and your Engineer before issuing."
        self.say(msg)
        self.status.setToolTip(msg)
        self.fold_req.set_open(False, "Draw another detail from words (click to open)")

    def add_notes(self):
        """The notes written for the detail drawn without notes: put them on the drawing now open."""
        import json
        held = getattr(self, "_held", None)
        if not held:
            return
        dxf, specs = held
        try:
            Path(self.win.edits_path()).write_text(json.dumps({"elements": [], "overrides": {}, "specs": specs}), encoding="utf-8")
            self.win.open_file(dxf)
            self.b_notes.setEnabled(False)
            self.say("Notes added (%d). Click any part to change its spec, or press 'Auto note everything' for the rest." % len(specs))
        except Exception as ex:
            self.say("The notes could not be added: %s" % ex)
