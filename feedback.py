"""Send feedback to MCP Architecture from inside the program: a bug report or a feature request, with a list of what you already sent.

It goes by the email account set up in the Mail tab (nothing else to type). A bug report can carry the technical file (logs, version, what was
clicked last; no passwords or keys). Mouton answers by email, including whether a request can be done."""
import os
import time
from email.message import EmailMessage
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QFileDialog, QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QTabWidget, QVBoxLayout, QWidget, QCheckBox, QListWidget, QProgressBar

TO = "mouton@mcparchitecture.co.za"
KINDS = (("bug", "Something is wrong (bug)"), ("feature", "I would like a new feature"), ("improve", "Something could work better"))


def _sender(win):
    mp = getattr(win, "mail_page", None)
    try:
        if mp is not None and mp.ready():
            return mp.S
    except Exception:
        pass
    return None


class Mic:
    """Records from the computer's microphone (or the headset, whichever Windows has as its recording device) with Windows' own audio interface:
    nothing extra to install. The result is a small mono WAV file that goes with the email."""
    ALIAS = "mcpfeedbackrec"
    MAX_SECONDS = 300

    def __init__(self):
        self.on = False
        self.t0 = 0.0

    @staticmethod
    def available():
        return os.name == "nt"

    def mci(self, cmd):
        import ctypes
        buf = ctypes.create_unicode_buffer(256)
        rc = ctypes.windll.winmm.mciSendStringW(cmd, buf, 255, 0)
        if rc:
            eb = ctypes.create_unicode_buffer(256)
            ctypes.windll.winmm.mciGetErrorStringW(rc, eb, 255)
            raise RuntimeError(eb.value or "audio error %d" % rc)
        return buf.value

    def start(self):
        a = self.ALIAS
        try:
            self.mci("close %s" % a)
        except Exception:
            pass
        self.mci("open new type waveaudio alias %s" % a)
        try:
            self.mci("set %s time format ms bitspersample 16 channels 1 samplespersec 16000 format tag pcm" % a)
        except Exception:
            pass                                                  # the driver's own format is then used
        try:
            self.mci("record %s" % a)
        except Exception:
            try:
                self.mci("close %s" % a)
            except Exception:
                pass
            raise
        self.on, self.t0 = True, time.time()

    def stop(self, path):
        a = self.ALIAS
        self.on = False
        try:
            self.mci("stop %s" % a)
            self.mci('save %s "%s" wait' % (a, path))
        finally:
            try:
                self.mci("close %s" % a)
            except Exception:
                pass
        return os.path.exists(path) and os.path.getsize(path) > 100

    def play(self, path):
        a = "mcpfeedbackplay"
        try:
            self.mci("close %s" % a)
        except Exception:
            pass
        self.mci('open "%s" type waveaudio alias %s' % (path, a))
        self.mci("play %s" % a)


def build_message(kind, title, body, me, version, tab, system, attach_path="", pictures=(), voices=()):
    m = EmailMessage()
    tag = {"bug": "Bug", "feature": "Feature request", "improve": "Improvement"}.get(kind, "Feedback")
    m["From"], m["To"], m["Subject"] = me, TO, "[%s] %s" % (tag, title)
    if me:
        m["Reply-To"] = me
    m.set_content("%s\n\n--\nFrom: %s\nVersion: %s\nOpen tab: %s\nSystem: %s\nSent: %s\n" % (body, me or "(no email set up)", version, tab, system, time.strftime("%Y-%m-%d %H:%M")))
    if attach_path and os.path.exists(attach_path):
        with open(attach_path, "rb") as f:
            m.add_attachment(f.read(), maintype="application", subtype="zip", filename=os.path.basename(attach_path))
    for pth in voices or ():
        try:
            with open(pth, "rb") as f:
                m.add_attachment(f.read(), maintype="audio", subtype="wav", filename=os.path.basename(pth))
        except Exception:
            continue
    for pth in pictures or ():
        try:
            with open(pth, "rb") as f:
                data = f.read()
            ext = os.path.splitext(pth)[1].lower().lstrip(".") or "png"
            sub = "jpeg" if ext in ("jpg", "jpeg") else ext if ext in ("png", "gif", "webp", "bmp") else "png"
            m.add_attachment(data, maintype="image", subtype=sub, filename=os.path.basename(pth))
        except Exception:
            continue
    return m


class FeedbackDialog(QDialog):
    prog = Signal(int, str)

    def __init__(self, win, settings, make_report, save_settings, version="", system=""):
        super().__init__(win)
        self.win, self.S, self.make_report, self.save, self.version, self.system = win, settings, make_report, save_settings, version, system
        self.setWindowTitle("Send feedback to MCP Architecture")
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
        self.pics = []
        pr = QHBoxLayout()
        for txt, fn in (("Screenshot of the program", self.shot_window), ("Add a picture...", self.add_files), ("Paste a picture", self.paste_pic)):
            b_ = QPushButton(txt)
            b_.clicked.connect(fn)
            pr.addWidget(b_)
        pr.addStretch(1)
        v.addLayout(pr)
        self.voices = []
        self.mic = Mic()
        vr = QHBoxLayout()
        self.rec_btn = QPushButton("\u25cf Say it with my voice (microphone or headset)")
        self.rec_btn.setToolTip("Speak instead of typing: press, talk, press again. Windows uses the recording device you have set (the headset when it is plugged in). Up to 5 minutes.")
        self.rec_btn.clicked.connect(self.toggle_rec)
        vr.addWidget(self.rec_btn)
        self.play_btn = QPushButton("Play it back")
        self.play_btn.clicked.connect(self.play_voice)
        self.play_btn.setVisible(False)
        vr.addWidget(self.play_btn)
        vr.addStretch(1)
        v.addLayout(vr)
        self.rec_timer = QTimer(self)
        self.rec_timer.setInterval(500)
        self.rec_timer.timeout.connect(self._rec_tick)
        self.voicelist = QListWidget()
        self.voicelist.setMaximumHeight(50)
        self.voicelist.setToolTip("Double-click a recording to remove it")
        self.voicelist.itemDoubleClicked.connect(self.remove_voice)
        self.voicelist.setVisible(False)
        v.addWidget(self.voicelist)
        self.piclist = QListWidget()
        self.piclist.setMaximumHeight(70)
        self.piclist.setToolTip("Double-click a picture to remove it")
        self.piclist.itemDoubleClicked.connect(self.remove_pic)
        self.piclist.setVisible(False)
        v.addWidget(self.piclist)
        self.tech = QCheckBox("Include the technical report (logs and version, no passwords or keys) - helps me find a bug quickly")
        self.tech.setChecked(True)
        v.addWidget(self.tech)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(True)
        self.bar.setVisible(False)
        v.addWidget(self.bar)
        self.prog.connect(self._progress)
        row = QHBoxLayout()
        row.addStretch(1)
        self.send_btn = QPushButton("Send to MCP Architecture")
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

    def _tmp(self, ext="png"):
        import tempfile
        d = os.path.join(tempfile.gettempdir(), "mcp_feedback")
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, "screenshot_%s_%d.%s" % (time.strftime("%H%M%S"), len(self.pics) + 1, ext))

    def _add(self, path):
        self.pics.append(path)
        self.piclist.addItem(os.path.basename(path))
        self.piclist.setVisible(True)
        self.status.setText("%d picture%s will be sent with it (double-click one in the list to remove it)." % (len(self.pics), "" if len(self.pics) == 1 else "s"))

    def shot_window(self):
        try:
            self.hide()
            QApplication.processEvents()
            pm = self.win.grab()
            self.show()
            path = self._tmp()
            if pm.save(path, "PNG"):
                self._add(path)
        except Exception as e:
            self.show()
            self.status.setText("Could not take the screenshot: %s" % e)

    def add_files(self):
        fs, _ = QFileDialog.getOpenFileNames(self, "Add pictures", os.path.expanduser("~"), "Pictures (*.png *.jpg *.jpeg *.gif *.webp *.bmp)")
        for f in fs:
            self._add(f)

    def paste_pic(self):
        img = QApplication.clipboard().image()
        if img.isNull():
            self.status.setText("There is no picture on the clipboard. Copy one first (for example Win+Shift+S for a screenshot).")
            return
        path = self._tmp()
        if img.save(path, "PNG"):
            self._add(path)

    def toggle_rec(self):
        if not self.mic.available():
            self.status.setText("Voice recording works on Windows only. Please type it here instead.")
            return
        if self.mic.on:
            self._stop_rec()
            return
        try:
            self.mic.start()
        except Exception as e:
            self.status.setText("Could not use the microphone: %s. Check that a microphone or headset is plugged in and that Windows may use it (Settings > Privacy > Microphone)." % e)
            return
        self.rec_btn.setText("\u25a0 Stop recording  0:00")
        self.rec_timer.start()
        self.status.setText("Recording... talk now. Press the button again when you are done.")

    def _rec_tick(self):
        n = int(time.time() - self.mic.t0)
        self.rec_btn.setText("\u25a0 Stop recording  %d:%02d" % (n // 60, n % 60))
        if n >= self.mic.MAX_SECONDS:
            self._stop_rec()

    def _stop_rec(self):
        self.rec_timer.stop()
        self.rec_btn.setText("\u25cf Say it with my voice (microphone or headset)")
        path = self._tmp("wav").replace("screenshot_", "voice_")
        try:
            ok = self.mic.stop(path)
        except Exception as e:
            self.status.setText("The recording could not be saved: %s" % e)
            return
        if not ok:
            self.status.setText("Nothing was recorded. Check the microphone and try again.")
            return
        self.voices.append(path)
        self.voicelist.addItem("%s  (%d KB)" % (os.path.basename(path), max(1, os.path.getsize(path) // 1024)))
        self.voicelist.setVisible(True)
        self.play_btn.setVisible(True)
        self.status.setText("Your voice message is added and will be sent with it (double-click it in the list to remove it).")

    def play_voice(self):
        if self.voices:
            try:
                self.mic.play(self.voices[-1])
            except Exception as e:
                self.status.setText("Could not play it: %s" % e)

    def remove_voice(self, it):
        r = self.voicelist.row(it)
        if 0 <= r < len(self.voices):
            self.voices.pop(r)
            self.voicelist.takeItem(r)
            self.voicelist.setVisible(bool(self.voices))
            self.play_btn.setVisible(bool(self.voices))

    def remove_pic(self, it):
        r = self.piclist.row(it)
        if 0 <= r < len(self.pics):
            self.pics.pop(r)
            self.piclist.takeItem(r)
            self.piclist.setVisible(bool(self.pics))

    def fill_hist(self):
        self.hist.clear()
        for r in reversed(self.S.get("feedback_log") or []):
            self.hist.addItem("%s   %s   %s" % (r.get("when", ""), {"bug": "Bug", "feature": "Feature", "improve": "Improve"}.get(r.get("kind"), ""), r.get("title", "")))

    def _progress(self, pct, text, ok=None):
        """The same sending bar as the email window and the drawing register: red while it works, green when it is sent."""
        self.bar.setVisible(True)
        col = "#c0182c" if ok is None else ("#2e9e5b" if ok else "#b8860b")
        self.bar.setStyleSheet("QProgressBar{border:1px solid #555;border-radius:6px;text-align:center;font-weight:700;}QProgressBar::chunk{background:%s;border-radius:5px;}" % col)
        self.bar.setValue(pct)
        self.bar.setFormat("%s  %d%%" % (text, pct))

    def send(self):
        title, body = self.title.text().strip(), self.body.toPlainText().strip()
        if self.mic.on:
            self._stop_rec()
        if self.voices:
            title = title or "Voice message"
            body = body or "(spoken - see the attached voice recording)"
        if not title or not body:
            self.status.setText("Please fill in both the few words and the details, or record your voice.")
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
        msg = build_message(kind, title, body, me, self.version, tab, self.system, path, list(self.pics), list(self.voices))
        entry = {"when": time.strftime("%Y-%m-%d %H:%M"), "kind": kind, "title": title, "body": body, "pictures": len(self.pics), "voice": len(self.voices)}
        if S is None:
            self.status.setText("The Mail tab has no account set up, so I saved it for you to send by email.")
            self._fallback(msg, path, entry)
            return
        self.send_btn.setEnabled(False)
        self.status.setText("Sending...")
        self._progress(1, "Getting it ready...")
        mp = self.win.mail_page

        def work():
            from register_ext import deliver
            deliver(S, msg, progress=lambda frac, label="Sending": self.prog.emit(int(max(1, min(99, frac * 100))), label))
            return True

        def done(ok, err):
            self.send_btn.setEnabled(True)
            if err:
                self._progress(self.bar.value() or 1, "Not sent", False)
                self.status.setText("Not sent: %s" % err)
                return
            self._progress(100, "\u2713 Sent to %s" % TO, True)
            self.S.setdefault("feedback_log", []).append(entry)
            try:
                self.save()
            except Exception:
                pass
            self.fill_hist()
            self.title.clear()
            self.body.clear()
            self.pics, self.voices = [], []
            self.piclist.clear()
            self.piclist.setVisible(False)
            self.voicelist.clear()
            self.voicelist.setVisible(False)
            self.play_btn.setVisible(False)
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
        extra = "\n".join(list(self.pics) + list(self.voices))
        if path or extra:
            QMessageBox.information(self, "Feedback", "Attach these files to the email:\n%s" % "\n".join(x for x in (path, extra) if x))
