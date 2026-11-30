"""Send feedback to Mouton from inside the program: a bug report or a feature request, with a list of what you already sent.

It goes by the email account set up in the Mail tab (nothing else to type). A bug report can carry the technical file (logs, version, what was
clicked last; no passwords or keys). Mouton answers by email, including whether a request can be done."""
import os
import time
from email.message import EmailMessage
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QTabWidget, QVBoxLayout, QWidget, QCheckBox, QListWidget

TO = "info@mcparchitecture.co.za"
KINDS = (("bug", "Something is wrong (bug)"), ("feature", "I would like a new feature"), ("improve", "Something could work better"))


def _sender(win):
    mp = getattr(win, "mail_page", None)
    try:
        if mp is not None and mp.ready():
            return mp.S
    except Exception:
        pass
    return None


def build_message(kind, title, body, me, version, tab, system, attach_path=""):
    m = EmailMessage()
    tag = {"bug": "Bug", "feature": "Feature request", "improve": "Improvement"}.get(kind, "Feedback")
    m["From"], m["To"], m["Subject"] = me, TO, "[%s] %s" % (tag, title)
    if me:
        m["Reply-To"] = me
    m.set_content("%s\n\n--\nFrom: %s\nVersion: %s\nOpen tab: %s\nSystem: %s\nSent: %s\n" % (body, me or "(no email set up)", version, tab, system, time.strftime("%Y-%m-%d %H:%M")))
    if attach_path and os.path.exists(attach_path):
        with open(attach_path, "rb") as f:
            m.add_attachment(f.read(), maintype="application", subtype="zip", filename=os.path.basename(attach_path))
    return m


class FeedbackDialog(QDialog):
    def __init__(self, win, settings, make_report, save_settings, version="", system=""):
        super().__init__(win)
        self.win, self.S, self.make_report, self.save, self.version, self.system = win, settings, make_report, save_settings, version, system
        self.setWindowTitle("Send feedback to Mouton")
        self.resize(640, 560)
        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        lay.addWidget(tabs)
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(QLabel("Tell me what is wrong or what you would like. I read every one and answer by email, including whether it can be done."))
        self.kind = QComboBox()
        for k, n in KINDS:
            self.kind.addItem(n, k)
        v.addWidget(self.kind)
        self.title = QLineEdit()
        self.title.setPlaceholderText("In a few words (for example: 'Reply moves the email to Sent')")
        v.addWidget(self.title)
        self.body = QPlainTextEdit()
        self.body.setPlaceholderText("What did you do, what did you expect, what happened instead? For a new feature: what should it do and why would it help?")
        v.addWidget(self.body, 1)
        self.tech = QCheckBox("Include the technical report (logs and version, no passwords or keys) - helps me find a bug quickly")
        self.tech.setChecked(True)
        v.addWidget(self.tech)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        row = QHBoxLayout()
        row.addStretch(1)
        self.send_btn = QPushButton("Send to Mouton")
        self.send_btn.clicked.connect(self.send)
        row.addWidget(self.send_btn)
        v.addLayout(row)
        tabs.addTab(w, "New")
        h = QWidget()
        hv = QVBoxLayout(h)
        hv.addWidget(QLabel("What you have sent. My answer (done, planned, not possible) comes to your email."))
        self.hist = QListWidget()
        hv.addWidget(self.hist, 1)
        tabs.addTab(h, "Sent so far")
        self.fill_hist()

    def fill_hist(self):
        self.hist.clear()
        for r in reversed(self.S.get("feedback_log") or []):
            self.hist.addItem("%s   %s   %s" % (r.get("when", ""), {"bug": "Bug", "feature": "Feature", "improve": "Improve"}.get(r.get("kind"), ""), r.get("title", "")))

    def send(self):
        title, body = self.title.text().strip(), self.body.toPlainText().strip()
        if not title or not body:
            self.status.setText("Please fill in both the few words and the details.")
            return
        kind = self.kind.currentData()
        path = ""
        if self.tech.isChecked() or kind == "bug":
            try:
                path = self.make_report("%s: %s" % (kind, title), self.win) if self.tech.isChecked() else ""
            except Exception:
                path = ""
        S = _sender(self.win)
        tab = ""
        try:
            tab = self.win.main_tabs.tabText(self.win.main_tabs.currentIndex())
        except Exception:
            pass
        me = str((S or {}).get("mail_address") or "")
        msg = build_message(kind, title, body, me, self.version, tab, self.system, path)
        entry = {"when": time.strftime("%Y-%m-%d %H:%M"), "kind": kind, "title": title, "body": body}
        if S is None:
            self.status.setText("The Mail tab has no account set up, so I saved it for you to send by email.")
            self._fallback(msg, path, entry)
            return
        self.send_btn.setEnabled(False)
        self.status.setText("Sending...")
        mp = self.win.mail_page

        def work():
            from register_ext import deliver
            deliver(S, msg)
            return True

        def done(ok, err):
            self.send_btn.setEnabled(True)
            if err:
                self.status.setText("Not sent: %s" % err)
                return
            self.S.setdefault("feedback_log", []).append(entry)
            try:
                self.save()
            except Exception:
                pass
            self.fill_hist()
            self.title.clear()
            self.body.clear()
            self.status.setText("Sent. Thank you - I will answer by email.")
        mp.run(work, done)

    def _fallback(self, msg, path, entry):
        try:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            import urllib.parse as up
            QDesktopServices.openUrl(QUrl("mailto:%s?subject=%s&body=%s" % (TO, up.quote(msg["Subject"]), up.quote(entry["body"][:1500]))))
            if path:
                QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))
        except Exception:
            pass
        self.S.setdefault("feedback_log", []).append(entry)
        try:
            self.save()
        except Exception:
            pass
        self.fill_hist()
        if path:
            QMessageBox.information(self, "Feedback", "Attach this file to the email:\n%s" % path)
