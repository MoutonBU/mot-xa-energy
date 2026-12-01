"""The Writing menu (spelling, grammar, translate, shorter...) and the Speak button for any email box.
The Mail tool's New message window has its own copy of this; the drawing register uses this one, so the same helpers are there when an issue is sent."""
import html as _html
import threading as _th

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QMenu, QMessageBox, QPushButton, QTextBrowser, QVBoxLayout)


class WritingTools(QObject):
    _ai_done = Signal()
    _draft_done = Signal()
    _tok = Signal(str)
    _refine_sig = Signal()

    def __init__(self, owner, S, save, get_text, set_text, status, insert_text=None, get_to=None, set_to=None, get_subject=None, set_subject=None, has_pics=None, edit=None):
        """owner: the window the dialogs belong to; S: the settings dict; save(): saves them.
        get_text()/set_text(t): the email's typed text; status(t): shows a line to the person.
        insert_text(t): types words where the cursor is; get_to/set_to, get_subject/set_subject: optional, used when the voice writes a whole email."""
        super().__init__(owner)
        self.owner, self.S, self.save = owner, S, save
        self.get_text, self.set_text, self.status = get_text, set_text, status
        self.insert_text = insert_text
        self.get_to, self.set_to, self.get_subject, self.set_subject = get_to, set_to, get_subject, set_subject
        self.has_pics = has_pics or (lambda: False)
        self._edit = edit                       # the text box: when part of the text is selected, only that part is rewritten
        self._sel = None
        self.ai_btn = QPushButton("Writing  ▾")
        self.ai_btn.setToolTip("Fix spelling and grammar, translate to Afrikaans or English, make it sound less like AI, shorter, more formal or friendlier. You see every change before it is used.")
        self.ai_btn.clicked.connect(self._ai_menu)
        self.mic_btn = QPushButton("\U0001F3A4 Speak")
        self.mic_btn.setToolTip("Talk instead of typing. Say 'write a mail to Hennie saying we are busy with the drawings and he will have them shortly' and the email is written for you. "
                                "Anything else you say is typed into the message where the cursor is.")
        self.mic_btn.clicked.connect(self._voice_toggle)
        self.voice_box = QComboBox()
        self.voice_box.setToolTip("How carefully your voice is listened to. Low is the fastest, High is the most accurate but slower (and a bigger model).")
        for key, label in (("fast", "Voice: Low (fast)"), ("good", "Voice: Medium"), ("best", "Voice: High (slow)")):
            self.voice_box.addItem(label, key)
        self.voice_box.setCurrentIndex(max(0, self.voice_box.findData(self.S.get("voice_model") or "fast")))
        self.voice_box.setMinimumWidth(150)
        self.voice_box.activated.connect(self._voice_level)
        self._ai_done.connect(self._ai_finish)
        self._draft_done.connect(self._draft_finish)
        try:
            import voice_input as _vi
            self.vbar = _vi.VoiceBar()
        except Exception:
            self.vbar = None
        self._vc = None
        self._tok.connect(self._on_tok)
        self._refine_sig.connect(self._refine_done)
        self.prewarm()

    def edit(self):
        e = self._edit
        return e() if callable(e) else e

    def prewarm(self):
        """The speech model and Gemma are made ready while the window opens, so nothing waits after you have spoken."""
        try:
            import voice_input as vi
            vi.prefetch(vi.MODELS.get(self.S.get("voice_model") or "fast", vi.MODELS["fast"])[0])
        except Exception:
            pass
        try:
            import local_ai as LA
            if self.S.get("writer", "auto") != "online":
                LA.prewarm()
        except Exception:
            pass

    def _voice_level(self, i):
        import voice_input as vi
        key = self.voice_box.itemData(i)
        self.S["voice_model"] = key
        try:
            self.save()
        except Exception:
            pass
        if self._vc is not None:
            self._vc.size = key
        name = vi.MODELS.get(key, vi.MODELS["fast"])[0]
        if vi.model_cached(name):
            self.status("Voice set to %s." % self.voice_box.itemText(i).replace("Voice: ", ""))
            vi.warm(name)
        else:
            self.status("Getting the %s voice model (%d MB) in the background. You can also follow it in the Models menu." % (self.voice_box.itemText(i).replace("Voice: ", ""), vi.SIZES.get(name, 500)))
            vi.prefetch(name)

    # ---- speaking
    def _voice_obj(self):
        if self._vc is None:
            import voice_input as vi
            self._vc = vi.Voice(self.owner, self.S.get("voice_model") or "fast", self.S.get("voice_lang") or "")
            self._vc.state.connect(lambda t: self.status(t) if t else None)
            self._vc.partial.connect(lambda t: self.status("Hearing: " + t[-120:]) if self._vc.listening else None)
            self._vc.text.connect(self._voice_text)
            self._vc.failed.connect(lambda why: self.status("Voice: " + why))
            self._vc.active.connect(lambda on: self.mic_btn.setStyleSheet("QPushButton{background:#c0293a;color:white;}" if on else ""))
            self._vc.active.connect(lambda on: self.mic_btn.setText("⏹ Stop" if on else "\U0001F3A4 Speak"))
            if self.vbar is not None:
                self.vbar.attach(self._vc)
        return self._vc

    def _voice_toggle(self):
        import voice_input as vi
        ok, why = vi.available()
        if not ok:
            self.status("Voice is not available: %s." % why)
            return
        vc = self._voice_obj()
        if vc.listening:
            vc.stop()
        else:
            vc.size, vc.lang = self.S.get("voice_model") or "fast", self.S.get("voice_lang") or ""
            vc.start()

    def _voice_text(self, t):
        import ai_helper as _AH
        if _AH.is_instruction(t):
            self._voice_draft(t)
        elif self.insert_text:
            ed = self.edit()
            p0 = len(ed.toPlainText()) if ed is not None else None
            c0 = ed.textCursor().position() if ed is not None else None
            self.insert_text(t + " ")
            self.status("Typed what you said.")
            if ed is not None and c0 is not None:
                self._refine(t, c0)
        else:
            cur = self.get_text().rstrip()
            self.set_text((cur + " " if cur else "") + t)
            self.status("Typed what you said.")

    def _refine(self, said, pos):
        """What you said is typed at once, exactly as heard. Gemma (when it is already running on this computer) then tidies the spelling and grammar of just those words."""
        import local_ai as LA
        import ai_helper as _AH
        try:
            if self.S.get("voice_refine", True) is False or not LA.installed() or self.S.get("writer", "auto") == "online":
                return
            p = LA._proc["p"]
            if not p or p.poll() is not None:
                LA.prewarm()                                      # not awake yet: this one stays as heard, the next ones are polished
                return
        except Exception:
            return
        box = {}

        def work():
            try:
                box["out"] = _AH.run_local("fix", said)
            except Exception:
                box["out"] = ""
            self._refine_box = (box, said, pos)
            self._refine_sig.emit()
        _th.Thread(target=work, daemon=True).start()

    def _refine_done(self):
        box, said, pos = getattr(self, "_refine_box", ({}, "", 0))
        new = (box.get("out") or "").strip()
        ed = self.edit()
        if not new or ed is None or new == said.strip() or not (0.5 * len(said) <= len(new) <= 1.8 * len(said) + 10):
            return
        t = ed.toPlainText()
        if t[pos:pos + len(said)] != said:
            return                                                # you have changed that part since: leave it alone
        from PySide6.QtGui import QTextCursor
        c = ed.textCursor()
        keep = c.position()
        c.setPosition(pos)
        c.setPosition(pos + len(said), QTextCursor.MoveMode.KeepAnchor)
        c.insertText(new)
        delta = len(new) - len(said)
        if keep >= pos + len(said):
            c2 = ed.textCursor()
            c2.setPosition(keep + delta)
            ed.setTextCursor(c2)
        self.status("Tidied by Gemma.")

    def _engine_for_draft(self):
        import ai_helper as _AH
        import local_ai as _LA
        on, loc = _AH.available(), bool(_LA.installed())
        wr = self.S.get("writer", "auto")
        return "online" if (wr == "online" and on) else "local" if loc else "online" if on else ""

    def _ask_online(self, text):
        if self.S.get("ai_mail_ok"):
            return True
        if QMessageBox.question(self.owner, "Writing help", text) != QMessageBox.StandardButton.Yes:
            return False
        self.S["ai_mail_ok"] = True
        try:
            self.save()
        except Exception:
            pass
        return True

    def _voice_draft(self, instr):
        import ai_helper as _AH
        import contacts as _CT
        eng = self._engine_for_draft()
        if not eng:
            if QMessageBox.question(self.owner, "Write the email from my voice", "To write the email for you, the offline AI (Gemma, free, works without internet) must be set up on this computer first. Set it up now?") == QMessageBox.StandardButton.Yes:
                self._ai_setup()
            else:
                self.status("To write an email from your voice, set up the offline AI (Writing menu, last item) or turn Online on.")
            return
        if eng == "online" and not self._ask_online("This sends what you said to your AI provider using your own key. Continue?"):
            return
        nm, ad, _first = _CT.find(instr)
        self._draft_to = (nm, ad)
        self._stream = {"buf": "", "subj_done": False, "start": None, "live": False}
        self.status("Writing the email from what you said (%s)..." % ("on this computer" if eng == "local" else "Claude"))
        box = {}
        lang = "Afrikaans" if __import__("local_ai").looks_afrikaans(instr) else "English"
        ask = "WRITE THE EMAIL IN %s.\n\nInstruction: %s" % (lang.upper(), instr.strip()) + ("\n\n(The recipient is: %s)" % nm if nm else "")

        def work():
            try:
                if eng == "local":
                    import local_ai as LA
                    LA.chat_stream(_AH.DRAFT_SYSTEM, ask, self._tok.emit, max_tokens=450, temperature=0.4)
                    box["streamed"] = True
                else:
                    box["out"] = _AH.draft_email(instr, eng, nm)
            except Exception as e:
                box["err"] = str(e)
            self._draft_box = box
            self._draft_done.emit()
        _th.Thread(target=work, daemon=True).start()

    def _append_live(self, text):
        """Types text at the end of the email, the way a person would."""
        ed = self.edit()
        if ed is None:
            cur = self.get_text()
            self.set_text(cur + text)
            return
        from PySide6.QtGui import QTextCursor
        c = ed.textCursor()
        c.movePosition(QTextCursor.MoveOperation.End)
        c.insertText(text)
        ed.setTextCursor(c)

    def _on_tok(self, piece):
        st = getattr(self, "_stream", None)
        if st is None:
            return
        if not st["subj_done"]:
            st["buf"] += piece
            first_line = st["buf"].lstrip()
            low = first_line.lower()
            if "\n" not in first_line and len(first_line) < 80 and (low.startswith("subject") or low.startswith("onderwerp") or "subject".startswith(low) or "onderwerp".startswith(low)):
                return                                           # still reading the subject line
            st["subj_done"] = True
            import re as _re
            m = _re.match(r"\s*(?:subject|onderwerp)\s*:\s*(.*?)\s*\n+(.*)$", st["buf"], _re.I | _re.S)
            if m:
                subj, rest = m.group(1).strip(), m.group(2)
            else:
                subj, rest = "", st["buf"]
            if subj and self.set_subject and self.get_subject and not (self.get_subject() or "").strip():
                self.set_subject(subj)
            self._begin_live()
            if rest:
                self._append_live(rest)
            return
        self._append_live(piece)

    def _begin_live(self):
        st = self._stream
        cur = self.get_text().rstrip()
        if cur:
            self._append_live("\n\n") if self.edit() is not None else None
        ed = self.edit()
        if ed is not None:
            st["start"] = len(ed.toPlainText())
        st["live"] = True
        nm, ad = getattr(self, "_draft_to", ("", ""))
        if ad and self.set_to and self.get_to and not (self.get_to() or "").strip():
            self.set_to(ad)

    def _draft_finish(self):
        box = getattr(self, "_draft_box", {})
        if "err" in box:
            self.status("Could not write it: %s" % box["err"])
            return
        if box.get("streamed"):
            st = self._stream or {}
            if st and not st.get("subj_done") and st.get("buf"):
                st["subj_done"] = True
                self._begin_live()
                self._append_live(st["buf"])
            ed = self.edit()
            if ed is not None and st.get("start") is not None:                     # take out lines that are only a [placeholder], like the model's own signature line
                import re as _re
                t = ed.toPlainText()
                head, tail = t[:st["start"]], t[st["start"]:]
                tail2 = "\n".join(l for l in tail.splitlines() if not _re.match(r"^\s*\[[^\]]+\]\s*$", l)).strip()
                if tail2 != tail.strip():
                    from PySide6.QtGui import QTextCursor
                    c = ed.textCursor()
                    c.setPosition(st["start"])
                    c.movePosition(QTextCursor.MoveOperation.End, QTextCursor.MoveMode.KeepAnchor)
                    c.insertText(tail2)
            nm, ad = getattr(self, "_draft_to", ("", ""))
            self._stream = None
            self.status("Email written from your voice%s. Read it before you send." % ("" if ad or not nm else " (no saved address for %s: fill in To)" % nm))
            return
        subj, body = box.get("out", ("", ""))
        nm, ad = getattr(self, "_draft_to", ("", ""))
        if ad and self.set_to and self.get_to and not (self.get_to() or "").strip():
            self.set_to(ad)
        if subj and self.set_subject and self.get_subject and not (self.get_subject() or "").strip():
            self.set_subject(subj)
        cur = self.get_text().strip()
        self.set_text((cur + "\n\n" + body) if cur else body)
        self.status("Email written from your voice%s. Read it before you send." % ("" if ad or not nm else " (no saved address for %s: fill in To)" % nm))

    # ---- the Writing menu
    def _ai_menu(self):
        import ai_helper as _AH
        import local_ai as _LA
        m = QMenu(self.owner)
        on = _AH.available()
        loc = bool(_LA.installed())
        for k, (label, _s) in _AH.MODES.items():
            offline = k in _AH.OFFLINE
            a = m.addAction(label + ("" if (on or loc) else ("   (works offline, standard wording)" if k in ("af", "en") else "   (works offline)" if offline else "   (needs Online or the offline AI)")))
            a.setEnabled(on or offline or loc)
            a.triggered.connect(lambda _=False, k=k: self._ai_fix(k))
        m.addSeparator()
        m.addAction("Offline AI (Gemma): set up, test, choose online or offline...").triggered.connect(self._ai_setup)
        m.exec(self.ai_btn.mapToGlobal(self.ai_btn.rect().bottomLeft()))

    def _ai_setup(self):
        import local_ai_ui as _LU
        _LU.OfflineAIDialog(self.owner, self.S, self.save).exec()

    def _ai_fix(self, mode="fix", force=None):
        import ai_helper as _AH
        import local_ai as _LA
        text, self._sel = self.get_text().strip(), None
        try:
            ed = self.edit()
            c = ed.textCursor() if ed is not None else None
            if c is not None and c.hasSelection() and c.selectedText().strip():
                self._sel = (c.selectionStart(), c.selectionEnd())
                text = c.selectedText().replace("\u2029", "\n").strip()
        except Exception:
            self._sel = None
        if not text:
            self.status("Type something first.")
            return
        self._ai_mode, self._ai_note, self._ai_engine = mode, "", ""
        on = _AH.available()
        loc = bool(_LA.installed())
        use = force
        if use is None:
            wr = self.S.get("writer", "auto")
            if wr == "online":
                use = "online" if on else ("local" if loc else None)
            else:
                use = "local" if loc else ("online" if on else None)
                if use == "local" and on and wr == "auto" and self.S.get("writer_af_online") and (mode == "af" or _LA.looks_afrikaans(text)):
                    use = "online"
        box = {}
        if use == "local":
            self._ai_engine = "local"
            self.ai_btn.setEnabled(False)
            self.status("Gemma is working on it, on this computer (the first time it needs a minute to wake up)...")

            def work_l():
                try:
                    box["out"] = _AH.run_local(mode, text)
                except Exception as e:
                    box["err"] = str(e)
                self._ai_done.emit()
            self._ai_box, self._ai_text = box, text
            _th.Thread(target=work_l, daemon=True).start()
            return
        if use != "online":
            if mode not in _AH.OFFLINE:
                self.status("Turn Online on and add your key in Settings, or set up the offline AI (Writing menu, last item).")
                return
            out, note = _AH.run_offline(mode, text)
            self._ai_box, self._ai_text, self._ai_note = {"out": out}, text, note
            self._ai_finish()
            return
        self._ai_engine = "online"
        if not self._ask_online("This sends the text you typed (not attachments) to your AI provider using your own key. Continue?"):
            return
        self.ai_btn.setEnabled(False)
        self.status("Claude is working on it...")

        def work():
            try:
                box["out"] = _AH.run(mode, text)
            except Exception as e:
                box["err"] = str(e)
            self._ai_done.emit()
        self._ai_box, self._ai_text = box, text
        _th.Thread(target=work, daemon=True).start()

    def _ai_finish(self):
        import ai_helper as _AH
        self.ai_btn.setEnabled(True)
        box = self._ai_box
        if "err" in box:
            self.status("Could not check: %s" % box["err"])
            return
        new = box.get("out", "")
        if new.strip() == self._ai_text.strip():
            self.status("Nothing to change. It reads well." + ((" " + self._ai_note) if self._ai_note else ""))
            return
        self.status("")
        d = QDialog(self.owner)
        d.setWindowTitle("Writing help: the changes")
        d.resize(620, 420)
        lv = QVBoxLayout(d)
        _loc = getattr(self, "_ai_engine", "") == "local"
        lv.addWidget(QLabel("Red is removed, green is added. " + ("Accept to change the part you selected." if self._sel else "Accept to put this text in your email.") + (("\n" + self._ai_note) if self._ai_note else "")
                            + ("\nWritten offline by Gemma on this computer. Small models can slip, especially in Afrikaans: read it, or redo it with the online AI." if _loc else "")))
        tb = QTextBrowser()
        tb.setHtml("<div style='font-size:14px'>%s</div>" % _AH.diff_html(self._ai_text, new, _html.escape))
        lv.addWidget(tb, 1)
        r = QHBoxLayout()
        ok, no = QPushButton("Accept"), QPushButton("Cancel")
        ok.clicked.connect(d.accept)
        no.clicked.connect(d.reject)
        r.addStretch(1)
        if _loc and _AH.available():
            redo = QPushButton("Redo with online AI")
            redo.setToolTip("Sends the text you typed to your AI provider (Claude) and shows its version instead.")
            redo.clicked.connect(lambda: d.done(2))
            r.addWidget(redo)
        r.addWidget(ok)
        r.addWidget(no)
        lv.addLayout(r)
        res = d.exec()
        if res == 2:
            self._ai_fix(self._ai_mode, force="online")
            return
        if res == QDialog.DialogCode.Accepted:
            if self.has_pics():
                self.status("The email has pictures in the typed part, so the corrected text was not put in. Copy it from the review if you want it.")
                return
            if self._sel and self.edit() is not None:
                try:
                    c = self.edit().textCursor()
                    c.setPosition(self._sel[0])
                    c.setPosition(self._sel[1], c.MoveMode.KeepAnchor)
                    c.insertText(new)
                    self.status("Corrected the part you selected.")
                    return
                except Exception:
                    pass
            self.set_text(new)
            self.status("Corrected text placed in your email.")
