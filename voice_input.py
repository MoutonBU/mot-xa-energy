"""Voice input with Whisper (faster-whisper) running on this computer: no Windows speech recognition, no audio leaves the machine.
The speech model is downloaded once (first use) into the program's data folder, then it works offline."""
import os
import sys
import threading
import time

from PySide6.QtCore import QObject, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

RATE = 16000
STATUS = {"text": "", "busy": False}                 # what the speech model is doing now (downloading, loading), so the screen never just says "working"
SIZES = {"tiny": 75, "base": 145, "small": 484, "medium": 1530}      # download sizes in MB
MODELS = {"fast": ("base", "Low: fast, recommended (about 150 MB)"), "good": ("small", "Medium: accurate, included (about 480 MB)"), "best": ("medium", "High: most accurate, slower (1.5 GB download)")}
LANGS = {"": "Auto-detect", "en": "English", "af": "Afrikaans"}
# helps Whisper spell the words of this program and of the trade
HINT = "Architecture office in South Africa: erf, SANS 10400, building line, council submission, site development plan, costing, orders, drawing register, ArchiCAD, DXF, Projects, Inbox."


def model_dir():
    d = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "MCP_XA_Energy", "whisper")
    os.makedirs(d, exist_ok=True)
    return d


def available():
    """(ok, why not)"""
    try:
        import faster_whisper  # noqa: F401
    except Exception as e:
        return False, "the Whisper engine is not installed (%s)" % e
    try:
        import sounddevice as sd
        if not [d for d in sd.query_devices() if d.get("max_input_channels", 0) > 0]:
            return False, "no microphone was found"
    except Exception as e:
        return False, "the microphone could not be opened (%s)" % e
    return True, ""


_model = {}
_lock = threading.Lock()


def _model_ok(p):
    """A model file that is really there and not a half download (the smallest model is about 70 MB)."""
    try:
        return os.path.isfile(p) and os.path.getsize(p) > 20 * 1024 * 1024
    except Exception:
        return False


def _plain_dir(size):
    """Where the model is kept as ordinary files (no links: Windows often cannot follow the cache links and then cannot open model.bin)."""
    return os.path.join(model_dir(), "plain-faster-whisper-" + size)


def _wipe(size):
    """Removes every copy of the model (old cache and plain folder) so that it is fetched again."""
    import shutil
    for p in (os.path.join(model_dir(), "models--Systran--faster-whisper-" + size), _plain_dir(size)):
        try:
            shutil.rmtree(p, ignore_errors=True)
        except Exception:
            pass


def _bundled(size):
    """The speech model that came inside the installer (the folder 'models' next to the program), or '' when this build has none."""
    base = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
    p = os.path.join(base, "models", "plain-faster-whisper-" + size)
    return p if _model_ok(os.path.join(p, "model.bin")) else ""


def _where(size):
    return _bundled(size) or _plain_dir(size)


def model_cached(size):
    """True when this Whisper model is already on the computer (inside the installer, or downloaded earlier), so starting it needs no download."""
    return _model_ok(os.path.join(_where(size), "model.bin"))


WHISPER_FILES = ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt", "vocabulary.json", "preprocessor_config.json")


def _repo_files(size):
    """The files of this speech model on Hugging Face (the model itself is the big one)."""
    import json
    import urllib.request
    try:
        r = urllib.request.urlopen(urllib.request.Request("https://huggingface.co/api/models/Systran/faster-whisper-" + size, headers={"User-Agent": "MCP-Practice-Suite"}), timeout=30)
        names = [x["rfilename"] for x in json.load(r).get("siblings", [])]
        got = [n for n in names if n in WHISPER_FILES]
        if "model.bin" in got:
            return got
    except Exception:
        pass
    return ["config.json", "model.bin", "tokenizer.json", "vocabulary.txt"]


def download_model(size, progress=None, cancel=None):
    """Downloads one speech model through 32 connections at once into its own folder. progress(text, fraction)."""
    import fastdl
    d = _plain_dir(size)
    os.makedirs(d, exist_ok=True)
    total = SIZES.get(size, 500) * 1024 * 1024
    done_small = [0]

    def prog(got, tot, sp):
        frac = min(0.99, (done_small[0] + got) / float(total))
        t = "Downloading the speech model: %d%% (%.0f MB/s)" % (frac * 100, sp / 1e6)
        STATUS["text"] = t
        if progress:
            progress(t, frac)
    files = _repo_files(size)
    for n in sorted(files, key=lambda x: x == "model.bin"):          # the small files first, the big one last
        dest = os.path.join(d, n)
        if os.path.isfile(dest) and (n != "model.bin" or _model_ok(dest)):
            continue
        fastdl.download("https://huggingface.co/Systran/faster-whisper-%s/resolve/main/%s" % (size, n), dest, prog if n == "model.bin" else None, cancel=cancel)
        if n != "model.bin":
            done_small[0] += os.path.getsize(dest)


def _download(size, progress=None):
    download_model(size, (lambda t, f: progress(t)) if progress else None)
    if not _model_ok(os.path.join(_plain_dir(size), "model.bin")):
        raise RuntimeError("The speech model did not download completely. Check the internet connection and press Speak again.")


_prefetching = {"on": False}


def prefetch(size):
    """Gets the speech model in the background (download once, then load it), so pressing Speak never waits for it."""
    if size in _model or _prefetching["on"]:
        return
    _prefetching["on"] = True

    def go():
        try:
            time.sleep(45)                                           # the program opens first; this heavy loading (it made the whole computer lag at start) waits until it is calm
            ok, _why = available()                                   # (importing the speech engine takes seconds: never on the screen thread)
            if not ok:
                return
            load(size)
        except Exception:
            pass
        _prefetching["on"] = False
    threading.Thread(target=go, daemon=True).start()


def warm(size):
    """Loads the model in the background, so the first press of the microphone answers at once."""
    if size in _model or not model_cached(size):
        return
    threading.Thread(target=lambda: _safe_load(size), daemon=True).start()


def _safe_load(size):
    try:
        load(size)
    except Exception:
        pass


def load(size, progress=None):
    with _lock:
        if size in _model:
            return _model[size]
        from faster_whisper import WhisperModel
        if progress:
            progress("Getting the speech model (first time only)...")
        def make():
            STATUS["text"] = "Loading the speech model..."
            if progress:
                progress(STATUS["text"])
            return WhisperModel(_where(size), device="cpu", compute_type="int8", cpu_threads=max(2, min(8, os.cpu_count() or 4)))
        if not model_cached(size):
            _wipe(size)
            _download(size, progress)
        try:
            m = make()
        except Exception:
            if progress:
                progress("The speech model was damaged. Getting it again (one time)...")
            _wipe(size)
            _download(size, progress)
            m = make()
        _model[size] = m
        STATUS["text"] = ""
        return m


def transcribe(audio, size="small", lang="", progress=None):
    """audio: float32 numpy array at 16 kHz. Returns the text."""
    m = load(size, progress)
    segs, _info = m.transcribe(audio, language=lang or None, vad_filter=True, beam_size=1, initial_prompt=HINT, condition_on_previous_text=False)
    return " ".join(s.text.strip() for s in segs).strip()


class Voice(QObject):
    """start() listens until you stop talking (or press again). While you talk, `partial` shows the words so far; `text` is the final text."""
    state = Signal(str)      # status line for the user
    text = Signal(str)
    partial = Signal(str)
    failed = Signal(str)
    level = Signal(float)
    active = Signal(bool)    # True while recording

    SILENCE = 0.9            # seconds of quiet that ends the recording
    MAXSEC = 90
    THRESH = 0.012

    def __init__(self, parent=None, size="fast", lang=""):
        super().__init__(parent)
        self.size, self.lang = size, lang
        self.listening = False
        self._chunks = []
        self._stream = None
        self._heard = False
        self._quiet_since = None
        self._t0 = 0.0
        self._busy_partial = False
        self._working = False

    def _name(self):
        return MODELS.get(self.size, MODELS["fast"])[0]

    def start(self, device_ok=None):
        if self.listening:
            return
        ok, why = available() if device_ok is None else (device_ok, "")
        if not ok:
            self.failed.emit(why)
            return
        self._reset()
        import sounddevice as sd
        try:
            self._stream = sd.InputStream(samplerate=RATE, channels=1, dtype="float32", callback=lambda indata, f, t, st: self.feed(indata[:, 0].copy()), blocksize=1600)
            self._stream.start()
        except Exception as e:
            self.failed.emit("the microphone could not be opened (%s)" % e)
            return
        self._go()

    def _reset(self):
        self._chunks = []
        self._t0 = time.time()
        self._heard = False
        self._quiet_since = None
        self._busy_partial = False
        self._last_partial = 0.0
        self._voiced_n, self._total_n, self._best, self._inflight_n = 0, 0, None, -1

    def _go(self):
        self.listening = True
        self.active.emit(True)
        self.state.emit("Listening... talk now (it stops when you pause, or press the microphone again)")
        if self._name() not in _model:
            threading.Thread(target=lambda: _safe_load(self._name()), daemon=True).start()
            threading.Thread(target=self._ticker, daemon=True).start()

    def _ticker(self):
        """While the speech model is still being downloaded or loaded, the status line says so (and how far it is), instead of a silent wait."""
        while self._name() not in _model and (self.listening or self._working):
            t = STATUS.get("text")
            if t:
                self.state.emit(("Still listening... " if self.listening else "") + t + (" - your words will appear when it is ready" if not self.listening else ""))
            time.sleep(0.5)

    def feed(self, x):
        """One block of microphone audio (float32, 16 kHz). Tracks the level, spots the pause, starts the live words."""
        import numpy as np
        if not self.listening:
            return
        self._chunks.append(x)
        self._total_n += len(x)
        rms = float(np.sqrt(np.mean(x * x))) if len(x) else 0.0
        now = time.time()
        if rms > self.THRESH:
            self._heard, self._quiet_since = True, None
            self._voiced_n = self._total_n
        elif self._quiet_since is None:
            self._quiet_since = now
        try:
            self.level.emit(rms)
        except Exception:
            pass
        paused = bool(self._heard and self._quiet_since and now - self._quiet_since > 0.3)       # you have stopped talking: the words are worked out now, not after the pause ends
        covered = bool(self._best and self._best[0] >= self._voiced_n - RATE * 0.15)
        if self._heard and (now - self._last_partial > 1.3 or (paused and not covered)) and not self._busy_partial and self._name_loaded():
            self._last_partial = now
            self._busy_partial = True
            n = self._total_n
            if n > RATE * 0.8:
                audio = np.concatenate(self._chunks)[-RATE * 25:]
                self._inflight_n = n
                threading.Thread(target=self._partial_work, args=(audio, n), daemon=True).start()
            else:
                self._busy_partial = False
        if (self._heard and self._quiet_since and now - self._quiet_since > self.SILENCE) or now - self._t0 > self.MAXSEC:
            if self.listening:
                self.listening = False
                threading.Thread(target=self.stop, kwargs={"_auto": True}, daemon=True).start()

    def _name_loaded(self):
        return self._name() in _model

    def _partial_work(self, audio, n=0):
        try:
            t = transcribe(audio, self._name(), self.lang)
            if t:
                self._best = (n, t)
                if self.listening or self._busy_partial:
                    self.partial.emit(t)
        except Exception:
            pass
        self._busy_partial = False

    def stop(self, _auto=False):
        if not self.listening and not _auto:
            return
        self.listening = False
        try:
            if self._stream:
                self._stream.stop()
                self._stream.close()
        except Exception:
            pass
        self._stream = None
        self.active.emit(False)
        self.finish()

    def finish(self):
        import numpy as np
        audio = np.concatenate(self._chunks) if self._chunks else np.zeros(0, dtype="float32")
        self._t0 = 0.0
        if not self._heard or len(audio) < RATE * 0.4:
            self.state.emit("")
            self.failed.emit("I did not hear anything. Check that the right microphone is selected in Windows.")
            return
        self._working = True
        if self._name() in _model:
            self.state.emit("Working out what you said...")
        else:
            threading.Thread(target=self._ticker, daemon=True).start()
        threading.Thread(target=self._work, args=(audio,), daemon=True).start()

    def _work(self, audio):
        try:
            need = self._voiced_n - RATE * 0.15
            t0 = time.time()
            while self._busy_partial and self._inflight_n >= need and time.time() - t0 < 25:
                time.sleep(0.04)                                # the words are already being worked out: wait for them instead of starting again
            if self._best and self._best[0] >= need and len(audio) <= RATE * 25 + RATE * 2:
                t = self._best[1]                               # everything you said was already worked out while you were talking: no second pass
            else:
                t = transcribe(audio, self._name(), self.lang, progress=lambda s: self.state.emit(s))
        except Exception as e:
            self._working = False
            self.state.emit("")
            self.failed.emit("speech to text failed (%s)" % e)
            return
        self._working = False
        self.state.emit("")
        if t:
            self.text.emit(t)
        else:
            self.failed.emit("I could not make out any words.")


class VoiceBar(QWidget):
    """The strip that shows the microphone is live: a red dot, a moving sound wave of what it hears, the time, and what it is doing."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(34)
        self._lv = [0.0] * 60
        self._on = False
        self._busy = ""
        self._t0 = 0.0
        self._tm = QTimer(self)
        self._tm.setInterval(45)
        self._tm.timeout.connect(self.update)
        self.hide()

    def attach(self, voice):
        voice.level.connect(self.push)
        voice.active.connect(self.set_active)
        voice.state.connect(self.set_busy)
        return self

    def push(self, rms):
        self._lv.append(min(1.0, rms * 9.0))
        del self._lv[0]

    def set_active(self, on):
        self._on = bool(on)
        if on:
            self._t0 = time.time()
            self._lv = [0.0] * 60
            self._busy = ""
            self.show()
            self._tm.start()
        elif not self._busy:
            self._tm.stop()
            self.hide()

    def set_busy(self, text):
        if text and not text.startswith("Listening"):
            self._busy = text
            self.show()
            self._tm.start()
        elif not text:
            self._busy = ""
            if not self._on:
                self._tm.stop()
                self.hide()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(60, 20, 26) if self._on else QColor(34, 38, 46))
        p.drawRoundedRect(0, 0, w, h, 10, 10)
        if self._on:
            on = int(time.time() * 2) % 2 == 0
            p.setBrush(QColor(235, 64, 82) if on else QColor(150, 40, 52))
            p.drawEllipse(12, h // 2 - 5, 10, 10)
            p.setPen(QColor(255, 220, 224))
            tt = int(time.time() - self._t0)
            p.drawText(30, 0, 120, h, Qt.AlignVCenter | Qt.AlignLeft, "Listening  %d:%02d" % (tt // 60, tt % 60))
            x0, bw = 150, 4
            n = max(1, (w - x0 - 12) // bw)
            lv = self._lv[-n:]
            p.setBrush(QColor(255, 120, 135))
            for i, v in enumerate(lv):
                bh = max(2.0, v * (h - 8))
                p.drawRoundedRect(x0 + i * bw, int((h - bh) / 2), 2, int(bh), 1, 1)
        else:
            p.setPen(QColor(200, 205, 214))
            p.drawText(14, 0, w - 20, h, Qt.AlignVCenter | Qt.AlignLeft, self._busy or "")
