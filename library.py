"""The Library: your own documents (SANS standards, council by-laws, zoning schemes, specifications, notes) searched on this computer.
PDF, Word (.docx), text and markdown files in the library folder are cut into small pieces and indexed (SQLite full-text search, nothing leaves the PC).
A question finds the best pieces, and the offline AI answers from them and says where each answer comes from."""
import hashlib
import os
import re
import shutil
import sqlite3
import threading
import time
import zipfile

EXTS = (".pdf", ".docx", ".txt", ".md")
_LOCK = threading.Lock()


def default_dir():
    return os.path.join(os.path.expanduser("~"), "Documents", "MCP Library")


def _db(folder):
    os.makedirs(folder, exist_ok=True)
    c = sqlite3.connect(os.path.join(folder, ".library_index.db"), timeout=30, check_same_thread=False)
    c.execute("CREATE TABLE IF NOT EXISTS docs(path TEXT PRIMARY KEY, mtime REAL, size INTEGER, pages INTEGER, chunks INTEGER, scanned INTEGER)")
    c.execute("CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(text, path UNINDEXED, page UNINDEXED, tokenize='unicode61 remove_diacritics 2')")
    return c


# ------------------------------------------------------------ reading files
def _pdf(path):
    import fitz
    out = []
    with fitz.open(path) as d:
        for i, p in enumerate(d, 1):
            out.append((i, p.get_text("text")))
    return out


def _docx(path):
    with zipfile.ZipFile(path) as z:
        x = z.read("word/document.xml").decode("utf-8", "replace")
    x = re.sub(r"</w:p>", "\n", x)
    x = re.sub(r"<w:tab/>", "\t", x)
    t = re.sub(r"<[^>]+>", "", x)
    t = (t.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&apos;", "'"))
    return [(1, t)]


def read_pages(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        return _pdf(path)
    if ext == ".docx":
        return _docx(path)
    with open(path, encoding="utf-8", errors="replace") as f:
        return [(1, f.read())]


def _chunks(pages, size=900, overlap=150):
    for pg, text in pages:
        t = re.sub(r"[ \t]+", " ", text or "")
        t = re.sub(r"\n{3,}", "\n\n", t).strip()
        if len(t) < 40:
            continue
        i = 0
        while i < len(t):
            j = min(len(t), i + size)
            if j < len(t):                                     # end at a paragraph or sentence, not in the middle of a word
                k = max(t.rfind("\n", i + size // 2, j), t.rfind(". ", i + size // 2, j))
                if k > 0:
                    j = k + 1
            piece = t[i:j].strip()
            if len(piece) > 40:
                yield pg, piece
            if j >= len(t):
                break
            i = max(i + 1, j - overlap)


# ------------------------------------------------------------ indexing
def files(folder):
    out = []
    for dp, dn, fn in os.walk(folder):
        dn[:] = [d for d in dn if not d.startswith(".")]
        for f in fn:
            if f.lower().endswith(EXTS) and not f.startswith("."):
                out.append(os.path.join(dp, f))
    return sorted(out)


def index(folder, progress=None, cancel=None):
    """Brings the index up to date: new and changed files are read, removed files are forgotten. Returns {'files','chunks','scanned':[...],'failed':[...]}."""
    with _LOCK:
        c = _db(folder)
        have = {r[0]: (r[1], r[2]) for r in c.execute("SELECT path, mtime, size FROM docs")}
        fs = files(folder)
        rel = {p: os.path.relpath(p, folder) for p in fs}
        for p in list(have):
            if p not in rel.values():
                c.execute("DELETE FROM chunks WHERE path=?", (p,))
                c.execute("DELETE FROM docs WHERE path=?", (p,))
        scanned, failed = [], []
        for n, p in enumerate(fs, 1):
            if cancel and cancel():
                break
            r = rel[p]
            st = os.stat(p)
            if r in have and abs(have[r][0] - st.st_mtime) < 1 and have[r][1] == st.st_size:
                continue
            if progress:
                progress("Reading %s (%d of %d)..." % (os.path.basename(p), n, len(fs)), n, len(fs))
            try:
                pages = read_pages(p)
                c.execute("DELETE FROM chunks WHERE path=?", (r,))
                cnt = 0
                for pg, piece in _chunks(pages):
                    c.execute("INSERT INTO chunks(text, path, page) VALUES (?,?,?)", (piece, r, pg))
                    cnt += 1
                sc = 1 if cnt == 0 else 0
                if sc:
                    scanned.append(r)                           # no text in it: a scan (picture) that needs OCR first
                c.execute("INSERT OR REPLACE INTO docs VALUES (?,?,?,?,?,?)", (r, st.st_mtime, st.st_size, len(pages), cnt, sc))
                c.commit()
            except Exception as e:
                failed.append("%s: %s" % (r, e))
        c.commit()
        tot = c.execute("SELECT COUNT(*), COALESCE(SUM(chunks),0) FROM docs").fetchone()
        c.close()
        return {"files": tot[0], "chunks": tot[1], "scanned": scanned, "failed": failed}


def documents(folder):
    """[(path, pages, chunks, scanned)] of what is indexed."""
    try:
        c = _db(folder)
        rows = c.execute("SELECT path, pages, chunks, scanned FROM docs ORDER BY path").fetchall()
        c.close()
        return rows
    except Exception:
        return []


def add_files(folder, paths):
    os.makedirs(folder, exist_ok=True)
    n = 0
    for p in paths:
        if p.lower().endswith(EXTS):
            dst = os.path.join(folder, os.path.basename(p))
            if os.path.abspath(p) != os.path.abspath(dst):
                shutil.copy2(p, dst)
            n += 1
    return n


# ------------------------------------------------------------ searching
_STOP = frozenset("the a an and or of to in on for with is are be it this that you your how do does can what where which when why i my me we our from at by as "
                  "was were has have had not but if then than into about there their they them will would should could may must any all some such per".split())


def _terms(q):
    ws = [w for w in re.findall(r"[A-Za-z0-9]+(?:[-./][A-Za-z0-9]+)*", q) if len(w) > 1 and w.lower() not in _STOP]
    out = []
    for w in ws:
        for part in re.split(r"[-./]", w) if re.search(r"[-./]", w) else [w]:
            if part and part.lower() not in _STOP and part not in out:
                out.append(part)
    return out[:14]


def search(folder, q, n=6):
    """The best pieces for a question: [{'path','page','text','score'}]; best first. Rare words count for more (BM25)."""
    ts = _terms(q)
    if not ts:
        return []
    try:
        c = _db(folder)
        match = " OR ".join('"%s"' % t.replace('"', "") for t in ts)
        rows = c.execute("SELECT path, page, text, bm25(chunks) AS s FROM chunks WHERE chunks MATCH ? ORDER BY s LIMIT ?", (match, n * 3)).fetchall()
        c.close()
    except Exception:
        return []
    out, seen = [], set()
    for p, pg, t, s in rows:
        k = (p, pg, t[:60])
        if k in seen:
            continue
        seen.add(k)
        hit = sum(1 for w in ts if re.search(r"(?i)\b" + re.escape(w), t))
        out.append({"path": p, "page": pg, "text": t, "score": -s, "hits": hit})
    out.sort(key=lambda r: (-r["hits"], -r["score"]))
    return out[:n]


def has_documents(folder):
    try:
        return bool(documents(folder))
    except Exception:
        return False


def context(folder, q, n=5, maxc=5500):
    """(text for the AI, list of sources) for a question; ('', []) when the library holds nothing useful."""
    hits = search(folder, q, n)
    if not hits or hits[0]["hits"] < 2 and len(_terms(q)) > 2:
        return "", []
    parts, src, used = [], [], 0
    for h in hits:
        name = os.path.splitext(os.path.basename(h["path"]))[0]
        piece = "[%s, page %d]\n%s" % (name, h["page"], h["text"])
        if used + len(piece) > maxc:
            break
        parts.append(piece)
        used += len(piece)
        s = "%s, page %d" % (name, h["page"])
        if s not in src:
            src.append(s)
    return "\n\n".join(parts), src
