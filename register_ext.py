"""Drawing register, part 2: the orders-and-revisions log (what the practice sends the client with every issue) and sending the email from the program."""
import datetime
import email as _email
import email.policy
import os
import re
import smtplib
import ssl
import sys
import tempfile
import threading
from collections import Counter
from email.message import EmailMessage
from email.utils import parsedate_to_datetime

from PySide6.QtCore import Qt, QTimer, QUrl, Signal, QPoint, QSize
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (QWidget, QAbstractItemView, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QSpinBox, QTableWidget,
                               QApplication, QInputDialog, QTableWidgetItem, QVBoxLayout, QStackedWidget, QScrollArea, QFrame, QSizePolicy)

LOGK = ("group", "priority", "type", "rev", "date", "order", "text", "extras", "kinds", "by", "req_subject", "req_date", "req_from", "sent_date", "sent_to", "status", "by_name", "by_email", "sent_subject")
LOGC = ["House or block", "Priority", "Type", "Rev", "Date", "Order number", "What was ordered or changed", "Extras the client wants", "Kind of change", "Asked by", "The client's email", "Received",
        "From", "Sent to the client on", "Sent to", "Status", "Client name", "Client email", "Email that was sent"]
TYPES = ["Order", "Change", "Issue"]
KINDS = ["Minor changes", "Medium changes", "Major changes", "Masters", "Final plans", "SDP", "NMD"]


def kind_size(kinds):
    """'major', 'medium', 'minor' or '' from the kinds text of a change."""
    k = str(kinds or "")
    return "major" if "Major" in k else "medium" if "Medium" in k else "minor" if "Minor" in k else ""


def kind_label(kinds, upper=False):
    """The tags of a change for people to read: 'major, SDP, final'."""
    k = str(kinds or "")
    bits = [x for x in (kind_size(k), "SDP" if re.search(r"\bSDP\b", k) else "", "NMD" if re.search(r"\bNMD\b", k) else "", "final" if "Final" in k else "") if x]
    t = ", ".join(bits)
    return t.upper() if upper else t
PRIO = ["", "Urgent", "Asked again"]
NOT_SORTED = "Not sorted"
NO_COMPANY = "No company"
LSTAT = ["New", "Draft", "Final", "Issued", "Superseded", "Done"]
PRESETS = {"Gmail": ("smtp.gmail.com", 465, "SSL"), "Outlook / Office 365": ("smtp.office365.com", 587, "STARTTLS"), "Other": ("", 587, "STARTTLS")}


def _iso(d):
    try:
        return parsedate_to_datetime(d).date().isoformat()
    except Exception:
        return ""


def email_picture(it, path):
    """Draws the email (subject, sender, date, text) as a picture next to the saved .eml and returns the picture's path ('' when it could not be made).
    It is a proof of what the client wrote, shown inside the order."""
    import html as _h
    try:
        from PySide6.QtCore import QSizeF
        from PySide6.QtGui import QFont, QImage, QPainter, QTextDocument
        e = lambda t: _h.escape(str(t or ""))
        body = str(it.get("body") or "").replace("\r", "")
        if not body.strip() and it.get("html"):
            body = re.sub(r"(?s)<[^>]+>", " ", re.sub(r"(?is)<(script|style).*?</\1>", "", str(it["html"])))
            body = _h.unescape(re.sub(r"[ \t]+", " ", body))
        lines = [ln.rstrip() for ln in body.split("\n") if not ln.lstrip().startswith(">")]
        body = "\n".join(lines).strip()[:3500]
        who = str(it.get("from", ""))
        m = re.match(r'\s*"?([^"<]*?)"?\s*<([^>]+)>', who)
        name, addr = (m.group(1).strip(), m.group(2)) if m else (who, "")
        initial = (name or addr or "?")[:1].upper()
        h = ('<div style="font-family:Arial;color:#202124;">'
             '<p style="font-size:19pt;margin:0 0 14px 0;">%s</p>'
             '<table cellspacing="0" cellpadding="0" width="100%%"><tr><td width="52"><table cellpadding="0" cellspacing="0"><tr><td bgcolor="#c2185b" width="40" height="40" align="center" '
             'style="color:#ffffff;font-size:17pt;">%s</td></tr></table></td>'
             '<td><b style="font-size:11pt;">%s</b> <span style="color:#5f6368;font-size:9pt;">&lt;%s&gt;</span><br>'
             '<span style="color:#5f6368;font-size:9pt;">%s</span></td></tr></table>'
             '<p style="font-size:11pt;margin-top:16px;">%s</p>%s</div>'
             % (e(it.get("subject")), e(initial), e(name or addr), e(addr), e(it.get("date")), e(body).replace("\n", "<br>"),
                ('<p style="color:#5f6368;font-size:9pt;">\U0001F4CE Attached: %s</p>' % e(", ".join(it.get("attach_names") or []))) if it.get("attach_names") else ""))
        d = QTextDocument()
        d.setDefaultFont(QFont("Arial", 10))
        d.setHtml(h)
        W, sc = 760, 2.0
        d.setPageSize(QSizeF(W, 1e7))
        hh = int(d.size().height()) + 28
        img = QImage(int(W * sc) + 40, int(hh * sc) + 24, QImage.Format.Format_RGB32)
        img.fill(0xFFFFFF)
        pa = QPainter(img)
        pa.translate(20, 14)
        pa.scale(sc, sc)
        d.drawContents(pa)
        pa.end()
        out = re.sub(r"\.eml$", "", path, flags=re.I) + ".png" if path else ""
        if not out:
            return ""
        return out if img.save(out, "PNG") else ""
    except Exception:
        return ""


def read_reference(path):
    """Subject, sender, date received and a body preview from an .eml (or the file name for any other kind of file)."""
    out = {"subject": os.path.splitext(os.path.basename(path))[0], "from": "", "date": "", "body": ""}
    low = path.lower()
    try:
        if low.endswith(".eml"):
            with open(path, "rb") as f:
                m = _email.message_from_binary_file(f, policy=email.policy.default)
            out["subject"] = str(m["subject"] or out["subject"])
            out["from"] = str(m["from"] or "")
            out["date"] = _iso(str(m["date"] or ""))
            b = m.get_body(preferencelist=("plain", "html"))
            out["body"] = (b.get_content() if b else "")[:3000]
        elif low.endswith(".msg"):
            import extract_msg
            m = extract_msg.Message(path)
            out.update({"subject": m.subject or out["subject"], "from": m.sender or "", "body": (m.body or "")[:3000]})
            out["date"] = _iso(str(m.date or ""))
    except Exception:
        pass
    if not out["date"]:
        try:
            out["date"] = datetime.date.fromtimestamp(os.path.getmtime(path)).isoformat()
        except OSError:
            pass
    return out


def find_order_no(text):
    for m in re.finditer(r"(?:purchase\s*order|order|\bPO\b)\s*(?:no\.?|number|nr\.?|#)?\s*[:\-]?\s*([A-Za-z0-9][A-Za-z0-9\-/]{3,20})", text or "", re.I):
        if re.search(r"\d", m.group(1)):
            return m.group(1)
    return ""


def short_date(iso):
    try:
        return datetime.date.fromisoformat(iso).strftime("%d %b %y").lstrip("0")
    except (ValueError, TypeError):
        return iso or ""


_KEEP = []


class EmailPreviewDialog(QDialog):
    """Two tabs: Edit (To, Cc, Subject and the text) and How it will look."""

    def __init__(self, page, to, cc, subject, body, attached):
        super().__init__(page)
        from PySide6.QtWidgets import QTabWidget, QTextBrowser
        self.setWindowTitle("Preview and edit the email")
        self.resize(780, 700)
        v = QVBoxLayout(self)
        self.tabs = QTabWidget()
        ed = QWidget()
        ev = QVBoxLayout(ed)
        f = QFormLayout()
        import chips as _chips
        self.to, self.cc, self.sub = _chips.AddressChips(to), _chips.AddressChips(cc), QLineEdit(subject)      # addresses as pebbles, like Gmail
        try:
            self.to.contacts(lambda: page._M())
            self.cc.contacts(lambda: page._M())
        except Exception:
            pass
        f.addRow("To", self.to)
        f.addRow("Cc", self.cc)
        f.addRow("Subject", self.sub)
        ev.addLayout(f)
        self.body = QPlainTextEdit(body)
        ev.addWidget(self.body, 1)
        self.tabs.addTab(ed, "Edit")
        self.view = QTextBrowser()
        self.page = page
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QImage, QTextDocument
        try:
            self.view.document().addResource(QTextDocument.ResourceType.ImageResource, QUrl("cid:mcplogo"), QImage.fromData(page.design_png()))
        except Exception:
            pass
        self.tabs.addTab(self.view, "How it will look")
        self.attached = attached
        self.tabs.currentChanged.connect(self._look)
        v.addWidget(self.tabs, 1)
        self.design_chk = QCheckBox("Send as a designed email (MCP look)")
        self.design_chk.setChecked(page.designed_on())
        self.design_chk.toggled.connect(lambda *_: self._look(self.tabs.currentIndex()))
        v.addWidget(self.design_chk)
        v.addWidget(QLabel(attached))
        bar = QHBoxLayout()
        bar.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        use = QPushButton("Use this email")
        use.setStyleSheet("font-weight:700;")
        use.clicked.connect(self.accept)
        bar.addWidget(cancel)
        bar.addWidget(use)
        v.addLayout(bar)

    def values(self):
        return self.to.text().strip(), self.cc.text().strip(), self.sub.text().strip(), self.body.toPlainText()

    def _look(self, i):
        if i != 1:
            return
        import html
        to, cc, sub, body = self.values()
        if self.design_chk.isChecked():
            try:
                _mp = list(getattr(self.page, "mail_pics", []))
                from PySide6.QtCore import QUrl as _QU
                from PySide6.QtGui import QImage as _QI, QTextDocument as _QTD
                for _i, _pc in enumerate(_mp):
                    self.view.document().addResource(_QTD.ResourceType.ImageResource, _QU("cid:mcppic%d" % _i), _QI.fromData(_pc["bytes"]))
                self.page.show_corners(self.view, self.page.design_html(sub, body, attached=self.attached, preview=True, pics=pic_srcs(_mp) or None))
                return
            except Exception:
                pass
        h = ('<div style="font-family:Segoe UI,Arial; font-size:10pt;">'
             '<table cellspacing="0" cellpadding="3"><tr><td><b>To</b></td><td>%s</td></tr>%s<tr><td><b>Subject</b></td><td><b>%s</b></td></tr></table><hr>'
             '<div style="white-space:pre-wrap;">%s</div><hr><p style="color:#777;">%s</p></div>' %
             (html.escape(to or "(nobody yet: add their email)"), ("<tr><td><b>Cc</b></td><td>%s</td></tr>" % html.escape(cc)) if cc else "",
              html.escape(sub), html.escape(body), html.escape(self.attached)))
        self.view.setHtml(h)

SIGK = (("sig_name", "Your name", "Mouton Burger"), ("sig_role", "Your position", "Director"), ("sig_company", "Company", "MCP Architecture & Interiors"),
        ("sig_phone", "Phone", "082 000 0000"), ("sig_email", "Email", "name@company.co.za"), ("sig_web", "Website", ""), ("sig_address", "Address", ""))


def signature_text(S, fallback=""):
    """The email signature of the person using this program (each person fills in their own)."""
    g = lambda k: str(S.get(k, "") or "").strip()
    lines = [g("sig_name"), g("sig_role"), g("sig_company") or "MCP Architecture & Interiors"]
    contact = " | ".join(x for x in (("Tel: " + g("sig_phone")) if g("sig_phone") else "", g("sig_email") or g("mail_address"), g("sig_web") or "www.mcparchitecture.co.za") if x)
    lines += [contact, g("sig_address")]
    lines = [x for x in lines if x]
    return "\n".join(lines) if g("sig_name") or g("sig_company") else fallback


class _SigCombo(QComboBox):
    """An editable drop-down that behaves like the line edit it replaces (text / setText / textChanged)."""
    textChanged = Signal(str)

    def __init__(self, value="", items=(), ph=""):
        super().__init__()
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        seen = set()
        for it in list(items):
            it = str(it or "").strip()
            if it and it.lower() not in seen:
                seen.add(it.lower())
                self.addItem(it)
        self.setEditText(str(value or ""))
        self.lineEdit().setPlaceholderText(ph)
        self.editTextChanged.connect(self.textChanged.emit)

    def text(self):
        return self.currentText()

    def setText(self, t):
        self.setEditText(str(t or ""))


class SignatureDialog(QDialog):
    """Your own details for the signature at the bottom of the register email. The background, logo and website are fixed;
    you type your name, position, phone and email and choose your photo."""

    FIELDS = (("sig_name", "Your name", "Mouton Burger"), ("sig_role", "Your position", "Director"),
              ("sig_phone", "Phone", "082 000 0000"), ("sig_email", "Email", "name@company.co.za"))

    def __init__(self, M, parent=None, store=None, on_save=None, title="My email signature", tag=""):
        super().__init__(parent)
        from PySide6.QtCore import QTimer as _QT
        self.M, self.S = M, (store if store is not None else M.SETTINGS)
        self._on_save, self._tag = on_save, tag
        self.photo = str(self.S.get("sig_photo", "") or "")
        self._new_photo = ""
        self.setWindowTitle(title)
        self.resize(780, 640)
        v = QVBoxLayout(self)
        v.addWidget(QLabel("Fill in your own details and choose your photo. The background, logo and website are the same for everyone. "
                           "This goes at the bottom of every register email you send from this computer."))
        G = self.M.SETTINGS
        pr0 = QHBoxLayout()                                           # presets: switch name, position, phone and email in one go
        pr0.addWidget(QLabel("Preset"))
        self.preset = QComboBox()
        self.preset.setMinimumWidth(260)
        pr0.addWidget(self.preset)
        b_sv = QPushButton("Save as preset...")
        b_sv.clicked.connect(self.save_preset)
        pr0.addWidget(b_sv)
        self.b_del = QPushButton("Delete preset")
        self.b_del.clicked.connect(self.delete_preset)
        pr0.addWidget(self.b_del)
        pr0.addStretch(1)
        v.addLayout(pr0)
        mails = [self.S.get("sig_email", ""), self.S.get("mail_address", ""), G.get("mail_address", "")]
        for a in G.get("mail_accounts") or []:
            mails.append(a.get("address", ""))
        mails += list(G.get("sig_emails") or [])
        phones = [self.S.get("sig_phone", "")] + list(G.get("sig_phones") or [])
        f = QFormLayout()
        self.ed = {}
        for k, label, ph in self.FIELDS:
            val = str(self.S.get(k, "") or (self.S.get("mail_address", "") if k == "sig_email" else ""))
            if k == "sig_email":
                w = _SigCombo(val, mails, ph)
            elif k == "sig_phone":
                w = _SigCombo(val, phones, ph)
            else:
                w = QLineEdit(val)
                w.setPlaceholderText(ph)
            w.textChanged.connect(self._prev_soon)
            f.addRow(label, w)
            self.ed[k] = w
        v.addLayout(f)
        self._fill_presets()
        self.preset.activated.connect(self._preset_chosen)
        pr = QHBoxLayout()
        pr.addWidget(QLabel("Your photo"))
        self.photo_btn = QPushButton("Choose my photo...")
        self.photo_btn.clicked.connect(self.choose_photo)
        pr.addWidget(self.photo_btn)
        self.photo_clear = QPushButton("Remove photo")
        self.photo_clear.clicked.connect(self.clear_photo)
        pr.addWidget(self.photo_clear)
        pr.addStretch(1)
        v.addLayout(pr)
        v.addWidget(QLabel("<b>How it will look</b>"))
        self.prev = QLabel()
        self.prev.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(self.prev, 1)
        self.note = QLabel("Use a head-and-shoulders photo with a plain background. It is cut to the slanted shape on the left.")
        self.note.setStyleSheet("color:gray;")
        self.note.setWordWrap(True)
        v.addWidget(self.note)
        bar = QHBoxLayout()
        bar.addStretch(1)
        ok = QPushButton("Save")
        ok.setStyleSheet("font-weight:700;")
        ok.clicked.connect(self.save)
        bar.addWidget(ok)
        v.addLayout(bar)
        self._t = _QT(self)
        self._t.setSingleShot(True)
        self._t.timeout.connect(self._prev)
        self._prev()

    def _vals(self):
        return {k: w.text().strip() for k, w in self.ed.items()}

    def _presets(self):
        return self.M.SETTINGS.setdefault("sig_presets", [])

    def _fill_presets(self):
        self.preset.blockSignals(True)
        self.preset.clear()
        self.preset.addItem("Switch to a preset...", None)
        for p_ in self._presets():
            self.preset.addItem("%s  (%s)" % (p_.get("name", ""), p_.get("sig_email", "")), p_)
        self.preset.blockSignals(False)
        self.b_del.setEnabled(self.preset.count() > 1)

    def _preset_chosen(self, i):
        p_ = self.preset.itemData(i)
        if not p_:
            return
        for k in ("sig_name", "sig_role", "sig_phone", "sig_email"):
            if k in self.ed and p_.get(k) is not None:
                self.ed[k].setText(p_.get(k, ""))
        self._prev()

    def save_preset(self):
        from PySide6.QtWidgets import QInputDialog
        d = self._vals()
        nm, ok = QInputDialog.getText(self, "Preset", "Name for this preset (for example Gmail, or Office):", text=d.get("sig_email", ""))
        nm = (nm or "").strip()
        if not ok or not nm:
            return
        L = [p_ for p_ in self._presets() if str(p_.get("name", "")).lower() != nm.lower()]
        L.append(dict(d, name=nm))
        self.M.SETTINGS["sig_presets"] = L
        self.M.save_settings()
        self._fill_presets()
        self.preset.setCurrentIndex(self.preset.count() - 1)

    def delete_preset(self):
        p_ = self.preset.currentData()
        if not p_:
            QMessageBox.information(self, "Preset", "Choose the preset to delete in the list first.")
            return
        self.M.SETTINGS["sig_presets"] = [x for x in self._presets() if x is not p_ and x.get("name") != p_.get("name")]
        self.M.save_settings()
        self._fill_presets()

    def _prev_soon(self, *_a):
        self._t.start(250)

    def _prev(self, *_a):
        import sig_banner
        from PySide6.QtGui import QPixmap
        d = dict(self._vals(), sig_photo=self.photo, mail_address=self.S.get("mail_address", ""))
        if not d.get("sig_name"):
            d["sig_name"] = "Your name"
        img = sig_banner.render(d)
        self.prev.setPixmap(QPixmap.fromImage(img).scaledToWidth(720, Qt.TransformationMode.SmoothTransformation))
        self.photo_clear.setEnabled(bool(self.photo))

    def choose_photo(self):
        p, _ = QFileDialog.getOpenFileName(self, "Your photo", "", "Pictures (*.jpg *.jpeg *.png *.webp *.bmp)")
        if not p:
            return
        import sig_banner
        dest = os.path.join(self.M._user_data_dir(), "signature_photo%s.png" % self._tag)
        try:
            os.makedirs(os.path.dirname(dest), exist_ok=True)
        except Exception:
            pass
        if not sig_banner.prepare_photo(p, dest):
            QMessageBox.information(self, "My email signature", "That picture could not be opened. Try a JPG or PNG.")
            return
        self.photo = self._new_photo = dest
        self._prev()

    def clear_photo(self):
        self.photo = ""
        self._prev()

    def save(self):
        self.S.update(self._vals())
        try:                                                              # the emails and numbers used are remembered for the drop-downs
            G = self.M.SETTINGS
            for key, fld in (("sig_emails", "sig_email"), ("sig_phones", "sig_phone")):
                val = self.S.get(fld, "")
                L = [x for x in (G.get(key) or []) if str(x).lower() != str(val).lower()]
                if val:
                    L.insert(0, val)
                G[key] = L[:12]
        except Exception:
            pass
        self.S["sig_photo"] = self.photo
        self.S.setdefault("sig_company", "MCP Architecture & Interiors")
        if self._on_save:
            self._on_save(self.S)
        self.M.save_settings()
        self.accept()


class AccountDialog(QDialog):
    """Type the email address and password, press Connect. The mail server is found by the program.
    Gmail needs an app password (the program shows where to get it) or the Sign in with Google button."""
    signed = Signal(bool, str)
    conn = Signal(bool, str, object)
    prog = Signal(str)

    def __init__(self, M, parent=None):
        super().__init__(parent)
        import mail_oauth
        self.mo = mail_oauth
        self.M = M
        self.S = M.SETTINGS
        self.setWindowTitle("Email account")
        self.resize(480, 300)
        v = QVBoxLayout(self)
        v.addWidget(QLabel("<b>Your email address</b>"))
        self.addr = QLineEdit(self.S.get("mail_address", ""))
        self.addr.setPlaceholderText("name@company.co.za")
        v.addWidget(self.addr)
        self.pw_lbl = QLabel("<b>Your email password</b>")
        v.addWidget(self.pw_lbl)
        self.pw = QLineEdit(self.S.get("smtp_pass", ""))
        self.pw.setEchoMode(QLineEdit.EchoMode.Password)
        v.addWidget(self.pw)
        self.hint = QLabel("")
        self.hint.setWordWrap(True)
        self.hint.setOpenExternalLinks(True)
        v.addWidget(self.hint)
        self.gbtn = QPushButton("Open Google's page to make the app password")
        self.gbtn.clicked.connect(self.open_app_pw)
        v.addWidget(self.gbtn)
        self._pw_mode = False
        self._closed = False
        self.finished.connect(lambda *_: setattr(self, "_closed", True))
        self.connect_b = QPushButton("Connect")
        self.connect_b.setMinimumHeight(40)
        self.connect_b.setStyleSheet("font-weight:700;")
        self.connect_b.clicked.connect(self.connect_now)
        v.addWidget(self.connect_b)
        self.pwlink = QPushButton("")
        self.pwlink.setFlat(True)
        self.pwlink.setStyleSheet("color: gray; text-decoration: underline; border: none;")
        self.pwlink.clicked.connect(self._toggle_pw)
        v.addWidget(self.pwlink)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        self.reqbtn = QPushButton("Ask for access (opens an email to the person who manages the program)")
        self.reqbtn.setVisible(False)
        self.reqbtn.clicked.connect(self.ask_access)
        v.addWidget(self.reqbtn)
        self.adv = QCheckBox("Other ways to connect (sign in with Google / Microsoft, or type the server by hand)")
        v.addWidget(self.adv)
        from PySide6.QtWidgets import QGroupBox, QWidget
        self.adv_w = QWidget()
        av = QVBoxLayout(self.adv_w)
        av.setContentsMargins(0, 0, 0, 0)
        self.prov = QComboBox()
        self.prov.addItems(["Gmail: sign in with Google", "Outlook / Microsoft 365: sign in with Microsoft", "Type the mail server by hand"])
        k0 = self.S.get("mail_provider", "smtp")
        self.prov.setCurrentIndex({"gmail": 0, "outlook": 1, "smtp": 2}.get(k0, 2))
        av.addWidget(self.prov)
        self.signbtn = QPushButton("")
        self.signbtn.setMinimumHeight(36)
        self.signbtn.clicked.connect(self.sign_in)
        av.addWidget(self.signbtn)
        self._show_setup = False
        self.setup_btn = QPushButton("Sign-in is not switched on yet: set it up (one time)...")
        self.setup_btn.clicked.connect(self._open_setup)
        av.addWidget(self.setup_btn)
        self.setup = QGroupBox("One-time setup of this program (whoever manages it)")
        sf = QFormLayout(self.setup)
        self.help = QLabel("")
        self.help.setWordWrap(True)
        self.help.setStyleSheet("color: gray; font-size: 11px;")
        sf.addRow(self.help)
        self.cid = QLineEdit()
        self.csec = QLineEdit()
        self.csec.setEchoMode(QLineEdit.EchoMode.Password)
        sf.addRow("Client ID", self.cid)
        self.csec_lbl = QLabel("Client secret")
        sf.addRow(self.csec_lbl, self.csec)
        av.addWidget(self.setup)
        self.smtp = QGroupBox("Mail server")
        mf = QFormLayout(self.smtp)
        self.host = QLineEdit(self.S.get("smtp_host", ""))
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(int(self.S.get("smtp_port") or 587))
        self.sec = QComboBox()
        self.sec.addItems(["SSL", "STARTTLS", "None"])
        self.sec.setCurrentText(self.S.get("smtp_security") or "STARTTLS")
        self.user = QLineEdit(self.S.get("smtp_user", ""))
        for k, w in (("Server", self.host), ("Port", self.port), ("Security", self.sec), ("User name", self.user)):
            mf.addRow(k, w)
        av.addWidget(self.smtp)
        self.adv_w.setVisible(False)
        v.addWidget(self.adv_w)
        self.bcc = QCheckBox("Send myself a copy of every email I send")
        self.bcc.setChecked(bool(self.S.get("smtp_bcc_me", True)))
        v.addWidget(self.bcc)
        other = QLabel("<b>Other accounts:</b> any account you added in the Mail tab (Gmail or other email) can send the register too. "
                       "Choose it under <b>Send from</b> on the <b>Check and send</b> page. The Gmail address book can be exported and imported there (<b>Address book</b>).")
        other.setWordWrap(True)
        other.setStyleSheet("color:gray;")
        v.addWidget(other)
        v.addStretch(1)
        bar = QHBoxLayout()
        self.test_b = QPushButton("Send a test to myself")
        self.out_b = QPushButton("Disconnect")
        ok = QPushButton("Done")
        self.test_b.clicked.connect(self.test)
        self.out_b.clicked.connect(self.sign_out)
        ok.clicked.connect(self.finish_up)
        for b in (self.test_b, self.out_b):
            bar.addWidget(b)
        bar.addStretch(1)
        bar.addWidget(ok)
        v.addLayout(bar)
        self.adv.toggled.connect(self.adv_w.setVisible)
        self.prov.currentIndexChanged.connect(self.refresh)
        self.addr.textChanged.connect(self.refresh)
        self.signed.connect(self._signed)
        self.conn.connect(self._connected)
        self.prog.connect(self.status.setText)
        self.refresh()
        if self.S.get("mail_provider") in ("gmail", "outlook") and self.mo.signed_in(self.S, self.S.get("mail_provider")):
            self.status.setText("Connected with %s. Mail goes from %s." % ("Google" if self.S["mail_provider"] == "gmail" else "Microsoft", self.S.get("mail_address", "")))
        elif self.S.get("smtp_host") and self.S.get("mail_address"):
            self.status.setText("Connected. Mail goes from %s." % self.S["mail_address"])
        if self.S.get("contacts_note") and self.S.get("mail_provider") == "gmail":
            self.status.setText(self.status.text() + "\nTo find your Gmail contacts when you type a name, press Sign in with Google once more and allow contacts.")

    def key(self):
        return ("gmail", "outlook", "smtp")[self.prov.currentIndex()]

    def _domain(self):
        a = self.addr.text().strip().lower()
        return a.split("@")[1] if "@" in a else ""

    def refresh(self):
        import mail_autoconfig as ac
        d = self._domain()
        link = ac.APP_PASSWORD_DOMAINS.get(d)
        self.easy = d in ("gmail.com", "googlemail.com") and self.mo.configured(self.S, "gmail") and not self._pw_mode
        self.pwlink.setVisible(False)
        self.adv.setVisible(False)
        self.bcc.setVisible(False)
        self.test_b.setVisible(False)
        self.out_b.setVisible(bool(mail_ready(self.S)))
        self.pwlink.setText("Use an app password instead" if self.easy else "Back: sign in with Google instead")
        self.pw_lbl.setVisible(not self.easy and bool(d))
        self.pw.setVisible(not self.easy and bool(d))
        self.connect_b.setText("Sign in with Google" if (self.easy or not d) else "Connect")
        self.connect_b.setVisible(True)
        self.gbtn.setVisible(bool(link) and not self.easy)
        if self.easy or not d:
            self.hint.setText("Type your Gmail address, then press the button. Google's own window opens: sign in there and press Allow.")
        elif link:
            self.pw_lbl.setText("<b>App password</b> (not your normal password)")
            self.hint.setText("%s does not accept your normal password in other programs. Press the button below, sign in, make an app password "
                              "(Google asks for 2-step verification once) and paste the 16 letters here." % d.split(".")[0].title())
        else:
            self.pw_lbl.setText("<b>Your email password</b>")
            self.hint.setText("")
        k = self.key()
        oauth = k in ("gmail", "outlook")
        self.signbtn.setVisible(oauth)
        self.smtp.setVisible(k == "smtp")
        need = oauth and not self.mo.configured(self.S, k)
        self.setup.setVisible(need and self._show_setup)
        self.setup_btn.setVisible(need and not self._show_setup)
        if oauth:
            name = "Google" if k == "gmail" else "Microsoft"
            self.signbtn.setText("Sign in with " + name)
            self.signbtn.setEnabled(not need)
            P = self.mo.PROVIDERS[k]
            self.cid.setText(self.S.get(P["id"], ""))
            self.csec.setText(self.S.get(P["secret"], "") if P["secret"] else "")
            self.csec.setVisible(bool(P["secret"]))
            self.csec_lbl.setVisible(bool(P["secret"]))
            self.help.setText(
                "Someone sets this up once (about 10 minutes) and it then works for everybody. In Google Cloud Console: make a project, switch on the Gmail API, "
                "set up the consent screen and publish it, then create an OAuth client of type 'Desktop app'. Paste its Client ID and Client secret here."
                if k == "gmail" else
                "Someone sets this up once. In the Azure portal > App registrations: new registration (any account type), redirect URI 'Public client' "
                "http://localhost, API permission Mail.Send (delegated). Paste the Application (client) ID here.")

    def open_app_pw(self):
        import webbrowser
        import mail_autoconfig as ac
        webbrowser.open(ac.APP_PASSWORD_DOMAINS.get(self._domain(), "https://myaccount.google.com/apppasswords"))

    def _safe(self, sig, *a):
        try:
            if not self._closed:
                sig.emit(*a)
            elif sig is self.signed and a and a[0]:
                self.M.save_settings()      # signed in after the window was closed: still keep the link
        except RuntimeError:
            pass

    def ask_access(self):
        import urllib.parse
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        admin = str(self.mo._bundled().get("admin_email", "") or "")
        me = self.addr.text().strip()
        q = urllib.parse.quote
        QDesktopServices.openUrl(QUrl("mailto:%s?subject=%s&body=%s" % (
            admin, q("Please approve my Gmail for the drawing register"),
            q("Please add this Gmail address so I can sign in to the drawing register:\n\n%s\n" % me))))

    def _toggle_pw(self):
        self._pw_mode = not self._pw_mode
        self.refresh()

    def connect_now(self):
        import mail_autoconfig as ac
        addr, pw = self.addr.text().strip(), self.pw.text()
        if not addr:
            self.status.setText("Type your email address first.")
            return
        if self.easy:
            if "@" not in addr:
                self.status.setText("Type your Gmail address first.")
                return
            self.prov.setCurrentIndex(0)
            self.sign_in()
            return
        if not addr or not pw:
            self.status.setText("Type your email address and password first.")
            return
        if self._domain() in ("gmail.com", "googlemail.com") and len(pw.replace(" ", "")) != 16:
            self.status.setText("That is not an app password. Gmail app passwords are 16 letters (shown in groups of four). Press the button above, "
                                "make one in your Google account, and paste it here instead of your normal password.")
            return
        self.connect_b.setEnabled(False)
        self.status.setText("Connecting...")

        def work():
            try:
                cfg = ac.detect(addr, pw.replace(" ", "") if self._domain() in ac.APP_PASSWORD_DOMAINS else pw, progress=lambda t: self._safe(self.prog, t))
                self._safe(self.conn, True, "", cfg)
            except Exception as e:
                self._safe(self.conn, False, str(e), None)
        threading.Thread(target=work, daemon=True).start()

    def _connected(self, ok, msg, cfg):
        self.connect_b.setEnabled(True)
        if not ok:
            self.status.setText("Could not connect: " + msg)
            return
        pw = self.pw.text()
        if "@" in self.addr.text() and self._domain() in ("gmail.com", "googlemail.com", "yahoo.com", "icloud.com", "me.com"):
            pw = pw.replace(" ", "")
        self.S.update(cfg)
        self.S.update({"mail_provider": "smtp", "mail_address": self.addr.text().strip(), "smtp_pass": pw, "smtp_from": self.addr.text().strip(),
                       "smtp_bcc_me": self.bcc.isChecked()})
        self.M.save_settings()
        self.host.setText(cfg["smtp_host"])
        self.status.setText("Connected (%s). You can send from the program now." % cfg["smtp_host"])

    def _open_setup(self):
        self._show_setup = True
        self.refresh()

    def _save_ids(self):
        k = self.key()
        if k in ("gmail", "outlook"):
            P = self.mo.PROVIDERS[k]
            if self.cid.text().strip():
                self.S[P["id"]] = self.cid.text().strip()
            if P["secret"] and self.csec.text().strip():
                self.S[P["secret"]] = self.csec.text().strip()

    def sign_in(self):
        self._save_ids()
        k = self.key()
        if not self.mo.configured(self.S, k):
            self.status.setText("Sign-in is not switched on yet.")
            return
        self.S["mail_provider"], self.S["mail_address"] = k, self.addr.text().strip()
        self.signbtn.setEnabled(False)
        self.status.setText("Your browser has opened. Sign in there, then come back here...")
        self.mo.sign_in_thread(self.S, k, self.addr.text().strip(), lambda ok, m: self._safe(self.signed, ok, m))

    def _signed(self, ok, msg):
        self.signbtn.setEnabled(True)
        if ok:
            if msg:
                self.S["mail_address"] = msg
                self.addr.setText(msg)
            self.M.save_settings()
            try:
                import contacts
                contacts.refresh_async(self.M, force=True)
            except Exception:
                pass
            self.refresh()
            self.status.setText("Signed in as %s. You can send from the program now." % (msg or "your account"))
        elif "access_denied" in msg and self.S.get("mail_provider") == "gmail":
            self.status.setText("Google says this address is not approved for the program yet. Press the button below to ask for access; "
                                "once you are approved, press Sign in with Google again.")
            self.reqbtn.setVisible(True)
        else:
            self.status.setText("Could not sign in: " + msg)

    def sign_out(self):
        for k in ("gmail", "outlook"):
            self.mo.sign_out(self.S, k)
        self.S.update({"smtp_pass": "", "smtp_host": "", "mail_provider": ""})
        self.pw.setText("")
        self.M.save_settings()
        self.status.setText("Disconnected.")

    def _commit(self):
        self._save_ids()
        self.S["smtp_bcc_me"] = self.bcc.isChecked()
        if self.adv.isChecked() and self.key() == "smtp" and self.host.text().strip():
            self.S.update({"mail_provider": "smtp", "mail_address": self.addr.text().strip(), "smtp_host": self.host.text().strip(),
                           "smtp_port": self.port.value(), "smtp_security": self.sec.currentText(), "smtp_user": self.user.text().strip() or self.addr.text().strip(),
                           "smtp_pass": self.pw.text(), "smtp_from": self.addr.text().strip()})
        self.M.save_settings()

    def finish_up(self):
        try:
            self._commit()
        except Exception:
            pass
        self.accept()

    def test(self):
        self._commit()
        try:
            addr = self.S.get("mail_address", "")
            m = EmailMessage()
            m["From"], m["To"], m["Subject"] = addr, addr, "Drawing register: test"
            m.set_content("This is a test from the drawing register. The email account works.")
            deliver(self.S, m)
            self.status.setText("Test sent to %s." % addr)
        except Exception as e:
            self.status.setText("Could not send: %s" % e)


def mail_ready(S):
    import mail_oauth
    k = S.get("mail_provider") or ("smtp" if S.get("smtp_host") else "")
    if k in ("gmail", "outlook"):
        return mail_oauth.signed_in(S, k)
    return bool(S.get("smtp_host") and S.get("mail_address") or S.get("smtp_host") and S.get("smtp_user"))


def deliver(S, m, bcc_me=False, thread_id="", progress=None):
    """Send m through the chosen account. The copy to myself is a Bcc header (web services) or an extra recipient (mail server)."""
    import mail_oauth
    k = S.get("mail_provider") or "smtp"
    me = S.get("mail_address") or S.get("smtp_user") or ""
    if k in ("gmail", "outlook"):
        if bcc_me and me:
            m["Bcc"] = me
        info = mail_oauth.send(S, k, m, thread_id, progress=(lambda f, l="Sending": progress(f, l)) if progress else None) or {}
        if k == "gmail" and (thread_id or info.get("threadId")):
            if progress:
                progress(1.0, "Keeping it in the conversation")                           # a reply belongs to the conversation: it stays in the inbox (Gmail files what you send under Sent only)
            keep_in_inbox(S, [t_ for t_ in (thread_id, info.get("threadId")) if t_], info.get("id", ""), conversation_only=not thread_id)
        return
    c = {x: S.get(x, "") for x in ("smtp_host", "smtp_port", "smtp_security", "smtp_user", "smtp_pass")}
    rc = [a for hdr in ("To", "Cc") for a in addresses(m[hdr] or "")] + ([me] if bcc_me and me else [])
    cb_ = (lambda f: progress(f, "Sending")) if progress else None
    MailMixin._send_with_bcc(c, m, rc, cb_) if rc else smtp_send(c, m, cb_)
    if progress and S.get("imap_host"):
        progress(1.0, "Saving a copy in Sent")
    if S.get("imap_host"):                                       # a non-Gmail account in the Mail tab: keep a copy in its Sent folder
        try:
            import mail_imap
            mail_imap.append_sent(S, m, also_inbox=bool(thread_id))
        except Exception:
            pass


def _mail_diag(text):
    try:
        import sys as _s
        m_ = _s.modules.get("mot_xa_energy") or _s.modules.get("__main__")
        m_.diag_log("Mail: " + text)
    except Exception:
        pass


def keep_in_inbox(S, tids, sent_id="", conversation_only=False):
    """A reply sent from the program keeps its conversation in the Inbox. Gmail files a sent message under Sent only, and it attaches the reply to the
    conversation a moment AFTER it accepted it, so the Inbox label is put on the whole conversation now, and checked again after 3 and 10 seconds
    (repaired when a message, the reply included, is still without it). Every step is written to the diagnostics log."""
    import mail_oauth
    tids = list(dict.fromkeys(t for t in tids if t))
    if not tids:
        return
    # Gmail sorts a client's mail into the Updates (or Promotions...) tab; the Inbox list shows Primary, and Gmail matches the Inbox label and the tab per email,
    # so a conversation with someone you write back and forth with is moved to Primary when you reply (what Gmail's own 'Move to Primary' does).
    TABS = ["CATEGORY_UPDATES", "CATEGORY_PROMOTIONS", "CATEGORY_SOCIAL", "CATEGORY_FORUMS"]
    BODY = {"addLabelIds": ["INBOX", "CATEGORY_PERSONAL"], "removeLabelIds": TABS}
    SYS = {"INBOX", "SENT", "DRAFT", "SPAM", "TRASH", "UNREAD", "STARRED", "IMPORTANT", "CHAT"}

    def group_labels(t_):
        """The labels you put on this conversation (your own groups), so the reply and the client's next mail land in the same group."""
        th = mail_oauth.gmail_call(S, "GET", "threads/%s" % t_, {"format": "minimal"})
        out = []
        for m in th.get("messages") or []:
            for x in m.get("labelIds") or []:
                if x not in SYS and not x.startswith("CATEGORY_") and x not in out:
                    out.append(x)
        return out, th

    if conversation_only:
        # a mail written from scratch (no reply) only counts as a conversation when somebody has already written back in that thread
        keep = []
        for t_ in tids:
            try:
                th = mail_oauth.gmail_call(S, "GET", "threads/%s" % t_, {"format": "minimal"})
                if any("SENT" not in (m.get("labelIds") or []) for m in th.get("messages") or []):
                    keep.append(t_)
            except Exception:
                pass
        tids = keep
        if not tids:
            return

    def put(t_):
        try:
            body = dict(BODY)
            try:
                body["addLabelIds"] = BODY["addLabelIds"] + [x for x in group_labels(t_)[0] if x not in BODY["addLabelIds"]]
            except Exception:
                pass
            mail_oauth.gmail_call(S, "POST", "threads/%s/modify" % t_, body=body)
        except Exception:                                                  # an account that refuses the tab labels still gets the Inbox one
            mail_oauth.gmail_call(S, "POST", "threads/%s/modify" % t_, body={"addLabelIds": ["INBOX"], "removeLabelIds": []})

    def check(when):
        for t_ in tids:
            try:
                th = mail_oauth.gmail_call(S, "GET", "threads/%s" % t_, {"format": "minimal"})
                msgs = th.get("messages") or []
                live = [m for m in msgs if "TRASH" not in (m.get("labelIds") or [])]
                miss = [m.get("id") for m in live if "INBOX" not in (m.get("labelIds") or [])]
                tabbed = [m.get("id") for m in live if any(x in (m.get("labelIds") or []) for x in TABS)]
                has_sent = any(m.get("id") == sent_id for m in msgs) if sent_id else True
                if miss or tabbed or not has_sent:
                    put(t_)
                    _mail_diag("reply %s: conversation %s put back in the Inbox (Primary) at %s (%d of %d messages were not in the Inbox, %d in another tab%s)" % (
                        sent_id, t_, when, len(miss), len(msgs), len(tabbed), "" if has_sent else "; the reply was not in it yet"))
                    if not has_sent:
                        return False
                elif when == "send":
                    _mail_diag("reply %s: conversation %s is in the Inbox (%d messages)" % (sent_id, t_, len(msgs)))
            except Exception as e:
                _mail_diag("reply %s: keeping conversation %s in the Inbox failed at %s: %s" % (sent_id, t_, when, e))
                return False
        return True

    try:
        put(tids[0])
    except Exception as e:
        _mail_diag("reply %s: first Inbox label on %s failed: %s" % (sent_id, tids[0], e))
    check("send")

    def later():
        import time as _t
        for wait_, name_ in ((3, "3 s"), (7, "10 s")):
            _t.sleep(wait_)
            check(name_)
    import threading as _th
    _th.Thread(target=later, daemon=True).start()


def smtp_send(c, msg, progress=None):
    host, port, sec = c["smtp_host"], int(c["smtp_port"]), c["smtp_security"]
    if not host:
        raise RuntimeError("no mail server set")
    ctx = ssl.create_default_context()
    if sec == "SSL":
        s = smtplib.SMTP_SSL(host, port, context=ctx, timeout=90)
    else:
        s = smtplib.SMTP(host, port, timeout=90)
        s.ehlo()
        if sec == "STARTTLS":
            s.starttls(context=ctx)
            s.ehlo()
    try:
        if c.get("smtp_user"):
            s.login(c["smtp_user"], c.get("smtp_pass", ""))
        _chunked(s, progress)
        s.send_message(msg)
    finally:
        try:
            s.quit()
        except Exception:
            pass


def _chunked(s, progress):
    """The message goes to the mail server in pieces, and progress(fraction) is told how much has gone."""
    if not progress:
        return
    orig = s.send

    def send(data):
        b = data.encode("utf-8", "surrogateescape") if isinstance(data, str) else bytes(data)
        if len(b) < 65536:
            return orig(b)
        n = len(b)
        for i in range(0, n, 65536):
            orig(b[i:i + 65536])
            progress(min(1.0, (i + 65536) / float(n)))
    s.send = send


def addresses(t):
    return [a.strip() for a in re.split(r"[;,]", t or "") if a.strip()]


LIMIT_MB = 17.0      # raw size per email: mail adds about a third when it encodes attachments, and most servers stop at 20 to 25 MB

LEVELS = [("normal", 150, 75), ("strong", 110, 55)]


def shrink_pdf(src, dst, level=0):
    """A smaller copy of a PDF: pictures are scaled down to print-sheet quality and the file is cleaned and compressed."""
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz
    _n, dpi, q = LEVELS[min(level, len(LEVELS) - 1)]
    d = fitz.open(src)
    try:
        d.rewrite_images(dpi_threshold=dpi + 30, dpi_target=dpi, quality=q)
    except Exception:
        pass
    d.save(dst, garbage=4, deflate=True, clean=True)
    d.close()


def split_parts(files, limit_mb=LIMIT_MB):
    """Share the files over as few emails as possible, each under the limit (a file bigger than the limit goes alone)."""
    parts, sizes = [], []
    for p in sorted(files, key=lambda x: -os.path.getsize(x)):
        mb = os.path.getsize(p) / 1e6
        for i, used in enumerate(sizes):
            if used + mb <= limit_mb:
                parts[i].append(p)
                sizes[i] += mb
                break
        else:
            parts.append([p])
            sizes.append(mb)
    return parts


class ManualIndexDialog(QDialog):
    """A sheet index typed by hand, for people whose drawing program does not make one: block or house, drawing number, title, revision, size and whether it goes today."""

    STATES = (("today", "Issued today"), ("earlier", "Issued earlier"), ("not", "Not yet issued"))

    def __init__(self, page, rows, files=(), parent=None):
        super().__init__(parent or page)
        self.setWindowTitle("My own sheet index")
        self.resize(900, 560)
        v = QVBoxLayout(self)
        n = QLabel("Type the drawings of the project here, or paste a list (one drawing per line: number, title, revision, size, separated by a tab, a comma or a |). "
                   "Choose for each one if it goes today, went earlier or is not issued yet. The email and the sheet index PDF are made from this list.")
        n.setWordWrap(True)
        v.addWidget(n)
        self.t = QTableWidget(0, 6)
        self.t.setHorizontalHeaderLabels(["Block / house", "No", "Title", "Rev", "Size, scale", "Status"])
        self.t.horizontalHeader().setStretchLastSection(False)
        for i, w in enumerate((150, 80, 330, 60, 110, 140)):
            self.t.setColumnWidth(i, w)
        v.addWidget(self.t, 1)
        for r in rows:
            self._row(r)
        bar = QHBoxLayout()
        for text, fn in (("+ Add a drawing", lambda: self._row({})), ("Remove the selected", self._remove), ("Paste a list...", self._paste),
                         ("Add the files I attached", lambda: self._from_files(files))):
            b = QPushButton(text)
            b.clicked.connect(fn)
            bar.addWidget(b)
        bar.addStretch(1)
        v.addLayout(bar)
        bb = QHBoxLayout()
        bb.addStretch(1)
        c = QPushButton("Cancel")
        c.clicked.connect(self.reject)
        ok = QPushButton("Use this sheet index")
        ok.setStyleSheet("font-weight:700;")
        ok.clicked.connect(self.accept)
        bb.addWidget(c)
        bb.addWidget(ok)
        v.addLayout(bb)

    def _row(self, r):
        i = self.t.rowCount()
        self.t.insertRow(i)
        for c, k in enumerate(("group", "no", "title", "rev", "size")):
            self.t.setItem(i, c, QTableWidgetItem(str(r.get(k, "") or "")))
        cb = QComboBox()
        for k, lab in self.STATES:
            cb.addItem(lab, k)
        cb.setCurrentIndex(max(0, cb.findData(r.get("status", "today"))))
        self.t.setCellWidget(i, 5, cb)

    def _remove(self):
        for i in sorted({x.row() for x in self.t.selectedIndexes()}, reverse=True):
            self.t.removeRow(i)

    def _paste(self):
        from PySide6.QtWidgets import QInputDialog
        txt, ok = QInputDialog.getMultiLineText(self, "Paste a list", "One drawing per line: number, title, revision, size", "")
        if not ok:
            return
        for ln in txt.split("\n"):
            if not ln.strip():
                continue
            f = [x.strip() for x in re.split(r"\t|\||;|,|\s{2,}", ln) if x.strip()]
            self._row({"no": f[0], "title": f[1] if len(f) > 1 else "", "rev": f[2] if len(f) > 2 else "", "size": f[3] if len(f) > 3 else ""} if len(f) > 1 else {"title": f[0]})

    def _from_files(self, files):
        have = {self.t.item(i, 1).text().strip().lower() for i in range(self.t.rowCount()) if self.t.item(i, 1)}
        for pth in files:
            b = re.sub(r"^\d+_\d+_", "", os.path.splitext(os.path.basename(pth))[0])
            m = re.match(r"^([A-Za-z]{0,3}[-_ ]?\d{1,4}[A-Za-z]?)[\s_.-]+(.+)$", b)
            no, title = (m.group(1), m.group(2)) if m else ("", b)
            if no.lower() not in have or not no:
                self._row({"no": no, "title": title.replace("_", " "), "status": "today"})

    def rows(self):
        out = []
        for i in range(self.t.rowCount()):
            g = lambda c: (self.t.item(i, c).text().strip() if self.t.item(i, c) else "")
            if g(1) or g(2):
                out.append({"group": g(0), "no": g(1), "title": g(2), "rev": g(3), "size": g(4), "status": self.t.cellWidget(i, 5).currentData()})
        return out


class MarkupCanvas(QWidget):
    """A picture you can draw on: pen, marker, box, circle, arrow, text, and an area to crop to. Everything is kept as shapes, so Undo works."""

    def __init__(self, img, parent=None):
        super().__init__(parent)
        self.img = img
        self.shapes, self.cur, self.tool, self.color, self.thick, self.zoom, self.crop = [], None, "pen", "#E01E37", 2, 1.0, None
        self.hist, self.sel, self.drag, self.hover = [], None, None, None
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self._fit(900)

    def _fit(self, w):
        self.zoom = max(0.05, min(1.0, w / max(1, self.img.width())))
        self._resize()

    def _resize(self):
        self.setFixedSize(int(self.img.width() * self.zoom), int(self.img.height() * self.zoom))
        self.update()

    def set_zoom(self, z):
        self.zoom = max(0.05, min(4.0, z))
        self._resize()

    def _unit(self):
        return max(2.0, self.img.width() / 450.0)

    def _paint_shapes(self, p, shapes):
        from PySide6.QtCore import QPointF, QRectF
        from PySide6.QtGui import QColor, QFont, QPen, QPolygonF
        import math
        for sh in shapes:
            col = QColor(sh["color"])
            w = self._unit() * sh["w"]
            k = sh["kind"]
            if k == "marker":
                col.setAlpha(110)
                p.setPen(QPen(col, w * 5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap, Qt.PenJoinStyle.RoundJoin))
            else:
                p.setPen(QPen(col, w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            pts = sh["pts"]
            if k in ("pen", "marker") and len(pts) > 1:
                for a, b in zip(pts, pts[1:]):
                    p.drawLine(QPointF(*a), QPointF(*b))
            elif k == "rect" and len(pts) > 1:
                _r = QRectF(QPointF(*pts[0]), QPointF(*pts[-1])).normalized()
                _rad = float(sh.get("round", 0)) * self._unit()
                if _rad > 0:
                    p.drawRoundedRect(_r, _rad, _rad)
                else:
                    p.drawRect(_r)
            elif k == "ellipse" and len(pts) > 1:
                p.drawEllipse(QRectF(QPointF(*pts[0]), QPointF(*pts[-1])).normalized())
            elif k == "arrow" and len(pts) > 1:
                (x1, y1), (x2, y2) = pts[0], pts[-1]
                p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
                ang = math.atan2(y2 - y1, x2 - x1)
                hl = w * 5
                tri = QPolygonF([QPointF(x2, y2), QPointF(x2 - hl * math.cos(ang - 0.45), y2 - hl * math.sin(ang - 0.45)),
                                 QPointF(x2 - hl * math.cos(ang + 0.45), y2 - hl * math.sin(ang + 0.45))])
                p.setBrush(col)
                p.drawPolygon(tri)
            elif k == "text" and sh.get("text"):
                f = QFont("Arial")
                f.setPixelSize(self._tpx(sh))
                f.setBold(True)
                p.setFont(f)
                p.setPen(col)
                p.drawText(QPointF(*pts[0]), sh["text"])

    # ----- shapes: where they are, picking them up, moving and resizing them -----
    def _tpx(self, sh):
        return int(sh.get("fs") or (self._unit() * 7 * sh["w"] / 2 + 8))

    def _bbox(self, sh):
        from PySide6.QtCore import QRectF, QPointF
        from PySide6.QtGui import QFont, QFontMetricsF
        pts = sh["pts"]
        if sh["kind"] == "text":
            f = QFont("Arial")
            f.setPixelSize(self._tpx(sh))
            f.setBold(True)
            fm = QFontMetricsF(f)
            return QRectF(pts[0][0], pts[0][1] - fm.ascent(), max(8.0, fm.horizontalAdvance(sh.get("text", ""))), fm.ascent() + fm.descent())
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        r = QRectF(QPointF(min(xs), min(ys)), QPointF(max(xs), max(ys)))
        pad = self._unit() * sh["w"] * (5 if sh["kind"] == "marker" else 1) / 2
        return r.adjusted(-pad, -pad, pad, pad)

    def _dist_seg(self, p, a, b):
        import math
        ax, ay, bx, by = a[0], a[1], b[0], b[1]
        dx, dy = bx - ax, by - ay
        L = dx * dx + dy * dy
        t = 0.0 if L == 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L))
        return math.hypot(p[0] - (ax + t * dx), p[1] - (ay + t * dy))

    def _hit(self, pt):
        """The top-most shape under the pointer (the lines are matched near the line itself, so thin strokes can be picked up)."""
        slack = 7 / self.zoom
        for i in range(len(self.shapes) - 1, -1, -1):
            sh = self.shapes[i]
            k, pts = sh["kind"], sh["pts"]
            wd = self._unit() * sh["w"] * (5 if k == "marker" else 1) / 2
            if k in ("pen", "marker"):
                if any(self._dist_seg(pt, a, b) <= wd + slack for a, b in zip(pts, pts[1:])):
                    return i
            elif k == "arrow":
                if self._dist_seg(pt, pts[0], pts[-1]) <= wd + slack + 4:
                    return i
            elif k == "text":
                if self._bbox(sh).adjusted(-slack, -slack, slack, slack).contains(pt[0], pt[1]):
                    return i
            else:
                r = self._bbox(sh)
                if r.adjusted(-slack, -slack, slack, slack).contains(pt[0], pt[1]):
                    inner = r.adjusted(wd + slack, wd + slack, -wd - slack, -wd - slack)
                    if inner.width() <= 0 or inner.height() <= 0 or not inner.contains(pt[0], pt[1]):
                        return i                                  # the outline, not the empty inside
        return None

    def _corners(self, r):
        return [r.topLeft(), r.topRight(), r.bottomRight(), r.bottomLeft()]

    def _handle_at(self, pt, r):
        hs = 10 / self.zoom
        for i, c in enumerate(self._corners(r)):
            if abs(pt[0] - c.x()) <= hs and abs(pt[1] - c.y()) <= hs:
                return i
        return None

    def _remap(self, sh, old, new):
        """The shape moved and stretched from the box `old` to the box `new` (text is scaled evenly)."""
        import copy
        n = copy.deepcopy(sh)
        sx = new.width() / max(1e-6, old.width())
        sy = new.height() / max(1e-6, old.height())
        if sh["kind"] == "text":
            f = max(0.2, sx)
            n["fs"] = max(6, int(round(self._tpx(sh) * f)))
            nb = self._bbox(n)
            n["pts"] = [(new.x(), new.y() + nb.height() * 0 + (sh["pts"][0][1] - old.y()) * f)]
            return n
        n["pts"] = [(new.x() + (x - old.x()) * sx, new.y() + (y - old.y()) * sy) for x, y in sh["pts"]]
        return n

    def _snap(self):
        import copy
        self.hist.append((copy.deepcopy(self.shapes), self.crop))
        del self.hist[:-60]

    def _drag_rect(self, corner, r0, pt, uniform=False):
        from PySide6.QtCore import QRectF, QPointF
        fixed = self._corners(r0)[(corner + 2) % 4]
        x, y = pt
        if uniform:
            f = max(0.15, abs(x - fixed.x()) / max(1e-6, r0.width()))
            sx = 1 if corner in (1, 2) else -1
            sy = 1 if corner in (2, 3) else -1
            return QRectF(fixed, QPointF(fixed.x() + sx * r0.width() * f, fixed.y() + sy * r0.height() * f)).normalized()
        r = QRectF(fixed, QPointF(x, y)).normalized()
        if r.width() < 6:
            r.setWidth(6)
        if r.height() < 6:
            r.setHeight(6)
        return r

    def paintEvent(self, _e):
        from PySide6.QtGui import QPainter, QPen, QColor, QPainterPath
        from PySide6.QtCore import QRectF, QPointF
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if self.zoom < 0.7:                                             # shown smaller than it is: a properly averaged small copy (kept), so lines and text stay crisp instead of jagged
            from PySide6.QtCore import QSize
            sz = QSize(max(1, int(self.img.width() * self.zoom)), max(1, int(self.img.height() * self.zoom)))
            ck = getattr(self, "_small", None)
            if ck is None or ck[0] != (sz.width(), sz.height(), self.img.cacheKey()):
                ck = ((sz.width(), sz.height(), self.img.cacheKey()), self.img.scaled(sz, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation))
                self._small = ck
            p.drawImage(0, 0, ck[1])
        p.scale(self.zoom, self.zoom)
        if self.zoom >= 0.7:
            p.drawImage(0, 0, self.img)
        dr = self.drag
        moving = dr is not None and dr.get("kind") == "shape"
        rest = [sh for i, sh in enumerate(self.shapes) if not (moving and i == self.sel)]
        self._paint_shapes(p, rest + ([self.cur] if self.cur and self.cur["kind"] != "crop" else []))
        u = max(1.0, 1.6 / self.zoom)
        if moving:                                                      # ghost: where it was (faint) and where it will land (see-through, with its box)
            p.setOpacity(0.22)
            self._paint_shapes(p, [self.shapes[self.sel]])
            p.setOpacity(0.75)
            self._paint_shapes(p, [dr["live"]])
            p.setOpacity(1.0)
            self._frame(p, self._bbox(dr["live"]), u, True)
        elif self.sel is not None and 0 <= self.sel < len(self.shapes) and self.tool == "select":
            self._frame(p, self._bbox(self.shapes[self.sel]), u, True)
        _h = getattr(self, "hover", None)
        if _h is not None and self.tool in ("pen", "marker") and not self.cur:          # a ring showing how wide the stroke will be
            _d = self.brush_d()
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(255, 255, 255, 220), max(1.0, 1.5 / self.zoom)))
            p.drawEllipse(QPointF(*_h), _d / 2 + 1 / self.zoom, _d / 2 + 1 / self.zoom)
            p.setPen(QPen(QColor(0, 0, 0, 220), max(1.0, 1.5 / self.zoom)))
            p.drawEllipse(QPointF(*_h), _d / 2, _d / 2)
        cr = self._crop_now()
        if cr is not None:                                              # the part that stays is clear; everything else is dimmed
            path = QPainterPath()
            path.addRect(QRectF(0, 0, self.img.width(), self.img.height()))
            inner = QPainterPath()
            inner.addRect(cr)
            p.fillPath(path.subtracted(inner), QColor(0, 0, 0, 125))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor("#FFFFFF"), u * 2.2))
            p.drawRect(cr)
            p.setPen(QPen(QColor("#1E90FF"), u * 1.4, Qt.PenStyle.DashLine))
            p.drawRect(cr)
            if self.tool == "crop" and not (self.cur and self.cur["kind"] == "crop"):
                self._frame(p, cr, u, False)
        p.end()

    def _crop_now(self):
        from PySide6.QtCore import QRectF, QPointF
        if self.cur and self.cur["kind"] == "crop":
            r = QRectF(QPointF(*self.cur["pts"][0]), QPointF(*self.cur["pts"][-1])).normalized()
            return r if r.width() > 2 and r.height() > 2 else self.crop
        if self.drag and self.drag.get("kind") == "crop":
            return self.drag["live"]
        return self.crop

    def _frame(self, p, r, u, dashed):
        from PySide6.QtGui import QPen, QColor
        p.setBrush(Qt.BrushStyle.NoBrush)
        if dashed:
            p.setPen(QPen(QColor("#1E90FF"), u, Qt.PenStyle.DashLine))
            p.drawRect(r)
        hs = 5 / self.zoom
        p.setPen(QPen(QColor("#1E90FF"), u))
        p.setBrush(QColor("#FFFFFF"))
        for c in self._corners(r):
            p.drawRect(c.x() - hs, c.y() - hs, 2 * hs, 2 * hs)

    def _pt(self, e):
        pos = e.position()
        return (pos.x() / self.zoom, pos.y() / self.zoom)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and self.sel is not None and 0 <= self.sel < len(self.shapes):
            self.delete_selected()
        elif e.key() == Qt.Key.Key_Escape:
            self.sel = None
            self.update()
        else:
            super().keyPressEvent(e)

    def delete_selected(self):
        if self.sel is not None and 0 <= self.sel < len(self.shapes):
            self._snap()
            self.shapes.pop(self.sel)
            self.sel = None
            self.update()

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        self.setFocus()
        pt = self._pt(e)
        import copy
        if self.tool == "select":
            if self.sel is not None and 0 <= self.sel < len(self.shapes):
                r0 = self._bbox(self.shapes[self.sel])
                h = self._handle_at(pt, r0)
                if h is not None:
                    self.drag = {"kind": "shape", "mode": "scale", "corner": h, "r0": r0, "start": pt, "live": copy.deepcopy(self.shapes[self.sel])}
                    return
            i = self._hit(pt)
            self.sel = i
            if i is not None:
                self.drag = {"kind": "shape", "mode": "move", "start": pt, "r0": self._bbox(self.shapes[i]), "live": copy.deepcopy(self.shapes[i])}
            self.update()
            return
        if self.tool == "crop" and self.crop is not None:
            h = self._handle_at(pt, self.crop)
            if h is not None:
                self.drag = {"kind": "crop", "mode": "scale", "corner": h, "r0": self.crop, "start": pt, "live": self.crop}
                return
            if self.crop.contains(pt[0], pt[1]):
                self.drag = {"kind": "crop", "mode": "move", "r0": self.crop, "start": pt, "live": self.crop}
                return
        if self.tool == "text":
            from PySide6.QtWidgets import QInputDialog
            t, ok = QInputDialog.getText(self, "Write on the picture", "Text:")
            if ok and t.strip():
                self._snap()
                self.shapes.append({"kind": "text", "color": self.color, "w": self.thick, "pts": [pt], "text": t.strip()})
                self.update()
            return
        self.cur = {"kind": self.tool, "color": self.color, "w": self.thick, "pts": [pt, pt], "round": getattr(self, "round", 0)}

    def mouseDoubleClickEvent(self, e):
        if self.tool == "select":
            i = self._hit(self._pt(e))
            if i is not None and self.shapes[i]["kind"] == "text":
                from PySide6.QtWidgets import QInputDialog
                t, ok = QInputDialog.getText(self, "Change the text", "Text:", text=self.shapes[i]["text"])
                if ok and t.strip():
                    self._snap()
                    self.shapes[i]["text"] = t.strip()
                    self.update()

    def brush_d(self):
        """The width of the pen or marker stroke in picture pixels."""
        return self._unit() * self.thick * (5 if self.tool == "marker" else 1)

    def leaveEvent(self, e):
        self.hover = None
        self.update()
        super().leaveEvent(e)

    def mouseMoveEvent(self, e):
        from PySide6.QtCore import QRectF
        pt = self._pt(e)
        self.hover = pt
        dr = self.drag
        if dr is not None:
            dx, dy = pt[0] - dr["start"][0], pt[1] - dr["start"][1]
            r0 = dr["r0"]
            if dr["mode"] == "move":
                new = QRectF(r0).translated(dx, dy)
            else:
                new = self._drag_rect(dr["corner"], r0, pt, uniform=(dr["kind"] == "shape" and self.shapes[self.sel]["kind"] == "text"))
            if dr["kind"] == "shape":
                dr["live"] = self._remap(self.shapes[self.sel], r0, new)
            else:
                dr["live"] = QRectF(new).intersected(QRectF(0, 0, self.img.width(), self.img.height()))
            self.update()
            return
        if self.cur is None:
            if self.tool in ("pen", "marker"):
                self.update()
            elif self.tool == "select":
                if self.sel is not None and 0 <= self.sel < len(self.shapes) and self._handle_at(pt, self._bbox(self.shapes[self.sel])) is not None:
                    self.setCursor(Qt.CursorShape.SizeFDiagCursor)
                else:
                    self.setCursor(Qt.CursorShape.SizeAllCursor if self._hit(pt) is not None else Qt.CursorShape.ArrowCursor)
            elif self.tool == "crop" and self.crop is not None:
                h = self._handle_at(pt, self.crop)
                self.setCursor(Qt.CursorShape.SizeFDiagCursor if h is not None else (Qt.CursorShape.SizeAllCursor if self.crop.contains(pt[0], pt[1]) else Qt.CursorShape.CrossCursor))
            else:
                self.setCursor(Qt.CursorShape.CrossCursor)
            return
        if self.cur["kind"] in ("pen", "marker"):
            self.cur["pts"].append(pt)
        else:
            self.cur["pts"][-1] = pt
        self.update()

    def mouseReleaseEvent(self, e):
        dr = self.drag
        if dr is not None:
            self.drag = None
            self._snap()
            if dr["kind"] == "shape":
                self.shapes[self.sel] = dr["live"]
            else:
                lv = dr["live"]
                self.crop = lv if lv.width() > 8 and lv.height() > 8 else self.crop
            self.update()
            return
        if self.cur is None:
            return
        from PySide6.QtCore import QRectF, QPointF
        sh, self.cur = self.cur, None
        if sh["kind"] == "crop":
            r = QRectF(QPointF(*sh["pts"][0]), QPointF(*sh["pts"][-1])).normalized().intersected(QRectF(0, 0, self.img.width(), self.img.height()))
            if r.width() > 8 and r.height() > 8:
                self._snap()
                self.crop = r
        elif len(sh["pts"]) > 1:
            self._snap()
            self.shapes.append(sh)
        self.update()

    def undo(self):
        if self.hist:
            self.shapes, self.crop = self.hist.pop()
            self.sel = None
        self.update()

    def clear(self):
        if self.shapes or self.crop is not None:
            self._snap()
        self.shapes, self.crop, self.sel = [], None, None
        self.update()

    def result(self, max_w=1800):
        """The finished picture (everything drawn on it, cropped) as (bytes, 'png' or 'jpeg')."""
        from PySide6.QtCore import QBuffer, QIODevice
        from PySide6.QtGui import QImage, QPainter
        out = QImage(self.img.size(), QImage.Format.Format_ARGB32)
        out.fill(Qt.GlobalColor.white)
        p = QPainter(out)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.drawImage(0, 0, self.img)
        self._paint_shapes(p, self.shapes)
        p.end()
        if self.crop is not None:
            out = out.copy(self.crop.toRect().intersected(out.rect()))
        if out.width() > max_w:
            out = out.scaledToWidth(max_w, Qt.TransformationMode.SmoothTransformation)
        for fmt, q in (("PNG", -1), ("JPEG", 88)):
            buf = QBuffer()
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            (out.convertToFormat(QImage.Format.Format_RGB32) if fmt == "JPEG" else out).save(buf, fmt, q)
            data = bytes(buf.data())
            if fmt == "JPEG" or len(data) < 1_500_000:
                return data, fmt.lower()


class MarkupDialog(QDialog):
    """Draw on a picture or a PDF page before it goes into the email."""

    def __init__(self, img, caption="", parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QButtonGroup, QScrollArea as _SA
        self.setWindowTitle("Mark up the picture")
        self.resize(1100, 780)
        v = QVBoxLayout(self)
        self.cv = MarkupCanvas(img)
        bar = QHBoxLayout()
        self.grp = QButtonGroup(self)
        for key, lab in (("pen", "\u270e Pen"), ("marker", "Marker"), ("rect", "Box"), ("ellipse", "Circle"), ("arrow", "Arrow"), ("text", "Text"), ("crop", "Crop area"), ("select", "\u2725 Move / resize")):
            b = QPushButton(lab)
            b.setCheckable(True)
            b.setChecked(key == "pen")
            b.clicked.connect(lambda _c=False, k=key: self._tool(k))
            self.grp.addButton(b)
            bar.addWidget(b)
        bar.addSpacing(10)
        for col in ("#E01E37", "#1E6FE0", "#18A058", "#F2C200", "#111111", "#FFFFFF"):
            c = QPushButton("")
            c.setFixedSize(26, 26)
            c.setStyleSheet("background:%s;border:2px solid #888;border-radius:13px;" % col)
            c.clicked.connect(lambda _c=False, k=col: self._color(k))
            bar.addWidget(c)
        bar.addStretch(1)
        for lab, fn in (("Undo", self.cv.undo), ("Delete selected", self.cv.delete_selected), ("Clear", self.cv.clear), ("\u2212", lambda: self.cv.set_zoom(self.cv.zoom / 1.25)), ("+", lambda: self.cv.set_zoom(self.cv.zoom * 1.25)),
                        ("Fit", lambda: self.cv._fit(self.sa.viewport().width() - 20))):
            b = QPushButton(lab)
            b.clicked.connect(fn)
            bar.addWidget(b)
        v.addLayout(bar)
        from PySide6.QtWidgets import QSlider, QSpinBox as _SB
        sr = QHBoxLayout()
        sr.addWidget(QLabel("<b>Thickness</b>"))
        self.tk = QComboBox()
        for lab, w in (("Thin", 2), ("Normal", 4), ("Thick", 8), ("Extra thick", 14), ("Huge", 24)):
            self.tk.addItem(lab, w)
        self.tk.setCurrentIndex(1)
        self.tk.activated.connect(lambda *_: self.sl.setValue(self.tk.currentData()))
        sr.addWidget(self.tk)
        self.sl = QSlider(Qt.Orientation.Horizontal)
        self.sl.setRange(1, 40)
        self.sl.setFixedWidth(240)
        self.sl.setToolTip("Drag to make the pen, marker, lines and text thinner or thicker. Each tool remembers its own thickness.")
        sr.addWidget(self.sl)
        self.sp = _SB()
        self.sp.setRange(1, 40)
        self.sp.setFixedWidth(64)
        sr.addWidget(self.sp)
        self.sl.valueChanged.connect(self.sp.setValue)
        self.sp.valueChanged.connect(self.sl.setValue)
        self.sl.valueChanged.connect(self._size)
        self.prev = QLabel()
        self.prev.setFixedSize(150, 40)
        sr.addWidget(self.prev)
        self.rnd = QCheckBox("Rounded corners (Box)")
        self.rnd.toggled.connect(lambda on: setattr(self.cv, "round", 6 if on else 0))
        sr.addWidget(self.rnd)
        sr.addStretch(1)
        v.addLayout(sr)
        self.sizes = {}
        self.sl.setValue(4)
        self._size(4)
        self.sa = _SA()
        self.sa.setWidget(self.cv)
        self.sa.setStyleSheet("QScrollArea{background:#333;}")
        v.addWidget(self.sa, 1)
        v.addWidget(QLabel("<b>Message for the person reading it</b> (shown in the email above the picture, so they know what to look at):"))
        self.cap = QPlainTextEdit(caption)
        self.cap.setFixedHeight(84)
        self.cap.setPlaceholderText("for example: Ground floor plan. Is the passage wide enough here? I marked the two walls in red.")
        v.addWidget(self.cap)
        bb = QHBoxLayout()
        bb.addStretch(1)
        c = QPushButton("Cancel")
        c.clicked.connect(self.reject)
        ok = QPushButton("Put it in the email")
        ok.setStyleSheet("font-weight:700;")
        ok.clicked.connect(self.accept)
        bb.addWidget(c)
        bb.addWidget(ok)
        v.addLayout(bb)

    def _tool(self, k):
        self.sizes[self.cv.tool] = self.sl.value()
        self.cv.tool = k
        if k != "select":
            self.cv.sel = None
        self.sl.setValue(self.sizes.get(k, 4))
        self._size(self.sl.value())
        self.cv.setMouseTracking(True)
        self.cv.update()

    def _color(self, c):
        self.cv.color = c
        self._size(self.sl.value())

    def _size(self, v):
        """The thickness changed: the canvas uses it from the next stroke, the small sample shows it."""
        from PySide6.QtGui import QPixmap, QPainter, QPen, QColor
        self.cv.thick = max(1, int(v)) / 2.0
        self.sizes[self.cv.tool] = int(v)
        k = 1
        for i in range(self.tk.count()):
            if self.tk.itemData(i) == int(v):
                k = i
        pm = QPixmap(150, 40)
        pm.fill(QColor("#e8e8e8"))
        pt = QPainter(pm)
        pt.setRenderHint(QPainter.RenderHint.Antialiasing)
        col = QColor(self.cv.color)
        mk = self.cv.tool == "marker"
        if mk:
            col.setAlpha(110)
        wpx = min(34.0, int(v) * 0.9 * (2.2 if mk else 1.0) / 1.0)
        pt.setPen(QPen(col, wpx, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap if mk else Qt.PenCapStyle.RoundCap))
        pt.drawLine(18, 20, 132, 20)
        pt.end()
        self.prev.setPixmap(pm)
        self.cv.update()

    def showEvent(self, e):
        super().showEvent(e)
        self.cv._fit(self.sa.viewport().width() - 20)

    def result(self):
        data, ext = self.cv.result()
        return {"bytes": data, "ext": ext, "caption": self.cap.toPlainText().strip()}


class PdfPageDialog(QDialog):
    """Choose a PDF (one of the drawings going with the email, or any PDF) and the page to mark up."""

    def __init__(self, files, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Choose the PDF page")
        self.resize(560, 520)
        v = QVBoxLayout(self)
        self.pdf = QComboBox()
        for pth in files:
            if pth.lower().endswith(".pdf") and os.path.exists(pth):
                self.pdf.addItem(re.sub(r"^\d+_\d+_", "", os.path.basename(pth)), pth)
        row = QHBoxLayout()
        row.addWidget(self.pdf, 1)
        br = QPushButton("Another PDF...")
        br.clicked.connect(self._browse)
        row.addWidget(br)
        v.addLayout(row)
        pr = QHBoxLayout()
        pr.addWidget(QLabel("Page"))
        self.pg = QSpinBox()
        self.pg.setMinimum(1)
        pr.addWidget(self.pg)
        self.of = QLabel("")
        pr.addWidget(self.of)
        pr.addStretch(1)
        v.addLayout(pr)
        self.th = QLabel("")
        self.th.setMinimumHeight(340)
        self.th.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(self.th, 1)
        bb = QHBoxLayout()
        bb.addStretch(1)
        c = QPushButton("Cancel")
        c.clicked.connect(self.reject)
        ok = QPushButton("Open to mark up")
        ok.setStyleSheet("font-weight:700;")
        ok.clicked.connect(self.accept)
        bb.addWidget(c)
        bb.addWidget(ok)
        v.addLayout(bb)
        self.pdf.currentIndexChanged.connect(self._load)
        self.pg.valueChanged.connect(self._thumb)
        self._doc = None
        self._load()

    def _browse(self):
        f, _ = QFileDialog.getOpenFileName(self, "Choose a PDF", "", "PDF (*.pdf)")
        if f:
            self.pdf.addItem(os.path.basename(f), f)
            self.pdf.setCurrentIndex(self.pdf.count() - 1)

    def _load(self, *_a):
        self._doc = None
        pth = self.pdf.currentData()
        if pth:
            try:
                import fitz
                self._doc = fitz.open(pth)
            except Exception:
                self._doc = None
        n = len(self._doc) if self._doc is not None else 0
        self.pg.setMaximum(max(1, n))
        self.pg.setValue(1)
        self.of.setText("of %d" % n if n else "(no PDF chosen)")
        self._thumb()

    @staticmethod
    def render(doc, page, long_side):
        import fitz
        from PySide6.QtGui import QImage
        pg = doc[page - 1]
        r = pg.rect
        z = max(0.2, min(4.0, long_side / max(r.width, r.height)))
        pm = pg.get_pixmap(matrix=fitz.Matrix(z, z), alpha=False)
        img = QImage(pm.samples, pm.width, pm.height, pm.stride, QImage.Format.Format_RGB888)
        return img.copy()

    def _thumb(self, *_a):
        if self._doc is None:
            self.th.setText("")
            return
        try:
            from PySide6.QtGui import QPixmap
            self.th.setPixmap(QPixmap.fromImage(self.render(self._doc, self.pg.value(), 520)))
        except Exception:
            self.th.setText("Cannot show this page")

    def image(self):
        return self.render(self._doc, self.pg.value(), 2600) if self._doc is not None else None


class OrderReplyDialog(QDialog):
    """Reply to the client about one or more houses: the text is filled in, the revised drawings are ticked, your signature goes at the bottom."""

    def __init__(self, page, to, cc, subject, body, files, parent=None, regen=None, has_index=False, manual=None):
        super().__init__(parent or page)
        self._regen, self._v, self._page = regen, 0, page
        self._auto = body
        self.setWindowTitle("Reply to the client")
        self.resize(780, 680)
        v = QVBoxLayout(self)
        f = QFormLayout()
        import chips as _chips
        self.to, self.cc, self.sub = _chips.AddressChips(to), _chips.AddressChips(cc), QLineEdit(subject)      # addresses as pebbles, like Gmail
        try:
            self.to.contacts(lambda: page._M())
            self.cc.contacts(lambda: page._M())
        except Exception:
            pass
        f.addRow("To", self.to)
        f.addRow("Cc", self.cc)
        f.addRow("Subject", self.sub)
        v.addLayout(f)
        hl = QHBoxLayout()
        hl.addWidget(QLabel("The message (your signature goes under it when it is sent):"), 1)
        if regen is not None:
            rg = QPushButton("Write the text again")
            rg.setToolTip("Writes the message again in a different voice. It replaces what is in the box.")
            rg.clicked.connect(self._again)
            hl.addWidget(rg)
        v.addLayout(hl)
        from PySide6.QtWidgets import QTabWidget, QTextBrowser
        rk = QHBoxLayout()
        rk.addWidget(QLabel("<b>This email is:</b>"))
        self.kind_box = QComboBox()
        self.kind_box.addItem("Revised drawings (shows what changed)", "revised")
        self.kind_box.addItem("A new set of drawings", "new")
        self.kind_box.addItem("These drawings (just the list, no changes shown)", "these")
        self.kind_box.setCurrentIndex(max(0, self.kind_box.findData(page.issue_kind())))
        self.kind_box.setToolTip("Revised: the email says what changed since the last issue. New set or These drawings: just the list, with no changes shown.")
        rk.addWidget(self.kind_box)
        rk.addSpacing(8)
        rk.addWidget(QLabel("<b>Revision</b>"))
        self.rev = QLineEdit(str(page.info.get("issue_no") or "0"))
        self.rev.setFixedWidth(60)
        self.rev.setToolTip("The revision number shown in the email and put in the drawing register when you send")
        rk.addWidget(self.rev)
        self.idx_btn = QPushButton()
        self.idx_btn.setCheckable(True)
        self.idx_btn.setChecked(page.info.get("show_index") != "0")
        self.idx_btn.setToolTip("On: the email also lists every drawing of the register and what is still to come. Off: only the drawings you are sending.")
        rk.addWidget(self.idx_btn)
        rk.addStretch(1)
        v.addLayout(rk)
        self.tabs = QTabWidget()
        self.body = QPlainTextEdit(body)
        self.tabs.addTab(self.body, "Edit")
        self.view = QTextBrowser()
        try:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QImage, QTextDocument
            self.view.document().addResource(QTextDocument.ResourceType.ImageResource, QUrl("cid:mcplogo"), QImage.fromData(page.design_png()))
        except Exception:
            pass
        self.tabs.addTab(self.view, "How it will look")
        self.tabs.currentChanged.connect(self._look)
        v.addWidget(self.tabs, 3)
        self.design_chk = QCheckBox("Send as a designed email with my signature (MCP look)")
        self.design_chk.setChecked(page.designed_on())
        self.design_chk.toggled.connect(lambda *_: self._look(self.tabs.currentIndex()))
        dr_ = QHBoxLayout()
        dr_.addWidget(self.design_chk)
        sgb = QPushButton("My email signature...")
        sgb.setToolTip("Change your name, position, phone, email and photo that go at the bottom of the email")
        sgb.clicked.connect(page.my_signature)
        dr_.addWidget(sgb)
        dr_.addStretch(1)
        v.addLayout(dr_)
        v.addWidget(QLabel("Drawings that go with it (tick what is sent):"))
        self.att = QListWidget()
        self.paths = []
        v.addWidget(self.att, 2)
        for lab, pth, on in files:
            self._add(lab, pth, on)
        v.addWidget(QLabel("Pictures in the email (shown inside the email, not as attachments):"))
        self.pics = []
        self.pl = QListWidget()
        self.pl.setViewMode(QListWidget.ViewMode.IconMode)
        self.pl.setIconSize(QSize(150, 100))
        self.pl.setFixedHeight(128)
        self.pl.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.pl.setMovement(QListWidget.Movement.Static)
        self.pl.itemDoubleClicked.connect(lambda *_: self._pic_edit())
        v.addWidget(self.pl)
        pr = QHBoxLayout()
        for text, fn in (("Paste a picture", self._pic_paste), ("Mark up a PDF page...", self._pic_pdf), ("Add a picture file...", self._pic_file),
                         ("Edit the selected", self._pic_edit), ("Remove the selected", self._pic_remove)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            pr.addWidget(b)
        pr.addStretch(1)
        v.addLayout(pr)
        mr = QHBoxLayout()
        self.man_chk = QCheckBox("Use my own sheet index")
        self.man_chk.setToolTip("For a project that has no sheet index in the register: type the drawings yourself and the email and the PDF are made from your list.")
        self.manual = list(manual or [])
        self.man_chk.setChecked(bool(self.manual) and not has_index)
        mb = QPushButton("Type my own sheet index...")
        mb.clicked.connect(self._edit_manual)
        mr.addWidget(self.man_chk)
        mr.addWidget(mb)
        mr.addStretch(1)
        v.addLayout(mr)
        self.man_chk.toggled.connect(lambda *_: self._rebuild())
        self.reg_chk = QCheckBox("Also send the drawing register report (PDF)")
        self.reg_chk.setChecked(True)
        self.reg_chk.setToolTip("The same drawing register report as the drawing register tool sends, listing the drawings in this email with their revisions.")
        v.addWidget(self.reg_chk)
        self.rec_chk = QCheckBox("Record this as a revision in the drawing register when it is sent")
        self.rec_chk.setChecked(True)
        self.rec_chk.setToolTip("The register remembers what went and which revision, so the next email can show what changed and what was issued earlier.")
        v.addWidget(self.rec_chk)
        self.idx_chk = QCheckBox("Also send the sheet index of these drawings (PDF, made from the drawing register)")
        self.idx_chk.setChecked(bool(has_index) or bool(manual) and self.man_chk.isChecked())
        self.idx_chk.setToolTip("Makes the same sheet index as the drawing register sends, listing only the ticked drawings that are in the register.")
        v.addWidget(self.idx_chk)
        row = QHBoxLayout()
        ab = QPushButton("Add drawings or files...")
        ab.clicked.connect(self._pick)
        row.addWidget(ab)
        self.size = QLabel("")
        row.addWidget(self.size, 1)
        v.addLayout(row)
        bar = QHBoxLayout()
        self.send = QPushButton("Send")
        self.send.setDefault(True)
        c = QPushButton("Cancel")
        self.send.clicked.connect(self._go)
        c.clicked.connect(self.reject)
        bar.addStretch(1)
        bar.addWidget(c)
        bar.addWidget(self.send)
        v.addLayout(bar)
        self.att.itemChanged.connect(self._size)
        self._style_idx()
        self.kind_box.currentIndexChanged.connect(self._rebuild)
        self.idx_btn.toggled.connect(lambda *_: (self._style_idx(), self._rebuild()))
        self.rev.editingFinished.connect(self._rebuild)
        self._size()

    # ----- pictures inside the email -----
    def _pic_add(self, img, caption=""):
        d = MarkupDialog(img, caption, self)
        if d.exec():
            self.pics.append(d.result())
            self._pic_list()

    def _pic_list(self):
        from PySide6.QtGui import QIcon, QPixmap
        self.pl.clear()
        for i, pc in enumerate(self.pics):
            pm = QPixmap()
            pm.loadFromData(pc["bytes"])
            it = QListWidgetItem(QIcon(pm), ((pc.get("caption") or "Picture %d" % (i + 1)).split("\n")[0])[:28])
            self.pl.addItem(it)
        if self.pics and not self.design_chk.isChecked():
            self.design_chk.setChecked(True)                 # pictures sit inside the designed email
        self.design_chk.setEnabled(not self.pics)
        self._look(self.tabs.currentIndex())

    def _pic_paste(self):
        img = QApplication.clipboard().image()
        if img.isNull():
            QMessageBox.information(self, "Picture", "There is no picture on the clipboard. Copy or screenshot one first (for example Win + Shift + S), then click Paste a picture.")
            return
        self._pic_add(img)

    def _pic_pdf(self):
        pd = PdfPageDialog(self.files() + [x for x in self._page_pdfs()], self)
        if pd.exec():
            img = pd.image()
            if img is not None:
                self._pic_add(img, "")

    def _page_pdfs(self):
        return [p for g in getattr(self._page, "groups", []) for r in g.get("rows", []) for p in [r.get("path")] if p and p not in self.files()]

    def _pic_file(self):
        from PySide6.QtGui import QImage
        f, _ = QFileDialog.getOpenFileName(self, "Add a picture", "", "Pictures (*.png *.jpg *.jpeg *.bmp *.gif *.webp)")
        if f:
            img = QImage(f)
            if not img.isNull():
                self._pic_add(img)

    def _pic_edit(self):
        from PySide6.QtGui import QImage
        i = self.pl.currentRow()
        if not (0 <= i < len(self.pics)):
            return
        img = QImage.fromData(self.pics[i]["bytes"])
        d = MarkupDialog(img, self.pics[i].get("caption", ""), self)
        if d.exec():
            self.pics[i] = d.result()
            self._pic_list()

    def _pic_remove(self):
        i = self.pl.currentRow()
        if 0 <= i < len(self.pics):
            self.pics.pop(i)
            self._pic_list()

    def display_subject(self):
        """The title of the designed email: the subject, the revision and the date, as the register writes it."""
        base = re.sub(r"^\s*((re|fw|fwd)\s*:\s*)+", "", self.sub.text().strip(), flags=re.I)
        return "%s - revision %s (%s)" % (base, self.rev.text().strip() or "0", self._page.issue_date())

    def pic_srcs(self, preview=False):
        return [("cid:mcppic%d" % i, pc.get("caption", "")) for i, pc in enumerate(self.pics)]

    def _edit_manual(self):
        d = ManualIndexDialog(self._page, self.manual, self.files(), self)
        if d.exec():
            self.manual = d.rows()
            self.man_chk.blockSignals(True)
            self.man_chk.setChecked(bool(self.manual))
            self.man_chk.blockSignals(False)
            self._rebuild()

    def manual_rows(self):
        return self.manual if (self.man_chk.isChecked() and self.manual) else None

    def _style_idx(self):
        on = self.idx_btn.isChecked()
        self.idx_btn.setText("Sheet index (what is still to come): ON" if on else "Sheet index (what is still to come): OFF")
        self.idx_btn.setStyleSheet("QPushButton{background-color:%s;color:#FFFFFF;font-weight:700;border:1px solid %s;border-radius:8px;padding:6px 14px;}" % (("#0F7C8C", "#0B5F6B") if on else ("#5A5F66", "#444A50")))

    def _rebuild(self, *_a):
        """The kind of email or the sheet index switch changed: write the drawings part of the text again."""
        if self._regen is not None:
            self._auto = self._regen(self._v, self._labels(), self._regtext())
            self.body.setPlainText(self._auto)
        self.idx_chk.setEnabled(bool(self._page._rows_for_paths(self.files())) or bool(self.manual_rows()))
        if self.manual_rows() and not self.idx_chk.isChecked():
            self.idx_chk.setChecked(True)
        self._look(self.tabs.currentIndex())

    def _look(self, i):
        if i != 1:
            return
        import html
        sub, body = self.sub.text(), self.body.toPlainText()
        if self.design_chk.isChecked():
            try:
                from PySide6.QtCore import QUrl
                from PySide6.QtGui import QImage, QTextDocument
                for i, pc in enumerate(self.pics):
                    self.view.document().addResource(QTextDocument.ResourceType.ImageResource, QUrl("cid:mcppic%d" % i), QImage.fromData(pc["bytes"]))
                self._page.show_corners(self.view, self._page.design_html(self.display_subject(), body, preview=True, pics=self.pic_srcs()))
                return
            except Exception:
                pass
        self.view.setHtml('<div style="font-family:Segoe UI,Arial;font-size:10pt;"><b>%s</b><hr><div style="white-space:pre-wrap;">%s</div></div>' % (html.escape(sub), html.escape(body)))

    def _labels(self):
        return [self._page._file_label(p) for p in self.files()]

    def _regtext(self):
        try:
            return self._page._register_sections(self.files(), self.kind_box.currentData(), self.idx_btn.isChecked(), self.manual_rows(), self.rev.text().strip() or None)
        except Exception:
            return ""

    def _again(self):
        self._v += 1
        self._auto = self._regen(self._v, self._labels(), self._regtext())
        self.body.setPlainText(self._auto)

    def _refresh_list(self):
        """The drawings listed in the text follow the ticks, as long as the text has not been edited by hand."""
        if self._regen is not None and self.body.toPlainText() == self._auto:
            self._auto = self._regen(self._v, self._labels(), self._regtext())
            self.body.setPlainText(self._auto)
        if hasattr(self, "idx_chk"):
            self.idx_chk.setEnabled(bool(self._page._rows_for_paths(self.files())) or bool(self.manual_rows()))

    def _add(self, label, path, on=True):
        try:
            mb = os.path.getsize(path) / 1e6
        except Exception:
            return
        it = QListWidgetItem("%s   (%.1f MB)" % (label, mb))
        it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        it.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self.att.addItem(it)
        self.paths.append(path)

    def _pick(self):
        fs, _ = QFileDialog.getOpenFileNames(self, "Add drawings or files")
        for x in fs:
            if x not in self.paths:
                self._add(os.path.basename(x), x, True)
        self._size()

    def files(self):
        return [p for i, p in enumerate(self.paths) if self.att.item(i).checkState() == Qt.CheckState.Checked]

    def _size(self, *_a):
        self._refresh_list()
        tot = sum(os.path.getsize(p) for p in self.files() if os.path.exists(p)) / 1e6
        self.size.setText("%d file%s, %.1f MB%s" % (len(self.files()), "" if len(self.files()) == 1 else "s", tot, "   (over 20 MB: many mail servers refuse this; use a download link)" if tot > 20 else ""))

    def _go(self):
        if not addresses(self.to.text()):
            QMessageBox.information(self, "Reply", "Type who the email goes to first.")
            return
        self.accept()


class PicPasteEdit(QPlainTextEdit):
    """The email text. Pasting a picture (Ctrl+V, a screenshot) does not put it in the text but in the picture strip under it."""
    picture = Signal(object)

    def canInsertFromMimeData(self, src):
        return src.hasImage() or super().canInsertFromMimeData(src)

    def insertFromMimeData(self, src):
        if src.hasImage() and not src.hasText():
            from PySide6.QtGui import QImage
            img = QImage(src.imageData()) if not isinstance(src.imageData(), QImage) else src.imageData()
            if not img.isNull():
                self.picture.emit(img)
                return
        super().insertFromMimeData(src)


class PicStrip(QWidget):
    """Pictures that sit inside the email (a mocked-up drawing, a screenshot, a marked-up PDF page, a photo of the problem). The list is shared
    with the register page, so what is added here is in the email whichever window it is sent from."""
    changed = Signal()

    def __init__(self, pics, files_fn=None, parent=None):
        super().__init__(parent)
        self.pics, self._files_fn = pics, files_fn or (lambda: [])
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(QLabel("<b>Pictures in the email</b> (paste a screenshot with Ctrl+V; shown inside the email under the text, not as attachments):"))
        self.pl = QListWidget()
        self.pl.setViewMode(QListWidget.ViewMode.IconMode)
        self.pl.setIconSize(QSize(150, 100))
        self.pl.setFixedHeight(128)
        self.pl.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.pl.setMovement(QListWidget.Movement.Static)
        self.pl.itemDoubleClicked.connect(lambda *_: self.edit())
        v.addWidget(self.pl)
        r = QHBoxLayout()
        for text, fn in (("Paste a picture", self.paste), ("Mark up a PDF page...", self.from_pdf), ("Add a picture file...", self.from_file),
                         ("Edit the selected", self.edit), ("Remove the selected", self.remove)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            r.addWidget(b)
        r.addStretch(1)
        v.addLayout(r)
        self.refresh()

    def refresh(self):
        from PySide6.QtGui import QIcon, QPixmap
        self.pl.clear()
        for i, pc in enumerate(self.pics):
            pm = QPixmap()
            pm.loadFromData(pc["bytes"])
            self.pl.addItem(QListWidgetItem(QIcon(pm), ((pc.get("caption") or "Picture %d" % (i + 1)).split("\n")[0])[:28]))
        self.pl.setVisible(bool(self.pics))

    def add(self, img, caption=""):
        d = MarkupDialog(img, caption, self)
        if d.exec():
            self.pics.append(d.result())
            self.refresh()
            self.changed.emit()

    def paste(self):
        img = QApplication.clipboard().image()
        if img.isNull():
            QMessageBox.information(self, "Picture", "There is no picture on the clipboard. Copy or screenshot one first (for example Win + Shift + S), then click Paste a picture.")
            return
        self.add(img)

    def from_pdf(self):
        pd = PdfPageDialog(list(self._files_fn()), self)
        if pd.exec():
            img = pd.image()
            if img is not None:
                self.add(img)

    def from_file(self):
        from PySide6.QtGui import QImage
        f, _ = QFileDialog.getOpenFileName(self, "Add a picture", "", "Pictures (*.png *.jpg *.jpeg *.bmp *.gif *.webp)")
        if f:
            img = QImage(f)
            if not img.isNull():
                self.add(img)

    def edit(self):
        from PySide6.QtGui import QImage
        i = self.pl.currentRow()
        if 0 <= i < len(self.pics):
            d = MarkupDialog(QImage.fromData(self.pics[i]["bytes"]), self.pics[i].get("caption", ""), self)
            if d.exec():
                self.pics[i] = d.result()
                self.refresh()
                self.changed.emit()

    def remove(self):
        i = self.pl.currentRow()
        if 0 <= i < len(self.pics):
            self.pics.pop(i)
            self.refresh()
            self.changed.emit()


def pic_srcs(pics):
    return [("cid:mcppic%d" % i, pc.get("caption", "")) for i, pc in enumerate(pics)]


def attach_pics(m, pics):
    for i, pc in enumerate(pics):
        m.get_payload()[1].add_related(pc["bytes"], maintype="image", subtype=pc["ext"], cid="<mcppic%d>" % i,
                                       filename="picture%d.%s" % (i + 1, "jpg" if pc["ext"] == "jpeg" else "png"), disposition="inline")


class SendDialog(QDialog):
    def __init__(self, page, subject, body, pdf_path, drawings, index_path=None):
        super().__init__(page)
        self.setWindowTitle("Send the drawing register")
        self.resize(760, 640)
        v = QVBoxLayout(self)
        f = QFormLayout()
        import chips as _chips
        self.to = _chips.AddressChips(page.info.get("email", ""))                # addresses as pebbles, like Gmail
        self.cc = _chips.AddressChips(page.info.get("cc", ""))
        self.sub = QLineEdit(subject)
        try:
            self.to.contacts(lambda: page._M())
            self.cc.contacts(lambda: page._M())
        except Exception:
            pass
        self.from_box = QComboBox()
        try:
            for lab, acct in page.send_accounts():
                self.from_box.addItem(lab, acct)
            want = str(page._M().SETTINGS.get("register_from", "") or "").lower()
            for i in range(self.from_box.count()):
                if want and want in self.from_box.itemText(i).lower():
                    self.from_box.setCurrentIndex(i)
        except Exception:
            pass
        f.addRow("Send from", self.from_box)
        f.addRow("To", self.to)
        self.cc.setPlaceholderText("type an address, then a comma or Enter (as many as you like)")
        self.cc.setToolTip("Add as many addresses as you like, separated by a comma or a semicolon: name@a.com, other@b.com")
        self.to.setPlaceholderText("type an address, then a comma or Enter (as many as you like)")
        f.addRow("Cc", self.cc)
        f.addRow("Subject", self.sub)
        v.addLayout(f)
        self.body = PicPasteEdit(body)
        wr_ = QHBoxLayout()
        wr_.addStretch(1)
        self.wt_status = QLabel("")
        self.wt_status.setWordWrap(True)
        self.wt_status.setStyleSheet("color: gray;")
        from writing_tools import WritingTools
        M_ = page._M()
        self.wt = WritingTools(self, M_.SETTINGS, M_.save_settings, self.body.toPlainText, self.body.setPlainText, self.wt_status.setText,
                               insert_text=self.body.insertPlainText, get_to=lambda: self.to.text(), set_to=lambda t: self.to.setText(t),
                               get_subject=lambda: self.sub.text(), set_subject=lambda t: self.sub.setText(t),
                               has_pics=lambda: bool(getattr(page, "mail_pics", None)), edit=self.body)
        wr_.addWidget(self.wt.ai_btn)
        wr_.addWidget(self.wt.mic_btn)
        wr_.addWidget(self.wt.voice_box)
        v.addLayout(wr_)
        if self.wt.vbar is not None:
            v.addWidget(self.wt.vbar)
        v.addWidget(self.wt_status)
        v.addWidget(self.body, 3)
        if not hasattr(page, "mail_pics"):
            page.mail_pics = []
        self.strip = PicStrip(page.mail_pics, lambda: list(drawings) + [pdf_path], self)
        self.strip.changed.connect(lambda: self.design_chk.setChecked(True) if page.mail_pics else None)
        self.body.picture.connect(self.strip.add)
        v.addWidget(self.strip)
        dr = QHBoxLayout()
        self.design_chk = QCheckBox("Send as a designed email (MCP look)")
        self.design_chk.setChecked(page.designed_on())
        dr.addWidget(self.design_chk)
        seeb = QPushButton("See how it looks")
        seeb.clicked.connect(lambda: page.show_design(self.sub.text(), self.body.toPlainText(), pics=page.mail_pics))
        dr.addWidget(seeb)
        dr.addStretch(1)
        v.addLayout(dr)
        lk = QHBoxLayout()
        lk.addWidget(QLabel("Download link:"))
        self.link = QLineEdit()
        self.link.setPlaceholderText("Swiss Transfer, WeTransfer or other link, when the drawings are too big to email")
        self.link.setToolTip("Paste the link where the drawings can be downloaded. It is put in the email under the first paragraph.")
        lk.addWidget(self.link, 1)
        self.link_note = QLineEdit()
        self.link_note.setPlaceholderText("Expires / password (optional)")
        self.link_note.setMaximumWidth(210)
        lk.addWidget(self.link_note)
        self.link_only = QCheckBox("Do not attach the drawings")
        self.link_only.setToolTip("Unticks every drawing below; the register, sheet index and reports still go with the email.")
        self.link_only.toggled.connect(self._link_only)
        lk.addWidget(self.link_only)
        v.addLayout(lk)
        self._link_block = ""
        self._drawing_paths = set(drawings)
        self.link.editingFinished.connect(self._put_link)
        self.link_note.editingFinished.connect(self._put_link)
        v.addWidget(QLabel("Attachments (tick what goes):"))
        self.att = QListWidget()
        self.items = []
        for label, p in [("Drawing register (PDF)", pdf_path)] + ([("Sheet index (PDF)", index_path)] if index_path else []) + [(os.path.basename(x), x) for x in drawings]:
            it = QListWidgetItem("%s   (%.1f MB)" % (label, os.path.getsize(p) / 1e6))
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked)
            self.att.addItem(it)
            self.items.append((it, p))
        self.att.itemChanged.connect(self._size)
        v.addWidget(self.att, 2)
        self._page = page
        self._rep = {}
        host = getattr(page, "host", None)
        if host is not None and hasattr(host, "_write_report_pdf"):
            rr = QHBoxLayout()
            rr.addWidget(QLabel("Also attach a report:"))
            for kind, label in (("lv", "Light & Ventilation"), ("xa", "Energy XA"), ("rd", "Rational design"), ("cov", "Coverage and FAR")):
                c = QCheckBox(label)
                c.setToolTip("Makes the report from the project that is open now and adds it to the attachments.")
                c.toggled.connect(lambda on, k=kind, l=label: self._report_toggled(k, l, on))
                rr.addWidget(c)
                self._rep_boxes = getattr(self, "_rep_boxes", {})
                self._rep_boxes[kind] = c
            rr.addStretch(1)
            v.addLayout(rr)
        self.size = QLabel("")
        self.size.setWordWrap(True)
        v.addWidget(self.size)
        sr = QHBoxLayout()
        self.shrink_b = QPushButton("Make the PDFs smaller")
        self.shrink_b.setToolTip("Makes smaller copies for the email (pictures are scaled down). Your own files are not changed.")
        self.shrink_b.clicked.connect(self.shrink)
        sr.addWidget(self.shrink_b)
        self.split_chk = QCheckBox("If it is still too big, send it in several emails")
        self.split_chk.setChecked(True)
        self.split_chk.toggled.connect(self._size)
        sr.addWidget(self.split_chk)
        sr.addStretch(1)
        v.addLayout(sr)
        self.level = 0
        self.tmp = tempfile.mkdtemp()
        bar = QHBoxLayout()
        self.send = QPushButton("Send")
        self.send.setDefault(True)
        c = QPushButton("Cancel")
        self.send.clicked.connect(self._go)
        c.clicked.connect(self.reject)
        bar.addStretch(1)
        bar.addWidget(c)
        bar.addWidget(self.send)
        v.addLayout(bar)
        self._size()
        self._auto_body = self.body.toPlainText()
        for k, c in getattr(self, "_rep_boxes", {}).items():     # the ones ticked on the register page start ticked here
            pc = getattr(page, "rep_chk", {}).get(k)
            if pc is not None and pc.isChecked():
                c.setChecked(True)

    def _report_toggled(self, kind, label, on):
        self._report_toggled2(kind, label, on)
        # keep the register page in step, so the email text and the register PDF list the same reports
        pc = getattr(self._page, "rep_chk", {}).get(kind)
        ok = (kind in self._rep) == bool(on)
        if pc is not None and ok and pc.isChecked() != bool(on):
            pc.setChecked(bool(on))
            if self.body.toPlainText() == getattr(self, "_auto_body", None):
                try:
                    sub, txt = self._page._mail_parts()
                    self.body.setPlainText(txt)
                    self._auto_body = self.body.toPlainText()
                except Exception:
                    pass

    def _report_toggled2(self, kind, label, on):
        """Make the report when it is ticked and put it in the attachment list; take it out again when unticked."""
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import Qt as _Qt
        if not on:
            it = self._rep.pop(kind, None)
            if it is not None:
                self.items = [(i, p) for i, p in self.items if i is not it]
                self.att.takeItem(self.att.row(it))
                self._size()
            return
        host = self._page.host
        w, pre = {"lv": (host._write_report_pdf, host.run_check), "xa": (host._write_xa_pdf, host._run_xa),
                  "rd": (host._write_rd_pdf, host._run_xa_quiet), "cov": (host._write_cov_pdf, lambda: None)}[kind]
        proj = re.sub(r'[\\/:*?"<>|]+', "-", self._page.project_name() or "Project")
        path = os.path.join(self.tmp, "%s - %s report.pdf" % (proj, label))
        QApplication.setOverrideCursor(_Qt.CursorShape.WaitCursor)
        self.size.setText("Making the %s report ..." % label)
        QApplication.processEvents()
        try:
            pre()
            w(path)
            if not os.path.exists(path):
                raise RuntimeError("the report was not written")
        except Exception as e:
            QApplication.restoreOverrideCursor()
            sender = self.sender()
            if sender is not None:
                sender.blockSignals(True)
                sender.setChecked(False)
                sender.blockSignals(False)
            QMessageBox.information(self, "Drawing register", "The %s report could not be made: %s\n\nOpen that tab and check the project first." % (label, e))
            self._size()
            return
        QApplication.restoreOverrideCursor()
        it = QListWidgetItem("%s report (PDF)   (%.1f MB)" % (label, os.path.getsize(path) / 1e6))
        it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        it.setCheckState(Qt.CheckState.Checked)
        self.att.addItem(it)
        self.items.append((it, path))
        self._rep[kind] = it
        self._size()

    def files(self):
        return [p for it, p in self.items if it.checkState() == Qt.CheckState.Checked]

    def parts(self):
        fs = self.files()
        if not self.split_chk.isChecked() or sum(os.path.getsize(p) for p in fs) / 1e6 <= LIMIT_MB:
            return [fs]
        return split_parts(fs)

    def shrink(self):
        from PySide6.QtWidgets import QApplication
        lvl = min(self.level, len(LEVELS) - 1)
        self.shrink_b.setEnabled(False)
        before = sum(os.path.getsize(p) for p in self.files())
        for i, (it, p) in enumerate(self.items):
            if it.checkState() != Qt.CheckState.Checked or not p.lower().endswith(".pdf"):
                continue
            self.size.setText("Making smaller: %s ..." % os.path.basename(p))
            QApplication.processEvents()
            out = os.path.join(self.tmp, "%d_%d_%s" % (lvl, i, os.path.basename(p)))
            try:
                shrink_pdf(p, out, lvl)
                if os.path.getsize(out) < os.path.getsize(p):
                    it.setText("%s   (%.1f MB, made smaller)" % (os.path.basename(p), os.path.getsize(out) / 1e6))
                    self.items[i] = (it, out)
            except Exception:
                pass
        after = sum(os.path.getsize(p) for p in self.files())
        self.level += 1
        self.shrink_b.setText("Make them smaller still" if self.level < len(LEVELS) else "Smallest setting used")
        self.shrink_b.setEnabled(self.level < len(LEVELS))
        self._size()
        self.size.setText("%.1f MB before, %.1f MB now.  %s" % (before / 1e6, after / 1e6, self.size.text()))

    def _put_link(self):
        """Put the download link in the email text, under the opening paragraph (replacing an earlier one)."""
        url = self.link.text().strip()
        txt = self.body.toPlainText()
        if self._link_block and self._link_block in txt:
            txt = txt.replace(self._link_block, "", 1)
        self._link_block = ""
        if url:
            note = self.link_note.text().strip()
            blk = "The drawings are too large to email. Download them here:\n%s%s\n\n" % (url, ("\n(%s)" % note) if note else "")
            k = txt.find("\n\n")
            k = txt.find("\n\n", k + 2) if k >= 0 else -1
            at = k + 2 if k >= 0 else len(txt)
            txt = txt[:at] + blk + txt[at:]
            self._link_block = blk
        self.body.setPlainText(txt)

    def _link_only(self, on):
        for it, p in self.items:
            if p in self._drawing_paths:
                it.setCheckState(Qt.CheckState.Unchecked if on else Qt.CheckState.Checked)

    def _size(self, *_a):
        fs = self.files()
        mb = sum(os.path.getsize(p) for p in fs) / 1e6
        n = len(self.parts())
        txt = "%d files, %.1f MB." % (len(fs), mb)
        big = [os.path.basename(p) for p in fs if os.path.getsize(p) / 1e6 > LIMIT_MB]
        if big:
            txt += "  %s alone is over the limit: make the PDFs smaller, or untick it and send it separately." % big[0]
        elif mb > LIMIT_MB and n > 1:
            txt += "  That is too big for one email, so it will go as %d emails (part 1 of %d ...)." % (n, n)
        elif mb > LIMIT_MB:
            txt += "  That is too big for one email (most mail servers stop at 20 to 25 MB): make the PDFs smaller, or tick \"send it in several emails\"."
        self.size.setText(txt)

    def _go(self):
        if not addresses(self.to.text()):
            QMessageBox.information(self, "Drawing register", "Enter who it goes to.")
            return
        self.accept()


class OrdersWizard(QDialog):
    """A step-by-step first set-up of the Orders tool: Gmail, the first company with its email addresses, the first area, then switch watching on."""
    signed = Signal(bool, str)

    def __init__(self, host):
        super().__init__(host)
        import mail_oauth
        from PySide6.QtWidgets import QStackedWidget
        self.host, self.mo = host, mail_oauth
        self.M = host._M()
        self.S = self.M.SETTINGS
        self.setWindowTitle("Orders setup guide")
        self.setMinimumSize(640, 480)
        v = QVBoxLayout(self)
        self.head = QLabel("")
        self.head.setStyleSheet("font-size:18px;font-weight:800;")
        v.addWidget(self.head)
        self.stack = QStackedWidget()
        v.addWidget(self.stack, 1)
        self.titles = ["Welcome", "Connect your Gmail", "Your first company", "Your first area (optional)", "Switch it on"]

        def page(html):
            w = QWidget()
            l = QVBoxLayout(w)
            t = QLabel(html)
            t.setWordWrap(True)
            t.setTextFormat(Qt.TextFormat.RichText)
            t.setAlignment(Qt.AlignmentFlag.AlignTop)
            l.addWidget(t)
            self.stack.addWidget(w)
            return l
        page("<p style='font-size:14px'>This guide sets up your orders in about two minutes. When it is done, orders that your clients email you arrive by themselves, "
             "filed under the right <b>company</b>, <b>area</b> and <b>house</b>.</p>"
             "<p>How it works:</p><ol><li><b>Company</b>: who you do the work for (for example Cosmo or CityDev). You list the email addresses they write from.</li>"
             "<li><b>Area</b>: the estate or development (for example Blue Hills Ext 120). The program makes areas by itself from the email subject, for example "
             "<i>Urbika Erf 670 | PTN 38</i>.</li><li><b>House</b>: the stand number inside the area. Later emails about the same house become <b>changes</b> inside its order.</li></ol>"
             "<p>The program only reads your mail. It never deletes or changes it.</p>")
        l = page("<p>The program needs your permission to <b>read</b> your Gmail. Press the button, sign in with Google and press Allow. "
                 "Google may say the program is not verified: press Advanced, then continue.</p>")
        self.gstat = QLabel("")
        self.gstat.setWordWrap(True)
        l.addWidget(self.gstat)
        self.gbtn = QPushButton("Allow Gmail reading (opens Google)")
        self.gbtn.setStyleSheet("font-weight:700;")
        self.gbtn.clicked.connect(self._allow)
        l.addWidget(self.gbtn)
        l.addStretch(1)
        l = page("<p>Type the name of the company and the email addresses its people write from. Only mail from these addresses is read. "
                 "Use a whole domain like <b>@cosmo.co.za</b> to cover everyone at the company.</p>")
        f = QFormLayout()
        self.cname = QLineEdit()
        self.cname.setPlaceholderText("for example Cosmo")
        f.addRow("Company name", self.cname)
        self.cemails = QPlainTextEdit()
        self.cemails.setPlaceholderText("orders@cosmo.co.za\n@cosmo.co.za")
        self.cemails.setFixedHeight(110)
        f.addRow("Email addresses (one per line)", self.cemails)
        l.addLayout(f)
        l.addStretch(1)
        l = page("<p>You can skip this: the program makes an area by itself when an email names one (for example <i>Blue Hills Ext 120 | Stand 2037</i> or <i>BH 2037</i>). "
                 "If you want one ready, type its name.</p>")
        f = QFormLayout()
        self.aname = QLineEdit()
        self.aname.setPlaceholderText("for example Blue Hills Ext 120")
        f.addRow("Area name", self.aname)
        l.addLayout(f)
        l.addStretch(1)
        l = page("<p>Last step. You can change all of this later (Orders > Watch inbox).</p>")
        self.watch = QCheckBox("Watch my Gmail for new orders while the program is open")
        self.watch.setChecked(True)
        l.addWidget(self.watch)
        self.old = QCheckBox("Also bring in the unread emails of the last 14 days from these addresses")
        self.old.setChecked(True)
        l.addWidget(self.old)
        l.addStretch(1)
        row = QHBoxLayout()
        self.back = QPushButton("\u2039 Back")
        self.nxt = QPushButton("Next \u203a")
        self.nxt.setStyleSheet("font-weight:700;")
        cl = QPushButton("Cancel")
        row.addWidget(cl)
        row.addStretch(1)
        row.addWidget(self.back)
        row.addWidget(self.nxt)
        v.addLayout(row)
        cl.clicked.connect(self.reject)
        self.back.clicked.connect(lambda: self._go(-1))
        self.nxt.clicked.connect(lambda: self._go(1))
        self.signed.connect(self._signed)
        self._show()

    def _show(self):
        i = self.stack.currentIndex()
        self.head.setText("Step %d of %d: %s" % (i + 1, len(self.titles), self.titles[i]))
        self.back.setEnabled(i > 0)
        self.nxt.setText("Finish" if i == len(self.titles) - 1 else "Next \u203a")
        if i == 1:
            self._gmail_status()

    def _gmail_status(self):
        ok = False
        try:
            ok = bool(self.mo.signed_in(self.S, "gmail") and self.S.get("gmail_read"))
        except Exception:
            pass
        self.gstat.setText("<b style='color:#3fb868'>Gmail reading is allowed.</b> You can go on." if ok else "Gmail reading is not allowed yet. You can also do this later and carry on.")
        self.gbtn.setText("Allow Gmail reading again" if ok else "Allow Gmail reading (opens Google)")

    def _allow(self):
        self.gbtn.setEnabled(False)
        self.gstat.setText("Waiting for Google in your browser...")
        self.mo.sign_in_thread(self.S, "gmail", self.S.get("mail_address", ""), lambda ok, m: self.signed.emit(ok, m), extra_scope=self.mo.GMAIL_READ)

    def _signed(self, ok, msg):
        self.gbtn.setEnabled(True)
        if ok:
            if msg and not self.S.get("mail_address"):
                self.S["mail_address"] = msg
            self.M.save_settings()
            self._gmail_status()
        else:
            self.gstat.setText("Not allowed: %s" % msg)

    def _go(self, d):
        i = self.stack.currentIndex()
        if d > 0 and i == 2 and self.cname.text().strip() and not [x for x in re.split(r"[\n,;]+", self.cemails.toPlainText()) if "@" in x]:
            QMessageBox.information(self, "Setup guide", "Add at least one email address for %s (or clear the company name to skip)." % self.cname.text().strip())
            return
        if d > 0 and i == len(self.titles) - 1:
            self._finish()
            return
        self.stack.setCurrentIndex(max(0, min(len(self.titles) - 1, i + d)))
        self._show()

    def _finish(self):
        h, S = self.host, self.S
        name = self.cname.text().strip()
        emails = "\n".join(x.strip() for x in re.split(r"[\n,;]+", self.cemails.toPlainText()) if "@" in x)
        if name:
            c = next((x for x in h.companies if _gnorm(x["name"]) == _gnorm(name)), None)
            if c is None:
                h.companies.append({"name": name, "emails": emails, "keys": ""})
            elif emails:
                c["emails"] = (str(c.get("emails", "")) + "\n" + emails).strip()
        an = self.aname.text().strip()
        if an:
            got = h._ensure_area(an)
            a = next((x for x in h.areas if x["name"] == got), None)
            if a is not None and name and not a.get("company"):
                a["company"] = name
        S["orders_wizard_done"] = True
        ok = False
        try:
            ok = bool(self.mo.signed_in(S, "gmail") and S.get("gmail_read"))
        except Exception:
            pass
        if self.watch.isChecked() and ok:
            if not S.get("inbox_on") and not self.old.isChecked():
                S["inbox_baseline"] = True
            S["inbox_on"] = True
            if self.old.isChecked():
                S["inbox_seen"] = []
                S.pop("inbox_baseline", None)
        self.M.save_settings()
        h.refresh_log()
        h._inbox_apply(now=True)
        self.accept()


class InboxDialog(QDialog):
    """Watch the Gmail inbox: new emails whose subject has your words become order lines, one per house, flagged New."""
    signed = Signal(bool, str)

    def __init__(self, host, parent=None):
        super().__init__(parent)
        self.host = host
        self.M = host._M()
        self.S = self.M.SETTINGS
        import mail_oauth
        self.mo = mail_oauth
        self.setWindowTitle("Watch my inbox for orders")
        self.setMinimumWidth(560)
        v = QVBoxLayout(self)
        t = QLabel("The program only looks at unread mail from the <b>email addresses of your companies</b> (right-click a company > Edit) and from the addresses you list below, "
                   "whatever the subject says; mail from anyone else is ignored (unless a company or area has its own subject words). Each email found is split into one order per house and added to the area's square marked <b>New</b>; a later email about a "
                   "house that already has its order is added to that order as a <b>change</b>. An estate that is not there yet gets its own square. "
                   "The program only reads; it never deletes or changes your mail.")
        t.setWordWrap(True)
        v.addWidget(t)
        v.addWidget(QLabel("<b>Which inbox is watched</b> (tick one or both):"))
        self.acc_chk = []
        for lab_, a_ in self.host.send_accounts():
            cb = QCheckBox(lab_.replace(" (main account)", "") + ("   (Gmail)" if (a_ is None or a_.get("kind") != "imap") else ""))
            key = str((a_ or {}).get("address") or "").lower() if a_ else "main"
            cb.setProperty("key", key)
            cb.setChecked(key in (self.S.get("inbox_accounts") or ["main"]))
            self.acc_chk.append(cb)
            v.addWidget(cb)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        self.allow = QPushButton("Allow Gmail reading (opens Google)")
        self.allow.setStyleSheet("font-weight:700;")
        self.allow.clicked.connect(self._allow)
        v.addWidget(self.allow)
        f = QFormLayout()
        self.froms = QPlainTextEdit("\n".join(self.S.get("inbox_from", [])))
        self.froms.setFixedHeight(80)
        self.froms.setPlaceholderText("client@example.co.za\n@developer.co.za")
        f.addRow("Always look at mail from (one address or @domain per line)", self.froms)
        self.secs = QSpinBox()
        self.secs.setRange(10, 600)
        self.secs.setSuffix(" seconds")
        self.secs.setValue(self._secs(self.S))
        f.addRow("Look every", self.secs)
        v.addLayout(f)
        self.on = QCheckBox("Watch my inbox while the program is open")
        self.on.setChecked(bool(self.S.get("inbox_on")))
        v.addWidget(self.on)
        hint = QLabel("Subject words belong to a company or an area: right-click a company or area > Edit and fill in its email words. Mail whose subject has those words is looked at too.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:gray;")
        v.addWidget(hint)
        self.auto = QCheckBox("Start the program with Windows and keep it in the tray, so orders are never missed after a restart")
        self.auto.setChecked(bool(self.S.get("start_with_windows", False)))
        self.auto.setVisible(sys.platform == "win32")
        v.addWidget(self.auto)
        self.old = QCheckBox("Also bring in the matching emails of the last 14 days (otherwise only emails that arrive from now on)")
        self.old.setChecked(False)
        v.addWidget(self.old)
        row = QHBoxLayout()
        row.addStretch(1)
        now = QPushButton("Save and check now")
        now.setStyleSheet("font-weight:700;")
        now.clicked.connect(self._save)
        cl = QPushButton("Close")
        cl.clicked.connect(self.reject)
        row.addWidget(now)
        row.addWidget(cl)
        v.addLayout(row)
        self.signed.connect(self._signed)
        self._refresh()

    @staticmethod
    def _secs(S):
        v = int(S.get("inbox_secs", 10) or 10)
        return 10 if v in (30, 60) else max(10, v)          # the earlier defaults (60 and 30 seconds) become 10

    def _refresh(self):
        mo, S = self.mo, self.S
        if not mo.configured(S, "gmail"):
            self.status.setText("Gmail sign-in is not set up in this program yet (Email account > Gmail).")
            self.allow.setEnabled(False)
        elif mo.signed_in(S, "gmail") and S.get("gmail_read"):
            self.status.setText("Gmail reading is allowed for %s." % (S.get("mail_address", "") or "your account"))
            self.allow.setText("Allow Gmail reading again")
        else:
            self.status.setText("Press the button, sign in with Google and press Allow. Google will say the program is not verified: press Advanced, then continue.")

    def _allow(self):
        self.allow.setEnabled(False)
        self.status.setText("Waiting for Google in your browser...")
        self.mo.sign_in_thread(self.S, "gmail", self.S.get("mail_address", ""), lambda ok, m: self.signed.emit(ok, m), extra_scope=self.mo.GMAIL_READ)

    def _signed(self, ok, msg):
        self.allow.setEnabled(True)
        if ok:
            if msg and not self.S.get("mail_address"):
                self.S["mail_address"] = msg
            self.M.save_settings()
        else:
            self.status.setText("Not allowed: %s" % msg)
            return
        self._refresh()

    def _save(self):
        S = self.S
        chosen = [str(c.property("key")) for c in self.acc_chk if c.isChecked()]
        if self.on.isChecked() and not chosen:
            QMessageBox.information(self, "Inbox", "Tick the inbox to watch first.")
            return
        if self.on.isChecked() and "main" in chosen and not (self.mo.signed_in(S, "gmail") and S.get("gmail_read")):
            QMessageBox.information(self, "Gmail inbox", "Press Allow Gmail reading first (or untick the Gmail inbox).")
            return
        S["inbox_accounts"] = chosen or ["main"]
        if self.on.isChecked() and not S.get("inbox_on") and not self.old.isChecked():
            S["inbox_baseline"] = True            # the first look only notes what is already there
        S["inbox_subject_search"] = False                     # subject words are now set per company / area
        if sys.platform == "win32":
            S["start_with_windows"] = self.auto.isChecked()
            self.M.set_autostart(self.auto.isChecked())
        S["inbox_from"] = [x.strip() for x in re.split(r"[\n,;]+", self.froms.toPlainText()) if x.strip() and ("@" in x)]
        S["inbox_secs"], S["inbox_on"] = self.secs.value(), self.on.isChecked()
        if self.old.isChecked():
            S["inbox_seen"] = []
            S.pop("inbox_baseline", None)
        self.M.save_settings()
        self.host._inbox_apply(now=True)
        self.accept()


def _gnorm(s):
    return re.sub(r"[^a-z0-9]+", "", str(s or "").lower())


class _ExtrasCell(QWidget):
    """Under a drop-down heading: the extras the client wants on this house (one per line, editable)."""

    def __init__(self, host, e, table):
        super().__init__()
        self.host, self.e, self.table = host, e, table
        v = QVBoxLayout(self)
        v.setContentsMargins(4, 2, 4, 2)
        v.setSpacing(2)
        self.btn = QPushButton()
        self.btn.setFlat(True)
        self.btn.setStyleSheet("text-align:left;font-weight:700;")
        self.btn.clicked.connect(self._toggle)
        v.addWidget(self.btn)
        self.box = QPlainTextEdit()
        self.box.setPlaceholderText("One extra per line")
        self.box.setPlainText("\n".join(LogMixin.extras_of(e)))
        self.box.textChanged.connect(self._edited)
        v.addWidget(self.box)
        self._show()

    def _show(self):
        n = len(LogMixin.extras_of(self.e))
        opened = id(self.e) not in self.host._extras_closed
        self.btn.setText(("\u25BE " if opened else "\u25B8 ") + ("Extras (%d)" % n if n else "Extras (none)"))
        self.box.setVisible(opened)
        self.box.setFixedHeight(max(1, n) * 20 + 14)

    def _toggle(self):
        k = id(self.e)
        if k in self.host._extras_closed:
            self.host._extras_closed.discard(k)
        else:
            self.host._extras_closed.add(k)
        self._show()
        self.updateGeometry()
        self.table.resizeRowsToContents()

    def _edited(self):
        lines = [x.strip() for x in self.box.toPlainText().split("\n") if x.strip()]
        self.e["extras"] = "; ".join(lines)
        self.box.setFixedHeight(max(1, len(lines)) * 20 + 14)
        self._show_count()
        self.host.update_mail()

    def _show_count(self):
        n = len(LogMixin.extras_of(self.e))
        opened = id(self.e) not in self.host._extras_closed
        self.btn.setText(("\u25BE " if opened else "\u25B8 ") + ("Extras (%d)" % n if n else "Extras (none)"))


class AreaTile(QPushButton):
    """A large area square: the photo (if there is one) fills it, darkened, with the text centred over it."""
    def __init__(self, photo="", urgent=False, light=False, logo="", accent="", done=False):
        super().__init__()
        self._pm = None
        self._logo = None
        self._accent = accent
        self._done = done
        self._urgent, self._light = urgent, light
        if logo and os.path.exists(logo) and not photo:
            from PySide6.QtGui import QPixmap
            lp = QPixmap(logo)
            self._logo = lp if not lp.isNull() else None
        if photo and os.path.exists(photo):
            from PySide6.QtGui import QPixmap
            pm = QPixmap(photo)
            self._pm = pm if not pm.isNull() else None

    def _paint_logo(self):
        from PySide6.QtGui import QPainter, QPen, QLinearGradient
        from PySide6.QtCore import QRectF
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        base = QColor(self._accent or "#d8132b")
        top = base.darker(150 if not self._light else 110)
        bot = base.darker(260 if not self._light else 150)
        gr = QLinearGradient(0, 0, self.width(), self.height())
        gr.setColorAt(0, top)
        gr.setColorAt(1, bot)
        p.setBrush(gr)
        edge = QColor("#d8132b") if self._urgent else QColor("#2ea44f") if self._done else (QColor(255, 255, 255, 110) if self.underMouse() else QColor(255, 255, 255, 50))
        p.setPen(QPen(edge, 2.5 if (self._urgent or self._done) else 1.5))
        p.drawRoundedRect(r, 14, 14)
        badge = QRectF((self.width() - 210) / 2, 14, 210, 74)           # the logo sits on a white badge so any logo reads well
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 245))
        p.drawRoundedRect(badge, 12, 12)
        sc = self._logo.scaled(int(190 * self.devicePixelRatioF()), int(58 * self.devicePixelRatioF()), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        sc.setDevicePixelRatio(self.devicePixelRatioF())
        dw, dh = sc.width() / self.devicePixelRatioF(), sc.height() / self.devicePixelRatioF()
        p.drawPixmap(int(badge.left() + (badge.width() - dw) / 2), int(badge.top() + (badge.height() - dh) / 2), sc)

    def paintEvent(self, ev):
        from PySide6.QtGui import QPainter, QPainterPath, QPen
        from PySide6.QtCore import QRectF
        if self._logo is not None:
            return self._paint_logo()
        if self._pm is None:
            return super().paintEvent(ev)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, 14, 14)
        p.setClipPath(path)
        sc = self._pm.scaled(self.size() * self.devicePixelRatioF(), Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
        sc.setDevicePixelRatio(self.devicePixelRatioF())
        dw, dh = sc.width() / self.devicePixelRatioF(), sc.height() / self.devicePixelRatioF()
        p.drawPixmap(int((self.width() - dw) / 2), int((self.height() - dh) / 2), sc)
        p.fillRect(self.rect(), QColor(0, 0, 0, 130 if not self.underMouse() else 95))
        p.setClipping(False)
        p.setPen(QPen(QColor("#d8132b") if (self._urgent or self.underMouse()) else QColor(255, 255, 255, 70), 2 if self._urgent else 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, 14, 14)


def _accent_of(path):
    """The main colour of a logo (ignoring white and see-through parts), as #rrggbb; the MCP red when there is none."""
    try:
        from PySide6.QtGui import QImage
        im = QImage(path).scaled(48, 48)
        r = g = b = n = 0
        for y in range(im.height()):
            for x in range(im.width()):
                c = im.pixelColor(x, y)
                if c.alpha() < 160 or (c.red() > 225 and c.green() > 225 and c.blue() > 225) or (c.red() < 25 and c.green() < 25 and c.blue() < 25):
                    continue
                r, g, b, n = r + c.red(), g + c.green(), b + c.blue(), n + 1
        if n > 20:
            return "#%02x%02x%02x" % (r // n, g // n, b // n)
    except Exception:
        pass
    return "#d8132b"


class OrderToast(QWidget):
    """The corner pop-up for new orders: MCP logo, the new orders by area and house, a glowing frame (red and fast when something is urgent) and Open / Accept / Dismiss."""
    G = 16                                   # room around the card for the glow

    def __init__(self, rows, logo_png, on_open, urgent, on_accept=None):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        from PySide6.QtCore import QVariantAnimation, QEasingCurve
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._urgent, self._on_open, self._on_accept, self._phase = urgent, on_open, on_accept, 0.0
        self.setFixedWidth(450 + 2 * self.G)
        v = QVBoxLayout(self)
        g = self.G
        v.setContentsMargins(g + 18, g + 14, g + 18, g + 14)
        v.setSpacing(9)
        top = QHBoxLayout()
        n = sum(r["count"] for r in rows)
        import ui_extras
        top.addWidget(ui_extras.ToastIcon("order", "#ff4056" if urgent else "#e2a93f", n or sum(r.get("changes", 0) for r in rows) or 1, urgent=urgent, size=64))    # a tag that drops in, swings and gets ticked
        c = sum(r.get("changes", 0) for r in rows)
        sub = ("%d new order%s" % (n, "" if n == 1 else "s") if n else "") + (" and " if n and c else "") + ("%d change%s" % (c, "" if c == 1 else "s") if c else "")
        t = QLabel("<div style='font-size:21px;font-weight:900;color:%s'>%s</div><div style='font-size:13px;color:#c4cad2'>%s</div>" % (
            "#ff5a6a" if urgent else "#ffffff", "URGENT" if urgent else ("New orders" if n else "Client changes"), sub or "the client wrote again"))
        top.addWidget(t, 1)
        v.addLayout(top)
        for r in rows[:6]:
            lab = QLabel(self._row_html(r))
            lab.setWordWrap(True)
            lab.setTextFormat(Qt.TextFormat.RichText)
            if r["urgent"]:
                lab.setStyleSheet("background:#ff1f3a;color:#ffffff;border-radius:9px;padding:9px 12px;font-size:14px;")
            else:
                lab.setStyleSheet("background:#2a2e35;color:#f2f4f6;border-radius:9px;padding:9px 12px;font-size:14px;")
            v.addWidget(lab)
        if len(rows) > 6:
            more = QLabel("and %d more..." % (len(rows) - 6))
            more.setStyleSheet("color:#aab0b8;")
            v.addWidget(more)
        bt = QHBoxLayout()
        bt.setSpacing(8)
        for text, fn, look in (("Open", self._open, "background:#d8132b;color:#ffffff;font-weight:800;"),
                               ("Accept", self._accept, "background:#2ea44f;color:#ffffff;font-weight:800;"),
                               ("Dismiss", self.close, "background:#3a3f46;color:#e6e8eb;")):
            b = QPushButton(text)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setMinimumHeight(34)
            b.setStyleSheet("QPushButton{border:none;border-radius:8px;padding:0 18px;font-size:14px;%s}QPushButton:hover{border:2px solid #ffffff;}" % look)
            b.clicked.connect(fn)
            bt.addWidget(b)
        v.addLayout(bt)
        self.adjustSize()
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(700 if urgent else 1600)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutSine)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._glow)
        self._anim.finished.connect(lambda: None)
        self._dir = 1
        self._anim.start()
        if not urgent:
            QTimer.singleShot(20000, self.close)

    @staticmethod
    def _row_html(r):
        esc = lambda x: str(x).replace("&", "&amp;").replace("<", "&lt;")
        tag = "<b>URGENT</b> &nbsp;" if r["urgent"] else ""
        cnt = (" &nbsp;<span style='opacity:.8'>%d lines</span>" % r["count"]) if r["count"] > 1 else ""
        if r.get("changes") and not r["count"]:
            cnt = " &nbsp;<span style='opacity:.8'>%d change%s</span>" % (r["changes"], "" if r["changes"] == 1 else "s")
        note = ("<br><span style='opacity:.85'>%s</span>" % esc(r["note"])) if r.get("note") else ""
        where = (esc(r["company"]) + " \u203a " if r.get("company") else "") + esc(r["area"])
        return "%s<b style='font-size:16px'>%s</b> &nbsp;%s%s%s" % (tag, esc(r["group"]), where, cnt, note)

    def _glow(self, val):
        # the value runs 0 to 1 and starts over: ping-pong it so the glow breathes in and out
        self._phase = float(val)
        self.update()

    def _open(self):
        try:
            self._on_open()
        finally:
            self.close()

    def _accept(self):
        try:
            if self._on_accept:
                self._on_accept()
        finally:
            self.close()

    def paintEvent(self, ev):
        import math
        from PySide6.QtGui import QPainter, QPen, QLinearGradient
        from PySide6.QtCore import QRectF
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        g = self.G
        k = 0.5 - 0.5 * math.cos(self._phase * 2 * math.pi)          # 0 .. 1 .. 0 each cycle
        col = QColor("#ff2a40") if self._urgent else QColor("#e8334a")
        card = QRectF(self.rect()).adjusted(g, g, -g, -g)
        for i in range(g, 0, -1):                                      # the glow: strokes that fade outwards
            a = (0.10 + 0.50 * k) * (1 - i / g) ** 1.6 * (1.0 if self._urgent else 0.65)
            c = QColor(col)
            c.setAlphaF(max(0.0, min(1.0, a)))
            p.setPen(QPen(c, 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(card.adjusted(-i, -i, i, i), 14 + i, 14 + i)
        gr = QLinearGradient(0, card.top(), 0, card.bottom())
        gr.setColorAt(0, QColor("#2e0f15") if self._urgent else QColor("#1d2025"))
        gr.setColorAt(1, QColor("#15171b"))
        edge = QColor(col)
        edge.setAlphaF(0.65 + 0.35 * k)
        p.setBrush(gr)
        p.setPen(QPen(edge, 3.2 if self._urgent else 2.2))
        p.drawRoundedRect(card, 14, 14)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col)
        p.drawRoundedRect(QRectF(card.left(), card.top() + 16, 5, card.height() - 32), 2.5, 2.5)


class LogMixin:
    """The orders-and-revisions log."""

    LOG_SIMPLE = ("group", "priority", "order", "text", "extras", "kinds", "by_name", "by_email", "req_subject", "sent_subject")

    def build_log(self, kind="Order"):
        """One of the two lists: the client's orders, or the client's changes. They share the log behind them, so the email and the PDF still find everything."""
        from PySide6.QtWidgets import QWidget
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 6, 0, 0)
        if not hasattr(self, "ltabs"):
            self.ltabs, self.lpages, self.lall = {}, {}, {}
            self._lgroup, self._ltiles, self._ltitle, self._lstack = {}, {}, {}, {}
            self._lidx, self._larea, self._lcomp = {}, {}, {}
        self._lgroup[kind] = None
        self._larea[kind] = None
        self._lcomp[kind] = None
        back = QHBoxLayout()
        bb = QPushButton("\u2039  All houses and blocks")
        bb.setStyleSheet("font-weight:700;")
        bb.clicked.connect(lambda _c=False, k=kind: self._close_group(k))
        ttl = QLabel("")
        ttl.setStyleSheet("font-size:16px;font-weight:700;")
        back.addWidget(bb)
        back.addWidget(ttl)
        back.addStretch(1)
        dn = QPushButton("\u2713  Mark completed")
        dn.setStyleSheet("font-weight:700;")
        dn.clicked.connect(lambda _c=False, k=kind: self._toggle_done(k))
        if kind == "Order":
            rb = QPushButton("\u2709  Reply to the client...")
            rb.setStyleSheet("font-weight:700;")
            rb.setToolTip("Reply with the order, the changes, the revised drawings and your signature")
            rb.clicked.connect(lambda _c=False: self.reply_houses())
            back.addWidget(rb)
            ib = QPushButton("R  Send to invoicing")
            ib.setStyleSheet("font-weight:700;")
            ib.setToolTip("Sends this house to the invoicing tool, where it waits to be invoiced")
            ib.clicked.connect(lambda _c=False: self.send_to_invoicing())
            ib.setVisible(getattr(self.host, "invoicing_page", None) is not None)       # invoicing is hidden for now
            back.addWidget(ib)
        back.addWidget(dn)
        if not hasattr(self, "_done_btns"):
            self._done_btns = {}
        self._done_btns[kind] = dn
        v.addLayout(back)
        self._ltitle[kind] = ttl
        if kind == "Order":
            note = "The orders the client placed, house by house. Add the line, attach the client's email as proof, and when you send the drawings the rest is filled in for you."
            btns = (("+ New order", lambda: self.add_log("Order"), True), ("Attach the client's email...", self.attach_ref, False), ("Open the client's email", self.open_ref, False),
                    ("Open the email I sent", self.open_sent, False), ("Remove line", self.remove_log, False))
        else:
            note = "The changes the client asked for, house by house. Add a change, or let the program make them from the revision rows of the drawings."
            btns = (("+ Client change", lambda: self.add_log("Change"), True), ("Get changes from the drawings", self.changes_from_drawings, True),
                    ("Attach the client's email...", self.attach_ref, False), ("Open the client's email", self.open_ref, False), ("Open the email I sent", self.open_sent, False),
                    ("Remove line", self.remove_log, False))
        n = QLabel(note)
        n.setWordWrap(True)
        v.addWidget(n)
        bar = QHBoxLayout()
        for text, fn, bold in btns:
            b = QPushButton(text)
            if bold:
                b.setStyleSheet("font-weight:700;")
            b.clicked.connect(fn)
            bar.addWidget(b)
        bar.addStretch(1)
        v.addLayout(bar)
        t = QTableWidget(0, len(LOGK))
        t.setHorizontalHeaderLabels(LOGC)
        t.verticalHeader().setVisible(False)
        t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        t.horizontalHeader().setStretchLastSection(True)
        for i, wd in enumerate((150, 100, 70, 40, 85, 110, 330, 300, 660, 130, 300, 85, 170, 85, 200, 80, 150, 200, 320)):
            t.setColumnWidth(i, wd)
        t.itemChanged.connect(self._log_cell)
        t.cellDoubleClicked.connect(lambda r, c: self.open_sent() if LOGK[c] == "sent_subject" else self.open_ref() if LOGK[c] == "req_subject" else None)
        v.addWidget(t, 1)
        if kind == "Order":
            from PySide6.QtWidgets import QScrollArea as _SA
            ct = QLabel("Changes the client asked for on this house, newest first. Click a change to open it.")
            ct.setStyleSheet("font-size:14px;font-weight:700;padding-top:6px;")
            chrow = QHBoxLayout()
            chrow.addWidget(ct, 1)
            addc = QPushButton("+ Add a change")
            addc.setStyleSheet("font-weight:700;")
            addc.clicked.connect(self.add_order_change)
            chrow.addWidget(addc)
            v.addLayout(chrow)
            sa = _SA()
            sa.setWidgetResizable(True)
            sa.setFrameShape(QFrame.Shape.NoFrame)
            sa.setMinimumHeight(170)
            sa.setStyleSheet("QScrollArea{background:transparent;} QScrollArea > QWidget > QWidget{background:transparent;}")
            hostw = QWidget()
            self._ch_lay = QVBoxLayout(hostw)
            self._ch_lay.setContentsMargins(0, 0, 0, 0)
            self._ch_lay.setSpacing(6)
            sa.setWidget(hostw)
            v.addWidget(sa, 2)
            self._ch_title = ct
        chk = QCheckBox("Show all details (rev, dates, who asked, sent to, status)")
        chk.toggled.connect(self._log_columns)
        v.addWidget(chk)
        self.ltabs[kind], self.lall[kind] = t, chk
        self._lrows = getattr(self, "_lrows", {})
        self._lrows[kind] = []
        self._log_columns()
        stack = QStackedWidget()
        if kind == "Order":
            stack.addWidget(self._company_page())
            stack.addWidget(self._area_page())
            self._lidx[kind] = {"companies": 0, "areas": 1, "houses": 2, "detail": 3}
        else:
            self._lidx[kind] = {"houses": 0, "detail": 1}
        stack.addWidget(self._tile_page(kind))
        stack.addWidget(w)
        self.lpages[kind], self._lstack[kind] = stack, stack
        return stack

    # ----- watching the Gmail inbox for orders -----
    def _changes_of(self, group, area=False):
        """The changes that live inside this house's order (from emails or added by hand); the Client changes tab keeps the others (drawing revisions, blocks).
        The house is the stand inside its area: the same number in another area is another house. area=False means the area that is open (None: any area)."""
        if area is False:
            area = self._larea.get("Order")
        return [c for c in self.log if c.get("type") == "Change" and c.get("of_order") and group and _gnorm(c.get("group")) == _gnorm(group)
                and (area is None or self._area_of(c) == area)]

    def add_order_change(self):
        g = self._lgroup.get("Order")
        if not g:
            return
        from PySide6.QtWidgets import QPlainTextEdit
        d = QDialog(self)
        d.setWindowTitle("Add a change to %s" % g)
        d.setMinimumWidth(480)
        v = QVBoxLayout(d)
        v.addWidget(QLabel("What must be changed on %s?" % g))
        te = QPlainTextEdit()
        te.setFixedHeight(110)
        v.addWidget(te)
        ur = QCheckBox("Urgent")
        v.addWidget(ur)
        row = QHBoxLayout()
        row.addStretch(1)
        ok = QPushButton("Add the change")
        ok.setStyleSheet("font-weight:700;")
        ok.clicked.connect(d.accept)
        cn = QPushButton("Cancel")
        cn.clicked.connect(d.reject)
        row.addWidget(ok)
        row.addWidget(cn)
        v.addLayout(row)
        if d.exec() != QDialog.DialogCode.Accepted or not te.toPlainText().strip():
            return
        order = next((x for x in self.log if x.get("type") == "Order" and x.get("group") == g), None)
        ce = {k: "" for k in LOGK}
        ce.update({"group": g, "type": "Change", "rev": str(1 + len(self._changes_of(g))), "date": datetime.date.today().isoformat(), "text": te.toPlainText().strip(),
                   "status": "Draft", "req_path": "", "sent_path": "", "drawings": "", "by_name": self.info.get("to", ""), "by_email": self.info.get("email", ""),
                   "area": (order or {}).get("area", ""), "priority": "Urgent" if ur.isChecked() else "", "of_order": True})
        self.log.append(ce)
        if ur.isChecked() and order:
            order["priority"] = "Urgent"
        if not hasattr(self, "_ch_open"):
            self._ch_open = set()
        self._ch_open.add(id(ce))
        self.refresh_log()

    def _rebuild_changes(self):
        lay = getattr(self, "_ch_lay", None)
        if lay is None:
            return
        while lay.count():
            it = lay.takeAt(0)
            w_ = it.widget()
            if w_ is not None:
                w_.setParent(None)
                w_.deleteLater()
        g = self._lgroup.get("Order")
        if not g:
            return
        chs = self._changes_of(g)
        ords_ = [e for e in self.log if self.log_kind(e) == "Order" and e.get("group") == g and (self._larea.get("Order") is None or self._area_of(e) == self._larea.get("Order"))
                 and ((e.get("req_img") and os.path.exists(e.get("req_img"))) or e.get("repeat") or e.get("fwd"))]
        if ords_:
            oc = QFrame()
            oc.setObjectName("och")
            oc.setStyleSheet("QFrame#och{border:1px solid #3a3f46;border-radius:8px;}")
            ov = QVBoxLayout(oc)
            ov.setContentsMargins(8, 6, 8, 6)
            ol = QLabel("<b>The order email</b>")
            ov.addWidget(ol)
            o0 = ords_[0]
            if o0.get("repeat"):
                w_ = QLabel("\u26a0 <b>Possible duplicate:</b> this same order came in again %d time%s: %s" % (int(o0["repeat"]), "" if int(o0["repeat"]) == 1 else "s", "; ".join(o0.get("repeat_info", [])[-5:])))
                w_.setWordWrap(True)
                w_.setStyleSheet("color:#d8932f;")
                ov.addWidget(w_)
            if o0.get("fwd"):
                f_ = QLabel("\u21aa <b>Forwarded:</b> this order reached you as a forwarded email, so check who it is really for.")
                f_.setWordWrap(True)
                f_.setStyleSheet("color:#d8932f;")
                ov.addWidget(f_)
            self._email_thumb(ov, o0)
            lay.addWidget(oc)
        self._ch_title.setText("Changes the client asked for on %s (%d)%s" % (g, len(chs), ", newest first. Click a change to open it." if chs else ": none yet. Follow-up emails about this house appear here."))
        if not hasattr(self, "_ch_open"):
            self._ch_open = set()
        from PySide6.QtWidgets import QPlainTextEdit
        for c in reversed(chs):
            card = QFrame()
            card.setStyleSheet("QFrame#chc{border:1px solid %s;border-radius:8px;}" % ("#d8132b" if self._is_urgent(c) else "#3a3f46"))
            card.setObjectName("chc")
            cv = QVBoxLayout(card)
            cv.setContentsMargins(8, 6, 8, 6)
            cv.setSpacing(4)
            urg = self._is_urgent(c)
            first = str(c.get("text", "")).split("\n")[0][:90]
            head = QPushButton()
            head.setCheckable(True)
            head.setStyleSheet("QPushButton{border:none;background:transparent;text-align:left;font-weight:700;padding:4px;%s}" % ("color:#ff4d5e;" if urg else ""))
            when = "%s%s" % (c.get("req_date") or c.get("date", ""), (", " + c["by_name"]) if c.get("by_name") else "")
            kd_ = lambda ent: ((kind_label(ent.get("kinds", ""), True).replace(", ", " + ") + "   ") if kind_label(ent.get("kinds", "")) else "")
            head.setText("%s  Change %s   %s   %s%s%s%s" % ("\u25be" if id(c) in self._ch_open else "\u25b8", c.get("rev") or "-", when,
                                                      "URGENT   " if urg else "", kd_(c), ("NEW   " if c.get("status") == "New" else ""), first))
            head.setChecked(id(c) in self._ch_open)
            cv.addWidget(head)
            body = QWidget()
            bl = QVBoxLayout(body)
            bl.setContentsMargins(4, 0, 4, 0)
            te = QPlainTextEdit(str(c.get("text", "")))
            te.setFixedHeight(84)
            te.textChanged.connect(lambda ent=c, w_=te: ent.__setitem__("text", w_.toPlainText()))
            bl.addWidget(te)
            if c.get("extras"):
                bl.addWidget(QLabel("Extras: " + str(c["extras"])))
            self._email_thumb(bl, c)
            row = QHBoxLayout()
            row.addWidget(QLabel("This change is:" if not c.get("kinds_auto") else "This change is (suggested from the wording, change it if wrong):"))
            kb = QComboBox()
            kb.addItems(["Not tagged", "Minor change", "Medium change", "Major change"])
            kb.setCurrentIndex({"": 0, "minor": 1, "medium": 2, "major": 3}[kind_size(c.get("kinds", ""))])

            def retag(ent, size=None, sdp=None, fin=None, nmd=None):
                k0 = str(ent.get("kinds", ""))
                nmd = nmd if nmd is not None else bool(re.search(r"\bNMD\b", k0))
                sz = size if size is not None else kind_size(k0)
                sdp = sdp if sdp is not None else bool(re.search(r"\bSDP\b", k0))
                fin = fin if fin is not None else ("Final" in k0)
                ent["kinds"] = ", ".join(x for x in ({"minor": "Minor changes", "medium": "Medium changes", "major": "Major changes"}.get(sz, ""), "SDP" if sdp else "", "NMD" if nmd else "", "Final plans" if fin else "") if x)
                ent["kinds_auto"] = False
                self._rebuild_changes()
            kb.currentIndexChanged.connect(lambda i_, f_=retag, ent=c: QTimer.singleShot(0, lambda: f_(ent, ("", "minor", "medium", "major")[i_])))
            row.addWidget(kb)
            sdpb = QCheckBox("SDP")
            sdpb.setToolTip("This change is for the site development plan")
            sdpb.setChecked(bool(re.search(r"\bSDP\b", str(c.get("kinds", "")))))
            sdpb.toggled.connect(lambda on, f_=retag, ent=c: QTimer.singleShot(0, lambda: f_(ent, None, on, None)))
            row.addWidget(sdpb)
            nmdb = QCheckBox("NMD")
            nmdb.setToolTip("NMD = New Master Development: this change belongs to a new master development")
            nmdb.setChecked(bool(re.search(r"\bNMD\b", str(c.get("kinds", "")))))
            nmdb.toggled.connect(lambda on, f_=retag, ent=c: QTimer.singleShot(0, lambda: f_(ent, None, None, None, on)))
            row.addWidget(nmdb)
            finb = QCheckBox("Final")
            finb.setToolTip("This change is on the final plans")
            finb.setChecked("Final" in str(c.get("kinds", "")))
            finb.toggled.connect(lambda on, f_=retag, ent=c: QTimer.singleShot(0, lambda: f_(ent, None, None, on)))
            row.addWidget(finb)
            if c.get("req_path") and os.path.exists(c["req_path"]):
                ob = QPushButton("Open the client's email")
                ob.clicked.connect(lambda _c=False, pth=c["req_path"]: QDesktopServices.openUrl(QUrl.fromLocalFile(pth)))
                row.addWidget(ob)
            if c.get("sent_date"):
                row.addWidget(QLabel("Sent to the client on %s" % c["sent_date"]))
            row.addStretch(1)
            db = QPushButton("Delete this change")
            db.clicked.connect(lambda _c=False, ent=c: self._delete_change(ent))
            row.addWidget(db)
            bl.addLayout(row)
            body.setVisible(id(c) in self._ch_open)
            cv.addWidget(body)

            def toggled(on, ent=c, b_=body, h_=head):
                if on:
                    self._ch_open.add(id(ent))
                    if ent.get("status") == "New":
                        ent["status"] = "Seen"
                else:
                    self._ch_open.discard(id(ent))
                b_.setVisible(on)
                h_.setText(h_.text().replace("\u25b8", "\u25be") if on else h_.text().replace("\u25be", "\u25b8"))
                h_.setText(h_.text().replace("NEW   ", "") if on else h_.text())
            head.toggled.connect(toggled)
            lay.addWidget(card)
        lay.addStretch(1)

    def _email_thumb(self, lay, ent):
        """The picture of the client's email under a change or order; click it to see it full size."""
        pth = ent.get("req_img")
        if not pth or not os.path.exists(pth):
            return
        from PySide6.QtGui import QPixmap
        pm = QPixmap(pth)
        if pm.isNull():
            return
        cap = QLabel("The client's email, as it came in (click to enlarge):")
        cap.setStyleSheet("color:#8d939b;font-size:11px;")
        lay.addWidget(cap)
        b = QPushButton()
        b.setFlat(True)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        t = pm.scaledToWidth(min(520, pm.width()), Qt.TransformationMode.SmoothTransformation)
        if t.height() > 300:
            t = t.copy(0, 0, t.width(), 300)
        b.setIcon(__import__("PySide6.QtGui", fromlist=["QIcon"]).QIcon(t))
        b.setIconSize(t.size())
        b.setFixedSize(t.width() + 8, t.height() + 8)
        b.setStyleSheet("QPushButton{border:1px solid #3a3f46;border-radius:6px;background:#ffffff;}QPushButton:hover{border-color:#d8132b;}")
        b.clicked.connect(lambda _c=False, p_=pth: QDesktopServices.openUrl(QUrl.fromLocalFile(p_)))
        lay.addWidget(b, 0, Qt.AlignmentFlag.AlignLeft)

    def _delete_change(self, ent):
        if QMessageBox.question(self, "Orders", "Delete this change?\n\nA wrong click can be brought back with Undo in the blue bar that appears.") != QMessageBox.StandardButton.Yes:
            return
        self._undo_snapshot("Deleted the change.")
        self.log[:] = [x for x in self.log if x is not ent]
        self.refresh_log()

    def _inbox_setup(self):
        if getattr(self, "_inbox_timer", None) is not None:
            return                                   # set up once: a second set-up would make every email arrive twice
        self._inbox_busy = False
        self._inbox_timer = QTimer(self)
        self._inbox_timer.timeout.connect(self.inbox_check)
        self.inbox_done.connect(self._inbox_result, Qt.ConnectionType.UniqueConnection)
        QTimer.singleShot(4000, self._inbox_apply)

    @staticmethod
    def extras_of(e):
        return [x.strip() for x in str(e.get("extras", "") or "").split(";") if x.strip()]

    def _migrate_extras(self):
        """Older order lines have the extras inside the text (an Extras: line): move them to their own column."""
        for e in self.log:
            if e.get("extras") or "extras:" not in str(e.get("text", "")).lower():
                continue
            keep, ex = [], []
            for ln in str(e["text"]).split("\n"):
                m = re.match(r"\s*extras\s*:\s*(.*)$", ln, re.I)
                if m:
                    ex += [x.strip() for x in re.split(r"[;,]", m.group(1)) if x.strip() and x.strip().lower() != "none"]
                else:
                    keep.append(ln)
            e["text"], e["extras"] = "\n".join(keep).strip(), "; ".join(ex)

    @staticmethod
    def _order_key(e):
        """Two lines with the same key are the same order, whichever email it came in: same house, same wording after the first line, same extras."""
        def n(x):
            return re.sub(r"\s+", " ", re.sub(r"^\s*(\d{1,2}[.)]|[-*])\s*", "", str(x or ""))).strip().lower()
        lines = [n(x) for x in str(e.get("text", "")).split("\n") if x.strip()]
        body = lines[1:] if len(lines) > 1 else lines
        ex = sorted({n(x) for x in LogMixin.extras_of(e)})
        return (e.get("type", ""), n(e.get("group", "")), tuple(body), tuple(ex), n(e.get("area", "")))

    @classmethod
    def _key_hash(cls, e):
        import hashlib
        return hashlib.sha1(repr(cls._order_key(e)).encode("utf-8")).hexdigest()[:16]

    def inbox_dedupe(self):
        """Removes copies of an order that came in more than once from the inbox (unsent lines only). Returns how many were removed."""
        seen, drop = set(), []
        for e in self.log:
            if e.get("type") != "Order" or e.get("sent_date") or not e.get("req_subject"):
                continue
            k = self._order_key(e)
            if k in seen:
                drop.append(e)
            seen.add(k)
        for e in drop:
            self.log.remove(e)
        return len(drop)

    def _chase(self, lines, urgent, alerts, it):
        """The client wrote again about an order that is already in the list: it moves up (urgent) or is marked as asked again."""
        for x in lines:
            x["chased"] = int(x.get("chased", 0) or 0) + 1
            if urgent:
                x["priority"] = "Urgent"
            elif not x.get("priority"):
                x["priority"] = "Asked again"
        if lines and urgent:
            alerts.append((lines[0].get("group", ""), it["subject"], "again"))

    def _order_toast(self, news, alerts):
        """The corner pop-up for orders that just came in (also when the program sits in the tray)."""
        rows, idx = [], {}
        for e in news:
            key = (self._area_of(e), e["group"])
            r = idx.get(key)
            if r is None:
                r = idx[key] = {"area": key[0], "group": key[1], "count": 0, "urgent": False, "note": "", "company": self._comp_of(e)}
                rows.append(r)
            r["count"] += 1
            r["urgent"] = r["urgent"] or e.get("priority") == "Urgent"
            if e.get("type") == "Change":
                r["count"] -= 1
                r["changes"] = r.get("changes", 0) + 1
                r["note"] = ("new change: " + str(e.get("text", "")).split("\n")[0][:70]) if not r["note"] else r["note"]
        for g, subj, how in alerts:
            if how in ("again", "change"):
                ue = next((x for x in self.log if x.get("group") == g and x.get("type") == "Order"), None)
                key = (self._area_of(ue) if ue else NOT_SORTED, g)
                r = idx.get(key)
                if r is None:
                    r = idx[key] = {"area": key[0], "group": g, "count": 0, "urgent": True, "note": "", "company": self._comp_of(ue) if ue else ""}
                    rows.append(r)
                r["urgent"] = True
                r["note"] = r["note"] or "the client wrote again"
        if not rows:
            return
        rows.sort(key=lambda r: not r["urgent"])
        urgent = rows[0]["urgent"]
        first = rows[0]

        def open_it():
            try:
                w = self.window()
                w.showNormal()
                w.raise_()
                w.activateWindow()
                self.show_orders("Order")
                self._open_company(first.get("company") or NO_COMPANY)
                self._open_area(first["area"])
                self._open_group("Order", first["group"])
            except Exception:
                pass
        try:
            from PySide6.QtWidgets import QApplication
            old = getattr(self, "_toast", None)
            if old is not None:
                try:
                    old.close()
                except Exception:
                    pass
            ids = {n.get("msg_id") for n in news if n.get("msg_id")}

            def accept_it():
                for x in self.log:
                    if x.get("msg_id") in ids and x.get("status") == "New":
                        x["status"] = "Seen"
                self.refresh_log()
            t = OrderToast(rows, self.design_png(True), open_it, urgent, accept_it)
            self._toast = t
            ag = (self.screen() or QApplication.primaryScreen()).availableGeometry()
            end = QPoint(ag.right() - t.width() - 16, ag.bottom() - t.height() - 16)
            t.move(end.x() + 60, end.y())
            t.setWindowOpacity(0.0)
            t.show()
            from PySide6.QtCore import QPropertyAnimation, QEasingCurve, QParallelAnimationGroup
            a1 = QPropertyAnimation(t, b"pos", t)
            a1.setStartValue(QPoint(end.x() + 60, end.y()))
            a1.setEndValue(end)
            a1.setDuration(320)
            a1.setEasingCurve(QEasingCurve.Type.OutCubic)
            a2 = QPropertyAnimation(t, b"windowOpacity", t)
            a2.setStartValue(0.0)
            a2.setEndValue(1.0)
            a2.setDuration(320)
            grp = QParallelAnimationGroup(t)
            grp.addAnimation(a1)
            grp.addAnimation(a2)
            grp.start()
            t._anim = grp
            if urgent:
                QApplication.beep()
        except Exception:
            pass


    def show_orders(self, kind="Order"):
        """Opens the Orders tool (or the register's own page when the tool is not there) on the Orders or Client changes page."""
        op_ = getattr(self, "orders_page", None)
        if op_ is not None:
            self.host.main_tabs.setCurrentIndex(self.host.main_tabs.indexOf(op_))
            op_.sub.setCurrentIndex(op_.sub.indexOf(self.lpages[kind]))
        else:
            self.sub.setCurrentIndex(self.sub.indexOf(self.lpages[kind]))

    def inbox_check_now(self):
        self.inbox_check(manual=True)

    def inbox_dialog(self):
        InboxDialog(self, self).exec()

    def _inbox_apply(self, now=False):
        S = self._M().SETTINGS
        self._inbox_timer.stop()
        if self.inbox_dedupe():
            self.refresh_log()
        self._auto_backup()
        if S.get("inbox_on"):
            self._inbox_timer.start(InboxDialog._secs(S) * 1000)
            if now or True:
                self.inbox_check()
        self._inbox_label()

    def _inbox_label(self, extra=""):
        S = self._M().SETTINGS
        on = bool(S.get("inbox_on"))
        txt = ("Watching your inbox (every %d s)" % InboxDialog._secs(S)) if on else "Not watching your inbox"
        bad = bool(re.search(r"could not|no email addresses|press Watch|not allowed|sign in|expired|cancelled", extra, re.I))
        busy = bool(re.search(r"checking|still", extra, re.I))
        col = "#ff4d5e" if bad else ("#d8932f" if (busy or not on) else "#3fb868")
        self.inbox_lbl.setText("\u25cf " + txt + (" - " + extra if extra else ""))
        self.inbox_lbl.setStyleSheet("font-weight:700;color:%s;" % col)
        self.inbox_lbl.setToolTip("Green: Gmail is being watched. Amber: not watching or checking now. Red: something needs your attention.")

    def _watch_targets(self):
        """[(kind, settings view)] of the inboxes that are watched: the main Gmail account and/or the other accounts of the Mail tab (Gmail or other email)."""
        S = self._M().SETTINGS
        import mail_oauth as mo
        want = [str(x).lower() for x in (S.get("inbox_accounts") or ["main"])]
        out = []
        if "main" in want and mo.signed_in(S, "gmail") and S.get("gmail_read") is not False:
            out.append(("gmail", S))
        for a in S.get("mail_accounts") or []:
            ad = str(a.get("address") or "").lower()
            if ad and ad in want:
                v = self.account_view(a)
                if a.get("kind") == "imap":
                    out.append(("imap", v))
                elif mo.signed_in(v, "gmail") and v.get("gmail_read") is not False:
                    out.append(("gmail", v))
        return out

    def inbox_check(self, manual=False):
        M = self._M()
        S = M.SETTINGS
        try:
            targets = self._watch_targets()
        except Exception:
            targets = []
        allowed = bool(targets)
        if manual and not allowed:
            self._inbox_label("press Watch my inbox for orders... and allow Gmail reading once")
            return
        if not (allowed and (S.get("inbox_on") or manual)) or self._inbox_busy:
            if manual and self._inbox_busy:
                self._inbox_label("still checking...")
            return
        if manual:
            self._inbox_label("checking...")
        self._inbox_busy = True
        self._inbox_manual = bool(manual)
        if S.get("inbox_seen_v", 0) < 3:
            S["inbox_seen"], S["inbox_seen_v"] = [], 3            # emails set aside by earlier versions (Maybe orders...) are looked at again
        # Check now looks at every unread match again (an email already in the list is recognised by its id and its content, so nothing is added twice)
        senders = list(S.get("inbox_from", [])) + [x for c in self.companies for x in self._company_emails(c)]
        by_subject = self._subject_search()
        if not senders and not by_subject:
            self._inbox_busy = False
            self._inbox_label("no email addresses yet: right-click a company > Edit and list the addresses to look at")
            return
        words, seen, folder = self._search_words(), (set() if manual else set(S.get("inbox_seen", []))), os.path.join(M._user_data_dir(), "inbox")

        def work():
            res, err = [], ""
            import mail_inbox
            for kind, view in targets:
                try:
                    if kind == "imap":
                        res += mail_inbox.fetch_new_imap(view, words, seen, stubs=bool(S.get("inbox_baseline")), senders=senders, by_subject=by_subject)
                    else:
                        res += mail_inbox.fetch_new(view, words, seen, folder, stubs=bool(S.get("inbox_baseline")), senders=senders, by_subject=by_subject)
                except Exception as ex:
                    err = err or str(ex)
            self.inbox_done.emit(res, "" if res else err)
        threading.Thread(target=work, daemon=True).start()

    @staticmethod
    def _derived_codes(name):
        """BH and BHE for Blue Hills; AL and ALE for Albertsdal: the initials (or the first two letters of a single name), with and without an E for extension."""
        words = [w for w in re.split(r"[^A-Za-z]+", LogMixin._area_base(name)) if w]
        if not words:
            return []
        base = "".join(w[0] for w in words).upper() if len(words) > 1 else words[0][:2].upper()
        return [base, base + "E"]

    def _area_codes(self, a):
        explicit = [c.strip().upper() for c in re.split(r"[,;\s]+", a.get("codes", "")) if c.strip()]
        return explicit + [c for c in self._derived_codes(a["name"]) if c not in explicit]

    def _subject_search(self):
        """Mail from other senders is looked at only when a company or an area has its own subject words (its email words)."""
        return any(str(x.get("keys", "")).strip() for x in list(self.companies) + list(self.areas))

    def _search_words(self):
        """The subject words the Gmail search uses: your own words, the order words, and for every area its name, its email words and its short codes (BH, BHE...).
        Only the subject is searched, never the whole email."""
        S = self._M().SETTINGS
        words = ["order", "orders", "bestelling", "bestellings", "extension", "ext", "uitbreiding"]
        for c in self.companies:
            words += [c["name"]] + [k.strip() for k in re.split(r"[,;\n]", c.get("keys", "")) if k.strip()]
        for a in self.areas:
            words += [a["name"], self._area_base(a["name"])] + [k.strip() for k in re.split(r"[,;\n]", a.get("keys", "")) if k.strip()] + self._area_codes(a)
        out = []
        for w in words:
            if w and w.lower() not in [x.lower() for x in out]:
                out.append(w)
        return ", ".join(out)

    def _learn_code(self, subject, area):
        """The short code at the start of a subject (BH, AD...) is remembered for the area it was filed in, so the next email with that code files itself."""
        import mail_inbox
        code = mail_inbox.subject_code(subject)
        a = next((x for x in self.areas if x["name"] == area), None) if area else None
        if not code or a is None:
            return
        codes = [c.strip().upper() for c in re.split(r"[,;\s]+", a.get("codes", "")) if c.strip()]
        if code.upper() not in codes:
            a["codes"] = ", ".join(codes + [code.upper()])

    def _process_email(self, it, st, force_area=None):
        """Takes one email from a client in: its orders go to the houses (or to the one order the house already has, as a change)."""
        import mail_inbox
        import hashlib
        from email.utils import parseaddr
        have, mem, alerts, news, houses = st["have"], st["mem"], st["alerts"], st["news"], st["houses"]
        nm, addr = parseaddr(it["from"])
        try:
            rd = short_date(parsedate_to_datetime(it["date"]).date().isoformat())
        except Exception:
            rd = it["date"][:16]
        urgent = mail_inbox.is_urgent(it["subject"], it["body"])
        took = False
        for o in mail_inbox.parse_email_orders(it, houses):
            grp = o["group"] or "Not sure which house"
            area = force_area if force_area is not None else self._area_for(it["subject"], it["body"], o["group"], o.get("area", ""), allow_same=False, addr=addr)
            same_g = [x for x in self.log if x.get("type") == "Order" and o["group"] and _gnorm(x.get("group")) == _gnorm(grp)]
            if area:
                existing = [x for x in same_g if self._area_of(x) == area]        # the same stand number in another area is another house
            else:
                existing = same_g                                                # the email names no area: it is about the house that is already there
                if existing and existing[0].get("area"):
                    area = existing[0]["area"]
                elif not existing:
                    sc_ = self._company_of_sender(addr)
                    if sc_ is not None and str(sc_.get("default_area", "")).strip():
                        area = self._ensure_area(sc_["default_area"].strip())      # the company's usual area
            comp = self._comp_of(existing[0]) if existing else self._company_for(it["subject"], it["body"], addr, area, grp)
            ad_ = next((x for x in self.areas if x["name"] == area), None) if area else None
            if ad_ is not None and not ad_.get("company") and comp:
                ad_["company"] = comp                                  # an area made by an email takes the company of the sender
            is_fwd = bool(re.match(r"\s*(fwd?|fw)\s*:", it["subject"], re.I))
            e = {k: "" for k in LOGK}
            e.update({"group": existing[0]["group"] if existing else grp, "company": comp, "type": "Order", "fwd": is_fwd, "date": datetime.date.today().isoformat(), "order": o["order"], "text": o["text"],
                      "extras": o.get("extras", ""), "status": "New", "kinds": o.get("kinds", ""), "req_subject": it["subject"], "req_date": rd, "req_from": it["from"],
                      "req_path": "", "sent_path": "", "drawings": "", "by_name": nm, "by_email": addr, "msg_id": it["id"], "area": area})
            k = self._order_key(e)
            kh = self._key_hash(e)
            if existing:
                # the house already has its one order: this is the client coming back about it
                ctext = mail_inbox.clean_change_text(o["text"] if len(str(o["text"]).split("\n")) > 1 or not it["body"].strip() else it["body"], e["group"])
                if not ctext and not e["extras"]:
                    self._chase(existing, urgent, alerts, it)       # "Stand 2037 is urgent": no new wording, only a reminder
                    took = True
                    continue
                ckey = ("change", _gnorm(e["group"]), re.sub(r"\s+", " ", (ctext + "|" + e["extras"]).lower()))
                ch = "c" + hashlib.sha1(repr(ckey).encode("utf-8")).hexdigest()[:15]
                if (ch in mem and not st.get("force")) or any(c.get("type") == "Change" and _gnorm(c.get("group")) == _gnorm(e["group"]) and self._area_of(c) == self._area_of(e) and re.sub(r"\s+", " ", (str(c.get("text", "")) + "|" + str(c.get("extras", ""))).lower()) == ckey[2]
                                    for c in self.log):
                    self._chase(existing, urgent, alerts, it)
                    took = True
                    continue
                for x in existing:
                    if x.get("status") == "Done":
                        x["status"] = "New"                          # the client came back: the house is open again
                ce = {k_: "" for k_ in LOGK}
                nrev = 1 + sum(1 for c in self.log if c.get("type") == "Change" and c.get("of_order") and _gnorm(c.get("group")) == _gnorm(e["group"]) and self._area_of(c) == self._area_of(e))
                mrev = re.search(r"\brev(?:ision)?\.?\s*(\d{1,3})\b", it["subject"], re.I)
                if mrev:
                    nrev = int(mrev.group(1))                        # "Urbika Erf 670 | PTN 38 | Rev 3 | Urgent": the client's own revision number
                ce.update({"group": e["group"], "type": "Change", "rev": str(nrev), "date": e["date"], "text": ctext or "(extras)", "extras": e["extras"], "status": "New",
                           "req_subject": it["subject"], "req_date": rd, "req_from": it["from"], "req_path": "", "sent_path": "", "drawings": "", "by_name": nm, "by_email": addr,
                           "msg_id": it["id"], "area": e["area"], "company": e["company"], "priority": "Urgent" if urgent else "", "of_order": True,
                           "kinds": self._guess_kind(ctext), "kinds_auto": True, "fwd": is_fwd})
                self.log.append(ce)
                mem.append(ch)
                if urgent:
                    for x in existing:
                        x["priority"] = "Urgent"
                    alerts.append((e["group"], it["subject"], "change"))
                news.append(dict(ce, type="Change"))
                st["changes"] += 1
                took = True
                continue
            ordered, wanted = mail_inbox.split_changes(e["text"])
            if wanted and len([x for x in ordered.split("\n") if x.strip()]) >= 2:
                e["text"] = ordered                                   # the "change ..." lines go to the house's changes, not into the order
                k = self._order_key(e)
                kh = self._key_hash(e)
            else:
                wanted = ""
            if k in have or (kh in mem and not st.get("force")):
                st["dups"] = st.get("dups", 0) + 1
                orig = next((x for x in self.log if x.get("type") == "Order" and self._order_key(x) == k), None)
                if orig is not None and it["id"] != orig.get("msg_id"):
                    orig["repeat"] = int(orig.get("repeat", 0) or 0) + 1                 # the same order came in again, from this email
                    orig.setdefault("repeat_info", []).append("%s from %s%s" % (rd, nm or addr, " (forwarded)" if is_fwd else ""))
                    if orig.get("status") == "Seen":
                        orig["status"] = "New"
                continue                                              # the same order came in before: only added once (Check now brings back one you deleted)
            if urgent:
                e["priority"] = "Urgent"
                alerts.append((e["group"], it["subject"], "new"))
            news.append(e)
            have.add(k)
            mem.append(kh)
            self.log.append(e)
            st["made"] += 1
            took = True
            if wanted:
                ce = {k_: "" for k_ in LOGK}
                ce.update({"group": e["group"], "type": "Change", "rev": "1", "date": e["date"], "text": wanted, "status": "New", "req_subject": it["subject"], "req_date": rd,
                           "req_from": it["from"], "req_path": "", "sent_path": "", "drawings": "", "by_name": nm, "by_email": addr, "msg_id": it["id"], "area": e["area"],
                           "priority": "Urgent" if urgent else "", "of_order": True, "kinds": self._guess_kind(wanted), "kinds_auto": True})
                self.log.append(ce)
                news.append(dict(ce, type="Change"))
                st["changes"] += 1
        if took:
            path = it.get("path", "")
            if not path:
                try:
                    path = mail_inbox.save_eml(st["folder"], it)
                except Exception:
                    path = ""
            pic = email_picture(it, path) if path else ""
            for x in self.log:
                if x.get("msg_id") == it["id"]:
                    if not x.get("req_path"):
                        x["req_path"] = path
                    if pic and not x.get("req_img"):
                        x["req_img"] = pic          # the email as a picture, shown inside the order / change
        return took

    def _inbox_result(self, items, err):
        self._inbox_busy = False
        M = self._M()
        S = M.SETTINGS
        now = datetime.datetime.now().strftime("%H:%M")
        if err:
            if re.search(r"ended the Gmail sign-in|invalid_grant|sign-in (has )?expired", str(err), re.I):
                self._gmail_expired_notice(err)
                self._inbox_label("Gmail sign-in ended: press Sign in again")
            else:
                self._inbox_label("could not check at %s: %s" % (now, err))
            return
        if S.get("gmail_expired"):
            S["gmail_expired"] = False
            self._expired_told = False
            self._update_banners()
        import mail_inbox
        base = S.pop("inbox_baseline", False)
        seen = list(S.get("inbox_seen", []))
        houses = [g["name"] for g in self.groups]
        for x in self.log:
            gx = x.get("group", "")
            if gx and gx != "Not sure which house" and gx not in houses:
                houses.append(gx)
        made = 0
        alerts, news = [], []
        have = {self._order_key(e) for e in self.log if e.get("type") == "Order"}
        mem = list(S.get("inbox_keys", []))
        have_ids = {e.get("msg_id") for e in self.log if e.get("msg_id")}
        folder = os.path.join(M._user_data_dir(), "inbox")
        st = {"made": 0, "changes": 0, "alerts": alerts, "news": news, "have": have, "mem": mem, "houses": houses, "folder": folder, "dups": 0,
              "force": bool(getattr(self, "_inbox_manual", False))}
        self._inbox_manual = False
        if not base and self.isVisible():
            okl = list(S.get("inbox_from", [])) + [x for c in self.companies for x in self._company_emails(c)]
            cands = [it for it in items if (it["id"] not in seen or st["force"]) and it["id"] not in have_ids
                     and (self._subject_search() or self._addr_in(mail_inbox.sender_addr(it["from"]), okl))]
            if len(cands) >= 6 and not self._confirm_import(cands):
                self._inbox_label("import cancelled: %d emails left unread in Gmail, press Check now to bring them in" % len(cands))
                return
        for it in reversed(items):
            if it["id"] in seen and not st["force"]:
                continue
            if it["id"] in have_ids:
                st["dups"] += 1
                continue
            if it["id"] not in seen:
                seen.append(it["id"])
            if base:
                continue
            if mail_inbox.ROBOT.search(mail_inbox.sender_addr(it["from"])):
                continue
            if not self._subject_search() and not self._addr_in(mail_inbox.sender_addr(it["from"]),
                                                                              list(S.get("inbox_from", [])) + [x for c in self.companies for x in self._company_emails(c)]):
                continue                                           # not from an address you listed
            self._process_email(it, st)
        made, changes_made = st["made"], st["changes"]
        S["inbox_seen"] = seen[-3000:]
        S["inbox_keys"] = mem[-3000:]
        M.save_settings()
        removed = self.inbox_dedupe()
        if made or removed or alerts or changes_made:
            self.refresh_log()
            self._order_toast(news, alerts)
            try:
                from PySide6.QtWidgets import QApplication
                QApplication.alert(self.window(), 0)
            except Exception:
                pass
        self._inbox_label("checked %s, %d unread email%s found%s" % (now, len(items), "" if len(items) == 1 else "s", ((", %d new order%s" % (made, "" if made == 1 else "s")) + ((", %d change%s" % (changes_made, "" if changes_made == 1 else "s")) if changes_made else "")) if (made or changes_made) else ((", nothing new to add" + ((" (%d already in your list)" % st["dups"]) if st["dups"] else "")) if items else ", none match your words, areas or senders")) + "")

    # ----- areas: the large squares (Blue Hills, another estate...) that the houses and orders sit in -----
    @staticmethod
    def _area_of(e):
        return e.get("area") or NOT_SORTED

    @staticmethod
    def _area_base(name):
        """Blue Hills Ext 120 -> Blue Hills: the name without a trailing extension, phase or number."""
        return re.sub(r"[\s,\-]*(ext(ension)?\.?|phase|stage|fase)?\s*\d+\s*$", "", str(name or ""), flags=re.I).strip()

    def _match_area(self, name):
        """The existing area this name belongs to (same name, same name apart from Ext 120, or a near spelling such as Blue Heels), else None."""
        import difflib
        g, b = _gnorm(name), _gnorm(self._area_base(name))
        for a in self.areas:
            if _gnorm(a["name"]) == g or (b and _gnorm(self._area_base(a["name"])) == b):
                return a["name"]
        for a in self.areas:
            ab = _gnorm(self._area_base(a["name"]))
            if b and len(b) >= 5 and difflib.SequenceMatcher(None, b, ab).ratio() >= 0.75:
                return a["name"]
        return None

    def _match_area_exact(self, name):
        return next((a for a in self.areas if _gnorm(a["name"]) == _gnorm(name)), None)

    def _ensure_area(self, name):
        g_ = _gnorm(name)
        for a in self.areas:                     # an earlier wrong name with filler in front ("Or fo Urbika Erf 670") becomes the clean one
            ga = _gnorm(a["name"])
            if g_ and ga != g_ and ga.endswith(g_) and len(ga) - len(g_) <= 6 and not self._match_area_exact(name):
                old = a["name"]
                a["name"] = name.strip()
                for e in self.log:
                    if e.get("area") == old:
                        e["area"] = a["name"]
                break
        got = self._match_area(name)
        if got:
            return got
        self.areas.append({"name": name.strip(), "keys": "", "codes": ", ".join(self._derived_codes(name))})
        return name.strip()

    _EXT_RX = re.compile(r"([A-Z][\w'\u2019-]+(?:[ \t]+[A-Z][\w'\u2019-]+){0,3})[ \t]*,?[ \t]*(?i:(?:ext(?:ension)?|uitbreiding|uitb)\b\.?(?:[ \t]*\d+)?|(?:phase|fase)[ \t]*\.?[ \t]*\d+)")
    _REV_RX = re.compile(r"(?i:ext(?:ension)?|uitbreiding)\.?[ \t]*\d+[ \t]*[-,:]?[ \t]*(?i:of|in|at|van)?[ \t]*([A-Z][\w'\u2019-]+(?:[ \t]+[A-Z][\w'\u2019-]+)?)")
    _LEAD = {"new", "order", "orders", "urgent", "re", "fwd", "fw", "for", "stand", "erf", "please", "hi", "dear", "dringend", "bestelling", "bestellings",
             "the", "from", "at", "in", "of", "to", "house", "houses", "list", "sheet"}

    def _area_from_text(self, text):
        """An estate name written as 'Albertsdal Ext 46' / 'Blue Hills Extension 120' in the text, without the number; "" when none."""
        rev = self._REV_RX.search(str(text))
        if rev and rev.group(1).lower() not in self._LEAD and not self._EXT_RX.search(str(text)):
            return rev.group(1)
        for m in self._EXT_RX.finditer(str(text)):
            words = m.group(1).split()
            while words and words[0].lower().strip(".,:-") in self._LEAD:
                words.pop(0)
            if words:
                return " ".join(words)
        return ""

    def _area_by_code(self, subject):
        """The area whose short code (BH, AD...) the subject starts with, or ''."""
        try:
            import mail_inbox
            code = mail_inbox.subject_code(subject)
        except Exception:
            return ""
        if code:
            for a in self.areas:
                if code.upper() in self._area_codes(a):
                    return a["name"]
        return ""

    def _company_of_sender(self, addr):
        return next((c for c in self.companies if addr and self._addr_in(addr, self._company_emails(c))), None)

    def _rule_area(self, addr, subject, body):
        """The area that the sender's company rules ('BH = Blue Hills Ext 120') name for this email, or ''."""
        c = self._company_of_sender(addr)
        if c is None:
            return ""
        hay = _gnorm(str(subject) + " " + str(body)[:1500])
        for ln in str(c.get("rules", "")).split("\n"):
            m = re.match(r"\s*(.+?)\s*(?:=>|->|=|:)\s*(.+?)\s*$", ln)
            if m and len(_gnorm(m.group(1))) >= 2 and _gnorm(m.group(1)) in hay:
                return m.group(2).strip()
        return ""

    def _area_for(self, subject, body, group, from_table="", allow_same=True, addr=""):
        """The area (name, or "" for Not sorted) for an incoming order. In order: the Township column; an existing area whose name or email words appear in the subject
        or top of the email; an estate written like 'Albertsdal Ext 46' (a missing area is made for it); the area this house already sits in."""
        ra = self._rule_area(addr, subject, body)
        if ra:
            return self._ensure_area(ra)                  # the company's own rule comes first
        if from_table.strip():
            return self._ensure_area(from_table.strip())
        import mail_inbox
        pa = mail_inbox.pipe_area(subject)
        if pa:
            return self._ensure_area(pa)            # "Urbika Erf 670 | PTN 38": what is before the | is the area
        bycode = self._area_by_code(subject)
        if bycode:
            return bycode
        hay = _gnorm(str(subject) + " " + str(body)[:3000])
        for a in self.areas:
            keys = [a["name"], self._area_base(a["name"])] + [k for k in re.split(r"[,;\n]", a.get("keys", "")) if k.strip()]
            if any(len(_gnorm(k)) >= 4 and _gnorm(k) in hay for k in keys):
                return a["name"]
        found = self._area_from_text(subject) or self._area_from_text(str(body)[:3000])
        if found:
            return self._ensure_area(self._area_base(found) or found)
        same = Counter(self._area_of(x) for x in self.log if x.get("type") == "Order" and _gnorm(x.get("group")) == _gnorm(group) and x.get("area"))
        if same and allow_same:
            return same.most_common(1)[0][0]
        return ""

    def _gmail_bar(self, bar):
        b = QPushButton("Watch my inbox for orders...")
        b.setStyleSheet("font-weight:700;")
        b.clicked.connect(self.inbox_dialog)
        self.inbox_btn = b
        bar.addWidget(b)
        cb_ = QPushButton("Check now")
        cb_.setStyleSheet("font-weight:700;")
        cb_.clicked.connect(lambda: self.inbox_check(manual=True))
        bar.addWidget(cb_)
        self.inbox_lbl = QLabel("")
        bar.addWidget(self.inbox_lbl)
        self._inbox_setup()

    def _tile_scroll(self, v):
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setStyleSheet("QScrollArea{background:transparent;} QScrollArea > QWidget > QWidget{background:transparent;}")
        host = QWidget()
        from PySide6.QtWidgets import QGridLayout
        gl = QGridLayout(host)
        gl.setContentsMargins(2, 4, 2, 4)
        gl.setSpacing(18)
        gl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        sc.setWidget(host)
        v.addWidget(sc, 1)
        return host, gl, sc

    def _company_page(self):
        pg = QWidget()
        v = QVBoxLayout(pg)
        v.setContentsMargins(0, 6, 0, 0)
        n = QLabel("Each large square is a company you do the work for (for example Cosmo, Central, CityDev). Open one to see its areas and developments. "
                   "Give a company its email addresses and the orders from those senders are filed in it by themselves.")
        n.setWordWrap(True)
        v.addWidget(n)
        self._ban_g = self._make_banner(v, self._gmail_relogin, red=True)
        self._ban_g.lbl.setText("Google ended the Gmail sign-in, so new orders are not being read. This happens every 7 days while the Google project is in Testing mode.")
        self._ban_g.btn.setText("Sign in again")
        self._ban_c = self._make_banner(v, self._assign_company)
        bar = QHBoxLayout()
        nc = QPushButton("+ New company")
        nc.setStyleSheet("font-weight:700;")
        nc.clicked.connect(self.new_company)
        bar.addWidget(nc)
        self._gmail_bar(bar)
        bar.addWidget(self._search_button())
        bar.addWidget(self._more_button("Delete all orders...", lambda: self.delete_all_log("Order")))
        bar.addStretch(1)
        v.addLayout(bar)
        host, gl, sc = self._tile_scroll(v)
        self._legend(v)
        self._ctiles = (host, gl, sc, [])
        sc.viewport().installEventFilter(self._area_filter("company"))
        return pg

    def _area_page(self):
        pg = QWidget()
        v = QVBoxLayout(pg)
        v.setContentsMargins(0, 6, 0, 0)
        bar0 = QHBoxLayout()
        bb = QPushButton("\u2039  All companies")
        bb.setStyleSheet("font-weight:700;")
        bb.clicked.connect(self._close_company)
        bar0.addWidget(bb)
        self._comp_title = QLabel("")
        self._comp_title.setStyleSheet("font-size:16px;font-weight:700;")
        bar0.addWidget(self._comp_title)
        bar0.addStretch(1)
        v.addLayout(bar0)
        n = QLabel("Each large square is an area or development of this company (for example Blue Hills). Everything the client sends for that area goes into its square. "
                   "Add your own with New area; the program also makes a square when an order names a new township.")
        n.setWordWrap(True)
        v.addWidget(n)
        self._ban_g2 = self._make_banner(v, self._gmail_relogin, red=True)
        self._ban_g2.lbl.setText("Google ended the Gmail sign-in, so new orders are not being read.")
        self._ban_g2.btn.setText("Sign in again")
        self._ban_a = self._make_banner(v, self._assign_area)
        bar = QHBoxLayout()
        na = QPushButton("+ New area")
        na.setStyleSheet("font-weight:700;")
        na.clicked.connect(self.new_area)
        bar.addWidget(na)
        bar.addWidget(self._search_button())
        bar.addWidget(self._more_button("Delete all this company's orders...", lambda: self.delete_all_log("Order")))
        bar.addStretch(1)
        v.addLayout(bar)
        host, gl, sc = self._tile_scroll(v)
        self._legend(v)
        self._atiles = (host, gl, sc, [])
        sc.viewport().installEventFilter(self._area_filter("area"))
        return pg

    def _area_filter(self, level="area"):
        from PySide6.QtCore import QObject, QEvent

        class F(QObject):
            def eventFilter(_s, obj, ev):
                if ev.type() == QEvent.Type.Resize:
                    QTimer.singleShot(0, lambda: self._reflow_areas(level))
                return False
        f = F(self)
        self._tile_filters = getattr(self, "_tile_filters", []) + [f]
        return f

    def _reflow_areas(self, level="area"):
        host, gl, sc, tiles = self._ctiles if level == "company" else self._atiles
        while gl.count():
            gl.takeAt(0)
        cols = max(1, (sc.viewport().width() - 4) // (self._sc(350) + 22))
        row = col = 0
        for w in tiles:
            if getattr(w, "_full", False):
                if col:
                    row, col = row + 1, 0
                gl.addWidget(w, row, 0, 1, cols)
                row, col = row + 1, 0
            else:
                gl.addWidget(w, row, col)
                col += 1
                if col >= cols:
                    row, col = row + 1, 0

    # ----- companies: the top level (Cosmo, Central, CityDev...) -----
    def _comp_of(self, e):
        """The company an order line sits in: the company of its area, else the company it was flagged with, else ''."""
        a = next((x for x in self.areas if x["name"] == e.get("area")), None) if e.get("area") else None
        return (a or {}).get("company") or e.get("company") or ""

    def _comp_matches(self, e, comp):
        return (self._comp_of(e) or NO_COMPANY) == comp

    def _company_names(self):
        names = [c["name"] for c in self.companies]
        extra = any(e.get("type") == "Order" and not self._comp_of(e) for e in self.log) or any(not a.get("company") for a in self.areas)
        if extra:
            names.append(NO_COMPANY)
        return names

    @staticmethod
    def _addr_in(addr, entries):
        addr = str(addr or "").strip().lower()
        for x in entries:
            x = str(x).strip().lower()
            if not x:
                continue
            if x.startswith("@"):
                if addr.endswith(x):
                    return True
            elif "@" in x:
                if addr == x:
                    return True
            elif addr.endswith("@" + x) or addr.endswith("." + x):
                return True                                 # a bare company domain
        return False

    def _company_emails(self, c):
        return [x.strip() for x in re.split(r"[\n,;]+", c.get("emails", "")) if x.strip()]

    def _company_for(self, subject, body, addr, area, group=""):
        """The company an incoming order is for: the company of its area; the sender's address or domain; the company's name or words in the subject or top of the email;
        the company the same house was already filed under."""
        a = next((x for x in self.areas if x["name"] == area), None) if area else None
        if a is not None and a.get("company"):
            return a["company"]
        for c in self.companies:
            if self._addr_in(addr, self._company_emails(c)):
                return c["name"]
        hay = _gnorm(str(subject) + " " + str(body)[:3000])
        for c in self.companies:
            keys = [c["name"]] + [k for k in re.split(r"[,;\n]", c.get("keys", "")) if k.strip()]
            if any(len(_gnorm(k)) >= 4 and _gnorm(k) in hay for k in keys):
                return c["name"]
        same = Counter(self._comp_of(x) for x in self.log if x.get("type") == "Order" and _gnorm(x.get("group")) == _gnorm(group) and self._comp_of(x))
        return same.most_common(1)[0][0] if same else ""

    def _rebuild_companies(self):
        host, gl, sc, tiles = self._ctiles
        for b in tiles:
            gl.removeWidget(b)
            b.setParent(None)
            b.deleteLater()
        tiles.clear()
        lt = self._M().light()
        txt = "#1c1f23" if lt else "#eceef0"
        qss = ("QPushButton{border-radius:14px;border:1px solid %s;background:%s;}QPushButton:hover{border-color:#d8132b;}"
               % (("#c3c9d0", "#ffffff") if lt else ("#3a3f46", "#1f2125")))
        names = self._company_names()

        def stat(n_):
            ents = [e for e in self.log if e.get("type") == "Order" and self._comp_matches(e, n_)]
            return ents, sum(1 for e in ents if self._is_urgent(e))
        urg = [n_ for n_ in names if stat(n_)[1]]
        order = urg + [n_ for n_ in names if n_ not in urg]
        heads = {}
        if urg:
            heads[urg[0]] = "Priority"
            rest = next((n_ for n_ in order if n_ not in urg), None)
            if rest:
                heads[rest] = "All companies"
        if not names:
            tiles.append(self._empty_card(host, "Welcome. Let's set up your orders.",
                                          "A company is who you work for (for example Cosmo or CityDev). Add one with the email addresses it writes from, and its orders will arrive by themselves. "
                                          "The setup guide takes you through it step by step.",
                                          [("Start the setup guide", self.setup_guide, True), ("+ New company", self.new_company, False)]))
            if not self._M().SETTINGS.get("orders_wizard_done") and not getattr(self, "_wiz_offered", False) and self.isVisible():
                self._wiz_offered = True
                QTimer.singleShot(600, self.setup_guide)
        for name in order:
            if name in heads:
                hl = QLabel(heads[name])
                hl.setStyleSheet("font-size:14px;font-weight:700;padding:6px 0 0 2px;%s" % ("color:#d8132b;" if heads[name] == "Priority" else ""))
                hl._full = True
                hl.setParent(host)
                hl.show()
                tiles.append(hl)
            ents, nurg = stat(name)
            houses = {e.get("group") for e in ents}
            areas_n = len({self._area_of(e) for e in ents} | {a["name"] for a in self.areas if (a.get("company") or NO_COMPANY) == name})
            new = sum(1 for e in ents if e.get("status") == "New")
            hdone = {g_ for g_ in houses if all(e.get("status") == "Done" for e in ents if e.get("group") == g_)}
            alldone = bool(houses) and len(hdone) == len(houses)
            lines = ["<b style='font-size:%dpx'>%s</b>" % (self._sc(21), name.replace("<", "&lt;")),
                     "%d area%s, %d house%s, %d order%s" % (areas_n, "" if areas_n == 1 else "s", len(houses), "" if len(houses) == 1 else "s", len(ents), "" if len(ents) == 1 else "s")]
            if nurg:
                lines.insert(1, "<b style='color:#ff4d5e'>URGENT</b>")
            if alldone:
                lines.append("<b style='color:#3fb868'>ALL COMPLETED</b>")
            if new:
                lines.append("<b style='color:#ff4d5e'>%d new</b>" % new)
            c = next((x for x in self.companies if x["name"] == name), None)
            btn = AreaTile((c or {}).get("photo", ""), bool(nurg), lt, (c or {}).get("logo", ""), (c or {}).get("accent", ""), alldone)
            btn.setFixedSize(self._sc(350), self._sc(170))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            has_ph = btn._pm is not None
            has_logo = btn._logo is not None
            if has_logo:
                lines = ["<b style='font-size:%dpx'>%s</b>" % (self._sc(17), name.replace("<", "&lt;"))] + [x.replace("font-size:%dpx" % self._sc(21), "font-size:%dpx" % self._sc(17)) for x in lines[1:]]
                has_ph = True                                            # white text on the coloured tile
            if has_ph:
                btn.setStyleSheet("QPushButton{background:transparent;border:none;}")
            else:
                btn.setStyleSheet(qss + ("QPushButton{border:2px solid #d8132b;}" if nurg else "") + ("QPushButton{background:%s;}" % ("#ffe3e6" if lt else "#3a1b20") if nurg else "")
                                  + ("QPushButton{border:2px solid #2ea44f;background:%s;}" % ("#dff5e5" if lt else "#17361f") if alldone and not nurg else ""))
            lab = QLabel("<br>".join(lines), btn)
            lab.setStyleSheet("background:transparent;border:none;color:%s;" % ("#ffffff" if has_ph else txt))
            lab.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            if has_logo:
                lab.setGeometry(12, 94, 326, 70)
                lab.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            else:
                lab.setGeometry(12, 8, self._sc(350) - 24, self._sc(170) - 16)
                lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lab.setWordWrap(True)
            if has_ph:
                from PySide6.QtWidgets import QGraphicsDropShadowEffect
                sh = QGraphicsDropShadowEffect(lab)
                sh.setBlurRadius(8)
                sh.setOffset(0, 1)
                sh.setColor(QColor(0, 0, 0, 220))
                lab.setGraphicsEffect(sh)
            btn.clicked.connect(lambda _c=False, n_=name: self._open_company(n_))
            btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            btn.customContextMenuRequested.connect(lambda _p, n_=name, b_=btn: self._company_menu(n_, b_))
            tiles.append(btn)
        self._reflow_areas("company")

    def _open_company(self, name):
        self._lcomp["Order"] = name
        self._larea["Order"] = None
        self._lgroup["Order"] = None
        self._comp_title.setText(name)
        self.refresh_log()
        self._lstack["Order"].setCurrentIndex(self._lidx["Order"]["areas"])

    def _close_company(self):
        self._lcomp["Order"] = None
        self._larea["Order"] = None
        self._lgroup["Order"] = None
        self._lstack["Order"].setCurrentIndex(self._lidx["Order"]["companies"])
        self.refresh_log()

    def _company_menu(self, name, btn):
        from PySide6.QtWidgets import QMenu
        m = QMenu(btn)
        a1 = m.addAction("Open")
        real = name != NO_COMPANY
        a2 = m.addAction("Edit name, email addresses and words..." if real else "Make this a company (name and email addresses)...")
        al = m.addAction("Set logo...") if real else None
        ac = m.addAction("Set tile colour...") if real else None
        ap = m.addAction("Set background photo...") if real else None
        c = next((x for x in self.companies if x["name"] == name), None)
        ax = m.addAction("Remove logo and photo") if (c and (c.get("photo") or c.get("logo"))) else None
        a3 = m.addAction("Delete this company and its orders..." if real else "Delete these orders...")
        pick = m.exec(btn.mapToGlobal(btn.rect().bottomLeft()))
        if pick is a1:
            self._open_company(name)
        elif a2 is not None and pick is a2:
            self.edit_company(name) if real else self.adopt_no_company()
        elif ap is not None and pick is ap:
            self._set_photo(c, name)
        elif al is not None and pick is al:
            self.set_company_logo(name)
        elif ac is not None and pick is ac:
            from PySide6.QtWidgets import QColorDialog
            col = QColorDialog.getColor(QColor(c.get("accent") or "#d8132b"), self, "Tile colour for %s" % name)
            if col.isValid():
                c["accent"] = col.name()
                self.refresh_log()
        elif ax is not None and pick is ax:
            c["photo"] = ""
            c["logo"] = ""
            self.refresh_log()
        elif pick is a3:
            self.delete_company(name)

    def _company_dialog(self, name="", emails="", keys="", rules="", default_area=""):
        d = QDialog(self)
        d.setWindowTitle("Company")
        d.setMinimumWidth(500)
        v = QVBoxLayout(d)
        f = QFormLayout()
        nm = QLineEdit(name)
        nm.setPlaceholderText("for example Cosmo")
        em = QPlainTextEdit(emails)
        em.setFixedHeight(90)
        em.setPlaceholderText("orders@cosmo.co.za\n@cosmo.co.za\nsomeone@gmail.com")
        kw = QLineEdit(keys)
        kw.setPlaceholderText("Cosmo City, CC")
        f.addRow("Company name", nm)
        f.addRow("Email addresses (one per line, or @domain)", em)
        f.addRow("Words in the subject (optional)", kw)
        rl = QPlainTextEdit(rules)
        rl.setFixedHeight(80)
        rl.setPlaceholderText("BH = Blue Hills Ext 120\nARF670 = Urbika Erf 670")
        f.addRow("This company's own rules (word = area, one per line)", rl)
        da = QLineEdit(default_area)
        da.setPlaceholderText("leave empty to use Not sorted")
        f.addRow("Area when the email names none (optional)", da)
        v.addLayout(f)
        t = QLabel("Mail from these addresses is looked at even when the subject has no order word, and its orders are filed in this company. "
                   "A company's areas are chosen inside it (right-click an area > Edit).")
        t.setWordWrap(True)
        v.addWidget(t)
        row = QHBoxLayout()
        row.addStretch(1)
        ok = QPushButton("Save")
        ok.setStyleSheet("font-weight:700;")
        ok.clicked.connect(d.accept)
        cn = QPushButton("Cancel")
        cn.clicked.connect(d.reject)
        row.addWidget(ok)
        row.addWidget(cn)
        v.addLayout(row)
        if d.exec() != QDialog.DialogCode.Accepted or not nm.text().strip():
            return None
        return (nm.text().strip(), "\n".join(x.strip() for x in re.split(r"[\n,;]+", em.toPlainText()) if x.strip()), kw.text().strip(),
                "\n".join(x.strip() for x in rl.toPlainText().split("\n") if x.strip()), da.text().strip())

    def new_company(self):
        r = self._company_dialog()
        if r is None:
            return
        if any(_gnorm(c["name"]) == _gnorm(r[0]) for c in self.companies) or r[0] == NO_COMPANY:
            QMessageBox.information(self, "Orders", "There is already a company called %s." % r[0])
            return
        self.companies.append({"name": r[0], "emails": r[1], "keys": r[2], "rules": r[3], "default_area": r[4]})
        self.refresh_log(tables=False)
        if QMessageBox.question(self, "Orders", "Add the logo of %s now?" % r[0]) == QMessageBox.StandardButton.Yes:
            self.set_company_logo(r[0])

    def set_company_logo(self, name):
        c = next((x for x in self.companies if x["name"] == name), None)
        if c is None:
            return
        fn, _ = QFileDialog.getOpenFileName(self, "Logo for %s" % name, "", "Pictures (*.png *.jpg *.jpeg *.webp *.bmp *.svg)")
        if not fn:
            return
        from PySide6.QtGui import QImage
        im = QImage(fn)
        if im.isNull():
            QMessageBox.warning(self, "Orders", "That picture could not be opened.")
            return
        im = im.scaled(600, 240, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        d_ = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "MCP_XA_Energy", "company_logos")
        os.makedirs(d_, exist_ok=True)
        out = os.path.join(d_, "%s_%d.png" % (re.sub(r"\W+", "_", name)[:40], int(datetime.datetime.now().timestamp())))
        if not im.save(out, "PNG"):
            QMessageBox.warning(self, "Orders", "The logo could not be saved.")
            return
        c["logo"], c["photo"] = out, ""
        c["accent"] = _accent_of(out)                 # the tile takes the colour of the logo; change it with Set tile colour
        self.refresh_log(tables=False)

    def adopt_no_company(self):
        """Turns the No company square into a real company: its areas and orders move into it."""
        r = self._company_dialog()
        if r is None:
            return
        if any(_gnorm(c["name"]) == _gnorm(r[0]) for c in self.companies) or r[0] == NO_COMPANY:
            QMessageBox.information(self, "Orders", "There is already a company called %s." % r[0])
            return
        self.companies.append({"name": r[0], "emails": r[1], "keys": r[2], "rules": r[3], "default_area": r[4]})
        for a in self.areas:
            if not a.get("company"):
                a["company"] = r[0]
        for e in self.log:
            if e.get("type") in ("Order", "Change") and not self._comp_of(e):
                e["company"] = r[0]
        self.refresh_log()

    def edit_company(self, name):
        c = next((x for x in self.companies if x["name"] == name), None)
        if c is None:
            return
        r = self._company_dialog(c["name"], c.get("emails", ""), c.get("keys", ""), c.get("rules", ""), c.get("default_area", ""))
        if r is None:
            return
        for a in self.areas:
            if a.get("company") == name:
                a["company"] = r[0]
        for e in self.log:
            if e.get("company") == name:
                e["company"] = r[0]
        c["name"], c["emails"], c["keys"], c["rules"], c["default_area"] = r
        self.refresh_log()

    def delete_company(self, name):
        ents = [e for e in self.log if e.get("type") == "Order" and self._comp_matches(e, name)]
        if QMessageBox.question(self, "Orders", "Delete %s and its %d order%s?\n\nIts areas are deleted too. A wrong click can be brought back with Undo in the blue bar that appears." % (name, len(ents), "" if len(ents) == 1 else "s")) != QMessageBox.StandardButton.Yes:
            return
        self._undo_snapshot("Deleted the company %s." % name)
        gs = {_gnorm(e.get("group")) for e in ents}
        gone = {id(e) for e in ents} | {id(c) for c in self.log if c.get("type") == "Change" and c.get("of_order") and _gnorm(c.get("group")) in gs}
        self.log[:] = [e for e in self.log if id(e) not in gone]
        self.areas[:] = [a for a in self.areas if (a.get("company") or NO_COMPANY) != name]
        self.companies[:] = [c for c in self.companies if c["name"] != name]
        self._close_company()

    def _area_names(self, company=None):
        """The area squares: all of them, or only those of one company (NO_COMPANY for the ones without a company)."""
        for e in self.log:
            if e.get("type") == "Order" and e.get("area") and not any(a["name"] == e["area"] for a in self.areas):
                self.areas.append({"name": e["area"], "keys": "", "codes": ", ".join(self._derived_codes(e["area"])), "company": e.get("company", "")})
        names = [a["name"] for a in self.areas if company is None or (a.get("company") or NO_COMPANY) == company]
        if any(e.get("type") == "Order" and not e.get("area") and (company is None or self._comp_matches(e, company)) for e in self.log):
            names.append(NOT_SORTED)
        return names

    def _rebuild_areas(self):
        host, gl, sc, tiles = self._atiles
        for b in tiles:
            gl.removeWidget(b)
            b.setParent(None)
            b.deleteLater()
        tiles.clear()
        lt = self._M().light()
        txt = "#1c1f23" if lt else "#eceef0"
        qss = ("QPushButton{border-radius:14px;border:1px solid %s;background:%s;}QPushButton:hover{border-color:#d8132b;}"
               % (("#c3c9d0", "#ffffff") if lt else ("#3a3f46", "#1f2125")))
        comp = self._lcomp.get("Order")
        names = self._area_names(comp)

        def stat(n_):
            ents = [e for e in self.log if e.get("type") == "Order" and self._area_of(e) == n_ and (comp is None or self._comp_matches(e, comp))]
            return ents, sum(1 for e in ents if self._is_urgent(e))
        urg = [n_ for n_ in names if stat(n_)[1]]
        order = urg + [n_ for n_ in names if n_ not in urg]
        heads = {}
        if urg:
            heads[urg[0]] = "Priority"
            rest = next((n_ for n_ in order if n_ not in urg), None)
            if rest:
                heads[rest] = "All areas"
        for name in order:
            if name in heads:
                hl = QLabel(heads[name])
                hl.setStyleSheet("font-size:14px;font-weight:700;padding:6px 0 0 2px;%s" % ("color:#d8132b;" if heads[name] == "Priority" else ""))
                hl._full = True
                hl.setParent(host)
                hl.show()
                tiles.append(hl)
            ents, nurg = stat(name)
            houses = len({e.get("group") for e in ents})
            new = sum(1 for e in ents if e.get("status") == "New")
            lines = ["<b style='font-size:19px'>%s</b>" % name.replace("<", "&lt;"),
                     ("%d house%s, %d order%s" % (houses, "" if houses == 1 else "s", len(ents), "" if len(ents) == 1 else "s")) if ents else "nothing yet"]
            hs = {e.get("group") for e in ents}
            hdone = {g_ for g_ in hs if all(e.get("status") == "Done" for e in ents if e.get("group") == g_)}
            alldone = bool(hs) and len(hdone) == len(hs)
            if nurg:
                lines.insert(1, "<b style='color:#ff4d5e'>URGENT</b>")
            if alldone:
                lines.append("<b style='color:#3fb868'>ALL COMPLETED</b>")
            elif hdone:
                lines.append("<b style='color:#3fb868'>%d completed</b>" % len(hdone))
            if new:
                lines.append("<b style='color:#ff4d5e'>%d new</b>" % new)
            ar = next((a for a in self.areas if a["name"] == name), None)
            photo = (ar or {}).get("photo", "")
            btn = AreaTile(photo, bool(nurg), lt)
            btn.setFixedSize(self._sc(350), self._sc(170))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            has_ph = btn._pm is not None
            if has_ph:
                btn.setStyleSheet("QPushButton{background:transparent;border:none;}")
            else:
                btn.setStyleSheet(qss + ("QPushButton{border:2px solid #d8132b;}" if nurg else "") + ("QPushButton{background:%s;}" % ("#ffe3e6" if lt else "#3a1b20") if nurg else "")
                                  + ("QPushButton{border:2px solid #2ea44f;background:%s;}" % ("#dff5e5" if lt else "#17361f") if alldone and not nurg else ""))
            lab = QLabel("<br>".join(lines), btn)
            lab.setStyleSheet("background:transparent;border:none;color:%s;" % ("#ffffff" if has_ph else txt))
            lab.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            lab.setGeometry(12, 8, self._sc(350) - 24, self._sc(170) - 16)
            lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lab.setWordWrap(True)
            if has_ph:
                from PySide6.QtWidgets import QGraphicsDropShadowEffect
                sh = QGraphicsDropShadowEffect(lab)
                sh.setBlurRadius(8)
                sh.setOffset(0, 1)
                sh.setColor(QColor(0, 0, 0, 220))
                lab.setGraphicsEffect(sh)
            btn.clicked.connect(lambda _c=False, n_=name: self._open_area(n_))
            btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            btn.customContextMenuRequested.connect(lambda _p, n_=name, b_=btn: self._area_menu(n_, b_))
            tiles.append(btn)
        if not tiles:
            tiles.append(self._empty_card(host, "No area yet",
                                          "Areas make themselves: when an email subject names one (for example Blue Hills Ext 120 | Stand 2037, or a short code like BH 2037) the program creates its square and files the order in it. "
                                          "You can also add one yourself.",
                                          [("+ New area", self.new_area, True)]))
        self._reflow_areas("area")

    def _open_area(self, name):
        self._larea["Order"] = name
        self._lgroup["Order"] = None
        self._area_title.setText(name)
        self.refresh_log()
        self._lstack["Order"].setCurrentIndex(self._lidx["Order"]["houses"])

    def _close_area(self):
        self._larea["Order"] = None
        self._lgroup["Order"] = None
        self._lstack["Order"].setCurrentIndex(self._lidx["Order"]["areas"] if self._lcomp.get("Order") is not None else self._lidx["Order"]["companies"])
        self.refresh_log()

    def _area_menu(self, name, btn):
        from PySide6.QtWidgets import QMenu
        m = QMenu(btn)
        a1 = m.addAction("Open")
        a2 = m.addAction("Edit name and email words...") if name != NOT_SORTED else None
        ap = m.addAction("Set photo...") if name != NOT_SORTED else None
        ar = next((a for a in self.areas if a["name"] == name), None)
        ax = m.addAction("Remove photo") if (ar and ar.get("photo")) else None
        apdf = m.addAction("Preview / print order progress (PDF for the client)...")
        a3 = m.addAction("Delete this area and its orders...")
        pick = m.exec(btn.mapToGlobal(btn.rect().bottomLeft()))
        if pick is apdf:
            self.area_progress_preview(name)
            return
        if ap is not None and pick is ap:
            self.set_area_photo(name)
            return
        if ax is not None and pick is ax:
            ar["photo"] = ""
            self.refresh_log()
            return
        if pick is a1:
            self._open_area(name)
        elif a2 is not None and pick is a2:
            self.edit_area(name)
        elif pick is a3:
            self.delete_area(name)

    @staticmethod
    def _day_key(v):
        """20261120 for '2026-11-20', '20261120', '20261120T0930' ... '' when there is no date."""
        d = re.sub(r"\D", "", str(v or ""))[:8]
        return d if len(d) == 8 else ""

    @staticmethod
    def _day_label(k):
        try:
            d = datetime.date(int(k[:4]), int(k[4:6]), int(k[6:8]))
        except Exception:
            return "No date"
        t = d.strftime("%A, %d %B %Y")
        return ("Today - " + t) if d == datetime.date.today() else t

    def _house_day(self, g, area=False):
        """The day the house's first order came in."""
        if area is False:
            area = self._larea.get("Order")
            hc = getattr(self, "_hd_cache", None)
            if hc is None and getattr(self, "_bg_cache", None) is not None:          # while the tiles are built: one pass over the list for every house
                hc = self._hd_cache = {}
                for e in self.log:
                    if self.log_kind(e) == "Order" and (area is None or self._area_of(e) == area):
                        k = self._day_key(e.get("date"))
                        if k and (e.get("group") not in hc or k < hc[e.get("group")]):
                            hc[e.get("group")] = k
            if hc is not None:
                return hc.get(g, "")
        ds = sorted(k for k in (self._day_key(e.get("date")) for e in self.log if self.log_kind(e) == "Order" and e.get("group") == g and (area is None or self._area_of(e) == area)) if k)
        return ds[0] if ds else ""

    def area_progress_html(self, name, day=None, only_done=False, only_houses=None):
        """The client's scope-of-work list for one area (or for the orders of one day in it): completed and still to be done, every house with its order lines, extras and changes.
        Front page in the same look as the other reports."""
        import html as _h
        e_ = lambda t: _h.escape(str(t or ""))
        orders = [e for e in self.log if self.log_kind(e) == "Order" and self._area_of(e) == name]
        houses = []
        for e in orders:
            if e.get("group") not in houses:
                houses.append(e.get("group"))
        if day is not None:
            houses = [g for g in houses if self._house_day(g, name) == day]
        if only_houses:
            houses = [g for g in houses if g in only_houses]
        def nat(g):
            m_ = re.findall(r"\d+", str(g))
            return [int(x) for x in m_] or [0]
        houses.sort(key=lambda g: (nat(g), str(g)))
        info = {}
        for g in houses:
            ents = [e for e in orders if e.get("group") == g]
            info[g] = (ents, self._changes_of(g, name), all(e.get("status") == "Done" for e in ents))
        done = [g for g in houses if info[g][2]]
        todo = [g for g in houses if not info[g][2]]
        comp = next((self._comp_of(e) for e in orders if self._comp_of(e)), "")
        dt_ = lambda v: re.sub(r"^(\d{4})-?(\d{2})-?(\d{2}).*$", r"\1-\2-\3", str(v or "").strip())[:10]
        RED, DARK = "#C8102E", "#DCDCDC"
        try:
            M = self._M()
            win = self.window()
            rd = {**M.RD_DEFAULTS, **getattr(win, "rd", {})}
        except Exception:
            rd = {"company": "MCP Architecture & Interiors", "project": "", "owner": "", "architect": "", "prepared_by": "", "reg_no": "", "contact": ""}
        title = "ORDER PROGRESS" if not only_done else "COMPLETED ORDERS"
        sub = "Scope of work" + ((" for orders received " + self._day_label(day).replace("Today - ", "")) if day else "")
        h = ['<p style="font-size:40pt;">&nbsp;</p><p align="center"><img src="logo" height="90"></p>',
             '<p align="center" style="font-size:11pt; color:#444444;">%s</p><p style="font-size:30pt;">&nbsp;</p>' % e_(rd.get("company")),
             '<table width="100%%" cellspacing="0" cellpadding="14" border="0"><tr><td bgcolor="%s" style="color:#222222;"><span style="font-size:24pt; font-weight:bold;">%s</span><br>'
             '<span style="font-size:9pt; color:#555555;">%s &nbsp;|&nbsp; %s</span></td></tr></table>'
             '<table width="100%%" cellspacing="0" cellpadding="0" border="0"><tr><td bgcolor="%s" height="4"></td></tr></table>' % (DARK, title, e_(sub), datetime.date.today().strftime("%d %B %Y"), RED),
             '<p style="font-size:12pt;">&nbsp;</p><p style="font-size:9pt; color:#666666;">PROJECT</p>'
             '<p style="font-size:16pt; font-weight:bold; color:#222222; margin-top:0px;">%s</p>' % e_(name)]
        if day:
            h.append('<p style="font-size:9pt; color:#666666;">ORDERS RECEIVED</p><p style="font-size:13pt; font-weight:bold; color:#222222; margin-top:0px;">%s</p>' % e_(self._day_label(day).replace("Today - ", "")))
        h.append('<p style="font-size:9pt; color:#666666;">HOUSES</p><p style="font-size:13pt; font-weight:bold; color:#222222; margin-top:0px;">%d in total: <span style="color:#1B7F3B;">%d completed</span>, %d still to be done</p>'
                 % (len(houses), len(done), len(todo)))
        h.append('<p style="font-size:12pt;">&nbsp;</p><table width="100%%" cellspacing="0" cellpadding="3" border="0"><tr>'
                 '<td width="50%%" style="font-size:8.5pt; color:#666666;">PREPARED FOR<br><span style="font-size:12pt; font-weight:bold; color:#222222;">%s</span></td>'
                 '<td width="50%%" style="font-size:8.5pt; color:#666666;">ARCHITECTURE FIRM<br><span style="font-size:12pt; font-weight:bold; color:#222222;">%s</span></td></tr></table>'
                 % (e_(comp or rd.get("owner") or "-"), e_(rd.get("architect") or rd.get("company") or "-")))
        h.append('<p style="font-size:24pt;">&nbsp;</p><p style="font-size:9pt; color:#666666;">THIS REPORT WAS COMPILED BY</p>'
                 '<p style="font-size:12pt; font-weight:bold; color:#222222; margin-top:0px;">%s</p>' % e_(rd.get("prepared_by") or rd.get("company")))
        if rd.get("contact"):
            h.append('<p style="font-size:8pt; color:#777777;">%s</p>' % e_(rd.get("contact")))

        def block(g, tick):
            ents, chs, _d = info[g]
            r = ['<tr><td colspan="3" bgcolor="%s" style="font-size:10pt;"><b>%s %s</b></td></tr>' % (DARK, "&#10003;" if tick else "&#9675;", e_(g))]
            for e in ents:
                t = e_(e.get("text")).replace("\n", "<br>")
                ex = ("<br><i>Extras: %s</i>" % e_(e.get("extras"))) if e.get("extras") else ""
                pr = (" <b style='color:#b00;'>%s</b>" % e_(e.get("priority"))) if e.get("priority") else ""
                if e.get("by_name") or e.get("by_email"):
                    ex += '<br><span style="font-size:8pt;color:#666;"><i>Ordered by %s%s on %s</i></span>' % (e_(e.get("by_name")), (" &lt;%s&gt;" % e_(e.get("by_email"))) if e.get("by_email") else "", e_(dt_(e.get("req_date") or e.get("date"))))
                r.append('<tr><td width="14%%">%s</td><td width="16%%">Order %s%s</td><td>%s%s</td></tr>' % (e_(dt_(e.get("date"))), e_(e.get("order") or "-"), pr, t, ex))
            for c in sorted(chs, key=lambda c: str(c.get("date"))):
                t = e_(c.get("text")).replace("\n", "<br>")
                who = " ".join(x for x in (str(c.get("by_name") or "").strip(), ("&lt;%s&gt;" % e_(c.get("by_email"))) if c.get("by_email") else "") if x)
                if who or c.get("req_date"):
                    t += '<br><span style="font-size:8pt;color:#666;"><i>Requested by %s on %s</i></span>' % (who.replace("&amp;", "&") if False else (e_(c.get("by_name")) + (" &lt;%s&gt;" % e_(c.get("by_email")) if c.get("by_email") else "")).strip() or "-", e_(dt_(c.get("req_date") or c.get("date"))))
                r.append('<tr><td>%s</td><td>Change %s%s</td><td>%s</td></tr>' % (e_(dt_(c.get("date"))), e_(c.get("rev") or ""), (" <b>(%s)</b>" % kind_label(c.get("kinds", ""))) if kind_label(c.get("kinds", "")) else "", t))
            return "".join(r)
        sections = (("Completed", done, True),) if only_done else (("Completed", done, True), ("Still to be done", todo, False))
        for i_, (t_, lst, tick) in enumerate(sections):
            h.append('<h3 style="margin-top:14px; color:%s;%s">%s (%d)</h3>' % ("#1B7F3B" if tick else RED, " page-break-before:always;" if i_ == 0 else "", t_, len(lst)))
            if not lst:
                h.append("<p>None.</p>")
                continue
            h.append('<table width="100%%" cellspacing="0" cellpadding="3" border="0.6" style="border-color:#bbbbbb; font-size:8.5pt;">%s</table>' % "".join(block(g, tick) for g in lst))
        h.append('<p style="font-size:7.5pt;color:#666;margin-top:16px;">%s. Status as at %s.</p>' % (e_(rd.get("company")), datetime.date.today().strftime("%d %B %Y")))
        return "".join(h)

    def _progress_write(self, path, name, day=None, only_done=False, only_houses=None):
        from PySide6.QtCore import QMarginsF, QUrl
        from PySide6.QtGui import QFont, QPageLayout, QPageSize, QPdfWriter, QTextDocument
        w = QPdfWriter(path)
        w.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Portrait, QMarginsF(14, 14, 14, 14), QPageLayout.Unit.Millimeter))
        w.setTitle("Order progress - " + name)
        d = QTextDocument()
        try:
            d.addResource(QTextDocument.ImageResource, QUrl("logo"), self.window()._dark_logo())
        except Exception:
            pass
        d.setDefaultFont(QFont("Arial", 9))
        d.setHtml('<html><body style="font-family:Arial;color:#111;">' + self.area_progress_html(name, day, only_done, only_houses) + "</body></html>")
        d.print_(w)

    def area_progress_preview(self, name, day=None, only_done=False, only_houses=None):
        """Preview the report in the program (zoom, Save PDF...), like the other reports."""
        if not any(self.log_kind(e) == "Order" and self._area_of(e) == name and (day is None or self._house_day(e.get("group"), name) == day) for e in self.log):
            QMessageBox.information(self, "Orders", "There are no orders to report on here.")
            return
        class _W:
            KEY = "areas"
            report_title = "Order progress - %s%s" % (name, (" - " + day) if day else "")
            def write(_s, path):
                self._progress_write(path, name, day, only_done, only_houses)
        wr = _W()
        self.window().preview_pdf_report(wr.write, lambda: None)

    def area_progress_pdf(self, name, day=None, only_done=False, only_houses=None):
        if not any(self.log_kind(e) == "Order" and self._area_of(e) == name and (day is None or self._house_day(e.get("group"), name) == day) for e in self.log):
            QMessageBox.information(self, "Orders", "There are no orders to report on here.")
            return
        dflt = re.sub(r'[\\/:*?"<>|]+', "-", "%s - %s%s.pdf" % ("Completed orders" if only_done else "Order progress", name, (" - " + day) if day else ""))
        fn, _ = QFileDialog.getSaveFileName(self, "Save report", dflt, "PDF (*.pdf)")
        if not fn:
            return
        self._progress_write(fn, name, day, only_done, only_houses)
        QDesktopServices.openUrl(QUrl.fromLocalFile(fn))

    def area_progress_email(self, name, day=None, only_done=False, only_houses=None):
        """Emails the client report as a PDF attachment through the mail account already set up for the drawing register."""
        from collections import Counter as _C
        from PySide6.QtWidgets import QPlainTextEdit as _PT
        M = self._M()
        S = M.SETTINGS
        ents = [e for e in self.log if self.log_kind(e) == "Order" and self._area_of(e) == name and (not only_houses or e.get("group") in only_houses)
                and (day is None or self._house_day(e.get("group"), name) == day)]
        if not ents:
            QMessageBox.information(self, "Orders", "There are no orders to report on here.")
            return
        if not mail_ready(S):
            QMessageBox.information(self, "Orders", "Set up your email account first (Drawing register > Email account), then try again. You can save the PDF meanwhile.")
            return
        senders = _C(str(e.get("by_email", "")).lower() for e in ents if e.get("by_email"))
        comp = next((self._comp_of(e) for e in ents if self._comp_of(e)), "")
        c = next((x for x in self.companies if x["name"] == comp), None)
        guess = senders.most_common(1)[0][0] if senders else ((self._company_emails(c) or [""])[0] if c else "")
        guess = "" if guess.startswith("@") else guess
        nm = next((e.get("by_name") for e in ents if e.get("by_name")), "")
        houses = []
        for e in ents:
            if e.get("group") not in houses:
                houses.append(e.get("group"))
        ndone = sum(1 for g in houses if all(x.get("status") == "Done" for x in ents if x.get("group") == g))
        d = QDialog(self)
        d.setWindowTitle("Email the order report")
        d.setMinimumWidth(560)
        v = QVBoxLayout(d)
        f = QFormLayout()
        to = QLineEdit(guess)
        sub = QLineEdit("Order progress - %s%s" % (name, (" - " + self._day_label(day).replace("Today - ", "")) if day else ""))
        f.addRow("To", to)
        f.addRow("Subject", sub)
        v.addLayout(f)
        body = _PT("Dear %s,\n\nPlease find attached the progress on your orders for %s: %d of %d houses completed, %d still to be done.\n\nKind regards,\n%s"
                   % ((nm.split()[0] if nm else "client"), name, ndone, len(houses), len(houses) - ndone, M.RD_DEFAULTS.get("company", "")))
        body.setMinimumHeight(150)
        v.addWidget(body)
        v.addWidget(QLabel("The report is attached as a PDF."))
        row = QHBoxLayout()
        cl = QPushButton("Cancel")
        sn = QPushButton("Send")
        sn.setStyleSheet("font-weight:700;")
        row.addStretch(1)
        row.addWidget(cl)
        row.addWidget(sn)
        v.addLayout(row)
        cl.clicked.connect(d.reject)
        sn.clicked.connect(d.accept)
        if d.exec() != QDialog.DialogCode.Accepted:
            return
        if "@" not in to.text():
            QMessageBox.information(self, "Orders", "Type the client's email address first.")
            return
        import tempfile
        pdf = os.path.join(tempfile.gettempdir(), re.sub(r'[\\/:*?"<>|]+', "-", "Order progress - %s.pdf" % name))
        try:
            self._progress_write(pdf, name, day, only_done, only_houses)
            m = EmailMessage()
            m["From"] = S.get("mail_address", "") or S.get("smtp_user", "")
            m["To"], m["Subject"] = to.text().strip(), sub.text().strip()
            m.set_content(body.toPlainText())
            with open(pdf, "rb") as fh:
                m.add_attachment(fh.read(), maintype="application", subtype="pdf", filename=os.path.basename(pdf))
            deliver(S, m, bcc_me=True)
            QMessageBox.information(self, "Orders", "Sent to %s." % to.text().strip())
        except Exception as ex:
            QMessageBox.warning(self, "Orders", "Could not send: %s\n\nYou can save the PDF and send it yourself." % ex)

    def _day_menu(self, name, day, btn):
        from PySide6.QtWidgets import QMenu
        m = QMenu(btn)
        ap = m.addAction("Preview report (PDF)...")
        ac = m.addAction("Save the whole list as PDF...")
        ad = m.addAction("Save completed list only as PDF...")
        ae = m.addAction("Email it to the client...")
        m.addSeparator()
        am = m.addAction("Mark all of these houses as completed")
        pick = m.exec(btn.mapToGlobal(btn.rect().bottomLeft()))
        if pick is ap:
            self.area_progress_preview(name, day)
        elif pick is ac:
            self.area_progress_pdf(name, day)
        elif pick is ad:
            self.area_progress_pdf(name, day, True)
        elif pick is ae:
            self.area_progress_email(name, day)
        elif pick is am:
            for g in {e.get("group") for e in self.log if self.log_kind(e) == "Order" and self._area_of(e) == name}:
                if self._house_day(g, name) == day:
                    for e in self.log:
                        if e.get("group") == g and self._area_of(e) == name and (self.log_kind(e) == "Order" or (e.get("type") == "Change" and e.get("of_order"))):
                            e["status"] = "Done"
            self.refresh_log()

    def set_area_photo(self, name):
        self._set_photo(next((x for x in self.areas if x["name"] == name), None), name)

    def _set_photo(self, a, name):
        if a is None:
            return
        fn, _ = QFileDialog.getOpenFileName(self, "Photo for %s" % name, "", "Pictures (*.jpg *.jpeg *.png *.webp *.bmp)")
        if not fn:
            return
        from PySide6.QtGui import QImage
        im = QImage(fn)
        if im.isNull():
            QMessageBox.warning(self, "Orders", "That picture could not be opened.")
            return
        im = im.scaled(900, 440, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
        d_ = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "MCP_XA_Energy", "area_photos")
        os.makedirs(d_, exist_ok=True)
        out = os.path.join(d_, "%s_%d.jpg" % (re.sub(r"\W+", "_", name)[:40], int(datetime.datetime.now().timestamp())))
        if not im.save(out, "JPG", 88):
            QMessageBox.warning(self, "Orders", "The picture could not be saved.")
            return
        a["photo"] = out
        self.refresh_log(tables=False)

    def _area_dialog(self, name="", keys="", codes="", company=""):
        d = QDialog(self)
        d.setWindowTitle("Area")
        d.setMinimumWidth(460)
        v = QVBoxLayout(d)
        f = QFormLayout()
        nm = QLineEdit(name)
        nm.setPlaceholderText("for example Blue Hills Ext 120")
        kw = QLineEdit(keys)
        kw.setPlaceholderText("Blue Hills, Cosmo")
        cd = QLineEdit(codes)
        cd.setPlaceholderText("BH, BHE")
        f.addRow("Area name", nm)
        f.addRow("Words in the client's emails", kw)
        f.addRow("Short codes at the start of the subject", cd)
        cm = QComboBox()
        cm.addItem("(no company)", "")
        for c_ in self.companies:
            cm.addItem(c_["name"], c_["name"])
        cm.setCurrentIndex(max(0, cm.findData(company)))
        f.addRow("Company", cm)
        v.addLayout(f)
        t = QLabel("An email whose subject or first lines have the area name (or one of these words) is put in this area. "
                   "An order table with a Township column is put in the area of that name.")
        t.setWordWrap(True)
        v.addWidget(t)
        row = QHBoxLayout()
        row.addStretch(1)
        ok = QPushButton("Save")
        ok.setStyleSheet("font-weight:700;")
        ok.clicked.connect(d.accept)
        cn = QPushButton("Cancel")
        cn.clicked.connect(d.reject)
        row.addWidget(ok)
        row.addWidget(cn)
        v.addLayout(row)
        if d.exec() != QDialog.DialogCode.Accepted or not nm.text().strip():
            return None
        return nm.text().strip(), kw.text().strip(), cd.text().strip(), cm.currentData() or ""

    def new_area(self):
        cur = self._lcomp.get("Order")
        r = self._area_dialog(company=cur if cur and cur != NO_COMPANY else "")
        if r is None:
            return
        if self._match_area(r[0]) and _gnorm(self._match_area(r[0])) == _gnorm(r[0]):
            QMessageBox.information(self, "Orders", "There is already an area called %s." % r[0])
            return
        self.areas.append({"name": r[0], "keys": r[1], "codes": r[2], "company": r[3]})
        self.refresh_log(tables=False)
        if QMessageBox.question(self, "Orders", "Choose a photo for the %s square now?" % r[0]) == QMessageBox.StandardButton.Yes:
            self.set_area_photo(r[0])

    def edit_area(self, name):
        a = next((x for x in self.areas if x["name"] == name), None)
        if a is None:
            return
        r = self._area_dialog(a["name"], a.get("keys", ""), a.get("codes", ""), a.get("company", ""))
        if r is None:
            return
        for e in self.log:
            if e.get("area") == name:
                e["area"] = r[0]
        a["name"], a["keys"], a["codes"], a["company"] = r
        self.refresh_log()

    def delete_area(self, name):
        ents = [e for e in self.log if e.get("type") == "Order" and self._area_of(e) == name]
        if QMessageBox.question(self, "Orders", "Delete the area %s and its %d order%s?\n\nA wrong click can be brought back with Undo in the blue bar that appears." % (name, len(ents), "" if len(ents) == 1 else "s")) != QMessageBox.StandardButton.Yes:
            return
        self._undo_snapshot("Deleted the area %s." % name)
        gone = {id(e) for e in ents}
        self.log[:] = [e for e in self.log if id(e) not in gone]
        self.areas[:] = [a for a in self.areas if a["name"] != name]
        self._close_area()

    def move_house(self, group):
        from PySide6.QtWidgets import QInputDialog
        cur = self._larea.get("Order")
        opts = [n for n in self._area_names() if n != cur] + ([NOT_SORTED] if cur != NOT_SORTED and NOT_SORTED not in self._area_names() else [])
        if not opts:
            return
        pick, ok = QInputDialog.getItem(self, "Move %s" % group, "Move %s and its orders to:" % group, opts, 0, False)
        if not ok:
            return
        for e in self.log:
            if e.get("type") == "Order" and e.get("group") == group and self._area_of(e) == cur:
                e["area"] = "" if pick == NOT_SORTED else pick
        for c in self._changes_of(group, cur):
            c["area"] = "" if pick == NOT_SORTED else pick
        if pick != NOT_SORTED:
            for e in self.log:
                if e.get("group") == group and e.get("req_subject"):
                    self._learn_code(e["req_subject"], pick)
                    break
        self.refresh_log()

    def new_order(self):
        """Asks for the house (and the area when none is open) and starts an order line for it."""
        from PySide6.QtWidgets import QInputDialog
        area = self._larea.get("Order")
        if area is None:
            names = self._area_names(self._lcomp.get("Order")) or [NOT_SORTED]
            area, ok = QInputDialog.getItem(self, "New order", "Area:", names, 0, False)
            if not ok:
                return
        house, ok = QInputDialog.getText(self, "New order", "House or stand (for example Stand 2037):")
        if not ok or not house.strip():
            return
        e = {k: "" for k in LOGK}
        ad = next((x for x in self.areas if x["name"] == area), None)
        cur_c = self._lcomp.get("Order")
        comp = (ad or {}).get("company") or (cur_c if cur_c and cur_c != NO_COMPANY else "")
        e.update({"group": house.strip(), "area": "" if area == NOT_SORTED else area, "company": comp, "type": "Order", "date": datetime.date.today().isoformat(), "status": "Draft",
                  "text": "New order", "req_path": "", "sent_path": "", "drawings": "", "by_name": self.info.get("to", ""), "by_email": self.info.get("email", "")})
        self.log.append(e)
        self._lcomp["Order"] = comp or NO_COMPANY
        self._comp_title.setText(comp or NO_COMPANY)
        self._larea["Order"] = area
        self._area_title.setText(area)
        self._lgroup["Order"] = None
        self.refresh_log()
        self._lstack["Order"].setCurrentIndex(self._lidx["Order"]["houses"])
        self._open_group("Order", house.strip())

    # ----- the house and block squares -----
    TILE_QSS = ("QPushButton{text-align:left;padding:10px 12px;border-radius:10px;border:1px solid palette(mid);background:palette(base);}"
                "QPushButton:hover{border-color:#d8132b;}")

    def _tile_page(self, kind):
        pg = QWidget()
        v = QVBoxLayout(pg)
        v.setContentsMargins(0, 6, 0, 0)
        n = QLabel("Click a house or stand to open its orders." if kind == "Order" else "Click a house or block to open the changes the client asked for. Add a change inside it, or let the program make them from the revision rows of the drawings.")
        n.setWordWrap(True)
        v.addWidget(n)
        bar = QHBoxLayout()
        if kind == "Order":
            ab = QPushButton("\u2039  All areas")
            ab.setStyleSheet("font-weight:700;")
            ab.clicked.connect(self._close_area)
            bar.addWidget(ab)
            self._area_title = QLabel("")
            self._area_title.setStyleSheet("font-size:16px;font-weight:700;")
            bar.addWidget(self._area_title)
            nb = QPushButton("+ Add house / new order")
            nb.setStyleSheet("font-weight:700;")
            nb.clicked.connect(self.new_order)
            bar.addWidget(nb)
            bar.addWidget(self._search_button())
            sc_b = QPushButton("\u2713  Select the completed")
            sc_b.setStyleSheet("font-weight:700;")
            sc_b.setToolTip("Picks every completed house of this area. You can also drag a box around houses with the mouse to pick them.")
            sc_b.clicked.connect(self._select_completed)
            bar.addWidget(sc_b)
            self._selbar = QPushButton("")
            self._selbar.setStyleSheet("font-weight:700;color:#4aa3ff;")
            self._selbar.clicked.connect(self._sel_menu)
            self._selbar.hide()
            bar.addWidget(self._selbar)
            bar.addWidget(self._more_button("Delete this area's orders...", lambda: self.delete_all_log("Order", None)))
        else:
            b = QPushButton("Get changes from the drawings")
            b.setStyleSheet("font-weight:700;")
            b.clicked.connect(self.changes_from_drawings)
            bar.addWidget(b)
            da = QPushButton("Delete all...")
            da.clicked.connect(lambda: self.delete_all_log(kind))
            bar.addWidget(da)
        bar.addStretch(1)
        v.addLayout(bar)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setStyleSheet("QScrollArea{background:transparent;} QScrollArea > QWidget > QWidget{background:transparent;}")
        host = QWidget()
        from PySide6.QtWidgets import QGridLayout
        gl = QGridLayout(host)
        gl.setContentsMargins(2, 4, 2, 4)
        gl.setSpacing(12)
        gl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        sc.setWidget(host)
        v.addWidget(sc, 1)
        if kind == "Order":
            self._legend(v)
        self._ltiles[kind] = (host, gl, sc, [])
        if kind == "Order":
            host.installEventFilter(self._band_filter(host))
        sc.viewport().installEventFilter(self._tile_filter(kind))
        return pg

    def _tile_filter(self, kind):
        from PySide6.QtCore import QObject, QEvent

        class F(QObject):
            def eventFilter(_s, obj, ev):
                if ev.type() == QEvent.Type.Resize:
                    QTimer.singleShot(0, lambda: self._reflow(kind))
                return False
        f = F(self)
        self._tile_filters = getattr(self, "_tile_filters", []) + [f]
        return f

    def _reflow(self, kind):
        host, gl, sc, tiles = self._ltiles[kind]
        while gl.count():
            gl.takeAt(0)
        cols = max(1, (sc.viewport().width() - 4) // (self._sc(220) + 12))
        row = col = 0
        for w in tiles:
            if getattr(w, "_full", False):
                if col:
                    row, col = row + 1, 0
                gl.addWidget(w, row, 0, 1, cols)
                row, col = row + 1, 0
            else:
                gl.addWidget(w, row, col)
                col += 1
                if col >= cols:
                    row, col = row + 1, 0

    @staticmethod
    def _is_urgent(e):
        return e.get("priority") == "Urgent" and not e.get("sent_date") and e.get("status") != "Done"

    def _in_scope(self, e, kind):
        """The line belongs to this kind and, for orders, to the area that is open."""
        if self.log_kind(e) != kind:
            return False
        if kind == "Change" and e.get("of_order"):
            return False                      # a change that lives inside an order is shown in its house, not here
        if kind == "Order":
            if self._lcomp.get("Order") is not None and not self._comp_matches(e, self._lcomp["Order"]):
                return False
            if self._larea.get("Order") is not None:
                return self._area_of(e) == self._larea["Order"]
        return True

    def _by_group(self, kind):
        """{house: [its lines in scope]} in one pass (the tiles used to scan the whole list once per house)."""
        c = getattr(self, "_bg_cache", None)
        if c is not None and kind in c:
            return c[kind]
        out = {}
        for e in self.log:
            if self._in_scope(e, kind):
                out.setdefault(e.get("group"), []).append(e)
        if c is not None:
            c[kind] = out
        return out

    def _done_houses(self, kind):
        """Houses whose lines are all marked Done."""
        return {g for g, ents in self._by_group(kind).items() if ents and all(e.get("status") == "Done" for e in ents)}

    def _toggle_done(self, kind):
        g = self._lgroup.get(kind)
        if g:
            was = g in self._done_houses(kind)
            self.set_house_done(kind, g, not was)
            if not was:
                self._close_group(kind)            # a completed house drops down to the Completed squares

    def set_house_done(self, kind, name, done=True):
        """Marks every line of the house (and, for orders, the changes inside it) Done, or opens them again."""
        for e in self.log:
            if e.get("group") != name:
                continue
            if self._in_scope(e, kind) or (kind == "Order" and e.get("type") == "Change" and e.get("of_order") and self._area_of(e) == self._larea.get("Order")):
                if done:
                    e["status"] = "Done"
                elif e.get("status") == "Done":
                    e["status"] = "Final" if e.get("sent_date") else "New"
        self.refresh_log()

    def _tile_names(self, kind):
        if kind == "Order":
            names = []
        else:
            names = [g["name"] for g in self.groups]
        have = set(names)
        by = self._by_group(kind)
        for g in by:
            if g and g not in have:
                names.append(g)
                have.add(g)
        urg = {g for g, ents in by.items() if any(self._is_urgent(e) for e in ents)}
        done = self._done_houses(kind)
        return ([n for n in names if n in urg and n not in done] + [n for n in names if n not in urg and n not in done]
                + [n for n in names if n in done])          # urgent houses first, completed ones last

    def _rebuild_tiles(self, kind):
        self._bg_cache = {}
        self._hd_cache = None
        try:
            self._rebuild_tiles2(kind)
        finally:
            self._bg_cache = None
            self._hd_cache = None

    def _rebuild_tiles2(self, kind):
        host, gl, sc, tiles = self._ltiles[kind]
        for b in tiles:
            gl.removeWidget(b)
            b.setParent(None)
            b.deleteLater()
        tiles.clear()
        lt = self._M().light()
        txt = "#1c1f23" if lt else "#eceef0"
        qss = ("QPushButton{border-radius:10px;border:1px solid %s;background:%s;}QPushButton:hover{border-color:#d8132b;}"
               % (("#c3c9d0", "#ffffff") if lt else ("#3a3f46", "#1f2125")))
        names_ = self._tile_names(kind)
        done_set = self._done_houses(kind)
        by_ = self._by_group(kind)
        urgent_names = [n_ for n_ in names_ if n_ not in done_set and any(self._is_urgent(e) for e in by_.get(n_, ()))]
        heads = {}
        if urgent_names:
            heads[urgent_names[0]] = "Priority"
        rest_ = [n_ for n_ in names_ if n_ not in urgent_names and n_ not in done_set]
        dayhead = {}
        if kind == "Order" and self._larea.get("Order") is not None:
            # undone houses sit under a big date header: the day their order came in (newest day first); one header menu reports on the whole day
            byday = {}
            for n_ in rest_:
                byday.setdefault(self._house_day(n_), []).append(n_)
            rest_ = []
            for k_ in sorted(byday, reverse=True):
                for n_ in byday[k_]:
                    rest_.append(n_)
                dayhead[byday[k_][0]] = k_
            names_ = [n_ for n_ in names_ if n_ in urgent_names] + rest_ + [n_ for n_ in names_ if n_ in done_set]
        elif urgent_names and rest_:
            heads[rest_[0]] = "All houses and blocks"
        done_l = [n_ for n_ in names_ if n_ in done_set]
        if done_l:
            heads[done_l[0]] = "Completed"
        chmap = None
        daycount = {}
        for n2 in rest_:
            _d = self._house_day(n2)
            daycount[_d] = daycount.get(_d, 0) + 1
        for name in names_:
            if name in dayhead:
                k_ = dayhead[name]
                nday = daycount.get(k_, 0)
                hb = QPushButton("%s   (%d %s)   \u25be" % (self._day_label(k_), nday, "house" if nday == 1 else "houses"))
                hb.setFlat(True)
                hb.setCursor(Qt.CursorShape.PointingHandCursor)
                hb.setStyleSheet("QPushButton{font-size:18px;font-weight:800;text-align:left;padding:10px 6px 4px 2px;border:none;border-bottom:2px solid #d8132b;color:%s;}QPushButton:hover{color:#d8132b;}" % txt)
                hb.setToolTip("Click or right-click: preview the report for this day, save it as a PDF for the client, or mark the whole day completed")
                hb._full = True
                an_ = self._larea["Order"]
                hb.clicked.connect(lambda _c=False, a_=an_, d_=k_, b_=hb: self._day_menu(a_, d_, b_))
                hb.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                hb.customContextMenuRequested.connect(lambda _p, a_=an_, d_=k_, b_=hb: self._day_menu(a_, d_, b_))
                hb.setParent(host)
                hb.show()
                tiles.append(hb)
            if name in heads:
                hl = QLabel(heads[name])
                hl.setStyleSheet("font-size:14px;font-weight:700;padding:6px 0 0 2px;%s" % ("color:#d8132b;" if heads[name] == "Priority" else ("color:#3fb868;" if heads[name] == "Completed" else "")))
                hl._full = True
                hl.setParent(host)
                hl.show()
                tiles.append(hl)
            ents = by_.get(name, [])
            new = sum(1 for e in ents if e.get("status") == "New")
            open_ = sum(1 for e in ents if not e.get("sent_date"))
            last = max([str(e.get("date", "")) for e in ents] or [""])
            lines = ["<b style='font-size:%dpx'>%s</b>" % (self._sc(14), name.replace("<", "&lt;")),
                     ("%d %s" % (len(ents), ("order" if kind == "Order" else "change") + ("" if len(ents) == 1 else "s"))) if ents else "nothing yet"]
            if kind == "Order":
                if chmap is None:
                    chmap = {}
                    ar_ = self._larea.get("Order")
                    for c_ in self.log:
                        if c_.get("type") == "Change" and c_.get("of_order") and c_.get("group") and (ar_ is None or self._area_of(c_) == ar_):
                            chmap.setdefault(_gnorm(c_.get("group")), []).append(c_)
                chs = chmap.get(_gnorm(name), []) if name else []
                if chs:
                    lines[1] += ", %d change%s" % (len(chs), "" if len(chs) == 1 else "s")
                    new += sum(1 for c in chs if c.get("status") == "New")
            isdone = name in done_set
            rep_n = sum(int(e.get("repeat", 0) or 0) for e in ents) if kind == "Order" else 0
            fwd_ = kind == "Order" and any(e.get("fwd") for e in ents)
            insel = kind == "Order" and (self._larea.get("Order"), name) in getattr(self, "_sel_houses", set())
            urg = sum(1 for e in ents if self._is_urgent(e))
            asked = sum(1 for e in ents if e.get("priority") == "Asked again" and not e.get("sent_date"))
            if isdone:
                lines = [lines[0], "<b style='color:#3fb868'>COMPLETED</b>", lines[1]]
                new = 0
            elif urg:
                lines.insert(1, "<b style='color:#ff4d5e'>URGENT</b>")
            elif asked:
                lines.insert(1, "<b style='color:#d8932f'>client asked again</b>")
            if isdone:
                pass
            elif new:
                lines.append("<b style='color:#ff4d5e'>%d new</b>" % new)
            elif open_:
                lines.append("%d not sent yet" % open_)
            elif last:
                lines.append("last: %s" % last)
            btn = QPushButton()
            btn._house = name
            btn.setFixedSize(self._sc(220), self._sc(100))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(qss + ("QPushButton{border:2px solid #d8132b;}" if urg else "") + ("QPushButton{background:%s;}" % ("#ffe3e6" if lt else "#3a1b20") if urg else "")
                              + ("QPushButton{border:2px solid #2ea44f;background:%s;}" % ("#dff5e5" if lt else "#17361f") if isdone else ""))
            if rep_n and not isdone:
                lines.append("<b style='color:#d8932f'>\u26a0 sent again (%d\u00d7)</b>" % (rep_n + 1))
            if fwd_ and not isdone:
                lines.append("<b style='color:#d8932f'>\u21aa forwarded</b>")
            if kind == "Order":
                ip_ = getattr(self.host, "invoicing_page", None)
                if ip_ is not None and ip_.allowed():
                    st_, no_ = ip_.state_of(self._larea.get("Order"), name)
                    if st_:
                        lines.append("<b style='color:%s'>%s</b>" % (("#2ea44f" if st_ == "paid" else "#d8932f" if st_ == "to invoice" else "#4aa3ff"),
                                                                      {"to invoice": "R  waiting to be invoiced", "invoiced": "R  invoiced %s" % no_, "paid": "R  paid %s" % no_}[st_]))
            if insel:
                lines.append("<b style='color:#4aa3ff'>\u2713 picked</b>")
                btn.setStyleSheet(btn.styleSheet() + "QPushButton{border:2px dashed #4aa3ff;}")
            lab = QLabel("<br>".join(lines), btn)
            lab.setStyleSheet("background:transparent;border:none;color:%s;" % txt)
            lab.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            lab.setGeometry(12, 8, self._sc(220) - 24, self._sc(100) - 16)
            lab.setWordWrap(True)
            btn.clicked.connect(lambda _c=False, k=kind, n_=name: self._open_group(k, n_))
            btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            btn.customContextMenuRequested.connect(lambda _p, k=kind, n_=name, b_=btn: self._tile_menu(k, n_, b_))
            tiles.append(btn)
        self._reflow(kind)

    # ----- reply to the client from the orders (one house, or several picked houses) -----
    @staticmethod
    def _stand_no(group):
        m = re.search(r"(\d+)\s*$", str(group or "").strip()) or re.search(r"(\d+)", str(group or ""))
        return m.group(1) if m else ""

    def _drawings_for(self, group):
        """Register drawings that belong to this house: the stand or PTN number stands on its own in the drawing number, title or file name."""
        n = self._stand_no(group)
        if not n:
            return []
        rx = re.compile(r"(?<![0-9])0*%s(?![0-9])" % re.escape(n))
        out = []
        for g in getattr(self, "groups", []):
            for r in g.get("rows", []):
                p = r.get("path")
                if p and os.path.exists(p) and any(rx.search(str(r.get(k, "") or "")) for k in ("no", "title", "file")) and p not in [x[1] for x in out]:
                    out.append((r, p))
        return out

    def _row_of_path(self, path):
        for g in getattr(self, "groups", []):
            for r in g.get("rows", []):
                if r.get("path") == path:
                    return r
        return None

    def _file_label(self, path):
        """How a drawing is listed in the email, like the register: number, title, revision."""
        r = self._row_of_path(path)
        if r is None:
            return re.sub(r"^\d+_\d+_", "", os.path.splitext(os.path.basename(path))[0])
        return ("%s  %s%s" % (r.get("no") or "-", (r.get("title") or os.path.basename(path)).upper(), ("  (REVISION %s)" % r["rev"]) if r.get("rev") else "")).strip()

    def _rows_for_paths(self, paths):
        ps = set(paths)
        return [r for g in getattr(self, "groups", []) for r in g.get("rows", []) if r.get("path") in ps]

    def _manual_swap(self, rows):
        """(groups, history) built from a hand-typed sheet index, in the shape the register's own email and PDF code reads."""
        groups, gm, earlier = [], {}, {}
        for r in rows:
            nm = (r.get("group") or "Drawings").strip() or "Drawings"
            row = {"no": r.get("no", ""), "title": r.get("title", ""), "rev": r.get("rev", ""), "size": r.get("size", ""), "scale": "", "about": "", "status": "For information",
                   "on": r.get("status") == "today", "path": ""}
            if nm not in gm:
                gm[nm] = {"name": nm, "rows": []}
                groups.append(gm[nm])
            gm[nm]["rows"].append(row)
            if r.get("status") == "earlier":
                earlier[self.key(row)] = {"rev": row["rev"], "rdate": "", "title": row["title"], "no": row["no"], "comment": ""}
        hist = [{"issue": "0", "date": datetime.date.today().isoformat(), "rows": earlier}] if earlier else []
        return groups, hist

    def _register_sections(self, paths, kind=None, show_index=None, manual=None, rev=None):
        """The drawing-register part of the register's own email for just these drawings: what changed since the last revision, and the sheet index
        (issued today / issued earlier / still to come, with revisions), exactly as the register writes it. '' when none of them is in the register."""
        if manual:
            return self._swapped(lambda: self._register_sections(["<manual>"], kind, show_index, None, rev), manual)
        if not self._rows_for_paths(paths):
            return ""
        rows = [r for g in getattr(self, "groups", []) for r in g.get("rows", [])]
        was = [r.get("on", True) for r in rows]
        old_txt, old_man = self.mail.toPlainText(), getattr(self, "_mail_manual", False)
        ps = set(paths)
        old_info = (self.info.get("issue_kind"), self.info.get("show_index"))
        old_no = self.info.get("issue_no")
        try:
            if rev:
                self.info["issue_no"] = rev
            if kind:
                self.info["issue_kind"] = kind
            if show_index is not None:
                self.info["show_index"] = "1" if show_index else "0"
            for r in rows:
                if not getattr(self, "_manual_paths", None):
                    r["on"] = r.get("path") in ps
            self.write_mail()
            lines = self.mail.toPlainText().split("\n")
        except Exception:
            return ""
        finally:
            for r, w in zip(rows, was):
                r["on"] = w
            self.info["issue_no"] = old_no
            for k_, v_ in zip(("issue_kind", "show_index"), old_info):
                if v_ is None:
                    self.info.pop(k_, None)
                else:
                    self.info[k_] = v_
            self.mail.setPlainText(old_txt)
            self._mail_manual = old_man
        start = next((i for i, x in enumerate(lines) if re.match(r"^(WHAT CHANGED|THE DRAWINGS|THE FULL LIST)", x)), None)
        if start is None:
            return ""
        out, skip = [], False
        for x in lines[start:]:
            if re.match(r"^(REPORTS SENT|Status of this revision|Please let me know)", x):
                break
            if re.match(r"^(ORDERS COVERED|CLIENT CHANGES COVERED)", x):
                skip = True
                continue
            if skip:
                if not x.strip():
                    skip = False
                continue
            out.append(x)
        return "\n".join(out).strip()

    def _swapped(self, fn, manual):
        """Runs fn with the register's drawings and history replaced by the hand-typed sheet index, then puts everything back."""
        g0, h0 = self.groups, self.history
        try:
            self.groups, self.history = self._manual_swap(manual)
            for g in self.groups:
                for r in g["rows"]:
                    r["path"] = "<manual>"
            self._manual_paths = {"<manual>"}
            return fn()
        finally:
            self.groups, self.history = g0, h0
            self._manual_paths = None

    def _index_pdf_for(self, paths, out, manual=None, register=False, rev=None):
        """The register's sheet index, or with register=True the full drawing register report (same cover and look), listing only these drawings."""
        if manual:
            return self._swapped(lambda: self._index_pdf_for(["<manual>"], out, None, register, rev), manual)
        rows = [r for g in getattr(self, "groups", []) for r in g.get("rows", [])]
        was = [r.get("on", True) for r in rows]
        ps = set(paths)
        old_no = self.info.get("issue_no")
        try:
            if rev:
                self.info["issue_no"] = rev
            for r in rows:
                if not getattr(self, "_manual_paths", None):
                    r["on"] = r.get("path") in ps
            (self.write_pdf if register else self.write_index_pdf)(out)
        finally:
            for r, w in zip(rows, was):
                r["on"] = w
            self.info["issue_no"] = old_no
        return out

    def _record_issue(self, paths, rev, sent):
        """Records an Orders reply as an issue in the drawing register: the revision number, which drawings went and when, so the next one shows 'issued earlier'."""
        rows = [r for g in getattr(self, "groups", []) for r in g.get("rows", [])]
        was = [r.get("on", True) for r in rows]
        ps = set(paths)
        try:
            for r in rows:
                r["on"] = r.get("path") in ps
            self.info["issue_no"] = rev
            self.mark_issued(sent=sent, ask=False)
        finally:
            for r, w in zip(rows, was):
                r["on"] = w
            try:
                self.refresh()
            except Exception:
                pass

    def reply_houses(self, names=None):
        names = list(names or [])
        if not names:
            g = self._lgroup.get("Order")
            names = [g] if g else []
        if not names:
            return
        S = self._M().SETTINGS
        area = self._larea.get("Order")
        if not mail_ready(S):
            QMessageBox.information(self, "Orders", "First choose the email you send from (Gmail or Outlook) and sign in.")
            self.email_account()
            if not mail_ready(S):
                return
        if not signature_text(S) and not getattr(self, "_sig_asked", False):
            self._sig_asked = True
            if QMessageBox.question(self, "Orders", "Your name and details are not set up for the bottom of the email yet. Set up your signature now?") == QMessageBox.StandardButton.Yes:
                self.my_signature()
        ents_all, to_l, cc_l, subj, who, files, blocks = [], [], [], "", "", [], []
        for g in names:
            ords = [e for e in self.log if e.get("type") == "Order" and _gnorm(e.get("group")) == _gnorm(g) and (area is None or self._area_of(e) == area)]
            chs = sorted(self._changes_of(g, area), key=lambda c: str(c.get("date")))
            ents_all += ords + chs
            for e in ords + chs:
                a = str(e.get("by_email") or "").strip()
                if a and a.lower() not in [x.lower() for x in to_l]:
                    to_l.append(a)
                who = who or str(e.get("by_name") or "").strip()
                subj = subj or str(e.get("req_subject") or "").strip()
            ls = [g]
            for e in ords:
                t = [x for x in str(e.get("text") or "").strip().split("\n") if x.strip()]
                if len(t) > 1:
                    t = t[1:]                                       # the first line is only the heading of the email ("New order Urbika Erf 670 | PTN 38")
                elif t and ("|" in t[0] or _gnorm(g) in _gnorm(t[0])):
                    t = ["new order"]
                ls.append("  - Order: " + (t[0] if t else "") + ("".join("\n    " + x for x in t[1:]) if len(t) > 1 else "") + (" [earlier]" if e.get("sent_date") else " [new]"))
            for c in chs:
                kd = kind_label(c.get("kinds", ""))
                ls.append("  - Change %s%s: %s%s" % (c.get("rev") or "", (" (%s)" % kd) if kd else "", str(c.get("text") or "").strip().replace("\n", " "), " [earlier]" if c.get("sent_date") else " [new]"))
            dr = self._drawings_for(g)
            files += [("%s: %s" % (g, os.path.basename(p)), p) for _r, p in dr]
            blocks.append("\n".join(ls))
        first = (who.split() or [""])[0]
        sub = ("Re: " + re.sub(r"^\s*((re|fw|fwd)\s*:\s*)+", "", subj, flags=re.I)) if subj else ("Re: %s - %s" % (area or "orders", ", ".join(names[:3]) + ("..." if len(names) > 3 else "")))
        quoted = next((str(e.get("text") or "") for e in ents_all if e.get("type") == "Order"), "")
        what = names[0] if len(names) == 1 else "these %d houses" % len(names)

        def make_body(v=0, labels=(), reg=""):
            """Short, plain wording in a few different voices; 'Write the text again' moves to the next one."""
            hi = ("Hi %s," % first) if first else "Hi,"
            gd = ("Good day %s," % first) if first else "Good day,"
            tops = (
                (hi, "Thanks for the order. This is where %s stands:" % what, "Shout if anything needs changing.", "Regards,"),
                (hi, "Got your order, thanks. Here is what I have for %s:" % what, "Let me know if I missed anything.", "Cheers,"),
                (gd, "I have been through %s. The summary is below:" % what, "If you have any questions just reply here or give me a call.", "Kind regards,"),
                (hi, "Quick update on %s:" % what, "Tell me if something looks off and I will sort it out.", "Thanks,"),
            )
            g_, intro, outro, close = tops[v % len(tops)]
            dl = reg or (("Drawings attached:\n" + "\n".join("  - " + x for x in labels)) if labels else "No drawings attached yet.")
            t = g_ + "\n\n" + intro + "\n\n" + "\n\n".join(blocks) + "\n\n" + dl + "\n\n" + outro + "\n\n" + close + "\n"
            if quoted.strip():
                t += "\n\n----- Your original order -----\n" + "\n".join("> " + x for x in quoted.strip().split("\n"))
            return t
        _man0 = (S.get("reply_manual_index", {}) or {}).get(area or "_", [])
        _has0 = bool(self._rows_for_paths([p_ for _l, p_ in files]))
        body = make_body(0, [self._file_label(p_) for _l, p_ in files], self._register_sections([p_ for _l, p_ in files], None, None, (_man0 if (_man0 and not _has0) else None)))
        dlg = OrderReplyDialog(self, ", ".join(to_l), "", sub, body, [(l, p, True) for l, p in files], regen=make_body, has_index=bool(self._rows_for_paths([p_ for _l, p_ in files])), manual=(S.get("reply_manual_index", {}) or {}).get(area or "_", []))
        if not dlg.exec():
            return
        S = self.account_view(dlg.from_box.currentData())           # the account chosen in 'Send from'
        try:
            self._M().SETTINGS["register_from"] = dlg.from_box.currentText()
        except Exception:
            pass
        if not mail_ready(S):
            QMessageBox.warning(self, "Drawing register", "That account cannot send yet. Check its sign-in or mail server settings (Mail tab, or Email account...).")
            return
        frm = S.get("mail_address") or S.get("smtp_from") or S.get("smtp_user")
        to, cc = addresses(dlg.to.text()), addresses(dlg.cc.text())
        m = EmailMessage()
        m["From"], m["To"] = frm, ", ".join(to)
        m["Subject"] = dlg.sub.text().strip()
        if cc:
            m["Cc"] = ", ".join(cc)
        for e in ents_all:                                                  # reply inside the client's own email thread when we still have their email
            rp = e.get("req_path")
            if rp and os.path.exists(rp):
                try:
                    mid = _email.message_from_binary_file(open(rp, "rb"), policy=email.policy.default).get("Message-ID")
                    if mid:
                        m["In-Reply-To"] = mid
                        m["References"] = mid
                        break
                except Exception:
                    pass
        text = dlg.body.toPlainText()
        sig = signature_text(S)
        m.set_content(text + (("\n\n" + sig) if sig and not (dlg.design_chk.isChecked() or dlg.pics) else ""))
        if dlg.design_chk.isChecked() or dlg.pics:
            try:
                m.add_alternative(self.design_html(dlg.display_subject(), text, both=True, pics=dlg.pic_srcs()), subtype="html")
                for _i, _pc in enumerate(dlg.pics):
                    m.get_payload()[1].add_related(_pc["bytes"], maintype="image", subtype=_pc["ext"], cid="<mcppic%d>" % _i, filename="picture%d.%s" % (_i + 1, "jpg" if _pc["ext"] == "jpeg" else "png"), disposition="inline")
                m.get_payload()[1].add_related(self.design_png(), maintype="image", subtype="png", cid="<mcplogo>", filename="mcp-logo.png", disposition="inline")
                m.get_payload()[1].add_related(self.design_png(True), maintype="image", subtype="png", cid="<mcplogod>", filename="mcp-logo-dark.png", disposition="inline")
                if self.sig_picture_on():
                    self.sig_parts()
                    for _i, _b in enumerate(self._sig_cache[2]):
                        m.get_payload()[1].add_related(_b, maintype="image", subtype="jpeg", cid="<mcpsig%d>" % _i, filename="signature%d.jpg" % _i, disposition="inline")
            except Exception:
                pass
        import mimetypes
        sent_files = dlg.files()
        idx_path = ""
        man = dlg.manual_rows()
        try:
            S.setdefault("reply_manual_index", {})[area or "_"] = list(dlg.manual)
            self._M().save_settings()
        except Exception:
            pass
        if dlg.idx_chk.isChecked() and (man or self._rows_for_paths(sent_files)):
            try:
                idx_path = self._index_pdf_for(sent_files, os.path.join(tempfile.mkdtemp(), re.sub(r'[\\/:*?"<>|]+', "-", "Sheet index - %s.pdf" % (area or self.project_name()))), man)
            except Exception:
                idx_path = ""
        reg_path = ""
        rev = dlg.rev.text().strip() or "0"
        if dlg.reg_chk.isChecked() and (man or self._rows_for_paths(sent_files)):
            try:
                reg_path = self._index_pdf_for(sent_files, os.path.join(tempfile.mkdtemp(), re.sub(r'[\\/:*?"<>|]+', "-", "Drawing register - %s - revision %s.pdf" % (area or self.project_name(), rev))), man, True, rev)
            except Exception:
                reg_path = ""
        for pth in sent_files + ([reg_path] if reg_path else []) + ([idx_path] if idx_path else []):
            mt = (mimetypes.guess_type(pth)[0] or "application/octet-stream")
            mn, sb = (mt.split("/", 1) + ["octet-stream"])[:2]
            with open(pth, "rb") as fh:
                m.add_attachment(fh.read(), maintype=mn, subtype=sb, filename=re.sub(r"^\d+_\d+_", "", os.path.basename(pth)))
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            deliver(S, m, bool(S.get("smtp_bcc_me", True)))
        except Exception as ex:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Orders", "The email was not sent: %s\n\nCheck the account (Email account...) and the addresses." % ex)
            return
        QApplication.restoreOverrideCursor()
        path = ""
        try:
            M = sys.modules[type(self.host).__module__]
            d = os.path.join(M._user_data_dir(), "register_sent")
            os.makedirs(d, exist_ok=True)
            path = os.path.join(d, "%s - %s.eml" % (datetime.datetime.now().strftime("%Y-%m-%d %H%M"), re.sub(r'[\\/:*?"<>|]+', "-", m["Subject"])[:80]))
            with open(path, "wb") as fh:
                fh.write(bytes(m))
        except Exception:
            path = ""
        now = datetime.date.today().isoformat()
        if dlg.rec_chk.isChecked() and not man and self._rows_for_paths(sent_files):
            try:
                self._record_issue(sent_files, rev, {"to": ", ".join(to + cc), "subject": m["Subject"], "path": path, "body": text, "cc": ", ".join(cc),
                                                    "files": [os.path.basename(x) for x in sent_files], "emails": 1})
            except Exception:
                pass
        for e in ents_all:
            e["sent_date"], e["sent_to"], e["sent_subject"], e["sent_path"] = now, ", ".join(to + cc), m["Subject"], path
            e["drawings"] = ", ".join(os.path.basename(x) for x in sent_files)[:400]
        self.refresh_log()
        QMessageBox.information(self, "Orders", "Sent to %s.\nEvery line of %s now shows the date and the email that was sent." % (", ".join(to), ", ".join(names)))

    def _tile_menu(self, kind, name, btn):
        from PySide6.QtWidgets import QMenu
        m = QMenu(btn)
        a1 = m.addAction("Open")
        isdone = name in self._done_houses(kind)
        a4 = m.addAction("Reopen (not completed)" if isdone else "Mark as completed")
        a3 = m.addAction("Move to another area...") if kind == "Order" else None
        insel = (self._larea.get("Order"), name) in getattr(self, "_sel_houses", set())
        a5 = m.addAction("Remove from the client report" if insel else "Select for the client report") if kind == "Order" else None
        a6 = m.addAction("Reply to the client..." if not (insel and len(self._sel_names()) > 1) else "Reply to the client for the %d picked houses..." % len(self._sel_names())) if kind == "Order" else None
        a7 = m.addAction("Send to invoicing..." if not (insel and len(self._sel_names()) > 1) else "Send the %d picked houses to invoicing..." % len(self._sel_names())) if (kind == "Order" and getattr(self.host, "invoicing_page", None) is not None) else None
        a2 = m.addAction("Delete all the %s of %s..." % ("orders" if kind == "Order" else "changes", name))
        pick = m.exec(btn.mapToGlobal(btn.rect().bottomLeft()))
        if a7 is not None and pick is a7:
            self.send_to_invoicing(self._sel_names() if (insel and len(self._sel_names()) > 1) else [name])
        elif a6 is not None and pick is a6:
            self.reply_houses(self._sel_names() if (insel and len(self._sel_names()) > 1) else [name])
        elif a5 is not None and pick is a5:
            self._toggle_sel(name)
        elif pick is a1:
            self._open_group(kind, name)
        elif pick is a2:
            self.delete_all_log(kind, name)
        elif a3 is not None and pick is a3:
            self.move_house(name)
        elif pick is a4:
            self.set_house_done(kind, name, not isdone)

    # ----- friendly helpers: setup guide, help, empty screens, banners, undo -----
    def setup_guide(self):
        OrdersWizard(self).exec()

    def orders_help(self):
        from PySide6.QtWidgets import QTextBrowser
        d = QDialog(self)
        d.setWindowTitle("Orders help")
        d.resize(700, 620)
        v = QVBoxLayout(d)
        tb = QTextBrowser()
        tb.setHtml(
            "<h2>How the Orders tool works</h2>"
            "<p>Your clients email you orders. The program reads <b>unread</b> mail from the addresses you list and files each order for you: "
            "<b>Company &rsaquo; Area &rsaquo; House</b>.</p>"
            "<h3>The three levels</h3><ul>"
            "<li><b>Company</b>: who you work for. Right-click a square to edit its email addresses, add a logo or a colour.</li>"
            "<li><b>Area</b>: an estate or development. The subject <i>Urbika Erf 670 | PTN 38</i> makes the area <i>Urbika Erf 670</i>. Short codes like BH or AD also work. "
            "Right-click an area for its photo and its client report.</li>"
            "<li><b>House</b>: the stand number. A follow-up email about the same house becomes a <b>change</b> inside its order.</li></ul>"
            "<h3>What the colours mean</h3><ul>"
            "<li><b style='color:#d8132b'>Red frame</b>: urgent.</li><li><b style='color:#2ea44f'>Green frame</b>: completed.</li>"
            "<li><b style='color:#ff4d5e'>Red &lsquo;new&rsquo;</b>: you have not opened it yet.</li>"
            "<li><b style='color:#4aa3ff'>Blue dashed frame</b>: picked for the client report.</li></ul>"
            "<h3>Everyday jobs</h3><ul>"
            "<li><b>Check now</b>: look for new mail straight away.</li>"
            "<li><b>Mark completed</b>: open a house and press the button. It drops to the green Completed row.</li>"
            "<li><b>Client report</b>: click a date header (or right-click houses and choose Select for the client report) to preview, save or email a PDF.</li>"
            "<li><b>Mistake?</b> After a delete, press <b>Undo</b> on the blue bar.</li>"
            "<li><b>Search</b>: find any house, area or word across everything.</li></ul>"
            "<h3>If something does not arrive</h3><ul>"
            "<li>The sender's address must be on a company's list (right-click the company &rsaquo; Edit).</li>"
            "<li>Only <b>unread</b> mail is read: mark the email unread in Gmail and press Check now.</li>"
            "<li>The green/red line at the top shows whether Gmail is being watched.</li></ul>")
        v.addWidget(tb)
        row = QHBoxLayout()
        sg = QPushButton("Open the setup guide")
        sg.clicked.connect(lambda: (d.accept(), self.setup_guide()))
        cl = QPushButton("Close")
        cl.clicked.connect(d.accept)
        row.addWidget(sg)
        row.addStretch(1)
        row.addWidget(cl)
        v.addLayout(row)
        d.exec()

    def _empty_card(self, host, title, text, buttons):
        card = QFrame()
        card.setObjectName("emptycard")
        card.setStyleSheet("QFrame#emptycard{border:2px dashed #3a3f46;border-radius:14px;}")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(22, 18, 22, 18)
        t = QLabel(title)
        t.setStyleSheet("font-size:20px;font-weight:800;border:none;")
        cl.addWidget(t)
        x = QLabel(text)
        x.setWordWrap(True)
        x.setStyleSheet("border:none;")
        cl.addWidget(x)
        row = QHBoxLayout()
        for label, fn, bold in buttons:
            b = QPushButton(label)
            if bold:
                b.setStyleSheet("font-weight:700;")
            b.clicked.connect(lambda _c=False, f=fn: f())
            row.addWidget(b)
        row.addStretch(1)
        cl.addLayout(row)
        card._full = True
        card.setParent(host)
        card.show()
        return card

    def _make_banner(self, v, fn, red=False):
        fr = QFrame()
        fr.setObjectName("homebar")
        fr.setStyleSheet("QFrame#homebar{background:#3a1218;border:1px solid #ff4d5e;border-radius:8px;} QLabel{color:#ffd0d5;border:none;}" if red else
                         "QFrame#homebar{background:#3a2d12;border:1px solid #d8932f;border-radius:8px;} QLabel{color:#ffe2b0;border:none;}")
        hl = QHBoxLayout(fr)
        hl.setContentsMargins(10, 6, 10, 6)
        fr.lbl = QLabel("")
        fr.lbl.setWordWrap(True)
        hl.addWidget(fr.lbl, 1)
        fr.btn = QPushButton("")
        fr.btn.setStyleSheet("font-weight:700;")
        fr.btn.clicked.connect(fn)
        hl.addWidget(fr.btn)
        fr.hide()
        v.addWidget(fr)
        return fr

    def _gmail_relogin(self):
        import mail_oauth as mo
        S = self._M().SETTINGS
        try:
            self.gmail_signed.disconnect()
        except Exception:
            pass
        self.gmail_signed.connect(self._gmail_relogin_done)
        self._inbox_label("waiting for Google in your browser...")
        mo.sign_in_thread(S, "gmail", S.get("mail_address", ""), lambda ok, m: self.gmail_signed.emit(ok, m), extra_scope=mo.GMAIL_READ)

    def _gmail_relogin_done(self, ok, msg):
        S = self._M().SETTINGS
        if ok:
            S["gmail_expired"] = False
            self._expired_told = False
            self._M().save_settings()
            self._inbox_label("signed in again")
            self._update_banners()
            self.inbox_check(manual=True)
        else:
            self._inbox_label("not allowed: %s" % msg)

    def _gmail_expired_notice(self, err):
        """Google ended the sign-in: say so in red, in a banner and once as a tray message, with a button to sign in again."""
        S = self._M().SETTINGS
        S["gmail_expired"] = True
        self._update_banners()
        if not getattr(self, "_expired_told", False):
            self._expired_told = True
            try:
                tr = getattr(self.window(), "_tray", None)
                if tr is not None:
                    tr.showMessage("Gmail sign-in ended", "Open the program and press Sign in again, or new orders will not be read.", tr.MessageIcon.Warning, 10000)
            except Exception:
                pass

    def _update_banners(self):
        pl = lambda n, w: "%d %s%s" % (n, w, "" if n == 1 else "s")
        gx = bool(self._M().SETTINGS.get("gmail_expired"))
        for bn in (getattr(self, "_ban_g", None), getattr(self, "_ban_g2", None)):
            if bn is not None:
                bn.setVisible(gx)
        b = getattr(self, "_ban_c", None)
        if b is not None:
            nc = [e for e in self.log if e.get("type") == "Order" and not self._comp_of(e)]
            b.setVisible(bool(nc) and bool(self.companies))
            b.lbl.setText("%s came from addresses that are not on any company's list, so they sit in No company." % pl(len(nc), "order"))
            b.btn.setText("Put them in a company...")
        b = getattr(self, "_ban_a", None)
        if b is not None:
            cur = self._lcomp.get("Order")
            na = [e for e in self.log if e.get("type") == "Order" and not e.get("area") and (cur is None or self._comp_matches(e, cur))]
            b.setVisible(bool(na))
            b.lbl.setText("%s could not be placed in an area (the email names none the program knows)." % pl(len(na), "order"))
            b.btn.setText("Choose an area...")

    def _assign_company(self):
        from PySide6.QtWidgets import QInputDialog
        names = [c["name"] for c in self.companies]
        if not names:
            return
        pick, ok = QInputDialog.getItem(self, "Put orders in a company", "These orders belong to:", names, 0, False)
        if not ok:
            return
        self._undo_snapshot("Moved the orders into %s." % pick)
        c = next(x for x in self.companies if x["name"] == pick)
        senders = set()
        for e in self.log:
            if e.get("type") in ("Order", "Change") and not self._comp_of(e):
                e["company"] = pick
                if e.get("by_email"):
                    senders.add(str(e["by_email"]).lower())
        for a in self.areas:
            if not a.get("company"):
                a["company"] = pick
        have = self._company_emails(c)
        new = [x for x in sorted(senders) if not self._addr_in(x, have)]
        if new:
            c["emails"] = (str(c.get("emails", "")) + "\n" + "\n".join(new)).strip()          # next time these senders file themselves
        self.refresh_log()

    def _assign_area(self):
        from PySide6.QtWidgets import QInputDialog
        cur = self._lcomp.get("Order")
        opts = [n for n in self._area_names(cur) if n != NOT_SORTED] + ["+ A new area..."]
        pick, ok = QInputDialog.getItem(self, "Choose an area", "These orders belong to:", opts, 0, False)
        if not ok:
            return
        if pick == "+ A new area...":
            pick, ok = QInputDialog.getText(self, "New area", "Name of the area:")
            pick = pick.strip()
            if not ok or not pick:
                return
        self._undo_snapshot("Moved the orders into %s." % pick)
        pick = self._ensure_area(pick)
        a = next((x for x in self.areas if x["name"] == pick), None)
        if a is not None and cur and cur != NO_COMPANY and not a.get("company"):
            a["company"] = cur
        for e in self.log:
            if e.get("type") in ("Order", "Change") and not e.get("area") and (cur is None or self._comp_matches(e, cur)):
                e["area"] = pick
                if e.get("req_subject"):
                    self._learn_code(e["req_subject"], pick)
        self.refresh_log()

    def _undo_snapshot(self, label):
        """Keeps a copy of everything before a delete, so the blue bar can bring it back."""
        import copy
        S = self._M().SETTINGS
        self._undo = {"label": label, "log": copy.deepcopy(self.log), "areas": copy.deepcopy(self.areas), "companies": copy.deepcopy(self.companies),
                      "seen": list(S.get("inbox_seen", [])), "keys": list(S.get("inbox_keys", []))}
        QTimer.singleShot(0, self._show_undo)

    def _show_undo(self):
        if not getattr(self, "_undo", None):
            return
        host = (getattr(self, "order_pages", None) or [self])[0]
        bar = getattr(self, "_undo_bar", None)
        if bar is None:
            bar = QFrame(host)
            bar.setObjectName("undobar")
            bar.setStyleSheet("QFrame#undobar{background:#1f2f45;border:1px solid #4aa3ff;border-radius:8px;} QLabel{color:#ffffff;border:none;}")
            hl = QHBoxLayout(bar)
            hl.setContentsMargins(12, 6, 8, 6)
            self._undo_lbl = QLabel("")
            hl.addWidget(self._undo_lbl, 1)
            ub = QPushButton("Undo")
            ub.setStyleSheet("font-weight:700;")
            ub.clicked.connect(self._do_undo)
            hl.addWidget(ub)
            xb = QPushButton("\u2715")
            xb.setFixedWidth(30)
            xb.clicked.connect(bar.hide)
            hl.addWidget(xb)
            self._undo_bar = bar
            self._undo_timer = QTimer(self)
            self._undo_timer.setSingleShot(True)
            self._undo_timer.timeout.connect(bar.hide)
        bar.setParent(host)
        self._undo_lbl.setText(self._undo["label"] + "  Made a mistake?")
        bar.setFixedWidth(min(560, max(320, host.width() - 40)))
        bar.adjustSize()
        bar.move(20, max(0, host.height() - bar.height() - 16))
        bar.show()
        bar.raise_()
        self._undo_timer.start(25000)

    def _do_undo(self):
        u = getattr(self, "_undo", None)
        if not u:
            return
        import copy
        S = self._M().SETTINGS
        self.log[:] = copy.deepcopy(u["log"])
        self.areas[:] = copy.deepcopy(u["areas"])
        self.companies[:] = copy.deepcopy(u["companies"])
        S["inbox_seen"], S["inbox_keys"] = list(u["seen"]), list(u["keys"])
        self._M().save_settings()
        self._undo = None
        if getattr(self, "_undo_bar", None) is not None:
            self._undo_bar.hide()
        self._lgroup["Order"] = None
        self.refresh_log()

    def _confirm_import(self, items):
        """Before a big first import: a list of what was found, so nothing floods in unseen. True to go on."""
        d = QDialog(self)
        d.setWindowTitle("Bring these emails in?")
        d.resize(640, 420)
        v = QVBoxLayout(d)
        v.addWidget(QLabel("Found <b>%d unread emails</b> from your listed senders. Bring them in as orders?" % len(items)))
        lw = QListWidget()
        for it in items[:200]:
            lw.addItem("%s   |   %s" % (str(it.get("subject", ""))[:70], re.sub(r"<.*", "", str(it.get("from", ""))).strip()[:30]))
        v.addWidget(lw, 1)
        row = QHBoxLayout()
        no = QPushButton("Not now")
        yes = QPushButton("Bring them in")
        yes.setStyleSheet("font-weight:700;")
        no.clicked.connect(d.reject)
        yes.clicked.connect(d.accept)
        row.addStretch(1)
        row.addWidget(no)
        row.addWidget(yes)
        v.addLayout(row)
        return d.exec() == QDialog.DialogCode.Accepted

    # ----- text size, search, legend, more menu, report selection -----
    def _sc(self, n):
        return int(round(n * int(self._M().SETTINGS.get("orders_scale", 100) or 100) / 100.0))

    def _apply_scale(self):
        host = (getattr(self, "order_pages", None) or [None])[0]
        if host is None:
            return
        if not hasattr(self, "_base_pt"):
            self._base_pt = host.font().pointSizeF() if host.font().pointSizeF() > 0 else 9.0
        f = host.font()
        f.setPointSizeF(self._base_pt * int(self._M().SETTINGS.get("orders_scale", 100) or 100) / 100.0)
        host.setFont(f)

    def orders_text_size(self):
        from PySide6.QtWidgets import QInputDialog
        S = self._M().SETTINGS
        opts = ["Normal", "Large", "Extra large"]
        cur = {100: 0, 118: 1, 136: 2}.get(int(S.get("orders_scale", 100) or 100), 0)
        pick, ok = QInputDialog.getItem(self, "Text size", "Size of the text and squares in Orders:", opts, cur, False)
        if not ok:
            return
        S["orders_scale"] = (100, 118, 136)[opts.index(pick)]
        self._M().save_settings()
        self._apply_scale()
        self.refresh_log()

    def _more_button(self, del_label, del_fn):
        from PySide6.QtWidgets import QMenu
        b = QPushButton("More  \u25be")
        b.setToolTip("Search, setup guide, help, text size and the delete-all button")
        m = QMenu(b)
        m.addAction("Search all orders...", self.orders_search)
        m.addAction("Setup guide...", self.setup_guide)
        m.addAction("Help: how this works", self.orders_help)
        m.addAction("Text size...", self.orders_text_size)
        m.addSeparator()
        m.addAction("Back up the orders...", self.orders_backup)
        m.addAction("Restore from a backup...", self.orders_restore)
        m.addAction("Open the automatic backups folder", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self._backup_dir())))
        m.addSeparator()
        m.addAction(del_label, del_fn)
        b.setMenu(m)
        return b

    def _search_button(self):
        b = QPushButton("\U0001F50D Search")
        b.setToolTip("Find any house, area, company or word in all your orders")
        b.clicked.connect(self.orders_search)
        return b

    def _legend(self, v):
        lt = QLabel("<span style='color:#d8132b'>\u25a0</span> red frame = urgent &nbsp;&nbsp; <span style='color:#2ea44f'>\u25a0</span> green frame = completed &nbsp;&nbsp; "
                    "<span style='color:#ff4d5e'>new</span> = not opened yet &nbsp;&nbsp; <span style='color:#4aa3ff'>\u25a0</span> blue dashed = picked for the client report")
        lt.setStyleSheet("color:#8d939b;font-size:11px;padding:2px 2px;")
        v.addWidget(lt)
        return lt

    def orders_search(self):
        from PySide6.QtWidgets import QLineEdit as _LE
        d = QDialog(self)
        d.setWindowTitle("Search all orders")
        d.resize(720, 460)
        v = QVBoxLayout(d)
        q = _LE()
        q.setPlaceholderText("a house or stand (PTN 38, 2037), an area, a company, or a word from the order")
        v.addWidget(q)
        lw = QListWidget()
        v.addWidget(lw, 1)
        info = QLabel("Double-click a result to open it.")
        v.addWidget(info)
        hits = []

        def run():
            lw.clear()
            hits.clear()
            toks = [t for t in re.split(r"\s+", q.text().lower().strip()) if t]
            if not toks:
                return
            for e in self.log:
                if not (e.get("type") == "Order" or (e.get("type") == "Change" and e.get("of_order"))):
                    continue
                hay = " ".join(str(e.get(k, "")) for k in ("group", "area", "text", "extras", "req_subject", "by_name", "order")) + " " + (self._comp_of(e) or NO_COMPANY)
                hay = hay.lower()
                if all(t in hay for t in toks):
                    first = str(e.get("text", "")).split("\n")[0][:70]
                    lw.addItem("%s  \u203a  %s  \u203a  %s   %s%s" % (self._comp_of(e) or NO_COMPANY, self._area_of(e), e.get("group", ""),
                                                                     "(change %s) " % (e.get("rev") or "") if e.get("type") == "Change" else "", first))
                    hits.append(e)
                if len(hits) >= 200:
                    break
            info.setText("%d found. Double-click a result to open it." % len(hits))

        def go(i):
            e = hits[lw.row(i)]
            d.accept()
            self.show_orders("Order")
            comp = self._comp_of(e) or NO_COMPANY
            self._open_company(comp)
            self._open_area(self._area_of(e))
            self._open_group("Order", e.get("group"))
        q.textChanged.connect(run)
        lw.itemDoubleClicked.connect(go)
        q.setFocus()
        d.exec()

    # --- picking houses for the client report ---
    def _backup_dir(self):
        d = os.path.join(self._M()._user_data_dir(), "backups")
        os.makedirs(d, exist_ok=True)
        return d

    def _backup_payload(self):
        S = self._M().SETTINGS
        return {"version": 1, "saved": datetime.datetime.now().isoformat(timespec="seconds"), "log": self.log, "areas": self.areas, "companies": self.companies,
                "settings": {k: S.get(k) for k in ("inbox_from", "inbox_words", "inbox_subject_search", "orders_scale") if k in S}}

    def orders_backup(self, path=None, quiet=False):
        """Saves every order, area and company (and the inbox lists) to one file."""
        import json
        if path is None:
            path, _ = QFileDialog.getSaveFileName(self, "Back up the orders", os.path.join(os.path.expanduser("~"), "Orders backup %s.json" % datetime.date.today().isoformat()), "Backup (*.json)")
            if not path:
                return None
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self._backup_payload(), f, ensure_ascii=False, indent=1)
        if not quiet:
            QMessageBox.information(self, "Orders", "Saved %d orders, %d areas and %d companies to:\n%s" % (sum(1 for e in self.log if e.get("type") == "Order"), len(self.areas), len(self.companies), path))
        return path

    def orders_restore(self):
        import json
        path, _ = QFileDialog.getOpenFileName(self, "Restore orders from a backup", self._backup_dir(), "Backup (*.json)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
            log, areas, comps = list(d["log"]), list(d.get("areas", [])), list(d.get("companies", []))
        except Exception as ex:
            QMessageBox.warning(self, "Orders", "That file is not an orders backup: %s" % ex)
            return
        n = sum(1 for e in log if e.get("type") == "Order")
        if QMessageBox.question(self, "Orders", "Replace what is here now with the backup from %s (%d orders, %d areas, %d companies)?\n\nYou can undo this straight afterwards."
                                % (str(d.get("saved", "?")).replace("T", " "), n, len(areas), len(comps))) != QMessageBox.StandardButton.Yes:
            return
        self._undo_snapshot("Restored the backup.")
        self.log[:] = log
        self.areas[:] = areas
        self.companies[:] = comps
        S = self._M().SETTINGS
        for k, v_ in (d.get("settings") or {}).items():
            S[k] = v_
        self._M().save_settings()
        self._lgroup["Order"] = None
        self.refresh_log()

    def _auto_backup(self):
        """One copy a day (the last 14 are kept) in the program's backups folder."""
        try:
            if not any(e.get("type") == "Order" for e in self.log):
                return
            d = self._backup_dir()
            fn = os.path.join(d, "orders_%s.json" % datetime.date.today().isoformat())
            if not os.path.exists(fn):
                self.orders_backup(fn, quiet=True)
                old = sorted(x for x in os.listdir(d) if x.startswith("orders_") and x.endswith(".json"))
                for x in old[:-14]:
                    os.remove(os.path.join(d, x))
        except Exception:
            pass

    def _band_filter(self, host):
        """Drag a box with the left mouse button over the houses to pick them (hold Ctrl to add to the ones already picked)."""
        from PySide6.QtCore import QObject, QEvent, QRect
        from PySide6.QtWidgets import QRubberBand
        page = self

        class B(QObject):
            o = None
            rb = None

            def eventFilter(s, obj, ev):
                if obj is not host:
                    return False
                t = ev.type()
                if t == QEvent.Type.MouseButtonPress and ev.button() == Qt.MouseButton.LeftButton:
                    s.o = ev.position().toPoint()
                    if s.rb is None:
                        s.rb = QRubberBand(QRubberBand.Shape.Rectangle, host)
                    s.rb.setGeometry(QRect(s.o, s.o))
                    s.rb.show()
                    return True
                if t == QEvent.Type.MouseMove and s.o is not None:
                    s.rb.setGeometry(QRect(s.o, ev.position().toPoint()).normalized())
                    return True
                if t == QEvent.Type.MouseButtonRelease and s.o is not None:
                    r = s.rb.geometry()
                    s.rb.hide()
                    s.o = None
                    page._band_select(r, bool(ev.modifiers() & Qt.KeyboardModifier.ControlModifier))
                    return True
                return False
        b = B(self)
        self._tile_filters = getattr(self, "_tile_filters", []) + [b]
        return b

    def _band_select(self, rect, add):
        area = self._larea.get("Order")
        tiles = self._ltiles["Order"][3]
        hit = [w._house for w in tiles if getattr(w, "_house", None) and w.geometry().intersects(rect)]
        s_ = getattr(self, "_sel_houses", None)
        if s_ is None:
            s_ = self._sel_houses = set()
        if rect.width() < 6 and rect.height() < 6:
            if not add:
                self._sel_houses = {k for k in s_ if k[0] != area}                    # a click on empty space clears the picks
        else:
            if not add:
                s_ = self._sel_houses = {k for k in s_ if k[0] != area}
            s_.update((area, n) for n in hit)
        self._rebuild_tiles("Order")
        self._update_selbar()

    def _select_completed(self):
        area = self._larea.get("Order")
        done = self._done_houses("Order")
        names = [n for n in self._tile_names("Order") if n in done]
        s_ = getattr(self, "_sel_houses", None)
        if s_ is None:
            s_ = self._sel_houses = set()
        if not names:
            QMessageBox.information(self, "Orders", "No house in this area is marked completed yet.")
            return
        keys = {(area, n) for n in names}
        if keys <= s_:
            s_.difference_update(keys)                                                 # all of them were picked: a second click lets them go
        else:
            s_.update(keys)
        self._rebuild_tiles("Order")
        self._update_selbar()

    def send_to_invoicing(self, names=None):
        """Send houses (the one that is open, or the picked ones) to the invoicing tool, where they wait to be invoiced."""
        names = list(names or [])
        if not names:
            g = self._lgroup.get("Order")
            names = [g] if g else []
        if not names:
            return
        ip = getattr(self.host, "invoicing_page", None)
        if ip is None:
            QMessageBox.information(self, "Orders", "The invoicing tool is not available in this copy of the program.")
            return
        if not ip.allowed():
            QMessageBox.information(self, "Orders", "Only people the owner has allowed can send orders to invoicing. Open the Invoicing tool and unlock it with your PIN or access code first.")
            return
        area = self._larea.get("Order")
        done = self._done_houses("Order")
        notdone = [n for n in names if n not in done]
        if notdone and QMessageBox.question(self, "Orders", "%d of these houses %s not marked completed yet (%s). Send them to invoicing anyway?"
                                            % (len(notdone), "is" if len(notdone) == 1 else "are", ", ".join(notdone[:4]) + ("..." if len(notdone) > 4 else ""))) != QMessageBox.StandardButton.Yes:
            return
        S = self._M().SETTINGS
        pr = S.setdefault("inv_price_area", {})
        t, ok = QInputDialog.getText(self, "Send to invoicing", "Price per house, excluding VAT (%d house%s). Leave empty to fill it in on the invoice:" % (len(names), "" if len(names) == 1 else "s"), text=str(pr.get(area or "_", "")))
        if not ok:
            return
        price = None
        if t.strip():
            try:
                price = float(t.replace(" ", "").replace(",", ".").replace("R", ""))
                pr[area or "_"] = t.strip()
                self._M().save_settings()
            except ValueError:
                QMessageBox.information(self, "Orders", "That price is not a number.")
                return
        a = next((x for x in self.areas if x["name"] == area), None) if area else None
        comp = (a or {}).get("company") or ""
        c = next((x for x in self.companies if x["name"] == comp), None)
        email = (str(c.get("emails", "")).split("\n")[0].strip() if c else "")
        items = []
        for n in names:
            nch = len(self._changes_of(n, area))
            items.append({"area": area or "", "group": n, "company": comp, "email": email, "price": price,
                          "desc": "%s, %s: plan drawings%s" % (n, area or "", (" and %d change%s" % (nch, "" if nch == 1 else "s")) if nch else "")})
        added = ip.queue_houses(items)
        self._rebuild_tiles("Order")
        QMessageBox.information(self, "Orders", "%d house%s sent to invoicing%s. Open the Invoicing tool, Waiting to be invoiced, to make the invoice."
                                % (added, "" if added == 1 else "s", ("" if added == len(names) else " (%d already there)" % (len(names) - added))))

    def _toggle_sel(self, name):
        s_ = getattr(self, "_sel_houses", None)
        if s_ is None:
            s_ = self._sel_houses = set()
        key = (self._larea.get("Order"), name)
        s_.symmetric_difference_update({key})
        self._rebuild_tiles("Order")
        self._update_selbar()

    def _sel_names(self):
        a = self._larea.get("Order")
        return [n for (ar, n) in getattr(self, "_sel_houses", set()) if ar == a]

    def _update_selbar(self):
        b = getattr(self, "_selbar", None)
        if b is None:
            return
        n = len(self._sel_names())
        b.setVisible(n > 0)
        b.setText("%d picked house%s: report, reply or invoice  \u25be" % (n, "" if n == 1 else "s"))

    def _sel_menu(self):
        from PySide6.QtWidgets import QMenu
        names = self._sel_names()
        if not names:
            return
        area = self._larea.get("Order")
        m = QMenu(self._selbar)
        ap = m.addAction("Preview report (PDF)...")
        ac = m.addAction("Save as PDF...")
        ae = m.addAction("Email it to the client...")
        ar = m.addAction("Reply to the client about these houses (with drawings)...")
        ai = m.addAction("Send these houses to invoicing...")
        m.addSeparator()
        am = m.addAction("Mark these houses as completed")
        ax = m.addAction("Clear the picks")
        pick = m.exec(self._selbar.mapToGlobal(self._selbar.rect().bottomLeft()))
        if pick is ap:
            self.area_progress_preview(area, None, False, names)
        elif pick is ac:
            self.area_progress_pdf(area, None, False, names)
        elif pick is ae:
            self.area_progress_email(area, None, False, names)
        elif pick is ar:
            self.reply_houses(names)
        elif pick is ai:
            self.send_to_invoicing(names)
        elif pick is am:
            for g in names:
                self.set_house_done("Order", g, True)
            self._sel_houses = {k for k in self._sel_houses if k[0] != area}
            self.refresh_log()
        elif pick is ax:
            self._sel_houses = {k for k in self._sel_houses if k[0] != area}
            self._rebuild_tiles("Order")
            self._update_selbar()

    def _guess_kind(self, text):
        """Suggests Minor or Major from the wording; the person can change it."""
        t = str(text or "")
        if re.search(r"\b(add|added|new|remov|delet|extend|extension|room|bedroom|garage|stor[e]?y|floor|roof|stair|enlarg|redesign|re-design|relocat)", t, re.I):
            return "Major changes"
        if re.search(r"\d+([.,]\d+)?\s*(mm|cm|m|meter|metre|meters|metres)\b", t, re.I) or len(t.strip()) < 60:
            return "Minor changes"
        return "Major changes" if self.MAJOR.search(t) else "Minor changes"

    def delete_all_log(self, kind, group=None):
        """Removes every order (or change) line, or only those of one house. Deleting all orders also makes the inbox watcher forget what it has read,
        so Check now brings the emails in again from the start."""
        what = "orders" if kind == "Order" else "changes"
        ents = [e for e in self.log if self._in_scope(e, kind) and (group is None or e.get("group") == group)]
        if not ents:
            QMessageBox.information(self, "Drawing register", "There are no %s to delete." % what)
            return
        sent = sum(1 for e in ents if e.get("sent_date"))
        txt = "Delete %d %s%s?%s\n\nA wrong click can be brought back with Undo in the blue bar that appears." % (len(ents), what, (" of " + group) if group else "",
                                                                  ("\n%d of them were already sent to the client." % sent) if sent else "")
        if QMessageBox.question(self, "Drawing register", txt) != QMessageBox.StandardButton.Yes:
            return
        self._undo_snapshot("Deleted %d %s." % (len(ents), what))
        gone = {id(e) for e in ents}
        if kind == "Order":
            gs = {(_gnorm(e.get("group")), self._area_of(e)) for e in ents}
            gone |= {id(c) for c in self.log if c.get("type") == "Change" and c.get("msg_id") and (_gnorm(c.get("group")), self._area_of(c)) in gs}
        self.log[:] = [e for e in self.log if id(e) not in gone]
        if kind == "Order" and group is None and self._larea.get("Order") is None and self._lcomp.get("Order") is None:
            S = self._M().SETTINGS
            S["inbox_seen"], S["inbox_keys"] = [], []
            self._M().save_settings()
        self._lgroup[kind] = None
        if kind != "Order" or self._larea.get("Order") is not None:
            self._lstack[kind].setCurrentIndex(self._lidx[kind]["houses"])
        else:
            self._lstack[kind].setCurrentIndex(self._lidx[kind]["areas"] if self._lcomp.get("Order") is not None else self._lidx[kind]["companies"])
        self.refresh_log()

    def _open_group(self, kind, name):
        self._lgroup[kind] = name
        self._ltitle[kind].setText(name)
        self.refresh_log()
        self._lstack[kind].setCurrentIndex(self._lidx[kind]["detail"])

    def _close_group(self, kind):
        self._lgroup[kind] = None
        self._lstack[kind].setCurrentIndex(self._lidx[kind]["houses"])
        self.refresh_log()

    @staticmethod
    def log_kind(e):
        return "Order" if e.get("type") == "Order" else "Change"

    def _cur_log(self):
        """(entry, kind) of the selected line in the tab that is open, or (None, None)."""
        kinds = list(self.ltabs)
        op_ = getattr(self, "orders_page", None)
        cur = (op_.sub if op_ is not None else self.sub).currentWidget() if hasattr(self, "sub") else None
        mine = [k for k in kinds if cur is not None and (self.lpages[k] is cur or self.lpages[k].isAncestorOf(cur))]
        for k in (mine or kinds):
            r = self.ltabs[k].currentRow()
            if 0 <= r < len(self._lrows.get(k, [])):
                return self._lrows[k][r], k
        return None, None

    def _kinds_box(self, e):
        """Tick boxes for the kind of change: Minor changes, Major changes, Masters, Final plans, SDP."""
        from PySide6.QtWidgets import QWidget
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(4, 0, 4, 0)
        have = {x.strip() for x in str(e.get("kinds", "")).split(",") if x.strip()}
        for kname in KINDS:
            cb = QCheckBox(kname)
            cb.setChecked(kname in have)
            cb.toggled.connect(lambda _on, ent=e: self._kinds_changed(ent, w))
            h.addWidget(cb)
        h.addStretch(1)
        return w

    def _kinds_changed(self, ent, w):
        ent["kinds"] = ", ".join(cb.text() for cb in w.findChildren(QCheckBox) if cb.isChecked())
        self.update_mail()

    def _log_columns(self, *_a):
        for kind, t in getattr(self, "ltabs", {}).items():
            full = self.lall[kind].isChecked()
            for i, k in enumerate(LOGK):
                t.setColumnHidden(i, not (full or k in self.LOG_SIMPLE) or (k == "kinds" and kind == "Order"))      # orders have no "Kind of change" column

    # ----- fill the log from the drawings' revision rows -----
    MAJOR = re.compile(r"\b(add|added|new|remov|delet|mov|reloc|redesign|re-?design|enlarg|resiz|extend|extension|re-?lay|stair|structur|wall|roof|window|door|room|bedroom|kitchen|bathroom|garage|floor|level|coverage|building line)", re.I)
    MINOR = re.compile(r"\b(dimension|dim\b|text|note|label|typo|spelling|annotation|correct|update|tidy|clarif|title ?block|scale|legend|symbol|hatch|tag)", re.I)

    def guess_kinds(self, rows_changed, new_rows, group):
        """Tick-box suggestions for one house or block: which kind of change it looks like."""
        kinds = []
        text = " ".join(str(x) for r in rows_changed + new_rows for x in (r.get("title", ""), r.get("no", ""), r.get("comment", ""), self._what(r), r.get("status", ""))) + " " + group
        low = text.lower()
        major = bool(new_rows) or len(rows_changed) >= 4 or any(self.MAJOR.search(self._what(r) or "") and not self.MINOR.search(self._what(r) or "") for r in rows_changed)
        kinds.append("Major changes" if major else "Minor changes")
        if new_rows or "master" in low:
            kinds.append("Masters")
        if re.search(r"\bfinal\b|for construction|approved|approval set", low) or any((r.get("status") or "").lower().startswith("final") for r in rows_changed + new_rows):
            kinds.append("Final plans")
        if re.search(r"\bsdp\b|site development", low):
            kinds.append("SDP")
        return [k for k in KINDS if k in kinds]

    def changes_from_drawings(self):
        """Orders and changes > Get changes from the drawings: one line per house or block with what the revision rows say changed, and the kind of change ticked as a suggestion."""
        if not self.history:
            QMessageBox.information(self, "Drawing register", "There is nothing to compare with yet. Record an issue first, or use More > Continue from an earlier issue I already sent.")
            return
        made = 0
        for name, rows in self.groups_in_issue():
            rev, new = [], []
            for r in rows:
                try:
                    labelled = [it for it in self.rev_items(r) if it[2].strip()]
                except Exception:
                    labelled = []
                if not labelled:
                    continue          # only drawings whose revision column says what changed
                kind, _t = self.change_of(r)
                if kind == "revised":
                    rev.append(r)
                elif kind == "new":
                    new.append(r)
            line = next((e for e in self.log if e.get("group") == name and not e.get("sent_date") and e.get("auto_text") is not None
                         and e.get("text") in ("", e.get("auto_text"))), None)
            if not (rev or new):
                if line is not None:      # an earlier automatic line that no longer has anything behind it
                    self.log.remove(line)
                continue
            rv_ = lambda r: (" (Rev %s)" % r["rev"]) if r.get("rev") else ""
            parts = ["%s %s%s: %s" % (r.get("no") or "-", r.get("title", ""), rv_(r), self._what(r)) for r in rev]
            parts += ["%s %s%s: NEW drawing, %s" % (r.get("no") or "-", r.get("title", ""), rv_(r), self._what(r)) for r in new]
            text = "\n".join(parts)          # one drawing per line
            kinds = ", ".join(self.guess_kinds(rev, new, name))
            if line is None:
                line = {k: "" for k in LOGK}
                line.update({"group": name, "type": "Change", "date": datetime.date.today().isoformat(), "status": "Draft", "req_path": "", "sent_path": "", "drawings": "",
                             "by_name": self.info.get("to", ""), "by_email": self.info.get("email", "")})
                self.log.append(line)
            line["text"], line["auto_text"] = text, text
            if not line.get("kinds") or line.get("kinds_auto") == line.get("kinds"):
                line["kinds"], line["kinds_auto"] = kinds, kinds
            made += 1
        self.refresh_log()
        if made:
            self.count.setText("%d change line%s made from the drawings. Check the ticked kind of change on each." % (made, "" if made == 1 else "s"))
            QMessageBox.information(self, "Drawing register", "%d change line%s made from the revision rows in the drawings.\n\n"
                                    "The kind of change is ticked as a suggestion: Major for new or reworked rooms and walls, Minor for dimensions and notes, Masters for new drawings, "
                                    "Final plans and SDP when the drawings say so. Change any of them." % (made, "" if made == 1 else "s"))
        else:
            QMessageBox.information(self, "Drawing register", "No drawing has a described change in its revision column since the last issue. Add the revised PDFs or press Re-read the PDFs first.")

    # ----- the memory: every issue that went out, with what changed -----
    @staticmethod
    def _long_date(d):
        try:
            return datetime.date.fromisoformat(d).strftime("%d %B %Y").lstrip("0")
        except Exception:
            return d or ""

    def build_history(self):
        from PySide6.QtWidgets import QSplitter, QTextBrowser, QWidget
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 6, 0, 0)
        n = QLabel("Every register that went out from this project, with the date, who it went to, and what changed since the one before. "
                   "It is kept in the project file, so it is here when you open the project again.")
        n.setWordWrap(True)
        v.addWidget(n)
        bar = QHBoxLayout()
        self.h_open_mail = QPushButton("Open the email that was sent")
        self.h_open_dir = QPushButton("Open the drawings folder")
        self.h_open_mail.clicked.connect(self._h_open_mail)
        self.h_open_dir.clicked.connect(self._h_open_dir)
        bar.addWidget(self.h_open_mail)
        bar.addWidget(self.h_open_dir)
        bar.addSpacing(18)
        self.h_add = QPushButton("Add an earlier issue (email, PDF or folder)...")
        self.h_add.setToolTip("Continue from a register that was sent before: pick the email you sent (.eml), its register PDF, or the folder of that revision's drawings, or type the revision and date. It is added to this list.")
        self.h_add.clicked.connect(self.continue_from_earlier)
        self.h_del = QPushButton("Delete selected")
        self.h_del.setToolTip("Takes the highlighted revision out of the list. The next register then compares with the revision before it.")
        self.h_del.clicked.connect(self._h_delete)
        self.h_clear = QPushButton("Start fresh (delete all)")
        self.h_clear.setToolTip("Clears the whole list so the next register is a first issue. Your drawings stay as they are.")
        self.h_clear.clicked.connect(self._h_clear)
        bar.addWidget(self.h_add)
        bar.addWidget(self.h_del)
        bar.addWidget(self.h_clear)
        bar.addStretch(1)
        v.addLayout(bar)
        sp = QSplitter(Qt.Orientation.Vertical)
        self.htab = QTableWidget(0, 6)
        self.htab.setHorizontalHeaderLabels(["Revision", "Date", "Sent to", "Drawings", "Sheets changed", "Email subject"])
        self.htab.verticalHeader().setVisible(False)
        self.htab.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.htab.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.htab.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.htab.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.htab.horizontalHeader().setStretchLastSection(True)
        for i, wd in enumerate((110, 190, 220, 80, 420, 300)):
            self.htab.setColumnWidth(i, wd)
        self.htab.itemSelectionChanged.connect(self._h_show)
        sp.addWidget(self.htab)
        self.hview = QTextBrowser()
        self.hview.setOpenLinks(False)
        sp.addWidget(self.hview)
        sp.setSizes([220, 500])
        v.addWidget(sp, 1)
        self._h_rows = []
        return w

    def refresh_history(self):
        if not hasattr(self, "htab"):
            return
        keep = self.htab.currentRow()
        hist = list(self.history)
        self._h_rows = list(reversed(hist))             # newest first
        t = self.htab
        t.blockSignals(True)
        t.setRowCount(len(self._h_rows))
        for i, h in enumerate(self._h_rows):
            sent = h.get("sent") or {}
            vals = ["Revision %s" % h.get("issue", ""), "%s%s" % (self._long_date(h.get("date", "")), (" " + h["time"]) if h.get("time") else ""),
                    sent.get("to") or "(recorded, not sent from here)", str(len(h.get("rows", {}))), self._h_where(h, hist), sent.get("subject", "")]
            for c, val in enumerate(vals):
                t.setItem(i, c, QTableWidgetItem(val))
        t.blockSignals(False)
        if self._h_rows:
            t.selectRow(min(max(keep, 0), len(self._h_rows) - 1))
            self._h_show()
        else:
            self.hview.setHtml("<p>Nothing has been sent from this project yet. When you send a register (or record one as issued), it is kept here.</p>")
        self._h_buttons()

    def _h_where(self, h, hist):
        """The sheets the changes were made on: '3 revised: 001 Ground Floor, 002 First Floor, ...' (the sheet numbers, not just a count)."""
        i = hist.index(h) if h in hist else -1
        sheets = []
        if h.get("groups"):
            for g in h["groups"]:
                for d in g.get("drawings", []):
                    if d.get("kind") in ("new", "revised"):
                        sheets.append((d.get("no", ""), d.get("title", ""), d.get("kind")))
        elif i > 0:
            new, rev = self._h_diff(hist[i - 1], h)
            sheets = [(r.get("no", ""), r.get("title", ""), "revised") for r in rev] + [(r.get("no", ""), r.get("title", ""), "new") for r in new]
        if not sheets:
            return h.get("summary") or self._h_summary(h, hist)
        if h.get("first"):
            return "First issue: all %d sheets" % len(h.get("rows", {}))
        txt = ", ".join(("%s %s" % (n, t)).strip() + (" (new)" if k == "new" else "") for n, t, k in sheets)
        return "%d sheet%s: %s" % (len(sheets), "" if len(sheets) == 1 else "s", txt)

    def _h_delete(self):
        h = self._h_current()
        if h is None:
            return
        import copy
        snap = copy.deepcopy(self.state())
        self.history = [x for x in self.history if x is not h]
        self._h_after_change()
        self._toast_undo("Revision %s taken out of the list. The next register compares with the one before it." % h.get("issue", ""), snap)

    def _h_clear(self):
        if not self.history:
            return
        import copy
        snap = copy.deepcopy(self.state())
        n = len(self.history)
        self.history = []
        self._h_after_change()
        self._toast_undo("All %d revisions taken out. The next register is a first issue." % n, snap)

    def _h_after_change(self):
        """After revisions were removed: the next revision number follows the last one left, and the 'what changed' lines are worked out again."""
        last = self.history[-1] if self.history else None
        if last:
            try:
                self.info["issue_no"] = str(int(str(last.get("issue"))) + 1)
            except ValueError:
                self.info["issue_no"] = str(last.get("issue")) + "+"
        else:
            self.info["issue_no"] = "0"
        for g in self.groups:
            for x in g["rows"]:
                x["comment"] = x["auto"] = ""
                try:
                    self._merge(x, dict(x, comment=""))
                except Exception:
                    pass
        self._mail_manual = False
        try:
            self.mail.setPlainText("")
        except Exception:
            pass
        self.refresh()
        self.refresh_history()

    def _h_summary(self, h, hist):
        """A short line for an issue recorded without the full memory: compare its drawings with the issue before it."""
        i = hist.index(h) if h in hist else -1
        if i <= 0:
            return "First issue" if h.get("rows") else ""
        new, rev = self._h_diff(hist[i - 1], h)
        bits = []
        if rev:
            bits.append("%d revised" % len(rev))
        if new:
            bits.append("%d new" % len(new))
        return ", ".join(bits) or "No drawing changed"

    @staticmethod
    def _h_diff(prev, cur):
        p, c = prev.get("rows", {}), cur.get("rows", {})
        new = [c[k] for k in c if k not in p]
        rev = [c[k] for k in c if k in p and (c[k].get("rev") or "") != (p[k].get("rev") or "")]
        return new, rev

    def _h_current(self):
        r = self.htab.currentRow() if hasattr(self, "htab") else -1
        return self._h_rows[r] if 0 <= r < len(self._h_rows) else None

    def _h_buttons(self):
        h = self._h_current()
        p = ((h or {}).get("sent") or {}).get("path", "")
        self.h_open_mail.setEnabled(bool(p and os.path.exists(p)))
        self.h_open_dir.setEnabled(bool(self._h_folder(h)))

    def _h_folder(self, h):
        for g in (h or {}).get("groups", []):
            for d in g.get("drawings", []):
                p = d.get("path", "")
                if p and os.path.isdir(os.path.dirname(p)):
                    return os.path.dirname(p)
        return ""

    def _h_open_mail(self):
        h = self._h_current()
        p = ((h or {}).get("sent") or {}).get("path", "")
        if p and os.path.exists(p):
            QDesktopServices.openUrl(QUrl.fromLocalFile(p))

    def _h_open_dir(self):
        d = self._h_folder(self._h_current())
        if d:
            QDesktopServices.openUrl(QUrl.fromLocalFile(d))

    def _h_show(self):
        h = self._h_current()
        self._h_buttons()
        if h is not None:
            self.hview.setHtml(self.history_html(h))

    def history_html(self, h):
        from html import escape as e
        RED = "#C8102E"
        hist = list(self.history)
        i = hist.index(h) if h in hist else -1
        prev = hist[i - 1] if i > 0 else None
        sent = h.get("sent") or {}
        out = ['<h2 style="margin-bottom:2px;">Revision %s <span style="font-size:11pt;font-weight:400;">&nbsp;%s%s</span></h2>' % (
            e(str(h.get("issue", ""))), e(self._long_date(h.get("date", ""))), (" at " + e(h["time"])) if h.get("time") else "")]
        if sent:
            out.append('<p><b>Sent to:</b> %s%s<br><b>Subject:</b> %s<br><b>Attached:</b> %s</p>' % (
                e(sent.get("to", "")), (" &nbsp;(cc %s)" % e(sent["cc"])) if sent.get("cc") else "", e(sent.get("subject", "")),
                e(", ".join(sent.get("files", [])) or "the drawing register and the drawing PDFs")))
        else:
            out.append('<p><i>Recorded in the project without an email from here (sent another way, or carried on from an earlier issue).</i></p>')
        out.append('<h3 style="color:%s;margin-bottom:2px;">What changed, by sheet%s</h3>' % (RED, (" (since revision %s)" % e(str(prev.get("issue", "")))) if prev else ""))
        groups = h.get("groups")
        shown = False
        if groups:
            for g in groups:
                ch = [d for d in g.get("drawings", []) if d.get("kind") in ("new", "revised")]
                if not ch:
                    continue
                shown = True
                if len(groups) > 1:
                    out.append('<p style="margin-bottom:0px;"><b>%s</b></p>' % e(g.get("name", "")))
                for d in ch:
                    tag = " (new drawing)" if d.get("kind") == "new" and not h.get("first") else ""
                    out.append('<p style="margin:6px 0 0 0;"><b>Sheet %s &nbsp;%s</b>%s%s</p>' % (e(d.get("no", "")), e(d.get("title", "")), (" &nbsp;(Revision %s)" % e(d["rev"])) if d.get("rev") else "", tag))
                    its = d.get("changes") or []
                    if its:
                        out.append("<ul style='margin-top:0px;'>%s</ul>" % "".join("<li>%s</li>" % e(x) for x in its))
        elif prev:
            new, rev = self._h_diff(prev, h)
            for r in rev:
                shown = True
                out.append("<p style='margin:4px 0 0 0;'><b>%s %s</b>: Revision %s to %s</p>" % (e(r.get("no", "")), e(r.get("title", "")), e(str(prev["rows"].get(next((k for k, v in h["rows"].items() if v is r), ""), {}).get("rev", "-"))), e(r.get("rev", "-"))))
            for r in new:
                shown = True
                out.append("<p style='margin:4px 0 0 0;'><b>%s %s</b>: new drawing</p>" % (e(r.get("no", "")), e(r.get("title", ""))))
        if h.get("first") or (not prev and not shown):
            out.append("<p>First issue of this project: all %d drawings were sent.</p>" % len(h.get("rows", {})))
        elif not shown:
            out.append("<p>No drawing changed.</p>")
        # the orders and changes of that day
        day = [x for x in self.log if x.get("sent_date") == h.get("date") and x.get("type") in ("Order", "Change") and x.get("text")]
        if day:
            out.append('<h3 style="color:%s;margin-bottom:2px;">Orders and changes that day</h3><ul style="margin-top:0px;">' % RED)
            for x in day:
                out.append("<li><b>%s</b>: %s%s%s</li>" % (e(x.get("group", "")), e(((x.get("text") or "") + ((" (extras: %s)" % "; ".join(LogMixin.extras_of(x))) if LogMixin.extras_of(x) else "")).replace("\n", " / ")),
                                                           (" [%s]" % e(x["kinds"])) if x.get("kinds") else "", (" (asked by %s)" % e(x["by_name"])) if x.get("by_name") else ""))
            out.append("</ul>")
        # the drawings in this revision
        rows = []
        for g in (groups or []):
            for d in g.get("drawings", []):
                rows.append((g.get("name", ""), d.get("no", ""), d.get("title", ""), d.get("rev", ""), (d.get("size", "") + " " + d.get("scale", "")).strip(), d.get("kind", "")))
        if not rows:
            rows = [("", r.get("no", ""), r.get("title", ""), r.get("rev", ""), "", "") for r in h.get("rows", {}).values()]
        if rows:
            out.append('<h3 style="color:%s;margin-bottom:2px;">The %d drawings in this revision</h3><table cellspacing="0" cellpadding="3" width="100%%">' % (RED, len(rows)))
            for gname, no, title, rv, sz, kind in rows:
                mark = {"new": " NEW", "revised": " CHANGED"}.get(kind, "")
                out.append("<tr><td width='60'>%s</td><td>%s</td><td width='70'>Rev %s</td><td width='110'>%s</td><td width='90'><b>%s</b></td></tr>" % (e(no), e(title), e(rv or "-"), e(sz), e(mark.strip())))
            out.append("</table>")
        if sent.get("body"):
            out.append('<h3 style="color:%s;margin-bottom:2px;">The email as it was sent</h3><pre style="font-family:Segoe UI,Arial;">%s</pre>' % (RED, e(sent["body"])))
        return "".join(out)

    def add_log(self, typ):
        e = {k: "" for k in LOGK}
        e.update({"group": (getattr(self, "_lgroup", {}).get(self.log_kind({"type": typ})) or self.groups[self.cur]["name"]), "type": typ,
                  "area": ((self._larea.get("Order") or "") if typ == "Order" and self._larea.get("Order") != NOT_SORTED else ""),
                  "company": ((self._lcomp.get("Order") or "") if typ == "Order" and self._lcomp.get("Order") != NO_COMPANY else ""), "date": datetime.date.today().isoformat(), "status": "Draft",
                  "text": "New order" if typ == "Order" else "", "req_path": "", "sent_path": "", "drawings": "",
                  "by_name": self.info.get("to", ""), "by_email": self.info.get("email", "")})
        self.log.append(e)
        self.refresh_log()
        k = self.log_kind(e)
        self.ltabs[k].selectRow(len(self._lrows[k]) - 1)

    def remove_log(self):
        e, _k = self._cur_log()
        if e is not None and e in self.log:
            self._undo_snapshot("Removed the line.")
            self.log.remove(e)
            self.refresh_log()

    def attach_ref(self):
        e, _k = self._cur_log()
        if e is None:
            QMessageBox.information(self, "Drawing register", "Add an order or a change first, select it, then attach the email.")
            return
        p, _ = QFileDialog.getOpenFileName(self, "The client's email (.eml, .msg, .pdf or a screenshot)", "", "Email or document (*.eml *.msg *.pdf *.png *.jpg *.jpeg *.txt);;All files (*)")
        if not p:
            return
        ref = read_reference(p)
        e["req_path"], e["req_subject"], e["req_from"], e["req_date"] = p, ref["subject"], ref["from"], ref["date"]
        from email.utils import parseaddr
        nm, ad = parseaddr(ref["from"] or "")
        if nm or ad:
            e["by_name"], e["by_email"] = nm or e.get("by_name", ""), ad or e.get("by_email", "")
        if not e.get("order"):
            e["order"] = find_order_no(ref["subject"] + " " + ref["body"])
        if not e.get("text") or e["text"] == "New order":
            e["text"] = ref["subject"] or e.get("text") or "Change"
        low = (ref["subject"] + " " + ref["body"]).lower()
        if not e.get("by"):
            e["by"] = "Council request" if re.search(r"council|municip", low) else "Client request"
        self.refresh_log()

    def open_sent(self):
        e, _k = self._cur_log()
        if e is not None:
            p = e.get("sent_path")
            if p and os.path.exists(p):
                QDesktopServices.openUrl(QUrl.fromLocalFile(p))
            else:
                QMessageBox.information(self, "Drawing register", "That line has no sent email yet. It is linked when you send the drawings from the program.")

    def open_ref(self):
        e, _k = self._cur_log()
        if e is not None:
            p = e.get("req_path") or e.get("sent_path")
            if p and os.path.exists(p):
                QDesktopServices.openUrl(QUrl.fromLocalFile(p))

    def _log_cell(self, it):
        t = it.tableWidget()
        kind = next((k for k, tt in self.ltabs.items() if tt is t), None)
        if self._busy or kind is None or not (0 <= it.row() < len(self._lrows.get(kind, []))):
            return
        self._lrows[kind][it.row()][LOGK[it.column()]] = it.text().strip()
        self.update_mail()

    def _row_widgets(self, kind, t, i):
        """The drop-downs and tick boxes of one order row. Made only for the rows on screen (hundreds of orders at once froze the program)."""
        ents = self._lrows.get(kind) or []
        if not (0 <= i < len(ents)) or i >= t.rowCount() or t.cellWidget(i, LOGK.index("kinds")) is not None:
            return
        e = ents[i]
        from register import BYS
        for k, vals in (("group", [g["name"] for g in self.groups]), ("priority", PRIO), ("type", TYPES), ("by", None), ("status", LSTAT)):
            cb = QComboBox()
            items = list(vals if vals is not None else BYS)
            cur_ = str(e.get(k, ""))
            if k in ("group", "by"):
                cb.setEditable(True)                              # these two take typed names; the others are fixed lists (a drop-down that is not editable is much cheaper to make)
            elif cur_ and cur_ not in items:
                items.append(cur_)
            cb.addItems(items)
            cb.setCurrentText(cur_)
            cb.currentTextChanged.connect(lambda tx, ent=e, kk=k: ent.__setitem__(kk, tx))
            if k == "priority":
                cb.currentTextChanged.connect(lambda _tx: QTimer.singleShot(0, self.refresh_log))
            t.setCellWidget(i, LOGK.index(k), cb)
        t.setCellWidget(i, LOGK.index("kinds"), self._kinds_box(e))
        t.setCellWidget(i, LOGK.index("extras"), _ExtrasCell(self, e, t))
        t.resizeRowToContents(i)

    def _lazy_fill(self, kind, first=None):
        t = self.ltabs.get(kind)
        if t is None:
            return
        n = t.rowCount()
        if n == 0:
            return
        if first is None:
            r0, r1 = t.rowAt(0), t.rowAt(max(0, t.viewport().height() - 1))
            first = max(0, r0) if r0 >= 0 else 0
            last = (r1 if r1 >= 0 else n - 1) + 3
            first = max(0, first - 2)
        else:
            last = first + 11
        for i in range(first, min(n, last + 1)):
            self._row_widgets(kind, t, i)

    def refresh_log(self, tables=True):
        self._busy = True
        if not hasattr(self, "_extras_closed"):
            self._extras_closed = set()
        try:
            self._migrate_extras()
            for e_ in self.log:                 # houses made as "ARF670-PTN38" are just the stand, "PTN 38" (the farm is the area)
                mm_ = re.fullmatch(r"[A-Za-z]{2,5}\s?\d{1,5}\s*[-_/ ]\s*PTN\s*\.?\s*(\d{1,4})", str(e_.get("group", "")).strip(), re.I)
                if mm_:
                    e_["group"] = "PTN %d" % int(mm_.group(1))
            for e_ in self.log:
                if e_.get("type") == "Change" and e_.get("msg_id") and "of_order" not in e_:
                    e_["of_order"] = True       # changes that came in by email belong to their order
            for kind, t in getattr(self, "ltabs", {}).items():
                keep_row = t.currentRow()
                if not tables:
                    self._rebuild_tiles(kind)
                    continue
                gsel = self._lgroup.get(kind)
                ents = [e for e in self.log if self._in_scope(e, kind) and (gsel is None or e.get("group") == gsel)]
                ents.sort(key=lambda e: 0 if self._is_urgent(e) else 1)          # urgent ones on top
                self._lrows[kind] = ents
                t.setRowCount(0)
                t.setRowCount(len(ents))
                for i, e in enumerate(ents):
                    for c, k in enumerate(LOGK):
                        it = QTableWidgetItem("" if k in ("kinds", "extras") else str(e.get(k, "")))
                        if k in ("kinds", "extras"):
                            it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
                        if k in ("req_subject",) and e.get("req_path"):
                            it.setToolTip(e["req_path"])
                        if self._is_urgent(e):
                            it.setBackground(QColor(216, 19, 43, 70))
                        elif e.get("status") == "Done":
                            it.setBackground(QColor(46, 164, 79, 80))
                        elif e.get("status") == "Draft":
                            it.setBackground(QColor(120, 90, 20, 90))
                        t.setItem(i, c, it)
                t.verticalHeader().setDefaultSectionSize(54)
                if not getattr(t, "_lazy_hooked", False):
                    t._lazy_hooked = True
                    t.verticalScrollBar().valueChanged.connect(lambda _v=0, k_=kind: self._lazy_fill(k_))
                self._lazy_fill(kind, 0)
                QTimer.singleShot(0, lambda k_=kind: self._lazy_fill(k_))
                if 0 <= keep_row < len(ents):
                    t.selectRow(keep_row)
                self._rebuild_tiles(kind)
            self._rebuild_changes()
            for k_, b_ in getattr(self, "_done_btns", {}).items():
                g_ = self._lgroup.get(k_)
                b_.setText("Reopen this house" if (g_ and g_ in self._done_houses(k_)) else "\u2713  Mark completed")
            self._rebuild_areas()
            self._rebuild_companies()
            self._update_banners()
            self._apply_scale()
            self._update_selbar()
        finally:
            self._busy = False
        self.update_mail()

    # called when an issue goes out
    def log_issue(self, gi, changes, first, sent):
        today = datetime.date.today().isoformat()
        for name, rows in gi:
            items = [r for r in rows if first or changes.get(id(r)) in ("new", "revised")]
            pend = next((e for e in self.log if e.get("group") == name and not e.get("sent_date")), None)
            if not items and pend is None:
                continue
            if pend is None:
                pend = {k: "" for k in LOGK}
                pend.update({"group": name, "type": "Issue" if first else "Change", "req_path": "", "sent_path": "", "drawings": ""})
                self.log.append(pend)
            done = sum(1 for e in self.log if e.get("group") == name and e.get("sent_date"))
            if not pend.get("rev"):
                pend["rev"] = str(done)
            by = Counter(r.get("by") for r in items if r.get("by")).most_common(1)
            if not pend.get("by") and by:
                pend["by"] = by[0][0]
            if not pend.get("by_name"):
                pend["by_name"] = self.info.get("to", "")
            if not pend.get("by_email"):
                pend["by_email"] = self.info.get("email", "")
            pend["drawings"] = "; ".join("%s Rev %s" % (r.get("no") or r.get("title", ""), r.get("rev") or "-") for r in items)
            if not pend.get("text") or pend["text"] == "New order":
                parts = ["%s %s" % (r.get("no") or r.get("title", ""), self._what(r)) for r in items if r.get("comment") or r.get("by") or self.rev_items(r)]
                pend["text"] = (pend.get("text") or "") + ("; ".join(parts) if parts else ("Drawings issued" if first else "Drawings revised"))
            pend["date"] = today
            if sent:
                pend["sent_date"], pend["sent_to"], pend["sent_subject"], pend["sent_path"] = today, sent["to"], sent["subject"], sent.get("path", "")
                if sent.get("path"):
                    pend["sent_subject"] = "%s  (%s)" % (sent["subject"], os.path.basename(sent["path"]))
            else:
                pend["sent_date"] = today
            pend["status"] = "Final"
        self.refresh_log()

    # ----- the log as it prints (the layout of the register you use now) -----
    def log_html(self, e_, td, th, RED, only=None):
        ents_all = [x for x in self.log if only is None or self.log_kind(x) == only]
        if not ents_all:
            return ""
        out = ['<h3 style="color:%s;margin-bottom:3px;">%s</h3>' % (RED, {"Order": "Orders", "Change": "Client changes"}.get(only, "Orders and revisions"))]
        names = [g["name"] for g in self.groups] + sorted({x.get("group") for x in self.log} - {g["name"] for g in self.groups})
        body = ""
        for name in names:
            ents = [x for x in ents_all if x.get("group") == name]
            ents.sort(key=lambda x: (x.get("sent_date") or "9999", x.get("date", "")))
            for x in ents:
                head = ("New order" if x.get("type") == "Order" else "Change on" if x.get("type") == "Change" else "Issue") 
                txt = x.get("text", "")
                first = '<b>%s</b>' % e_(txt) if x.get("type") == "Order" else '<b><font color="#C00000">%s</font> %s</b>' % (e_(head), e_(txt)) if x.get("type") == "Change" else '<b>%s</b>' % e_(txt)
                if x.get("order"):
                    first += ' &nbsp;<b>[Order no. %s]</b>' % e_(x["order"])
                lines = [first]
                if x.get("drawings"):
                    lines.append('<font color="#555555">Drawings: %s</font>' % e_(x["drawings"]))
                if x.get("req_subject") or x.get("by"):
                    lines.append('<font color="#1E8CC8">Request%s: %s%s%s</font>' % (" (%s)" % e_(x["by"]) if x.get("by") else "", e_(x.get("req_subject", "")),
                                 " (date received %s)" % e_(short_date(x["req_date"])) if x.get("req_date") else "", " " + e_(x["req_from"].split("<")[0].strip()) if x.get("req_from") else ""))
                if x.get("by_name") or x.get("by_email"):
                    lines.append('<font color="#1E8CC8">%s%s</font>' % (e_(x.get("by_name", "")), ("<br>" + e_(x["by_email"])) if x.get("by_email") else ""))
                if x.get("sent_date"):
                    lines.append('<font color="#1E9C5A">email sent: %s %s</font>' % (e_(x.get("sent_subject", "")), e_(short_date(x["sent_date"]))))
                left = '<b>%s</b>' % e_(name)
                if x.get("status"):
                    left += '<br><font color="#1E9C5A"><b>%s</b></font>' % e_(x["status"].lower())
                if x.get("sent_to"):
                    left += '<br><font size="1">sent to %s</font>' % e_(x["sent_to"])
                body += "<tr>%s%s%s%s</tr>" % (td(left), td("<br>".join(lines)), td("<b>%s</b>" % e_(x.get("rev", "")), "center"), td(e_(short_date(x.get("sent_date") or x.get("date", ""))), "center"))
        out.append('<table width="100%%" border="0.6" cellspacing="0" style="font-size:8.5pt;"><tr>%s</tr>%s</table>' %
                   ("".join((th("House / block", 20), th("Description", 60), th("Rev", 6), th("Date", 14))), body))
        return "".join(out)


class MailMixin:
    def _M(self):
        return sys.modules[type(self.host).__module__]

    def design_png(self, dark=False):
        """The MCP logo as PNG bytes with a transparent background: black and red (for light mode, the default) or white and red (dark=True)."""
        import base64
        M = self._M()
        raw = base64.b64decode(M.LOGO_B64)
        if dark:
            return raw
        from PySide6.QtCore import QBuffer, QIODevice
        from PySide6.QtGui import QColor, QImage
        im = QImage.fromData(raw, "PNG").convertToFormat(QImage.Format.Format_ARGB32)
        for y in range(im.height()):
            for x in range(im.width()):
                c = im.pixelColor(x, y)
                if c.alpha() and c.red() > 200 and c.green() > 200 and c.blue() > 200:
                    im.setPixelColor(x, y, QColor(17, 17, 17, c.alpha()))
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        im.save(buf, "PNG")
        return bytes(buf.data())

    def show_corners(self, view, html_text):
        """Show the preview in a QTextBrowser, adding the little corner pictures that make the cards rounded."""
        import mail_design
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QImage, QTextDocument
        for name, png in mail_design.preview_resources():
            view.document().addResource(QTextDocument.ResourceType.ImageResource, QUrl(name), QImage.fromData(png))
        if self.sig_picture_on():
            try:
                view.document().addResource(QTextDocument.ResourceType.ImageResource, QUrl("cid:mcpsig"), QImage.fromData(self.sig_bytes()))
            except Exception:
                pass
        view._corner_html = html_text
        self._fit_sig(view)
        if not getattr(view, "_sig_fit_on", False):
            view._sig_fit_on = True
            from PySide6.QtCore import QObject, QEvent, QTimer
            page = self

            class _F(QObject):
                def eventFilter(s, o, e):
                    if e.type() == QEvent.Type.Resize and getattr(view, "_corner_html", None):
                        if not hasattr(view, "_sig_t"):
                            view._sig_t = QTimer(view)
                            view._sig_t.setSingleShot(True)
                            view._sig_t.timeout.connect(lambda: page._fit_sig(view))
                        view._sig_t.start(120)
                    return False
            view._sig_f = _F(view)
            view.viewport().installEventFilter(view._sig_f)

    def _fit_sig(self, view):
        """Make the signature banner as wide as the cards (it follows the preview width)."""
        h = view._corner_html
        if 'alt="Signature"' in h:
            w = max(260, view.viewport().width() - 32)
            if w < 420:
                # a small window (like a phone): plain readable text instead of the picture
                import re, html as _h
                import sig_banner
                lt = sig_banner.link_text(self._M().SETTINGS)
                card = ('<table width="100%%" cellpadding="12" cellspacing="0" bgcolor="#F1F1F1"><tr><td>'
                        '<span style="font-size:15pt;font-weight:700;color:#111111;">%s</span><br>'
                        '<span style="font-size:10pt;font-weight:700;color:#D1121F;">%s</span><br><br>'
                        '<span style="font-size:11pt;color:#111111;">%s<br>%s<br>www.mcparchitecture.co.za</span></td></tr></table>'
                        % (_h.escape(lt["name"]), _h.escape(lt["role"]), _h.escape(lt["phone"]), _h.escape(lt["email"])))
                h = re.sub(r'<img src="cid:mcpsig"[^>]*>', lambda m_: card, h, count=1)
            else:
                h = h.replace('width="600" alt="Signature"', 'width="%d" alt="Signature"' % w)
        sb = view.verticalScrollBar().value()
        view.setHtml(h)
        view.verticalScrollBar().setValue(sb)

    def sig_picture_on(self):
        try:
            import sig_banner
            return sig_banner.available(self._M().SETTINGS)
        except Exception:
            return False

    def sig_parts(self):
        import sig_banner
        if not hasattr(self, "_sig_cache") or self._sig_cache[0] != str(self._sig_key()):
            rows, jp = sig_banner.slices(self._M().SETTINGS)
            self._sig_cache = (str(self._sig_key()), rows, jp)
        return self._sig_cache[1], sig_banner.link_text(self._M().SETTINGS)

    def _sig_key(self):
        S = self._M().SETTINGS
        return tuple(str(S.get(k, "")) for k in ("sig_name", "sig_role", "sig_phone", "sig_email", "mail_address", "sig_photo"))

    def sig_bytes(self):
        import sig_banner
        return sig_banner.jpeg_bytes(self._M().SETTINGS)

    def design_html(self, subject, body, src="cid:mcplogo", attached="", both=False, preview=False, pics=None):
        import mail_design
        return mail_design.build(subject, body, pics=pics, logo_src=src, logo_dark_src=("cid:mcplogod" if both else ""), preview=preview, attached=attached,
                                 company=self._M().SETTINGS.get("sig_company") or "MCP Architecture & Interiors", sig_src=("cid:mcpsig" if self.sig_picture_on() else ""),
                                 sig_parts=(self.sig_parts() if (both and self.sig_picture_on()) else None))

    def designed_on(self):
        try:
            return bool(self._M().SETTINGS.get("mail_designed", True))
        except Exception:
            return True

    def show_design(self, subject, body, attached="", pics=None):
        """A window showing the designed email."""
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QImage, QTextDocument
        from PySide6.QtWidgets import QTextBrowser
        d = QDialog(self)
        d.setWindowTitle("How the designed email will look")
        d.resize(760, 860)
        v = QVBoxLayout(d)
        tb = QTextBrowser()
        img = QImage.fromData(self.design_png())
        tb.document().addResource(QTextDocument.ResourceType.ImageResource, QUrl("cid:mcplogo"), img)
        for i, pc in enumerate(pics or []):
            tb.document().addResource(QTextDocument.ResourceType.ImageResource, QUrl("cid:mcppic%d" % i), QImage.fromData(pc["bytes"]))
        self.show_corners(tb, self.design_html(subject, body, attached=attached, preview=True, pics=pic_srcs(pics or []) or None))
        v.addWidget(tb, 1)
        v.addWidget(QLabel("This is a preview. The email arrives in light or dark mode to match the person's mail program."))
        b = QPushButton("Close")
        b.clicked.connect(d.accept)
        v.addWidget(b)
        d.exec()

    def preview_email(self):
        """Show the email as the client will get it, and let the person change anything before it is sent."""
        subj, body = self._mail_parts()
        d = EmailPreviewDialog(self, self.info.get("email", ""), self.info.get("cc", ""), subj, body, self.att_lbl.text())
        if d.exec():
            to, cc, subj, body = d.values()
            self.info["email"], self.info["cc"] = to, cc
            if "email" in self.f:
                self.f["email"].setText(to)
            if "cc" in self.f:
                self.f["cc"].setText(cc)
            self._mail_setting = True
            try:
                self.mail.setPlainText(("Subject: %s\n\n" % subj if subj else "") + body)
            finally:
                self._mail_setting = False
            self._mail_manual = True
            try:
                self._M().SETTINGS["mail_designed"] = bool(d.design_chk.isChecked())
            except Exception:
                pass

    def my_signature(self):
        M = self._M()
        if not hasattr(M, "SETTINGS"):
            return None
        r = SignatureDialog(M, self).exec()
        if r:
            self._mail_manual = False
            self.write_mail()
            self._sync_issuer()
        return r

    def send_accounts(self):
        """[(label, account or None)]: the main account of the program and every other account of the Mail tab (Gmail or other), to choose what the register is sent from."""
        S = self._M().SETTINGS
        out = []
        main = str(S.get("mail_address") or S.get("smtp_from") or S.get("smtp_user") or "")
        out.append(("%s (main account)" % main if main else "Main account", None))
        for a in S.get("mail_accounts") or []:
            ad = str(a.get("address") or "")
            if ad and ad.lower() != main.lower():
                out.append(("%s%s" % (ad, "" if a.get("kind") != "imap" else "  (other email)"), a))
        return out

    def account_view(self, acct):
        if not acct:
            return self._M().SETTINGS
        import ui_extras
        return ui_extras.MailAcct(self._M().SETTINGS, acct)

    def email_account(self):
        M = self._M()
        if not hasattr(M, "SETTINGS"):
            return None
        d = AccountDialog(M, self)
        _KEEP.append(d)          # a sign-in thread may still answer after the window is closed: never let the window be deleted under it
        del _KEEP[:-3]
        return d.exec()

    def send_mail(self):
        gi = self.groups_in_issue()
        if not gi:
            QMessageBox.information(self, "Drawing register", "Tick the drawings that go in this issue first.")
            return
        S = self._M().SETTINGS
        if not mail_ready(S) and not S.get("mail_accounts"):
            QMessageBox.information(self, "Drawing register", "First choose the email you send from (Gmail or Outlook) and sign in.")
            self.email_account()
            if not mail_ready(S):
                return
        try:
            import contacts
            contacts.refresh_async(self._M())
        except Exception:
            pass
        if not signature_text(S) and not getattr(self, "_sig_asked", False):
            self._sig_asked = True
            if QMessageBox.question(self, "Drawing register", "Your name and details are not set up for the bottom of the email yet. Set up your signature now?") == QMessageBox.StandardButton.Yes:
                self.my_signature()
        if not getattr(self, "_mail_manual", False):
            self.write_mail()
        subj, body = self._mail_parts()
        tmp = tempfile.mkdtemp()
        pdf = os.path.join(tmp, re.sub(r'[\\/:*?"<>|]+', "-", "Drawing register - %s - revision %s.pdf" % (self.project_name(), self.info["issue_no"] or "0")))
        self.write_pdf(pdf)
        idx_pdf = os.path.join(tmp, re.sub(r'[\\/:*?"<>|]+', "-", "Sheet index - %s - revision %s.pdf" % (self.project_name(), self.info["issue_no"] or "0")))
        try:
            self.write_index_pdf(idx_pdf)
        except Exception:
            idx_pdf = None
        seen, drawings = set(), []
        for _n, rows in gi:
            for r in rows:
                p = r.get("path")
                if p and os.path.exists(p) and p not in seen:
                    seen.add(p)
                    drawings.append(p)
        dlg = SendDialog(self, subj, body, pdf, drawings, idx_pdf)
        if not dlg.exec():
            return
        S = self.account_view(dlg.from_box.currentData())           # the account chosen in 'Send from' (the register used to always send from the main account)
        try:
            self._M().SETTINGS["register_from"] = dlg.from_box.currentText()
        except Exception:
            pass
        if not mail_ready(S):
            QMessageBox.warning(self, "Drawing register", "That account cannot send yet. Check its sign-in or mail server settings (Mail tab, or Email account...).")
            return
        frm = S.get("mail_address") or S.get("smtp_from") or S.get("smtp_user")
        to, cc = addresses(dlg.to.text()), addresses(dlg.cc.text())
        parts = [p for p in dlg.parts() if p] or [[]]
        n = len(parts)
        msgs = []
        for i, files in enumerate(parts):
            m = EmailMessage()
            m["From"], m["To"] = frm, ", ".join(to)
            m["Subject"] = dlg.sub.text().strip() + ((" (part %d of %d)" % (i + 1, n)) if n > 1 else "")
            if cc:
                m["Cc"] = ", ".join(cc)
            if i == 0:
                m.set_content((("This issue is sent in %d emails because of the size. This is part 1.\n\n" % n) if n > 1 else "") + dlg.body.toPlainText())
            else:
                m.set_content("Part %d of %d of the drawing issue for %s.\n\nIn this email:\n%s\n" % (i + 1, n, self.project_name(), "\n".join("  - " + os.path.basename(p) for p in files)))
            _mp = list(getattr(self, "mail_pics", []))
            if i == 0 and (dlg.design_chk.isChecked() or _mp):
                try:
                    note = ("This issue is sent in %d emails because of the size. This is part 1." % n) if n > 1 else ""
                    m.add_alternative(self.design_html(dlg.sub.text().strip(), dlg.body.toPlainText(), attached=note, both=True, pics=pic_srcs(_mp)), subtype="html")
                    attach_pics(m, _mp)
                    m.get_payload()[1].add_related(self.design_png(), maintype="image", subtype="png", cid="<mcplogo>", filename="mcp-logo.png", disposition="inline")
                    m.get_payload()[1].add_related(self.design_png(True), maintype="image", subtype="png", cid="<mcplogod>", filename="mcp-logo-dark.png", disposition="inline")
                    if self.sig_picture_on():
                        self.sig_parts()
                        for _i, _b in enumerate(self._sig_cache[2]):
                            m.get_payload()[1].add_related(_b, maintype="image", subtype="jpeg", cid="<mcpsig%d>" % _i, filename="signature%d.jpg" % _i, disposition="inline")
                except Exception:
                    pass
            for p in files:
                import mimetypes
                _mt = (mimetypes.guess_type(p)[0] or "application/octet-stream") if not p.lower().endswith(".pdf") else "application/pdf"
                _main, _sub = (_mt.split("/", 1) + ["octet-stream"])[:2]
                with open(p, "rb") as f:
                    m.add_attachment(f.read(), maintype=_main, subtype=_sub,
                                     filename=re.sub(r"^\d+_\d+_", "", os.path.basename(p)))
            msgs.append(m)
        bcc_me = bool(S.get("smtp_bcc_me", True))
        self._M().SETTINGS["mail_designed"] = bool(dlg.design_chk.isChecked())
        self._M().save_settings()
        self.info["email"], self.info["cc"] = dlg.to.text().strip(), dlg.cc.text().strip()
        self._sending = {"to": ", ".join(to + cc), "subject": dlg.sub.text().strip(), "msg": msgs[0], "body": dlg.body.toPlainText(),
                         "cc": ", ".join(cc), "to_only": ", ".join(to), "emails": n,
                         "files": [os.path.basename(p) for fl in parts for p in fl], "designed": bool(dlg.design_chk.isChecked() or getattr(self, "mail_pics", None))}
        self.count.setText("Sending %d email%s..." % (n, "s" if n > 1 else ""))
        self._lock(True)
        self._send_progress(1, "Getting the email ready...")

        def work():
            done = 0
            try:
                for m in msgs:
                    def cb(frac, label="Sending", _d=done):
                        self.send_prog.emit(int(max(1, min(99, ((_d + max(0.0, min(1.0, frac))) / n) * 100))),
                                            "%s%s" % ((("Email %d of %d: " % (_d + 1, n)) if n > 1 else ""), label))
                    deliver(S, m, bcc_me and done == 0, progress=cb)
                    done += 1
                self.mail_done.emit(True, "")
            except Exception as e:
                self.mail_done.emit(False, ("Email %d of %d failed (%d already sent): " % (done + 1, n, done) if n > 1 else "") + str(e))
        threading.Thread(target=work, daemon=True).start()

    @staticmethod
    def _send_with_bcc(cfg, m, rcpts, progress=None):
        host, port, sec = cfg["smtp_host"], int(cfg["smtp_port"]), cfg["smtp_security"]
        ctx = ssl.create_default_context()
        s = smtplib.SMTP_SSL(host, port, context=ctx, timeout=90) if sec == "SSL" else smtplib.SMTP(host, port, timeout=90)
        try:
            if sec != "SSL":
                s.ehlo()
                if sec == "STARTTLS":
                    s.starttls(context=ctx)
                    s.ehlo()
            if cfg.get("smtp_user"):
                s.login(cfg["smtp_user"], cfg.get("smtp_pass", ""))
            _chunked(s, progress)
            s.send_message(m, to_addrs=rcpts)
        finally:
            try:
                s.quit()
            except Exception:
                pass

    def _send_progress(self, pct, text):
        b = self.send_bar
        b.show()
        b.setStyleSheet("QProgressBar{border:1px solid #555;border-radius:6px;text-align:center;font-weight:700;}QProgressBar::chunk{background:#c0182c;border-radius:5px;}")
        b.setValue(pct)
        b.setFormat("%s  %d%%" % (text, pct))

    def _mail_finished(self, ok, err):
        self._lock(False)
        s = getattr(self, "_sending", None)
        b = self.send_bar
        b.show()
        if ok and s:
            b.setStyleSheet("QProgressBar{border:1px solid #555;border-radius:6px;text-align:center;font-weight:700;}QProgressBar::chunk{background:#2e9e5b;border-radius:5px;}")
            b.setValue(100)
            b.setFormat("\u2713 Sent to %s" % s["to"])
        else:
            b.setStyleSheet("QProgressBar{border:1px solid #555;border-radius:6px;text-align:center;font-weight:700;}QProgressBar::chunk{background:#b8860b;border-radius:5px;}")
            b.setFormat("Not sent")
        if not ok or not s:
            self.count.setText("Not sent")
            QMessageBox.warning(self, "Drawing register", "The email was not sent: %s\n\nCheck the account (Email account...) and the addresses." % err)
            return
        path = ""
        try:
            M = sys.modules[type(self.host).__module__]
            d = os.path.join(M._user_data_dir(), "register_sent")
            os.makedirs(d, exist_ok=True)
            path = os.path.join(d, "%s - %s.eml" % (datetime.datetime.now().strftime("%Y-%m-%d %H%M"), re.sub(r'[\\/:*?"<>|]+', "-", s["subject"])[:80]))
            with open(path, "wb") as f:
                f.write(bytes(s["msg"]))
        except Exception:
            path = ""
        self.count.setText("Sent to %s" % s["to"])
        try:
            self.mail_pics.clear()
            self.mail_strip.refresh()
        except Exception:
            pass
        self.mark_issued(sent={"to": s["to"], "subject": s["subject"], "path": path, "body": s.get("body", ""), "cc": s.get("cc", ""),
                               "files": s.get("files", []), "emails": s.get("emails", 1)}, ask=False)
        QMessageBox.information(self, "Drawing register", "Sent to %s.\nThe issue is recorded in the log; a copy of the email is saved with it." % s["to"])
