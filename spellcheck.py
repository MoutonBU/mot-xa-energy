"""Spell check for the Mail compose window: South African English and Afrikaans together (a word is right when it is right in either), your own added words,
Afrikaans compound words (plaasdeur = plaas + deur), red wavy underline, and suggestions on right-click."""
import re
import threading

from PySide6.QtGui import QColor, QSyntaxHighlighter, QTextCharFormat

_LOCK = threading.Lock()
_W = {"en": None, "af": None}
_CACHE = {}
_TOKEN = re.compile(r"[^\W\d_]+(?:['’\-][^\W\d_]+)*", re.U)
_EXTRA = frozenset("archicad zwartkoppies tergniet buffelsbaai vredenburg oudtshoorn brakrivier mosselbaai archviz houdini gmail pdf dwg dxf ifc sans wip erwe".split())
_ALPHA = "abcdefghijklmnopqrstuvwxyzéèêëïôöûüâä"


def ready():
    return _W["en"] is not None and _W["af"] is not None


def load():
    """Unpacks the word lists (about a third of a second); safe to call from any thread, once."""
    if ready():
        return
    with _LOCK:
        if ready():
            return
        z, b = __import__("zlib"), __import__("base64")
        sd = __import__("spell_data")
        for k in ("af", "en"):
            _W[k] = frozenset(z.decompress(b.b64decode(getattr(sd, k.upper()))).decode("utf-8").split("\n"))


def load_async():
    if not ready():
        threading.Thread(target=load, daemon=True).start()


def _compound(w, depth=0):
    """An Afrikaans compound: two or three known words, with the linking s or e allowed (plaas+deur, huis+e+deur is not needed, werk+s+winkel)."""
    af = _W["af"]
    if depth > 2 or len(w) < 8:
        return False
    for i in range(4, len(w) - 3):
        a, b = w[:i], w[i:]
        if (a in af or (a[-1] in "se" and len(a) > 3 and a[:-1] in af)) and (b in af or _compound(b, depth + 1)):
            return True
    return False


def known(word, user=()):
    w = word.lower().replace("’", "'")
    if w in user:
        return True
    hit = _CACHE.get(w)
    if hit is not None:
        return hit
    ok = _known(w, user)
    if len(_CACHE) > 20000:
        _CACHE.clear()
    _CACHE[w] = ok
    return ok


def _known(w, user):
    if len(w) <= 2 or w in _EXTRA or w in _W["en"] or w in _W["af"]:
        return True
    if "-" in w:
        return all(known(p, user) for p in w.split("-") if p)
    if "'" in w:
        base = w.split("'")[0]
        if w.endswith(("'s", "s'")) and (base in _W["en"] or base in _W["af"] or base in user):
            return True
        return w.replace("'", "") in _W["en"] or w.replace("'", "") in _W["af"]
    return _compound(w)


def check_word(word, user=()):
    """True when the word is spelled right (or is not something to check: a short word, an ALL-CAPS abbreviation)."""
    if not ready():
        return True
    if len(word) <= 2 or (word.isupper() and len(word) <= 8):
        return True
    return known(word, user)


def suggestions(word, user=(), limit=6):
    if not ready():
        return []
    w = word.lower()
    sp = [(w[:i], w[i:]) for i in range(len(w) + 1)]
    cand = {a + b[1:] for a, b in sp if b} | {a + b[1] + b[0] + b[2:] for a, b in sp if len(b) > 1} \
        | {a + c + b[1:] for a, b in sp if b for c in _ALPHA} | {a + c + b for a, b in sp for c in _ALPHA}
    good = [c for c in cand if c != w and len(c) > 1 and known(c, user)]
    good.sort(key=lambda c: (c[:1] != w[:1], abs(len(c) - len(w)), c))
    out = []
    for c in good[:limit]:
        out.append(c.capitalize() if word[:1].isupper() else c)
    return out


class SpellHighlighter(QSyntaxHighlighter):
    """Underlines misspelled words in red. It only changes how the words are drawn: the email's own text and formatting are not touched."""

    def __init__(self, doc, user=lambda: ()):
        super().__init__(doc)
        self.user = user
        self.on = True
        f = QTextCharFormat()
        f.setUnderlineStyle(QTextCharFormat.UnderlineStyle.WaveUnderline)
        f.setUnderlineColor(QColor("#e03050"))
        self.fmt = f

    def highlightBlock(self, text):
        if not self.on or not ready():
            return
        u = self.user()
        for m in _TOKEN.finditer(text):
            s, e = m.start(), m.end()
            if s > 0 and text[s - 1] in "@/\\.:#_" or e < len(text) and text[e] in "@/\\_":      # an address, a web link, a file name
                continue
            if not check_word(m.group(), u):
                self.setFormat(s, e - s, self.fmt)

    def word_at(self, block_text, pos):
        for m in _TOKEN.finditer(block_text):
            if m.start() <= pos <= m.end():
                return m.group(), m.start(), m.end()
        return None
