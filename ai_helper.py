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
    """A cheap, quick model when the provider is Claude; otherwise the user's own model choice."""
    try:
        m = _mod()
        if str(m.SETTINGS.get("provider", "Claude (Anthropic)")).startswith("Claude"):
            return (m.SETTINGS.get("help_model") or "").strip() or None
    except Exception:
        pass
    return None


FIX_SYSTEM = ("You are a careful proof-reader for business emails written by a South African architect. The text may be English, Afrikaans or a mix. "
              "Fix spelling, grammar and punctuation only. Keep the writer's meaning, tone, wording, language and line breaks. Do not add greetings, sign-offs or new sentences. "
              "Never change names, numbers, addresses, dates or technical terms. Reply with the corrected text only, nothing else.")


def fix_text(text):
    out = _mod().ai_request(text, max_tokens=2000, system=FIX_SYSTEM, model=_fast_model()).strip()
    out = re.sub(r"^```\w*\n|\n```$", "", out).strip()
    return out or text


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


def ask(question, history, topics_text):
    return _mod().ai_request(question, max_tokens=500, system=chat_system(topics_text), history=history, model=_fast_model()).strip()
