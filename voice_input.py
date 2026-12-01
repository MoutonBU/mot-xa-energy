"""Voice input with Whisper (faster-whisper) running on this computer: no Windows speech recognition, no audio leaves the machine.
The speech model is downloaded once (first use) into the program's data folder, then it works offline."""
import os
import sys
import threading
import time

from PySide6.QtCore import QObject, Signal

RATE = 16000
MODELS = {"fast": ("base", "Fast (about 150 MB)"), "good": ("small", "Accurate (about 480 MB)"), "best": ("medium", "Most accurate, slower (about 1.5 GB)")}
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


def load(size, progress=None):
    with _lock:
        if size in _model:
            return _model[size]
        from faster_whisper import WhisperModel
        if progress:
            progress("Getting the speech model (first time only)...")
        m = WhisperModel(size, device="cpu", compute_type="int8", download_root=model_dir(), cpu_threads=max(2, (os.cpu_count() or 4) // 2))
        _model[size] = m
        return m


def transcribe(audio, size="small", lang="", progress=None):
    """audio: float32 numpy array at 16 kHz. Returns the text."""
    m = load(size, progress)
    segs, _info = m.transcribe(audio, language=lang or None, vad_filter=True, beam_size=1, initial_prompt=HINT, condition_on_previous_text=False)
    return " ".join(s.text.strip() for s in segs).strip()


class Voice(QObject):
    """start() listens until you stop talking (or press again); the text arrives with `text`."""
    state = Signal(str)      # status line for the user
    text = Signal(str)
    failed = Signal(str)
    level = Signal(float)

    SILENCE = 1.6            # seconds of quiet that ends the recording
    MAXSEC = 90

    def __init__(self, parent=None, size="good", lang=""):
        super().__init__(parent)
        self.size, self.lang = size, lang
        self.listening = False
        self._chunks = []
        self._stream = None

    def start(self):
        if self.listening:
            return
        ok, why = available()
        if not ok:
            self.failed.emit(why)
            return
        import sounddevice as sd
        import numpy as np
        self._chunks = []
        self._t0 = time.time()
        self._heard = False
        self._quiet_since = None

        def cb(indata, frames, t, status):
            x = indata[:, 0].copy()
            self._chunks.append(x)
            rms = float(np.sqrt(np.mean(x * x))) if len(x) else 0.0
            now = time.time()
            if rms > 0.012:
                self._heard, self._quiet_since = True, None
            elif self._quiet_since is None:
                self._quiet_since = now
            try:
                self.level.emit(rms)
            except Exception:
                pass
            if (self._heard and self._quiet_since and now - self._quiet_since > self.SILENCE) or now - self._t0 > self.MAXSEC:
                threading.Thread(target=self.stop, daemon=True).start()
        try:
            self._stream = sd.InputStream(samplerate=RATE, channels=1, dtype="float32", callback=cb, blocksize=1600)
            self._stream.start()
        except Exception as e:
            self.failed.emit("the microphone could not be opened (%s)" % e)
            return
        self.listening = True
        self.state.emit("Listening... talk now (it stops when you pause, or press the microphone again)")

    def stop(self):
        if not self.listening:
            return
        self.listening = False
        try:
            self._stream.stop()
            self._stream.close()
        except Exception:
            pass
        self._stream = None
        import numpy as np
        audio = np.concatenate(self._chunks) if self._chunks else np.zeros(0, dtype="float32")
        if not self._heard or len(audio) < RATE * 0.4:
            self.state.emit("")
            self.failed.emit("I did not hear anything. Check that the right microphone is selected in Windows.")
            return
        self.state.emit("Working out what you said...")
        threading.Thread(target=self._work, args=(audio,), daemon=True).start()

    def _work(self, audio):
        try:
            t = transcribe(audio, MODELS.get(self.size, MODELS["good"])[0], self.lang, progress=lambda s: self.state.emit(s))
        except Exception as e:
            self.state.emit("")
            self.failed.emit("speech to text failed (%s)" % e)
            return
        self.state.emit("")
        if t:
            self.text.emit(t)
        else:
            self.failed.emit("I could not make out any words.")
