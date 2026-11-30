"""First-run setup: the person using this computer types their name, position, company, phone, email and (optionally) their
registration number and photo ONCE. The email signature, new projects ('Competent person', 'Registration number',
'Report prepared by') and Invoicing then start from them, so nobody has to type them again in every tool.
Reopen any time from File > My details."""
import os

DEFAULT_COMPANY = "MCP Architecture & Interiors"

# (settings key, label, placeholder, required)
FIELDS = (("sig_name", "Your name", "e.g. Mouton Burger", True),
          ("sig_role", "Your position", "e.g. Director, Architectural technologist", False),
          ("sig_company", "Company", DEFAULT_COMPANY, False),
          ("sig_phone", "Phone", "e.g. 082 000 0000", False),
          ("sig_email", "Email", "e.g. name@mcparchitecture.co.za", False),
          ("me_reg_no", "Your SACAP registration number", "only if you have one", False))


def needs_setup(S):
    """True only for a new person: never asked before and no name in the signature yet (people who already filled in
    their signature are not bothered)."""
    return not S.get("setup_done") and not str(S.get("sig_name", "") or "").strip()


def apply_details(S, vals, photo=None):
    """Write the answers into the settings. Empty boxes do not wipe what was there, except the optional ones the person cleared."""
    for k, _l, _p, _r in FIELDS:
        v = str(vals.get(k, "") or "").strip()
        if k == "sig_company" and not v:
            v = DEFAULT_COMPANY
        S[k] = v
    if photo is not None:
        S["sig_photo"] = photo
    S["setup_done"] = True
    return S


def personal_rd_defaults(S, base):
    """The project defaults with this person's details filled in: competent person, registration number and the
    company the report is prepared by. Only fills empty values, so a loaded project keeps what it was saved with."""
    rd = dict(base)
    name = str(S.get("sig_name", "") or "").strip()
    reg = str(S.get("me_reg_no", "") or "").strip()
    comp = str(S.get("sig_company", "") or "").strip()
    if name and not rd.get("prepared_by"):
        rd["prepared_by"] = name
    if reg and not rd.get("reg_no"):
        rd["reg_no"] = reg
    if comp and (not rd.get("company") or rd.get("company") == DEFAULT_COMPANY):
        rd["company"] = comp
    return rd


from PySide6.QtCore import Qt, QTimer                                                       # noqa: E402
from PySide6.QtWidgets import (QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,  # noqa: E402
                               QPushButton, QVBoxLayout)


class FirstRunDialog(QDialog):
    """One short page. Only the name is needed; everything else can stay empty and be filled in later."""

    def __init__(self, M, parent=None, first=True):
        super().__init__(parent)
        self.M, self.S = M, M.SETTINGS
        self.photo = str(self.S.get("sig_photo", "") or "")
        self.setWindowTitle("Welcome: your details" if first else "My details")
        self.setMinimumWidth(560)
        v = QVBoxLayout(self)
        t = QLabel("Welcome! Tell the program who you are" if first else "My details")
        t.setStyleSheet("font-size:20px; font-weight:700;")
        v.addWidget(t)
        sub = QLabel("Type these once. Your email signature, new projects (competent person, registration number) and Invoicing "
                     "start from them, so you rarely type them again. Only your name is needed; the rest can wait. "
                     "Change them any time under File > My details.")
        sub.setWordWrap(True)
        v.addWidget(sub)
        f = QFormLayout()
        self.ed = {}
        for k, label, ph, req in FIELDS:
            cur = str(self.S.get(k, "") or "")
            if k == "sig_email" and not cur:
                cur = str(self.S.get("mail_address", "") or "")
            if k == "sig_company" and not cur:
                cur = DEFAULT_COMPANY
            w = QLineEdit(cur)
            w.setPlaceholderText(ph)
            w.textChanged.connect(self._soon)
            f.addRow(label + (" *" if req else ""), w)
            self.ed[k] = w
        v.addLayout(f)
        pr = QHBoxLayout()
        pr.addWidget(QLabel("Photo for your email signature"))
        self.photo_btn = QPushButton("Choose my photo...")
        self.photo_btn.clicked.connect(self.choose_photo)
        pr.addWidget(self.photo_btn)
        self.photo_clear = QPushButton("Remove photo")
        self.photo_clear.clicked.connect(self.clear_photo)
        pr.addWidget(self.photo_clear)
        pr.addStretch(1)
        v.addLayout(pr)
        v.addWidget(QLabel("<b>Your email signature will look like this</b>"))
        self.prev = QLabel()
        self.prev.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.prev.setMinimumHeight(120)
        v.addWidget(self.prev, 1)
        self.err = QLabel("")
        self.err.setStyleSheet("color:#ff9a9a;")
        v.addWidget(self.err)
        bar = QHBoxLayout()
        self.later = QPushButton("Later" if first else "Cancel")
        self.later.setToolTip("You can fill this in any time under File > My details.")
        self.later.clicked.connect(self.skip)
        bar.addWidget(self.later)
        bar.addStretch(1)
        self.ok = QPushButton("Save  →" if first else "Save")
        self.ok.setDefault(True)
        self.ok.setMinimumHeight(36)
        self.ok.setStyleSheet("font-weight:700;")
        self.ok.clicked.connect(self.save)
        bar.addWidget(self.ok)
        v.addLayout(bar)
        self._first = first
        self._t = QTimer(self)
        self._t.setSingleShot(True)
        self._t.timeout.connect(self._prev)
        self._prev()
        self.ed["sig_name"].setFocus()

    def vals(self):
        return {k: w.text().strip() for k, w in self.ed.items()}

    def _soon(self, *_a):
        self.err.setText("")
        self._t.start(250)

    def _prev(self, *_a):
        self.photo_clear.setEnabled(bool(self.photo))
        try:
            import sig_banner
            from PySide6.QtGui import QPixmap
            d = dict(self.vals(), sig_photo=self.photo, mail_address=self.S.get("mail_address", ""))
            if not d.get("sig_name"):
                d["sig_name"] = "Your name"
            img = sig_banner.render(d)
            self.prev.setPixmap(QPixmap.fromImage(img).scaledToWidth(520, Qt.TransformationMode.SmoothTransformation))
        except Exception:
            self.prev.setText("(the preview could not be drawn; your details are still saved)")

    def choose_photo(self):
        p, _ = QFileDialog.getOpenFileName(self, "Your photo", "", "Pictures (*.jpg *.jpeg *.png *.webp *.bmp)")
        if not p:
            return
        import sig_banner
        dest = os.path.join(self.M._user_data_dir(), "signature_photo.png")
        try:
            os.makedirs(os.path.dirname(dest), exist_ok=True)
        except Exception:
            pass
        if not sig_banner.prepare_photo(p, dest):
            QMessageBox.information(self, self.windowTitle(), "That picture could not be opened. Try a JPG or PNG.")
            return
        self.photo = dest
        self._prev()

    def clear_photo(self):
        self.photo = ""
        self._prev()

    def skip(self):
        if self._first:                       # do not ask again at every start; File > My details is always there
            self.S["setup_done"] = True
            try:
                self.M.save_settings()
            except Exception:
                pass
        self.reject()

    def save(self):
        if not self.ed["sig_name"].text().strip():
            self.err.setText("Please type your name (the other boxes can wait).")
            self.ed["sig_name"].setFocus()
            return
        apply_details(self.S, self.vals(), self.photo)
        try:
            self.M.save_settings()
        except Exception:
            pass
        self.accept()


def open_details(win, M, first=False):
    """Show the dialog; after a save, a project that is still empty picks up the new details."""
    ok = FirstRunDialog(M, win, first=first).exec()
    if ok:
        rd = getattr(win, "rd", None)
        if isinstance(rd, dict):
            win.rd = personal_rd_defaults(M.SETTINGS, rd)
            try:
                win._rd_to_widgets()
            except Exception:
                pass
    return ok
