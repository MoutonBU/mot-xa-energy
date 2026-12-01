"""Window for the offline AI (Gemma): set it up, test it on your own text, choose online or offline for writing."""
import threading

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QProgressBar, QPushButton, QRadioButton, QVBoxLayout)

import local_ai as LA


class _Sig(QObject):
    prog = Signal(str, float)
    done = Signal(str)


class OfflineAIDialog(QDialog):
    def __init__(self, parent, settings, save):
        super().__init__(parent)
        self.S, self.save = settings, save
        self.setWindowTitle("Offline AI (Gemma)")
        self.resize(560, 560)
        v = QVBoxLayout(self)
        self.info = QLabel()
        self.info.setWordWrap(True)
        v.addWidget(self.info)
        row = QHBoxLayout()
        row.addWidget(QLabel("Model:"))
        self.cb = QComboBox()
        for k, (label, *_r) in LA.MODELS.items():
            self.cb.addItem(label, k)
        self.cb.setCurrentIndex(self.cb.findData(self.S.get("local_model") or LA.recommended()))
        self.cb.currentIndexChanged.connect(self._model_changed)
        row.addWidget(self.cb, 1)
        v.addLayout(row)
        self.btn = QPushButton()
        self.btn.clicked.connect(self._setup)
        v.addWidget(self.btn)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.hide()
        v.addWidget(self.bar)
        self.msg = QLabel("")
        self.msg.setWordWrap(True)
        v.addWidget(self.msg)

        v.addWidget(QLabel("<b>Who writes?</b>"))
        self.r_auto = QRadioButton("Automatic: offline first, online when it is not set up (recommended)")
        self.r_local = QRadioButton("Offline only (nothing leaves this computer)")
        self.r_online = QRadioButton("Online only (Claude, uses your key)")
        wr = self.S.get("writer", "auto")
        {"auto": self.r_auto, "local": self.r_local, "online": self.r_online}.get(wr, self.r_auto).setChecked(True)
        for r in (self.r_auto, self.r_local, self.r_online):
            r.toggled.connect(self._save)
            v.addWidget(r)
        self.af = QCheckBox("Afrikaans (and translating to Afrikaans) always goes to the online AI")
        self.af.setChecked(bool(self.S.get("writer_af_online")))
        self.af.toggled.connect(self._save)
        v.addWidget(self.af)

        v.addWidget(QLabel("<b>Test it on your own text</b> (it runs the Fix spelling and grammar job):"))
        self.t_in = QPlainTextEdit()
        self.t_in.setPlaceholderText("Type or paste a few sentences, English or Afrikaans...")
        self.t_in.setFixedHeight(80)
        v.addWidget(self.t_in)
        self.t_go = QPushButton("Test")
        self.t_go.clicked.connect(self._test)
        v.addWidget(self.t_go)
        self.t_out = QPlainTextEdit()
        self.t_out.setReadOnly(True)
        self.t_out.setFixedHeight(80)
        v.addWidget(self.t_out)
        self.sig = _Sig()
        self.sig.prog.connect(self._prog)
        self.sig.done.connect(self._done)
        self._refresh()

    def _key(self):
        return self.cb.currentData()

    def _model_changed(self):
        self.S["local_model"] = self._key()
        LA.PREFERRED = self._key()
        self._refresh()

    def _save(self, *_a):
        self.S["writer"] = "local" if self.r_local.isChecked() else "online" if self.r_online.isChecked() else "auto"
        self.S["writer_af_online"] = self.af.isChecked()
        try:
            self.save()
        except Exception:
            pass

    def _refresh(self):
        k = self._key()
        ready = LA.model_ready(k) and bool(LA.server_path())
        self.info.setText("Gemma is Google's multilingual AI. It runs on this laptop, so spelling, grammar, tightening and translating work without internet and nothing you write is sent anywhere. "
                          "This laptop has about %.0f GB of memory; recommended: %s." % (LA.ram_gb(), LA.MODELS[LA.recommended()][0].split(" (")[0]))
        self.btn.setText("Ready. Press to check again" if ready else "Download and set up (one time, %.1f GB)" % (LA.MODELS[k][3] / 1e9 + 0.03))
        self.btn.setEnabled(True)
        self.t_go.setEnabled(ready)

    def _setup(self):
        self.btn.setEnabled(False)
        self.bar.show()
        k = self._key()

        def work():
            try:
                LA.setup(k, progress=lambda t, f: self.sig.prog.emit(t, f))
                self.sig.done.emit("")
            except Exception as e:
                self.sig.done.emit(str(e))
        threading.Thread(target=work, daemon=True).start()

    def _prog(self, t, f):
        self.msg.setText(t)
        self.bar.setValue(int(f * 1000))

    def _done(self, err):
        if err == "__test__":
            self.done_test()
            return
        self.bar.hide()
        self.msg.setText(("Could not finish: " + err + ". Press the button again to carry on where it stopped.") if err else "Done. The offline AI is ready.")
        self._refresh()

    def _test(self):
        txt = self.t_in.toPlainText().strip()
        if not txt:
            return
        self.t_go.setEnabled(False)
        self.t_out.setPlainText("Working... (the first time it needs a minute to wake up)")
        import ai_helper as AH

        def work():
            try:
                self._res = AH.run_local("fix", txt)
            except Exception as e:
                self._res = "Error: %s" % e
            self.sig.done.emit("__test__")
        threading.Thread(target=work, daemon=True).start()

    def done_test(self):
        self.t_out.setPlainText(self._res)
        self.t_go.setEnabled(True)
