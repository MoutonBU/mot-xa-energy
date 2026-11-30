"""The guide's wider offline memory: a search over the program's own release notes (every feature ever added is described there) and over the buttons and menus
that are on screen, so 'where do I ...' can be answered without the internet."""
import math
import os
import re
import sys

_STOP = frozenset("the a an and or of to in on for with is are be it this that you your how do does can what where which when why i my me we our from at by as if so not no yes use used using".split())
_DOCS = []          # (version, title, text, term-frequency dict, length)
_DF = {}
_READY = [False]


def _tokens(t):
    return [w for w in re.findall(r"[a-z0-9]+", t.lower()) if len(w) > 2 and w not in _STOP]


def _notes_text():
    here = os.path.dirname(os.path.abspath(__file__))
    cands = [os.path.join(here, "RELEASE_NOTES.md")]
    try:
        m = sys.modules.get("mot_xa_energy") or sys.modules.get("__main__")
        cands.insert(0, os.path.join(m.code_update_dir(), "RELEASE_NOTES.md"))
        cands.append(m._app_data_file("RELEASE_NOTES.md"))
    except Exception:
        pass
    for c in cands:
        try:
            with open(c, encoding="utf-8") as f:
                return f.read()
        except Exception:
            continue
    return ""


def load():
    if _READY[0]:
        return
    _READY[0] = True
    for line in _notes_text().split("\n"):
        m = re.match(r"^- \*\*(.+?)\*\*\s*(.*)$", line.strip())
        if not m:
            continue
        head, body = m.group(1), m.group(2)
        ver = re.search(r"\(?(1\.\d+\.\d+)\)?", head)
        title = re.sub(r"[\s,]*\(?1\.\d+\.\d+\)?\.?\s*$", "", head).strip(" .:")
        text = re.sub(r"\*\*|`", "", body)
        if not title or re.fullmatch(r"[\d.\s]+", title):             # a heading that was only a version number: the first words of the text name it
            title = re.split(r"(?<=[.!?:])\s", text.strip(" :"), 1)[0][:80]
        toks = _tokens(title + " " + title + " " + text)          # the title counts double
        tf = {}
        for w in toks:
            tf[w] = tf.get(w, 0) + 1
        _DOCS.append((ver.group(1) if ver else "", title, text, tf, max(1, len(toks))))
        for w in tf:
            _DF[w] = _DF.get(w, 0) + 1


def search(q, n=2):
    """The release-note entries that best match the question: [(score, version, title, text)]."""
    load()
    qt = _tokens(q)
    if not qt or not _DOCS:
        return []
    N = len(_DOCS)
    avg = sum(d[4] for d in _DOCS) / N
    out = []
    for ver, title, text, tf, ln in _DOCS:
        sc = 0.0
        for w in set(qt):
            f = tf.get(w, 0)
            if not f:
                continue
            idf = math.log(1 + (N - _DF[w] + 0.5) / (_DF[w] + 0.5))
            sc += idf * f * 2.2 / (f + 1.2 * (0.25 + 0.75 * ln / avg))
        if sc:
            out.append((sc, ver, title, text))
    out.sort(key=lambda r: -r[0])
    if out and len({w for w in qt}) >= 2 and out[0][0] < 3.0:        # one weak shared word is not an answer
        return []
    return out[:n]


def excerpt(text, q, limit=520):
    """The sentences of an entry that best match the question, so the answer is short."""
    sents = re.split(r"(?<=[.!?])\s+(?=[A-Z(])", text)
    qt = set(_tokens(q))
    ranked = sorted(range(len(sents)), key=lambda i: (-len(qt & set(_tokens(sents[i]))), i))
    pick = sorted(ranked[:3])
    out = " ".join(sents[i] for i in pick)
    return out if len(out) <= limit else out[:limit].rsplit(" ", 1)[0] + "..."


def ui_index(win):
    """Every labelled button, check box and menu entry on screen: [(where, label, tip)]."""
    from PySide6.QtWidgets import QAbstractButton, QMenu, QTabWidget
    out, seen = [], set()
    try:
        tabs = win.main_tabs
        for i in range(tabs.count()):
            tab = tabs.tabText(i).replace("&&", "&") or "Start"
            for b in tabs.widget(i).findChildren(QAbstractButton):
                t = (b.text() or "").replace("&&", "&").strip()
                tip = (b.toolTip() or "").strip()
                if t and (tab, t) not in seen:
                    seen.add((tab, t))
                    out.append((tab, t, tip))
        for a in win.menuBar().actions():
            m = a.menu()
            if m:
                def walk(menu, path):
                    for x in menu.actions():
                        sub = x.menu()
                        if sub:
                            walk(sub, path + " > " + x.text().replace("&", ""))
                        elif x.text().strip():
                            out.append((path, x.text().replace("&", "").strip(), ""))
                walk(m, a.text().replace("&", ""))
    except Exception:
        pass
    return out


def where_is(win, q, n=4):
    qt = set(_tokens(q))
    if not qt:
        return []
    res = []
    for where, label, tip in ui_index(win):
        lt = set(_tokens(label))
        s = len(qt & lt) * 2 + len(qt & set(_tokens(tip))) * 0.5
        if s >= 2:
            res.append((s, where, label))
    res.sort(key=lambda r: -r[0])
    return res[:n]
