"""Models > Library and internet: your own documents for the offline AI to read, and the switch that lets it search the internet."""
import os
import threading

from PySide6.QtCore import Qt, Signal, QObject, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QProgressBar, QPushButton, QVBoxLayout)

import library as LIB


class _Sig(QObject):
    prog = Signal(str, int, int)
    done = Signal(str)


class LibraryDialog(QDialog):
    def __init__(self, parent, settings, save):
        super().__init__(parent)
        self.S, self.save = settings, save
        self.setWindowTitle("Library and internet")
        self.resize(720, 560)
        self.sig = _Sig()
        self.sig.prog.connect(self._prog)
        self.sig.done.connect(self._done)
        v = QVBoxLayout(self)
        h = QLabel("<b>Library: your own documents</b><br>Put your SANS standards, council by-laws, zoning schemes, specifications and notes here (PDF, Word, text). "
                   "The offline AI reads them on this computer and answers questions from them, naming the document and page. Nothing is uploaded. "
                   "Ask in the help chat, for example: <i>what is the maximum glazing in climatic zone 1?</i> or start with <i>library:</i> to search only your documents.")
        h.setWordWrap(True)
        v.addWidget(h)
        r = QHBoxLayout()
        r.addWidget(QLabel("Library folder:"))
        self.dir = QLineEdit(self.S.get("library_dir") or LIB.default_dir())
        self.dir.setReadOnly(True)
        r.addWidget(self.dir, 1)
        for txt, fn in (("Choose...", self._choose), ("Add files...", self._add), ("Open", self._open)):
            b = QPushButton(txt)
            b.clicked.connect(fn)
            r.addWidget(b)
        v.addLayout(r)
        self.lst = QListWidget()
        v.addWidget(self.lst, 1)
        self.bar = QProgressBar()
        self.bar.setVisible(False)
        v.addWidget(self.bar)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        b2 = QHBoxLayout()
        self.b_idx = QPushButton("Read new and changed documents")
        self.b_idx.clicked.connect(self._index)
        b2.addWidget(self.b_idx)
        self.b_cat = QPushButton("Download the free reference documents")
        self.b_cat.setToolTip("Fetches free official South African documents (building regulations, XA, NHBRC rules and requirements, Mossel Bay zoning by-law, guides) into the library folder.")
        self.b_cat.clicked.connect(self._catalog)
        b2.addWidget(self.b_cat)
        b2.addStretch(1)
        v.addLayout(b2)
        fm = QHBoxLayout()
        fm.addWidget(QLabel("Zoning scheme / by-laws for any municipality:"))
        self.mun = QLineEdit()
        self.mun.setPlaceholderText("e.g. Knysna, Stellenbosch, Mangaung, Msunduzi, Tshwane ...")
        self.mun.returnPressed.connect(self._find)
        fm.addWidget(self.mun, 1)
        self.b_find = QPushButton("Find and add")
        self.b_find.clicked.connect(self._find)
        fm.addWidget(self.b_find)
        v.addLayout(fm)
        line = QLabel("<b>Internet</b>")
        v.addWidget(line)
        self.web = QCheckBox("Let the offline AI search the internet when your library does not have the answer")
        self.web.setChecked(bool(self.S.get("ai_web")))
        self.web.toggled.connect(self._web)
        v.addWidget(self.web)
        w = QLabel("Only the search words leave your computer (never your emails, drawings or documents). The AI reads the best web pages and answers with the "
                   "sources. Start a question with <i>search:</i> to force a web search. Check rules and figures against the official document before a submission. "
                   "Works best with the 26B or 31B model.")
        w.setWordWrap(True)
        w.setStyleSheet("color:#8a9099;")
        v.addWidget(w)
        c = QPushButton("Close")
        c.clicked.connect(self.close)
        h2 = QHBoxLayout()
        h2.addStretch(1)
        h2.addWidget(c)
        v.addLayout(h2)
        self._fill()
        if LIB.files(self.dir.text()) and not LIB.documents(self.dir.text()):
            self._index()

    def _fill(self):
        self.lst.clear()
        rows = LIB.documents(self.dir.text())
        for p, pages, chunks, sc in rows:
            self.lst.addItem("%s   -   %d pages%s" % (p, pages, "   (no text: a scan, it needs text recognition first)" if sc else ""))
        if not rows:
            self.lst.addItem("No documents yet. Press 'Add files...' and pick your PDFs or Word files.")

    def _choose(self):
        p = QFileDialog.getExistingDirectory(self, "Library folder", self.dir.text())
        if p:
            self.dir.setText(p)
            self.S["library_dir"] = p
            self.save()
            self._fill()
            self._index()

    def _add(self):
        ps, _ = QFileDialog.getOpenFileNames(self, "Add documents to the library", "", "Documents (*.pdf *.docx *.txt *.md)")
        if ps:
            LIB.add_files(self.dir.text(), ps)
            self.S["library_dir"] = self.dir.text()
            self.save()
            self._index()

    def _open(self):
        os.makedirs(self.dir.text(), exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.dir.text()))

    def _web(self, on):
        self.S["ai_web"] = bool(on)
        self.save()

    def _catalog(self):
        import library_catalog as CAT
        folder = self.dir.text()
        if not CAT.missing(folder):
            self.status.setText("All the free reference documents are already in the library.")
            return
        self.b_cat.setEnabled(False)
        self.b_idx.setEnabled(False)
        self.bar.setVisible(True)
        self.bar.setRange(0, 0)

        def work():
            try:
                got, failed = CAT.fetch(folder, lambda t, a, b: self.sig.prog.emit(t, a, b))
                LIB.index(folder, lambda t, a, b: self.sig.prog.emit(t, a, b))
                msg = "%d documents downloaded and read." % len(got)
                if failed:
                    msg += " Not available right now (try again later): %s." % "; ".join(failed[:3])
                msg += " Still add your own SANS 10400 parts (incl. XA and O), SANS 204 and the NHBRC Home Building Manual with 'Add files...' (they are paid, copyrighted documents)."
            except Exception as e:
                msg = "It stopped: %s" % e
            self.sig.done.emit(msg)
        threading.Thread(target=work, daemon=True).start()

    def _find(self):
        import library_catalog as CAT
        name = self.mun.text().strip()
        if not name:
            self.status.setText("Type the municipality or town name first.")
            return
        for b in (self.b_find, self.b_cat, self.b_idx):
            b.setEnabled(False)
        self.bar.setVisible(True)
        self.bar.setRange(0, 0)
        folder = self.dir.text()

        def work():
            try:
                saved, msg = CAT.find_municipality(name, folder, lambda t, a, b: self.sig.prog.emit(t, a, b))
                if saved:
                    LIB.index(folder, lambda t, a, b: self.sig.prog.emit(t, a, b))
            except Exception as e:
                msg = "It stopped: %s" % e
            self.sig.done.emit(msg)
        threading.Thread(target=work, daemon=True).start()

    def _prog(self, t, a, b):
        self.status.setText(t)
        self.bar.setRange(0, max(1, b))
        self.bar.setValue(a)

    def _index(self):
        self.S["library_dir"] = self.dir.text()
        self.save()
        self.b_idx.setEnabled(False)
        self.bar.setVisible(True)
        self.bar.setRange(0, 0)
        self.status.setText("Reading the documents...")
        folder = self.dir.text()

        def work():
            try:
                r = LIB.index(folder, lambda t, a, b: self.sig.prog.emit(t, a, b))
                msg = "%d documents, %d pieces ready." % (r["files"], r["chunks"])
                if r["scanned"]:
                    msg += " %d have no readable text (scans): %s." % (len(r["scanned"]), ", ".join(r["scanned"][:3]))
                if r["failed"]:
                    msg += " Could not read: %s." % r["failed"][0][:120]
            except Exception as e:
                msg = "It stopped: %s" % e
            self.sig.done.emit(msg)
        threading.Thread(target=work, daemon=True).start()

    def _done(self, msg):
        self.bar.setVisible(False)
        self.b_idx.setEnabled(True)
        self.b_cat.setEnabled(True)
        self.b_find.setEnabled(True)
        self.status.setText(msg)
        self._fill()
