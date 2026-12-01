"""The Models window: every speech model and the offline AI model in one list, with what is included, what is downloaded and a Download button
(32 connections at once). Opened from the Models menu at the top, next to File."""
import os
import shutil
import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton, QVBoxLayout)

import local_ai as LA
import voice_input as VI


class _Sig(QObject):
    prog = Signal(str, str, float)       # row id, text, fraction
    done = Signal(str, str)              # row id, error text ("" = fine)


class ModelsDialog(QDialog):
    def __init__(self, parent, settings, save):
        super().__init__(parent)
        self.S, self.save = settings, save
        self.setWindowTitle("Models: speech and offline AI")
        self.resize(720, 560)
        self.sig = _Sig()
        self.sig.prog.connect(self._prog)
        self.sig.done.connect(self._done)
        self.rows = {}
        self.busy = {}
        v = QVBoxLayout(self)
        v.addWidget(self._head("Speech (Whisper): turns what you say into text"))
        v.addWidget(self._note("The Fast and Accurate models came with the program. The Most accurate model is a bigger download: only get it if the others miss words. "
                               "Downloads use 32 connections at once and carry on where they stopped if the internet drops."))
        for k, (name, label) in VI.MODELS.items():
            self._add("w:" + k, label, k)
        v.addSpacing(6)
        v.addWidget(self._head("Offline AI (Gemma): writes, corrects and translates without internet"))
        self.gpu_note = self._note("")
        v.addWidget(self.gpu_note)
        gr = QHBoxLayout()
        gr.addWidget(QLabel("Graphics card:"))
        self.gpu_mode = QComboBox()
        self.gpu_mode.addItem("Use the graphics card when the model fits (fast)", "auto")
        self.gpu_mode.addItem("Processor only", "off")
        self.gpu_mode.setCurrentIndex(0 if (self.S.get("local_gpu") or "auto") == "auto" else 1)
        self.gpu_mode.currentIndexChanged.connect(self._gpu_changed)
        gr.addWidget(self.gpu_mode)
        gr.addStretch(1)
        v.addLayout(gr)
        self._add("e:gpu", "Graphics-card engine (Vulkan, about 50 MB): makes Gemma many times faster on NVIDIA, AMD and Intel cards", "gpu")
        for k, m in LA.MODELS.items():
            self._add("g:" + k, m[0], k)
        v.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        c = QPushButton("Close")
        c.clicked.connect(self.accept)
        row.addWidget(c)
        v.addLayout(row)
        self._lay = v
        self.refresh()

    def _head(self, t):
        l = QLabel("<b>%s</b>" % t)
        l.setStyleSheet("font-size:14px;padding-top:4px;")
        return l

    def _note(self, t):
        l = QLabel(t)
        l.setWordWrap(True)
        l.setStyleSheet("color:gray;")
        return l

    def _add(self, rid, label, key):
        box = QFrame()
        box.setFrameShape(QFrame.Shape.StyledPanel)
        h = QHBoxLayout(box)
        left = QVBoxLayout()
        name = QLabel(label)
        name.setStyleSheet("font-weight:700;")
        status = QLabel("")
        status.setStyleSheet("color:gray;")
        bar = QProgressBar()
        bar.setRange(0, 1000)
        bar.setFixedHeight(14)
        bar.hide()
        left.addWidget(name)
        left.addWidget(status)
        left.addWidget(bar)
        h.addLayout(left, 1)
        use = QPushButton("Use this one")
        dl = QPushButton("Download")
        rm = QPushButton("Remove")
        for b in (use, dl, rm):
            b.setMinimumWidth(110)
            h.addWidget(b)
        use.clicked.connect(lambda: self._use(rid, key))
        dl.clicked.connect(lambda: self._download(rid, key))
        rm.clicked.connect(lambda: self._remove(rid, key))
        self.layout().addWidget(box) if self.layout() is not None else None
        self.rows[rid] = dict(box=box, status=status, bar=bar, use=use, dl=dl, rm=rm, key=key)

    # ---- state
    def _have(self, rid, key):
        """('included' | 'downloaded' | '') for this model."""
        if rid.startswith("w:"):
            n = VI.MODELS[key][0]
            if VI._bundled(n):
                return "included"
            return "downloaded" if VI._model_ok(os.path.join(VI._plain_dir(n), "model.bin")) else ""
        if rid == "e:gpu":
            return "downloaded" if LA.gpu_server_path() else ""
        return "downloaded" if LA.model_ready(key) and LA.server_path() else ""

    def _current(self, rid, key):
        if rid.startswith("w:"):
            return (self.S.get("voice_model") or "fast") == key
        if rid == "e:gpu":
            return True
        return (self.S.get("local_model") or LA.recommended()) == key

    def _gpu_changed(self):
        self.S["local_gpu"] = self.gpu_mode.currentData()
        LA.GPU_MODE = self.gpu_mode.currentData()
        LA.stop()
        self.save()
        self.refresh()

    def refresh(self):
        gi = LA.gpu_info() if LA.gpu_server_path() else None
        gg = LA.gpu_guess()
        if not gi and gg:
            self.gpu_note.setText("Your graphics card: %s, about %.0f GB video memory. Download the graphics-card engine below to use it. "
                                  "The list shows which model fits where." % (gg["name"], gg["total_mb"] / 1024))
        elif gi:
            self.gpu_note.setText("Graphics card found: %s, %.0f GB video memory. Each model below says whether it runs fully on the card (fast), "
                                  "partly on the card, or on the processor only." % (gi["name"], gi["total_mb"] / 1024))
        elif LA.gpu_server_path():
            self.gpu_note.setText("The graphics-card engine is installed but no graphics card was found, so the processor is used.")
        else:
            self.gpu_note.setText("Offline AI runs on the processor until the graphics-card engine below is downloaded. With a graphics card it is many times faster.")
        for rid, r in self.rows.items():
            have = self._have(rid, key := r["key"])
            busy = rid in self.busy
            cur = self._current(rid, key) and bool(have)
            r["status"].setText({"included": "Included with the program. Ready.", "downloaded": "Downloaded. Ready."}.get(have, "Not downloaded yet.") + ("   In use now." if cur and rid != "e:gpu" else ""))
            if rid.startswith("g:"):
                lv, tx = LA.fit(key)
                col = {"gpu": "#2fb465", "part": "#e8a317", "cpu": "#8a9099", "no": "#d93025"}[lv]
                best = "  \u2605 Best for this computer." if key == LA.recommended() else ""
                r["status"].setText(r["status"].text() + "<br><span style='color:%s'>%s%s</span>" % (col, tx, best))
                r["status"].setTextFormat(Qt.TextFormat.RichText)
            r["dl"].setVisible(not have and not busy)
            r["use"].setVisible(bool(have) and not cur and not busy)
            r["rm"].setVisible(have == "downloaded" and not busy)
            r["bar"].setVisible(busy)

    # ---- actions
    def _use(self, rid, key):
        self.S["voice_model" if rid.startswith("w:") else "local_model"] = key
        if not rid.startswith("w:"):
            LA.PREFERRED = key
        self.save()
        self.refresh()

    def _remove(self, rid, key):
        if QMessageBox.question(self, "Remove", "Remove this model from the computer? You can download it again later.") != QMessageBox.StandardButton.Yes:
            return
        try:
            if rid.startswith("w:"):
                shutil.rmtree(VI._plain_dir(VI.MODELS[key][0]), ignore_errors=True)
                VI._model.pop(VI.MODELS[key][0], None)
            else:
                LA.stop()
                if rid == "e:gpu":
                    shutil.rmtree(os.path.join(LA.root(), "bin_gpu"), ignore_errors=True)
                    LA._gpu.update(bad=False, info="unset")
                else:
                    p = LA.model_path(key)
                    if os.path.isfile(p):
                        os.remove(p)
        except Exception as e:
            QMessageBox.warning(self, "Remove", "Could not remove it: %s" % e)
        self.refresh()

    def _download(self, rid, key):
        if rid.startswith("g:") and LA.fit(key)[0] == "no":
            if QMessageBox.question(self, "Download", "%s\n\nDownload it anyway?" % LA.fit(key)[1]) != QMessageBox.StandardButton.Yes:
                return
        self.busy[rid] = True
        self.refresh()
        self.rows[rid]["bar"].setValue(0)
        self.rows[rid]["status"].setTextFormat(Qt.TextFormat.PlainText)
        self.rows[rid]["status"].setText("Starting the download with 32 connections...")

        def work():
            try:
                cb = lambda t, f: self.sig.prog.emit(rid, t, f)
                if rid.startswith("w:"):
                    VI.download_model(VI.MODELS[key][0], cb)
                elif rid == "e:gpu":
                    LA.download_engine(cb, "gpu")
                else:
                    LA.setup(key, cb)
                err = ""
            except Exception as e:
                err = str(e) or "the download failed"
            self.sig.done.emit(rid, err)
        threading.Thread(target=work, daemon=True).start()

    def _prog(self, rid, text, frac):
        r = self.rows.get(rid)
        if r:
            r["bar"].setValue(int(frac * 1000))
            r["status"].setText(text)

    def _done(self, rid, err):
        self.busy.pop(rid, None)
        if err:
            QMessageBox.warning(self, "Download", "The download did not finish: %s\n\nPress Download again to carry on where it stopped." % err)
        elif rid == "e:gpu":
            LA.gpu_info(refresh=True)
        elif rid.startswith("w:"):
            self.S["voice_model"] = self.rows[rid]["key"] if not self.S.get("voice_model") else self.S["voice_model"]
            self.save()
        self.refresh()

    def showEvent(self, ev):
        super().showEvent(ev)
        self.refresh()
