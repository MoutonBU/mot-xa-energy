"""Claude (or the chosen provider) as a writing helper and a help guide. It uses the user's own key from Settings > Online, so nothing is sent unless that is switched on."""
import difflib
import re
import sys


def _mod():
    return sys.modules.get("mot_xa_energy") or sys.modules.get("__main__")


def available():
    try:
        return bool(_mod().online_ready())
    except Exception:
        return False


def _fast_model():
    """A cheap, quick model when the provider is Claude (Haiku); otherwise the person's own model choice."""
    try:
        m = _mod()
        if str(m.SETTINGS.get("provider", "Claude (Anthropic)")).startswith("Claude") and not (m.SETTINGS.get("model") or "").strip():
            return (m.SETTINGS.get("help_model") or "").strip() or "claude-sonnet-5-5"
    except Exception:
        pass
    return None


def _effort():
    try:
        m = _mod()
        return m.ai_effort("help") if str(m.SETTINGS.get("provider", "Claude (Anthropic)")).startswith("Claude") else None
    except Exception:
        return None


def has_key():
    try:
        return bool(_mod().SETTINGS.get("api_key", "").strip())
    except Exception:
        return False


def guide_online():
    """The guide's own Offline / Online switch: Online needs a key; it does not depend on the Online mode tick used for reading screenshots."""
    try:
        return _mod().SETTINGS.get("help_mode") == "online" and has_key()
    except Exception:
        return False


FIX_SYSTEM = ("You are a careful proof-reader for business emails written by a South African architect. The text may be English, Afrikaans or a mix. "
              "Fix spelling, grammar and punctuation only. Keep the writer's meaning, tone, wording, language and line breaks. Do not add greetings, sign-offs or new sentences. "
              "Never change names, numbers, addresses, dates or technical terms. Reply with the corrected text only, nothing else.")


_KEEP = "Keep names, numbers, addresses, dates and technical terms exactly. Keep the line breaks. Reply with the resulting text only, nothing else."
MODES = {
    "fix": ("Fix spelling and grammar", FIX_SYSTEM),
    "af": ("Translate to Afrikaans", "Translate this business email into natural, everyday South African Afrikaans (not stiff or word for word). " + _KEEP),
    "en": ("Translate to English", "Translate this business email into natural, plain South African English. " + _KEEP),
    "human": ("Sound less like AI", "Rewrite this email so it sounds like a real, busy person wrote it: plain words, short sentences, no filler or stock phrases, no long dashes, no "
              "'I hope this finds you well', no 'delve', 'leverage' or 'seamless', no lists unless needed. Keep the meaning and the language it is written in. " + _KEEP),
    "short": ("Make it shorter", "Make this email shorter and to the point without losing any request, date or number. Keep the language and tone. " + _KEEP),
    "formal": ("More formal", "Make this email more formal and professional. Keep the language. " + _KEEP),
    "friendly": ("Friendlier", "Make this email warmer and friendlier but still professional. Keep the language. " + _KEEP),
}
OFFLINE = ("af", "en", "human")                  # what works without the internet


def run(mode, text):
    out = _mod().ai_request(text, max_tokens=2500, system=MODES[mode][1], model=_fast_model(), effort=_effort()).strip()
    out = re.sub(r"^```\w*\n|\n```$", "", out).strip()
    return out or text


def run_local(mode, text):
    """The same jobs with Gemma running on this computer (local_ai.py). Needs no key and no internet."""
    import local_ai as LA
    out = LA.chat(MODES[mode][1], text, max_tokens=min(2500, 400 + 3 * len(text)), temperature=0.2)
    return out or text


DRAFT_SYSTEM = ("You write emails for Mouton Burger, an architect at MCP Architecture & Interiors in South Africa. He dictated what he wants to say; write the email he will send. "
                "Rules: natural, warm, professional, plain everyday words, short (usually 2 to 5 sentences). Write in the language he spoke (Afrikaans if the instruction is Afrikaans, "
                "unless he names another language). Use ONLY the facts he gave: never invent dates, times, prices, amounts, names, attachments, meetings or promises that he did not say. "
                "Greet the recipient by first name if a name was given, otherwise 'Hi,' (Afrikaans: 'Goeie dag,'). End with 'Kind regards,' (Afrikaans: 'Groete,') and no name: his signature is added by the program. "
                "Reply in exactly this form: first line 'Subject: <short subject>', then a blank line, then the email body. Nothing else.")
_INSTR = re.compile(r"^\W*(?:(?:ok(?:ay)?|hey|hi|please|asseblief|can you|could you|would you|kan jy|sal jy|i want you to|i need you to)[\s,]+)*"
                    r"(?:write|draft|compose|create|make|prepare|send|skryf|stuur|maak|stel|saamstel)\b.{0,80}?\b(?:mails?|e-?mails?|e-?pos|epos|letter|brief|message|boodskap|note|nota)\b", re.I | re.S)


_INSTR2 = re.compile(r"^\W*(?:(?:ok(?:ay)?|hey|hi|please|asseblief)[\s,]+)*(?:e-?mail|mail|e-?pos|epos)\s+(?:to\s+|vir\s+|aan\s+)?\w[\w .'-]{0,40}?\s+(?:saying|say|that|telling|to say|om te s[eê]|dat|en s[eê])\b", re.I)


def is_instruction(text):
    """True when what was said is an order to write an email ('write a mail to ... saying ...', or 'email Yuan saying ...'), not words to type into the email."""
    return bool(_INSTR.search(text or "") or _INSTR2.search(text or ""))


def draft_email(instruction, engine="local", to_name=""):
    """(subject, body) written from a spoken instruction. engine: 'local' (Gemma on this computer) or 'online' (Claude)."""
    import local_ai as _LA
    lang = "Afrikaans" if _LA.looks_afrikaans(instruction) else "English"
    ask = "WRITE THE EMAIL IN %s.\n\nInstruction: %s" % (lang.upper(), instruction.strip()) + ("\n\n(The recipient is: %s)" % to_name if to_name else "")
    if engine == "local":
        import local_ai as LA
        out = LA.chat(DRAFT_SYSTEM, ask, max_tokens=700, temperature=0.4)
    else:
        out = _mod().ai_request(ask, max_tokens=900, system=DRAFT_SYSTEM, model=_fast_model(), effort=_effort()).strip()
    out = re.sub(r"^```\w*\n|\n```$", "", out).strip()
    out = "\n".join(l for l in out.splitlines() if not re.match(r"^\s*\[[^\]]+\]\s*$", l)).strip()
    m = re.match(r"\s*(?:subject|onderwerp)\s*:\s*(.+?)\s*\n+(.*)$", out, re.I | re.S)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return "", out


def fix_text(text):
    return run("fix", text)


def local_ready():
    """True when the offline Gemma is set up on this computer and the person has not switched it off."""
    try:
        import local_ai as LA
        if not LA.installed():
            return False
        try:
            return _mod().SETTINGS.get("local_ai_off") is not True
        except Exception:
            return True
    except Exception:
        return False


def ask_local(question, history, notes_text, on_token, destinations=""):
    """The guide's answer from the offline Gemma: it reads the best-matching notes and writes the answer, streamed. Returns the full text."""
    import local_ai as LA
    sysm = ("You are the friendly help guide inside the MCP Practice Suite, a desktop program used by a small South African architecture practice. "
            "Answer in a few short sentences, plainly, naming the exact tab, button or menu to click. Use ONLY the notes below; if the answer is not in them, say you are not sure "
            "and suggest asking Mouton. Never invent buttons. If the user writes Afrikaans, answer in Afrikaans.\n\nNOTES:\n" + notes_text[:9000])
    if destinations:
        sysm += ("\n\nPLACES THE USER CAN BE TAKEN TO (exact names):\n" + destinations[:1800] +
                 "\nIf the user asks to go to or open one of these, put [[go: exact name]] on the last line and say in one short sentence where you are taking them.")
    chat = "".join("%s: %s\n" % ("User" if r == "user" else "Guide", t) for r, t in history[-4:])
    ask = (("Earlier in this chat:\n" + chat + "\n") if chat else "") + "Question: " + question
    return LA.chat_stream(sysm, ask, on_token, max_tokens=500, temperature=0.2).strip()


def web_query(question, history=None):
    """Gemma decides whether the internet is needed for this question: returns the search words, or '' when it can answer without. (A tiny tool call.)"""
    import local_ai as LA
    sysm = ("You decide if a question needs a web search. Reply with exactly one line: either NO, or SEARCH: followed by good search words (4 to 10 words, in English, "
            "spell out acronyms, add 'South Africa' for rules, laws, prices or products). Questions about current facts, regulations, prices, products, standards, "
            "news, people or places need SEARCH. Questions about how to use the MCP Practice Suite, or about writing or translating, are NO.")
    out = LA.chat(sysm, question, max_tokens=40, temperature=0.0).strip()
    m = re.search(r"(?i)SEARCH\s*:\s*(.+)", out)
    return m.group(1).strip().strip('"')[:120] if m else ""


def ask_docs(question, history, library_text, web_pages, on_token):
    """Answer from the user's own library pieces and/or web pages, with the sources named. Returns the full text."""
    import local_ai as LA
    parts = []
    if library_text:
        parts.append("YOUR LIBRARY (the user's own documents):\n" + library_text)
    for i, p in enumerate(web_pages or [], 1):
        parts.append("WEB PAGE %d: %s (%s)\n%s" % (i, p["title"], p["url"], p["text"][:2600]))
    sysm = ("You answer questions for a South African architecture practice. Use ONLY the extracts below. Quote numbers, clause numbers and limits exactly as they appear. "
            "Name where each fact comes from: for the library write [document name, page N]; for the web give the page title. If the extracts do not contain the answer, say so plainly "
            "and do not guess. Keep it short and practical. If the user writes Afrikaans, answer in Afrikaans. Rules and numbers must be checked against the official document "
            "before a submission: say so in one short sentence when you give a regulation figure.\n\n" + "\n\n".join(parts)[:11000])
    chat = "".join("%s: %s\n" % ("User" if r == "user" else "Assistant", t[:600]) for r, t in (history or [])[-4:])
    ask = (("Earlier in this chat:\n" + chat + "\n") if chat else "") + "Question: " + question
    return LA.chat_stream(sysm, ask, on_token, max_tokens=700, temperature=0.2).strip()


def run_offline(mode, text):
    """(text, note) without the internet: stock phrases out for 'human'; standard email wording for the translations."""
    import help_write as HW
    if mode == "human":
        return HW.humanize(text), "Offline clean-up: AI-sounding phrases, long dashes and stacked exclamation marks were taken out. Turn Online on for a full rewrite."
    out, left, total = HW.translate(text, mode)
    note = "Offline translation covers standard email wording only. %d of %d sentences were translated; the other %d are left as you wrote them. Turn Online on and Claude translates everything." % (total - left, total, left)
    return out, note


def diff_html(a, b, esc=lambda s: s):
    """The corrected text with removed words struck red and added words green, for the review window."""
    aw, bw = re.findall(r"\s+|\S+", a), re.findall(r"\s+|\S+", b)
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, aw, bw, autojunk=False).get_opcodes():
        if op == "equal":
            out.append(esc("".join(aw[i1:i2])))
            continue
        if i2 > i1:
            out.append("<span style='background:#5a1f26;color:#ffb3bd;text-decoration:line-through'>%s</span>" % esc("".join(aw[i1:i2])))
        if j2 > j1:
            out.append("<span style='background:#17432b;color:#9be7b5'>%s</span>" % esc("".join(bw[j1:j2])))
    return "".join(out).replace("\n", "<br>")


def chat_system(topics_text):
    return ("You are the friendly help guide inside the MCP Practice Suite, a desktop program used by a small South African architecture practice. "
            "Answer how-to questions in a few short sentences, plainly, naming the tab or menu to click. Use only the help notes below; if the answer is not there, say you are not sure "
            "and suggest asking Mouton. Do not invent buttons.\n\nHELP NOTES:\n" + topics_text)


def ask(question, history, topics_text, long=False, destinations=""):
    sysm = chat_system(topics_text)
    if destinations:
        sysm += ("\n\nPLACES THE USER CAN BE TAKEN TO (exact names):\n" + destinations +
                 "\nIf the user asks to go to, open or see one of these places, put [[go: exact name]] on the last line of your reply (one place only) and say in one short sentence where you are taking them.")
    if long:
        sysm += ("\n\nThe user is new and asked for an explanation. Give a comprehensive, well organised walk through of what the tool or program is for, how a job normally runs "
                 "from start to finish, and each relevant tool with the exact tab, button or menu to click. Short numbered steps, plain language, nothing invented.")
    return _mod().ai_request(question, max_tokens=1600 if long else 500, system=sysm, history=history, model=_fast_model(), effort=_effort()).strip()
