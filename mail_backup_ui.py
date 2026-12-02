"""The 'Back up and restore email' window of the Mail tab, and the automatic backup that runs by itself in the background."""
import datetime
import os
import threading

from PySide6.QtCore import Qt, Signal, QObject, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMessageBox, QProgressBar, QPushButton, QVBoxLayout)

import mail_backup as MB


def default_dir():
    return os.path.join(os.path.expanduser("~"), "Documents", "MCP Mail Backup")


def backup_dir(G):
    return G.get("mail_backup_dir") or default_dir()


def _mb(n):
    return "%.1f GB" % (n / 2 ** 30) if n > 2 ** 30 else "%.0f MB" % (n / 2 ** 20)


def _when(m):
    if not m:
        return "never backed up"
    return "last backup %s: %d emails, %s" % (datetime.datetime.fromtimestamp(m["when"]).strftime("%d %b %Y %H:%M"), m.get("count", 0), _mb(m.get("size", 0)))


class _Sig(QObject):
    prog = Signal(str, int, int)
    done = Signal(str)


class BackupDialog(QDialog):
    def __init__(self, page):
        super().__init__(page)
        from ui_extras import MailAcct
        self.page, self.G, self.MailAcct = page, page.G, MailAcct
        self.setWindowTitle("Back up and restore email")
        self.resize(720, 560)
        self.cancel_flag = False
        self.busy = False
        self.sig = _Sig()
        self.sig.prog.connect(self._prog)
        self.sig.done.connect(self._done)
        v = QVBoxLayout(self)
        t = QLabel("<b>Back up your email</b><br>Every email of an account is saved as a normal file, together with its labels, folders, colours, read and starred marks. "
                   "If something ever happens to the program or the mailbox, <b>Restore</b> puts everything back as it was. The first backup takes a while "
                   "(a big mailbox can take an hour or more, you can keep working); after that only new email is added.")
        t.setWordWrap(True)
        v.addWidget(t)
        r = QHBoxLayout()
        r.addWidget(QLabel("Save backups in:"))
        self.dir = QLineEdit(backup_dir(self.G))
        self.dir.setReadOnly(True)
        r.addWidget(self.dir, 1)
        b = QPushButton("Choose folder...")
        b.clicked.connect(self._choose)
        r.addWidget(b)
        o = QPushButton("Open")
        o.clicked.connect(lambda: (os.makedirs(self.dir.text(), exist_ok=True), QDesktopServices.openUrl(QUrl.fromLocalFile(self.dir.text()))))
        r.addWidget(o)
        v.addLayout(r)
        tip = QLabel("Tip: choose a folder on another drive (an external disk or a synced cloud folder), so the backup survives if this computer fails.")
        tip.setWordWrap(True)
        tip.setStyleSheet("color:#8a9099;")
        v.addWidget(tip)
        self.lst = QListWidget()
        v.addWidget(self.lst, 1)
        a = QHBoxLayout()
        a.addWidget(QLabel("Back up by itself:"))
        self.auto = QComboBox()
        for txt, d in (("Off", 0), ("Every day", 1), ("Every week", 7)):
            self.auto.addItem(txt, d)
        cur = int(self.G.get("mail_backup_auto") or 0)
        self.auto.setCurrentIndex({0: 0, 1: 1, 7: 2}.get(cur, 0))
        self.auto.currentIndexChanged.connect(self._auto)
        a.addWidget(self.auto)
        a.addWidget(QLabel("(while the program is open)"))
        a.addStretch(1)
        v.addLayout(a)
        self.skip = QCheckBox("When restoring, skip emails that are still in the account (no doubles)")
        self.skip.setChecked(True)
        v.addWidget(self.skip)
        self.bar = QProgressBar()
        self.bar.setVisible(False)
        v.addWidget(self.bar)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        h = QHBoxLayout()
        self.b_back = QPushButton("Back up ticked accounts now")
        self.b_back.clicked.connect(self._backup)
        self.b_rest = QPushButton("Restore the selected account...")
        self.b_rest.clicked.connect(self._restore)
        self.b_stop = QPushButton("Stop")
        self.b_stop.clicked.connect(self._stop)
        self.b_stop.setVisible(False)
        c = QPushButton("Close")
        c.clicked.connect(self.close)
        for w in (self.b_back, self.b_rest, self.b_stop):
            h.addWidget(w)
        h.addStretch(1)
        h.addWidget(c)
        v.addLayout(h)
        self._fill()

    # ---- list
    def _fill(self):
        self.lst.clear()
        for a in self.page._accounts():
            addr = a.get("address")
            if not addr:
                continue
            it = QListWidgetItem("%s   -   %s" % (addr, _when(MB.info(self.dir.text(), addr))))
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked)
            it.setData(Qt.ItemDataRole.UserRole, addr)
            self.lst.addItem(it)
        if self.lst.count():
            self.lst.setCurrentRow(0)

    def _choose(self):
        p = QFileDialog.getExistingDirectory(self, "Folder for the email backups", self.dir.text())
        if p:
            self.dir.setText(p)
            self.G["mail_backup_dir"] = p
            self.page.get_M().save_settings()
            self._fill()

    def _auto(self):
        self.G["mail_backup_dir"] = self.dir.text()
        self.G["mail_backup_auto"] = int(self.auto.currentData() or 0)
        self.page.get_M().save_settings()

    def _acct(self, addr):
        for a in self.page._accounts():
            if a.get("address") == addr:
                return a
        return None

    # ---- work
    def _lock(self, on):
        self.busy = on
        for w in (self.b_back, self.b_rest, self.auto, self.lst):
            w.setEnabled(not on)
        self.b_stop.setVisible(on)
        self.bar.setVisible(on)
        if on:
            self.bar.setRange(0, 0)

    def _prog(self, text, a, b):
        self.status.setText(text)
        if b:
            self.bar.setRange(0, b)
            self.bar.setValue(min(a, b))
        else:
            self.bar.setRange(0, 0)

    def _done(self, text):
        self._lock(False)
        self.status.setText(text)
        self._fill()
        try:
            self.page.get_M().save_settings()
        except Exception:
            pass

    def _stop(self):
        self.cancel_flag = True
        self.status.setText("Stopping...")

    def _run(self, job, label):
        self.cancel_flag = False
        self._lock(True)

        def work():
            msgs = []
            try:
                msgs = job()
            except MB.Cancelled:
                msgs = ["Stopped. Press the button again to carry on where it stopped."]
            except Exception as e:
                msgs = ["It stopped: %s" % e]
            self.sig.done.emit("\n".join(msgs) if msgs else "Done.")
        threading.Thread(target=work, daemon=True).start()

    def _backup(self):
        addrs = [self.lst.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.lst.count()) if self.lst.item(i).checkState() == Qt.CheckState.Checked]
        if not addrs:
            self.status.setText("Tick at least one account.")
            return
        root = self.dir.text()
        self.G["mail_backup_dir"] = root
        os.makedirs(root, exist_ok=True)

        def job():
            out = []
            for ad in addrs:
                S = self.MailAcct(self.G, self._acct(ad))
                self.sig.prog.emit("%s: starting..." % ad, 0, 0)
                m = MB.backup(S, root, lambda t, a, b, ad=ad: self.sig.prog.emit("%s: %s" % (ad, t), a, b), lambda: self.cancel_flag)
                out.append("%s: backed up. %d emails in the backup (%d new)%s" % (ad, m["count"], m.get("new", 0), (", %d could not be read" % len(m["errors"])) if m.get("errors") else ""))
            return out
        self._run(job, "backup")

    def _restore(self):
        it = self.lst.currentItem()
        if it is None:
            return
        ad = it.data(Qt.ItemDataRole.UserRole)
        root = self.dir.text()
        m = MB.info(root, ad)
        if not m:
            self.status.setText("There is no backup of %s in that folder yet." % ad)
            return
        if QMessageBox.question(self, "Restore", "Put the %d backed-up emails of %s back, with their labels, folders and colours?\n\n"
                                "Emails that are still in the account are %s. This can take a long time for a big mailbox; you can stop it and carry on later." %
                                (m.get("count", 0), ad, "skipped" if self.skip.isChecked() else "added again (you will get doubles)")) != QMessageBox.StandardButton.Yes:
            return

        def job():
            S = self.MailAcct(self.G, self._acct(ad))
            st = MB.restore(S, root, lambda t, a, b: self.sig.prog.emit("%s: %s" % (ad, t), a, b), lambda: self.cancel_flag, self.skip.isChecked())
            out = ["%s: restored. %d emails put back, %d were already there." % (ad, st["added"], st["skipped"])]
            if st["big"]:
                out.append("%d emails were too big for Gmail's upload; they are in the backup folder as .eml files (open them in a mail program and drag them in)." % len(st["big"]))
            if st["failed"]:
                out.append("%d emails could not be put back (first: %s)." % (len(st["failed"]), st["failed"][0][:160]))
            return out
        self._run(job, "restore")

    def closeEvent(self, e):
        if self.busy:
            self.cancel_flag = True
        super().closeEvent(e)


def open_dialog(page):
    BackupDialog(page).exec()


# ---- automatic backup
_AUTO = {"on": False}


def auto_check(page):
    """Called by the program every few hours: backs up the accounts that are due, quietly, in the background."""
    G = page.G
    days = int(G.get("mail_backup_auto") or 0)
    root = G.get("mail_backup_dir")
    if not days or not root or _AUTO["on"]:
        return
    from ui_extras import MailAcct
    todo = [a for a in page._accounts() if a.get("address") and MB.due(root, a["address"], days)]
    if not todo:
        return
    _AUTO["on"] = True

    def work():
        try:
            for a in todo:
                try:
                    MB.backup(MailAcct(G, a), root, lambda t, x, y: None, lambda: False)
                except Exception:
                    pass
        finally:
            _AUTO["on"] = False
    threading.Thread(target=work, daemon=True).start()
