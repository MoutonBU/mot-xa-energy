"""The little guide in the corner of the window: a round chat button that opens a small chat.
Newest exchange on top. 'Take me to Costing' goes there. Offline it answers from built-in notes and the release history;
switched to Online it asks Claude (with your own API key), giving it the relevant notes so it answers about this program."""
import re
import sys
import threading

from PySide6.QtCore import QEvent, QObject, QSize, Qt, Signal
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea, QVBoxLayout, QWidget, QLineEdit as _LE)

import ai_helper
import help_kb
import help_nav
import help_topics

_EXPLAIN = re.compile(r"\b(explain|overview|tour|walk ?through|get(?:ting)? started|i.?m new|new user|new here|teach me|first time|beginner|how (?:do|does|to|can) (?:i |it |this |we )?(?:use|work)|what (?:is|does|do) (?:this|the|it)|what can (?:i|it|this) do|show me how|how it works|uitleg|verduidelik)\b", re.I)
_GENERAL = re.compile(r"\b(program|suite|software|app|application|everything|whole|all|this|it|tools?|uitleg)\b", re.I)

SUGGEST = ("Take me to Costing", "Send an email later", "Change the colours", "Translate to Afrikaans")


def _mod():
    return sys.modules.get("mot_xa_energy") or sys.modules.get("__main__")


def _icon(name, color, size):
    try:
        return _mod().icon_pixmap(name, color, size)
    except Exception:
        from PySide6.QtGui import QPixmap
        return QPixmap()


class _Bridge(QObject):
    got = Signal(object, str, bool)
    fallback = Signal(object, str)                     # the library and the web had nothing: answer from the help notes instead
    part = Signal(object, str)                         # the answer so far, while the offline Gemma is still writing it


class HelpPanel(QFrame):
    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("helpPanel")
        self.setFixedSize(380, 520)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.restyle()
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 10, 10, 10)
        top = QHBoxLayout()
        ic = QLabel()
        ic.setPixmap(_icon("chat", "#d8132b", 22))
        t = QLabel("<b>Guide</b>")
        self.mode_b = QPushButton()
        self.mode_b.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mode_b.clicked.connect(self.toggle_mode)
        clr = QPushButton("Clear")
        clr.setToolTip("Clear the whole chat")
        clr.clicked.connect(self.clear)
        x = QPushButton("×")
        x.setFixedWidth(30)
        x.clicked.connect(self.hide)
        top.addWidget(ic)
        top.addWidget(t)
        top.addStretch(1)
        top.addWidget(self.mode_b)
        top.addWidget(clr)
        top.addWidget(x)
        v.addLayout(top)
        self.sa = QScrollArea()
        self.sa.setWidgetResizable(True)
        self.sa.setFrameShape(QFrame.Shape.NoFrame)
        self.sa.setStyleSheet("QScrollArea{background:transparent;border:none;}")
        self.sa.viewport().setStyleSheet("background:transparent;")
        self.box = QWidget()
        self.box.setStyleSheet("background:transparent;")
        self.lay = QVBoxLayout(self.box)
        self.lay.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.sa.setWidget(self.box)
        v.addWidget(self.sa, 1)
        sg = QGridLayout()
        for i_, s in enumerate(SUGGEST):
            b = QPushButton(s)
            b.setStyleSheet("font-size:11px;padding:3px 6px;")
            b.clicked.connect(lambda _=False, s=s: self.ask(s))
            sg.addWidget(b, i_ // 2, i_ % 2)
        v.addLayout(sg)
        row = QHBoxLayout()
        self.inp = QLineEdit()
        self.inp.setPlaceholderText("Ask, or say: take me to Costing...")
        self.inp.returnPressed.connect(lambda: self.ask(self.inp.text()))
        go = QPushButton("Ask")
        go.clicked.connect(lambda: self.ask(self.inp.text()))
        self.mic = QPushButton("\U0001F3A4")
        self.mic.setFixedWidth(40)
        self.mic.setToolTip("Speak instead of typing: press it, then talk. Whisper (an AI that runs on this computer) writes what you say and sends it when you pause. The first time it downloads its speech model. Right-click for the model, the language (English / Afrikaans) and other choices.")
        self.mic.clicked.connect(self._mic)
        self.mic.setContextMenuPolicy(Qt.CustomContextMenu)
        self.mic.customContextMenuRequested.connect(self._mic_menu)
        row.addWidget(self.inp, 1)
        row.addWidget(self.mic)
        row.addWidget(go)
        self.vbar = None
        try:
            import voice_input as _vi
            self.vbar = _vi.VoiceBar()
            v.addWidget(self.vbar)
        except Exception:
            pass
        v.addLayout(row)
        self.hist = []
        self.br = _Bridge()
        self.br.got.connect(self._reply)
        self.br.fallback.connect(self._fallback)
        self.br.part.connect(lambda lbl, t: (lbl.setText(re.sub(r"\[\[go:.*", "", t).strip() or "..."), self.sa.verticalScrollBar().setValue(0)))
        self.busy = None
        self._mode_look()
        self.clear()

    def _set(self):
        try:
            return _mod().SETTINGS
        except Exception:
            return {}

    def _voice(self):
        if getattr(self, "_vc", None) is None:
            import voice_input as vi
            st = self._set()
            self._vc = vi.Voice(self, st.get("voice_model") or "fast", st.get("voice_lang") or "")
            self._vc.state.connect(lambda t: self.inp.setPlaceholderText(t or "Ask, or say: take me to Costing..."))
            self._vc.text.connect(self._heard)
            self._vc.partial.connect(lambda t: self.inp.setText(t) if self._vc.listening else None)
            self._vc.active.connect(self._mic_look)
            if self.vbar is not None:
                self.vbar.attach(self._vc)
            self._vc.failed.connect(lambda why: self.inp.setPlaceholderText("Voice input: " + why))
        return self._vc

    def _mic_look(self, on):
        self.mic.setText("\u23F9" if on else "\U0001F3A4")
        self.mic.setStyleSheet("QPushButton{background:#c0293a;color:white;border-radius:8px;}" if on else "")

    def _heard(self, t):
        self.inp.setText(t)
        self.inp.setPlaceholderText("Ask, or say: take me to Costing...")
        if self._set().get("voice_autosend", True):
            self.ask(t)

    def _mic(self):
        """Whisper (runs on this computer) listens and types for you. If Whisper is not usable, falls back to Windows voice typing."""
        self.inp.setFocus()
        if self._set().get("voice_engine") != "windows":
            try:
                import voice_input as vi
                ok, why = vi.available()
            except Exception as e:
                ok, why = False, str(e)
            if ok:
                vc = self._voice()
                if vc.listening:
                    vc.stop()
                else:
                    vc.size, vc.lang = self._set().get("voice_model") or "fast", self._set().get("voice_lang") or ""
                    vc.start()
                return
            self.inp.setPlaceholderText("Whisper is not available (%s); using Windows voice typing" % why)
        self._mic_windows()

    def _mic_menu(self, pos):
        from PySide6.QtGui import QActionGroup
        from PySide6.QtWidgets import QMenu
        import voice_input as vi
        st = self._set()
        m = QMenu(self)
        grp = QActionGroup(m)
        for k, (_sz, label) in vi.MODELS.items():
            a = m.addAction(label)
            a.setCheckable(True)
            a.setChecked((st.get("voice_model") or "fast") == k and st.get("voice_engine") != "windows")
            grp.addAction(a)
            a.triggered.connect(lambda _=False, k=k: self._voice_set(voice_model=k, voice_engine="whisper"))
        m.addSeparator()
        grp2 = QActionGroup(m)
        for k, label in vi.LANGS.items():
            a = m.addAction("Language: " + label)
            a.setCheckable(True)
            a.setChecked((st.get("voice_lang") or "") == k)
            grp2.addAction(a)
            a.triggered.connect(lambda _=False, k=k: self._voice_set(voice_lang=k))
        m.addSeparator()
        a = m.addAction("Send automatically when I stop talking")
        a.setCheckable(True)
        a.setChecked(bool(st.get("voice_autosend", True)))
        a.triggered.connect(lambda c: self._voice_set(voice_autosend=bool(c)))
        a = m.addAction("Use Windows voice typing instead")
        a.setCheckable(True)
        a.setChecked(st.get("voice_engine") == "windows")
        a.triggered.connect(lambda c: self._voice_set(voice_engine="windows" if c else "whisper"))
        m.exec(self.mic.mapToGlobal(pos))

    def _voice_set(self, **kw):
        st = self._set()
        st.update(kw)
        try:
            _mod().save_settings()
        except Exception:
            pass

    def _mic_windows(self):
        """Windows voice typing (Win + H) into the message box."""
        self.inp.setFocus()
        if sys.platform != "win32":
            self.inp.setPlaceholderText("Voice typing is built into Windows (Win + H); it is not available here.")
            return
        try:
            import ctypes
            u = ctypes.windll.user32
            VK_LWIN, VK_H, UP = 0x5B, 0x48, 0x0002
            u.keybd_event(VK_LWIN, 0, 0, 0)
            u.keybd_event(VK_H, 0, 0, 0)
            u.keybd_event(VK_H, 0, UP, 0)
            u.keybd_event(VK_LWIN, 0, UP, 0)
            self.inp.setPlaceholderText("Listening... speak now, then press Enter")
        except Exception:
            self.inp.setPlaceholderText("Press Win + H on the keyboard to talk, then Enter")

    # ---- light or dark, like the rest of the program
    def _dark(self):
        try:
            return not _mod().light()
        except Exception:
            return True

    def C(self):
        if self._dark():
            return dict(bg="#1b1d21", fg="#e8e8ea", inp="#121316", inp_fg="#ffffff", btn="#2a2e34", btn_fg="#ffffff", line="#3a3f46", me="#3a1217", them="#262a2f",
                        mute="rgb(190,195,202)", on="rgb(90,210,140)")
        return dict(bg="#ffffff", fg="#1c1f24", inp="#ffffff", inp_fg="#1c1f24", btn="#f1f3f5", btn_fg="#1c1f24", line="#c9ccd2", me="#fde4e7", them="#f1f3f5",
                    mute="#5f6670", on="#1f8a4c")

    def restyle(self):
        c = self.C()
        self._look = self._dark()
        self.setStyleSheet(("#helpPanel{background:%(bg)s;border:1px solid #d8132b;border-radius:12px;}QLabel{color:%(fg)s;background:transparent;}"
                            "QLineEdit{background:%(inp)s;color:%(inp_fg)s;border:1px solid %(line)s;border-radius:8px;padding:6px;}"
                            "QPushButton{background:%(btn)s;color:%(btn_fg)s;border:1px solid %(line)s;border-radius:8px;padding:5px 10px;}"
                            "QPushButton:hover{border-color:#d8132b;}") % c)
        for l in self.findChildren(QLabel):
            me = l.property("chat_me")
            if me is not None:
                l.setStyleSheet("background:%s;color:%s;border-radius:8px;padding:7px;" % (c["me"] if me else c["them"], c["fg"]))
        if hasattr(self, "mode_b"):
            self._mode_look()

    def showEvent(self, e):
        if getattr(self, "_look", None) != self._dark():        # the mode was switched while the panel was closed
            self.restyle()
        super().showEvent(e)
        try:
            if self._set().get("voice_engine") != "windows":
                import voice_input as vi
                vi.warm(vi.MODELS.get(self._set().get("voice_model") or "fast", vi.MODELS["fast"])[0])
        except Exception:
            pass

    # ---- mode: offline notes, or Claude with your own key
    def _win(self):
        return self.window()

    def online(self):
        return ai_helper.guide_online()

    def _mode_look(self):
        on = self.online()
        self.mode_b.setText("● Online" if on else "○ Offline")
        c = self.C()
        self.mode_b.setStyleSheet("QPushButton{color:%s;font-weight:700;}" % (c["on"] if on else c["mute"]))
        self.mode_b.setToolTip("Online: Claude answers, using your own API key (a few cents a day).\nOffline: answers come from the program's built-in notes. Click to switch.")

    def toggle_mode(self):
        m = _mod()
        if self.online():
            m.SETTINGS["help_mode"] = "offline"
            m.save_settings()
            self._mode_look()
            self._note("Offline: %s. Nothing leaves your computer." % ("the offline Gemma reads the built-in notes and answers" if ai_helper.local_ready() else "answering from the built-in notes (set up the offline AI in Models to let Gemma write the answers)"))
            return
        if not ai_helper.has_key():
            txt, ok = QInputDialog.getText(self, "Guide: go online",
                                           "Online, the guide asks Claude (or OpenAI) to think about your question, using your own API key.\n"
                                           "A free Claude chat account does not include an API key: keys are made at console.anthropic.com and are charged per use (the guide uses the cheapest model, a few cents a day).\n\n"
                                           "Paste your API key:", QLineEdit.EchoMode.Password)
            if not ok or not txt.strip():
                return
            m.SETTINGS["api_key"] = txt.strip()
        m.SETTINGS["help_mode"] = "online"
        m.save_settings()
        self._mode_look()
        self._note("Online: Claude answers, with the program's notes as background. Navigation ('take me to ...') and writing commands still work.")

    # ---- the chat: the newest exchange sits on top
    def _label(self, text, me):
        l = QLabel(text)
        l.setWordWrap(True)
        l.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        c = self.C()
        l.setProperty("chat_me", bool(me))
        l.setStyleSheet("background:%s;color:%s;border-radius:8px;padding:7px;" % (c["me"] if me else c["them"], c["fg"]))
        return l

    def _note(self, text):
        """A line from the guide itself (a welcome, a mode change), on top."""
        blk = QWidget()
        bl = QVBoxLayout(blk)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.addWidget(self._label(text, False))
        self.lay.insertWidget(0, blk)
        self.sa.verticalScrollBar().setValue(0)
        return blk

    def _exchange(self, q):
        """The question with its answer under it, placed at the top; returns the answer label."""
        blk = QWidget()
        bl = QVBoxLayout(blk)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(3)
        bl.addWidget(self._label(q, True))
        a = self._label("...", False)
        bl.addWidget(a)
        self.lay.insertWidget(0, blk)
        self.sa.verticalScrollBar().setValue(0)
        return a

    def clear(self):
        """Empty the chat (and what the guide remembers of it) and start again."""
        while self.lay.count():
            it = self.lay.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()
        self.hist = []
        self.busy = None
        self._note("Hi! Ask how anything in the suite works, or say where you want to go: 'take me to Costing', 'SANS XA', 'colours'. "
                   "To write: 'translate to Afrikaans: your text' or 'less AI: your text'. The newest answer is always on top.")

    _TR = re.compile(r"^\s*(?:translate(?: this| it)?(?: in)?\s*to|vertaal(?: dit)?\s*(?:na|in))\s+(afrikaans|english|engels)\s*[:\-]\s*(.+)$", re.I | re.S)
    _HU = re.compile(r"^\s*(?:(?:make (?:this|it) )?(?:sound )?less (?:like )?(?:ai|chatgpt)|humani[sz]e)\s*[:\-]\s*(.+)$", re.I | re.S)

    def _writing(self, q, a):
        """'translate to Afrikaans: ...' and 'less AI: ...' typed into the guide."""
        m = self._TR.match(q)
        if m:
            mode, body = ("af" if m.group(1).lower() == "afrikaans" else "en"), m.group(2).strip()
        else:
            m = self._HU.match(q)
            if not m:
                return False
            mode, body = "human", m.group(1).strip()
        if ai_helper.available() or self.online():
            self.busy = a

            def work():
                try:
                    self.br.got.emit(a, ai_helper.run(mode, body), False)
                except Exception as e:
                    self.br.got.emit(a, "I could not reach the AI: %s" % e, False)
            threading.Thread(target=work, daemon=True).start()
            return True
        if ai_helper.local_ready():
            self.busy = a
            a.setText("Gemma is writing...")

            def work_l():
                try:
                    self.br.got.emit(a, ai_helper.run_local(mode, body), False)
                except Exception as e:
                    out_, note_ = ai_helper.run_offline(mode, body)
                    self.br.got.emit(a, "%s\n\n(%s)" % (out_, note_), False)
            threading.Thread(target=work_l, daemon=True).start()
            return True
        out, note = ai_helper.run_offline(mode, body)
        a.setText("%s\n\n(%s)" % (out, note))
        return True

    def _offline_answer(self, q):
        """The best answer from the built-in notes, the release history and the buttons on screen; None when there is none."""
        win = self._win()
        top = help_topics.find(q, 1, scored_out=True)
        if top and top[0][0] >= 2:
            return "%s\n\n%s" % (top[0][1], top[0][2])
        notes = help_kb.search(q, 1)
        if top and not notes:
            return "%s\n\n%s" % (top[0][1], top[0][2])
        if notes:
            sc, ver, title, text = notes[0]
            return "%s%s\n\n%s" % (title, (" (version %s)" % ver) if ver else "", help_kb.excerpt(text, q))
        hits = help_kb.where_is(win, q)
        if hits:
            return "These buttons look related:\n" + "\n".join("%s  >  %s" % (w, l) for _s, w, l in hits)
        return None

    def ask(self, q):
        q = (q or "").strip()
        if not q or self.busy is not None:
            return
        self.inp.clear()
        a = self._exchange(q)
        if self._writing(q, a):
            return
        tgt = help_nav.resolve(q)                           # 'take me to ...': go there
        dyn = help_nav.dynamic(self._win(), q)              # any tab, sub-tab or menu command of the program
        if dyn and (not tgt or len(dyn[0].split(">")[-1].split()) >= 2 and len(help_nav._words(q)) >= 2):
            a.setText(help_nav.go_dynamic(dyn))             # a more exact place than the tool's name ('orders sent', 'register email account')
            return
        if tgt:
            a.setText(help_nav.go(self._win(), tgt))
            return
        long_ = bool(_EXPLAIN.search(q))
        if long_ and not self.online() and _GENERAL.search(q):
            a.setText(help_topics.overview())               # a new user, offline: the whole walk through from the built-in notes
            return
        if not self.online() and ai_helper.local_ready():
            return self._ask_gemma(q, a)
        if not self.online():
            r = self._offline_answer(q)
            a.setText(r or "I do not have a note on that. Try other words (the name of the tool or the button), or click Offline at the top to switch to Online so Claude can think about it.")
            return
        # online: Claude, given the notes that match the question
        self.busy = a
        hist = list(self.hist[-6:])
        self.hist += [("user", q)]
        ctx = [help_topics.all_text()]
        extra = help_kb.search(q, 3)
        if extra:
            ctx.append("RELATED RELEASE NOTES:\n" + "\n".join("- %s (v%s): %s" % (t_, v_, help_kb.excerpt(x_, q, 700)) for _s, v_, t_, x_ in extra))
        wi = help_kb.where_is(self._win(), q, 6)
        if wi:
            ctx.append("BUTTONS AND MENUS ON SCREEN:\n" + "\n".join("- %s > %s" % (w, l) for _s, w, l in wi))

        def work():
            try:
                dest = ""
                try:
                    dest = "\n".join("- " + l_.replace("\u203A", ">") for l_, _f, _s in self._win().command_list())[:6000]
                except Exception:
                    pass
                txt = ai_helper.ask(q, hist, "\n".join(ctx), long=long_, destinations=dest)
                self.br.got.emit(a, txt, True)
            except Exception as e:
                fb = self._offline_answer(q)
                self.br.got.emit(a, ("I could not reach the AI (%s).%s" % (e, ("\n\nFrom the built-in notes:\n" + fb) if fb else "")), False)
        threading.Thread(target=work, daemon=True).start()

    def _fallback(self, a, q):
        if self.busy is a:
            self.busy = None
        if self.hist and self.hist[-1][0] == "user":
            self.hist = self.hist[:-1]
        self.busy = None
        self._ask_gemma_notes(q, a)

    def _notes_for(self, q):
        """The notes that match the question, as plain text for the offline Gemma (it has a small window, so only the best ones go in)."""
        parts = []
        for t_, a_ in help_topics.find(q, 5):
            parts.append("- %s: %s" % (t_, a_))
        for _s, v_, t_, x_ in help_kb.search(q, 3):
            parts.append("- (release note %s) %s: %s" % (v_, t_, help_kb.excerpt(x_, q, 600)))
        wi = help_kb.where_is(self._win(), q, 6)
        if wi:
            parts.append("BUTTONS AND MENUS ON SCREEN:\n" + "\n".join("- %s > %s" % (w, l) for _s, w, l in wi))
        return "\n".join(parts) or help_topics.overview()[:3000]

    _LIBQ = re.compile(r"^\s*(?:library|bibliotheek|my documents?)\s*[:\-]\s*(.+)$", re.I | re.S)
    _WEBQ = re.compile(r"^\s*(?:search(?: the (?:web|internet))?|google|look up|soek(?: op die internet)?)\s*[:\-]\s*(.+)$", re.I | re.S)
    _USAGE = re.compile(r"\b(how (?:do|can|to|should) (?:i|we|you)|where (?:do|can|is|are)|which (?:button|tab|menu)|button|tab|menu|click|take me|show me where|open the|in the program|"
                        r"in the suite|hoe (?:doen|kan|werk)|waar)\b", re.I)
    _RULEQ = re.compile(r"\b(sans|nbr|by-?law|zoning|regulation|clause|section|requirement|requires?|allowed|permitted|minimum|maximum|coverage|building line|setback|"
                        r"fire|escape|glazing|climatic|xa\b|10400|council|scheme|standard|spec(?:ification)?|wet\s?fabric)\b", re.I)

    def _lib_dir(self):
        return _mod().SETTINGS.get("library_dir") or __import__("library").default_dir()

    def _ask_docs_path(self, q, a, force_lib=False, force_web=False):
        """Library first, then the internet (when switched on): the answer is written by Gemma from the pieces found, with the sources named."""
        import library as LIB
        import websearch as WS
        M = _mod()
        web_on = bool(M.SETTINGS.get("ai_web"))
        self.busy = a
        hist = list(self.hist[-4:])
        self.hist += [("user", q)]
        folder = self._lib_dir()

        def work():
            try:
                acc = []

                def tok(t):
                    acc.append(t)
                    self.br.part.emit(a, "".join(acc))
                lib_txt, srcs, pages = "", [], []
                if not force_web and LIB.files(folder):
                    self.br.part.emit(a, "Searching your library...")
                    try:
                        LIB.index(folder)                                  # new or changed files only; quick when nothing changed
                    except Exception:
                        pass
                    lib_txt, srcs = LIB.context(folder, q)
                if not lib_txt and (web_on or force_web):
                    wq = q if force_web else ai_helper.web_query(q)
                    if force_web and len(wq.split()) > 12:
                        wq = ai_helper.web_query(q) or wq
                    if wq:
                        self.br.part.emit(a, "Searching the internet for: %s ..." % wq)
                        pages = WS.gather(wq)
                        srcs = [p["url"] for p in pages]
                if not lib_txt and not pages:
                    return False
                self.br.part.emit(a, "Gemma is reading %s..." % ("your documents" if lib_txt else "the web pages"))
                txt = ai_helper.ask_docs(q, hist, lib_txt, pages, tok)
                if srcs:
                    txt += "\n\nSources: " + "; ".join(srcs[:6])
                self.br.got.emit(a, txt, True)
                return True
            except Exception as e:
                self.br.got.emit(a, "That did not work: %s" % e, False)
                return True
        return work

    def _ask_gemma(self, q, a):
        """Offline, with Gemma installed: the best notes are handed to Gemma, which writes the answer here, live."""
        mq = self._LIBQ.match(q)
        wq_ = self._WEBQ.match(q)
        M = _mod()
        usage = bool(self._USAGE.search(q))                      # 'how do I ...', 'where is the button': that is about the program itself
        import library as _LIB
        lib_has = bool(_LIB.files(self._lib_dir()))                  # documents in the folder (they are read into the index when first asked)
        if mq or wq_ or (not usage and (lib_has or M.SETTINGS.get("ai_web"))):
            qq = (mq or wq_).group(1).strip() if (mq or wq_) else q
            work = self._ask_docs_path(qq, a, force_lib=bool(mq), force_web=bool(wq_))
            if mq and not lib_has:
                a.setText("The library is empty. Add your documents in Models > Library and internet..., then ask again.")
                self.busy = None
                self.hist = self.hist[:-1] if self.hist and self.hist[-1][0] == "user" else self.hist
                return
            a.setText("...")
            res = {"ok": None}

            def wrap():
                res["ok"] = work()
                if res["ok"] is False:                       # nothing in the library and no web: the normal help notes
                    self.br.part.emit(a, "...")
                    self.br.fallback.emit(a, q)
            threading.Thread(target=wrap, daemon=True).start()
            return
        self._ask_gemma_notes(q, a)

    def _ask_gemma_notes(self, q, a):
        self.busy = a
        hist = list(self.hist[-4:])
        self.hist += [("user", q)]
        notes = self._notes_for(q)
        a.setText("Gemma is reading the notes...")

        def work():
            try:
                dest = ""
                try:
                    dest = "\n".join("- " + l_.replace("\u203A", ">") for l_, _f, _s in self._win().command_list())[:1800]
                except Exception:
                    pass
                acc = []

                def tok(t):
                    acc.append(t)
                    self.br.part.emit(a, "".join(acc))
                txt = ai_helper.ask_local(q, hist, notes, tok, dest)
                self.br.got.emit(a, txt or (self._offline_answer(q) or "I do not have a note on that."), True)
            except Exception as e:
                fb = self._offline_answer(q)
                self.br.got.emit(a, ("The offline AI did not answer (%s).%s" % (e, ("\n\nFrom the built-in notes:\n" + fb) if fb else "")), False)
        threading.Thread(target=work, daemon=True).start()

    def _reply(self, label, text, ok):
        m_ = re.search(r"\[\[go:\s*(.+?)\]\]", text or "")
        if m_:                                              # the AI chose a place: take the user there
            text = re.sub(r"\s*\[\[go:.*?\]\]\s*", "", text).strip()
            try:
                want = m_.group(1).strip().lower()
                for l_, fn_, _s in self._win().command_list():
                    if l_.replace("\u203A", ">").strip().lower() == want:
                        fn_()
                        break
            except Exception:
                pass
        label.setText(text)
        if self.busy is label:
            self.busy = None
        if ok:
            self.hist.append(("assistant", text))
        else:
            self.hist = self.hist[:-1] if self.hist and self.hist[-1][0] == "user" else self.hist
        self.sa.verticalScrollBar().setValue(0)


class HelpBubble(QObject):
    """Sits at the bottom-right of its window and follows it when resized."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.btn = QPushButton("", win)
        from PySide6.QtGui import QIcon
        self.btn.setIcon(QIcon(_icon("chat", "#ffffff", 24)))
        self.btn.setIconSize(QSize(24, 24))
        self.btn.setFixedSize(44, 44)
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.setToolTip("Guide: ask how things work, or say where you want to go")
        self.btn.setStyleSheet("QPushButton{background:#d8132b;color:#ffffff;font-size:20px;font-weight:700;border-radius:22px;border:2px solid #ffffff;}QPushButton:hover{background:#ee1d36;}")
        self.btn.clicked.connect(self.toggle)
        self.panel = HelpPanel(win)
        self.panel.hide()
        win.installEventFilter(self)
        self.place()
        self.btn.show()
        self.btn.raise_()

    def toggle(self):
        self.panel.setVisible(not self.panel.isVisible())
        self.place()
        if self.panel.isVisible():
            self.panel.raise_()
            self.panel._mode_look()
            self.panel.inp.setFocus()

    def place(self):
        w, h = self.win.width(), self.win.height()
        self.btn.move(w - 60, h - 60)
        self.panel.move(max(8, w - 396), max(8, h - 68 - self.panel.height()))
        self.btn.raise_()

    def eventFilter(self, o, e):
        if o is self.win and e.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self.place()
        return False
