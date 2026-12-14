"""Mail accounts that are not Gmail (your own domain, Outlook, Yahoo, iCloud ...): the Mail tab talks to them through this file.
It answers the same calls the Mail tab makes to Gmail (profile, labels, threads, history ...) but reads the mailbox over IMAP.
Sending goes through the program's normal SMTP path (register_ext.deliver)."""
import base64
import email
import email.header
import email.policy
import email.utils
import imaplib
import json
import quopri
import re
import socket
import ssl
import threading
import time
import urllib.parse
from html import unescape

imaplib._MAXLINE = 10_000_000

_POOL = {}
_PL = threading.Lock()
_META = {}                       # (account, thread id) -> (flags marker, Gmail-style thread)
_FOLDERS = {}                    # account -> (time, {"INBOX": name, "SENT": name ...}, [(name, delimiter)])
_LOCK_F = threading.Lock()
PAGE = 20


def handles(S):
    try:
        return bool(S.get("imap_host"))
    except Exception:
        return False


def _key(S):
    return (str(S.get("imap_host")), str(S.get("imap_port")), str(S.get("imap_user") or S.get("mail_address") or ""), hash(str(S.get("imap_pass") or "")))


# ------------------------------------------------------------------ connection
def connect(host, port, sec, user, password, timeout=30):
    ctx = ssl.create_default_context()
    try:
        if sec == "SSL":
            c = imaplib.IMAP4_SSL(host, int(port), ssl_context=ctx, timeout=timeout)
        else:
            c = imaplib.IMAP4(host, int(port), timeout=timeout)
            if sec == "STARTTLS":
                c.starttls(ssl_context=ctx)
        c.login(user, password)
        return c
    except imaplib.IMAP4.error as e:
        raise RuntimeError("the mail server refused the email or password (%s)" % str(e)[:100])
    except socket.timeout:
        raise RuntimeError("the mail server did not answer (timed out): a firewall or the network may be blocking mail")
    except ssl.SSLError as e:
        raise RuntimeError("secure connection to the mail server failed: %s" % (getattr(e, "reason", None) or e))
    except OSError as e:
        raise RuntimeError("could not reach the mail server (%s)" % e)


class _Use:
    def __init__(self, S):
        self.S = S
        self.k = _key(S)
        self.c = None

    def __enter__(self):
        with _PL:
            idle = _POOL.setdefault(self.k, [])
            self.c = idle.pop() if idle else None
        if self.c is not None and time.time() - getattr(self.c, "_t", 0) > 20:
            # kept open for a while: a router or the server may have closed it silently, and waiting on it would freeze for the whole timeout.
            # A quick check (4 s at most); if it fails a fresh connection is made at once.
            try:
                self.c.sock.settimeout(4)
                self.c.noop()
                self.c.sock.settimeout(30)
            except Exception:
                try:
                    self.c.shutdown()
                except Exception:
                    pass
                self.c = None
        if self.c is None:
            S = self.S
            self.c = connect(S.get("imap_host"), S.get("imap_port") or 993, S.get("imap_security") or "SSL",
                             S.get("imap_user") or S.get("mail_address"), S.get("imap_pass") or "")
            self.c._sel = None
        return self.c

    def __exit__(self, et, ev, tb):
        ok = et is None
        if ok:
            with _PL:
                idle = _POOL.setdefault(self.k, [])
                if len(idle) < 4:
                    self.c._t = time.time()
                    idle.append(self.c)
                    return False
        try:
            self.c.logout()
        except Exception:
            try:
                self.c.shutdown()
            except Exception:
                pass
        if et is not None and issubclass(et, (imaplib.IMAP4.abort, socket.timeout, OSError, EOFError)) and not issubclass(et, RuntimeError):
            raise RuntimeError("the mail server connection dropped (%s); trying again in a moment" % (ev or et.__name__))
        return False


_WATCH = {}


def watch(S, event):
    """Push for a non-Gmail account: a connection of its own sits in IMAP IDLE on the inbox, and the moment the server says something changed
    (new mail, a deletion, a flag) `event` is set, so the page asks at once instead of waiting for its next poll. Without IDLE the polling carries on."""
    k = _key(S)
    cur = _WATCH.get(k)
    if cur and cur["t"].is_alive():
        cur["ev"] = event
        return
    st = {"ev": event, "stop": False}

    def loop():
        fails = 0
        while not st["stop"] and _WATCH.get(k) is st:
            c = None
            tm = None
            try:
                c = connect(S.get("imap_host"), S.get("imap_port") or 993, S.get("imap_security") or "SSL",
                            S.get("imap_user") or S.get("mail_address"), S.get("imap_pass") or "", timeout=30)
                if "IDLE" not in [str(x).upper() for x in getattr(c, "capabilities", ())]:
                    st["stop"] = True
                    return
                c._sel = None
                roles, _ = folders(S, c)
                c.select('"%s"' % roles["INBOX"], True)
                fails = 0
                while not st["stop"] and _WATCH.get(k) is st:
                    tag = c._new_tag()
                    c.send(tag + b" IDLE\r\n")
                    c.sock.settimeout(None)
                    tm = threading.Timer(1500, lambda cc=c: _idle_done(cc))
                    tm.daemon = True
                    tm.start()
                    line = c.readline()
                    if not line.startswith(b"+"):
                        raise RuntimeError("idle refused")
                    changed = False
                    while True:
                        line = c.readline()
                        if not line:
                            raise EOFError("closed")
                        if line.startswith(tag):
                            break
                        if re.search(rb"^\* \d+ (EXISTS|EXPUNGE|FETCH|RECENT)", line):
                            if not changed:
                                changed = True
                                st["ev"].set()
                                _idle_done(c)                       # leave IDLE so the next one starts clean; the page is already on its way
                    tm.cancel()
            except Exception:
                fails += 1
                time.sleep(min(60, 5 * fails))
            finally:
                try:
                    if tm:
                        tm.cancel()
                    if c:
                        c.shutdown()
                except Exception:
                    pass
    st["t"] = threading.Thread(target=loop, daemon=True)
    _WATCH[k] = st
    st["t"].start()


def _idle_done(c):
    try:
        c.send(b"DONE\r\n")
    except Exception:
        pass


def unwatch(S):
    st = _WATCH.pop(_key(S), None)
    if st:
        st["stop"] = True


def _run(S, fn):
    """Run fn(connection); one retry on a dropped (old) pooled connection."""
    last = None
    for _ in range(2):
        try:
            with _Use(S) as c:
                return fn(c)
        except RuntimeError as e:
            last = e
            if "dropped" not in str(e):
                raise
            drop_pool(S)                                             # the other kept connections are probably dead too: start clean
    raise last


def drop_pool(S):
    with _PL:
        for c in _POOL.pop(_key(S), []):
            try:
                c.logout()
            except Exception:
                pass


# ------------------------------------------------------------------ parsing
def _q(name):
    return '"' + name.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _utf7_dec(s):
    if "&" not in s:
        return s
    def f(m):
        t = m.group(1)
        if t == "":
            return "&"
        try:
            b = base64.b64decode(t.replace(",", "/") + "=" * (-len(t) % 4))
            return b.decode("utf-16-be")
        except Exception:
            return m.group(0)
    return re.sub(r"&([^-]*)-", f, s)


def _utf7_enc(s):
    if all(ord(ch) < 128 for ch in s):
        return s.replace("&", "&-")
    out, buf = "", ""
    def flush():
        nonlocal out, buf
        if buf:
            out += "&" + base64.b64encode(buf.encode("utf-16-be")).decode().rstrip("=").replace("/", ",") + "-"
            buf = ""
    for ch in s:
        if 0x20 <= ord(ch) <= 0x7e:
            flush()
            out += "&-" if ch == "&" else ch
        else:
            buf += ch
    flush()
    return out


def _s(x):
    return x.decode("utf-8", "replace") if isinstance(x, (bytes, bytearray)) else str(x)


def _parse_fetch(data):
    """imaplib FETCH data -> [{"uid", "flags", "date", "lits": [bytes...], "text": str}]"""
    out, cur = [], None
    for it in data or []:
        if isinstance(it, tuple):
            meta, lit = it[0], it[1]
        else:
            meta, lit = it, None
        if not isinstance(meta, (bytes, bytearray)):
            continue
        t = meta.decode("latin-1")
        if re.match(r"^\s*\d+ \(", t):
            cur = {"lits": [], "text": ""}
            out.append(cur)
        if cur is None:
            continue
        cur["text"] += t + " "
        if lit is not None:
            cur["lits"].append(bytes(lit))
    for m in out:
        t = m["text"]
        u = re.search(r"UID (\d+)", t)
        m["uid"] = int(u.group(1)) if u else 0
        f = re.search(r"FLAGS \(([^)]*)\)", t)
        m["flags"] = set(x for x in (f.group(1).split() if f else []))
        d = re.search(r'INTERNALDATE "([^"]+)"', t)
        m["date"] = 0
        if d:
            try:
                m["date"] = int(time.mktime(imaplib.Internaldate2tuple(('INTERNALDATE "%s"' % d.group(1)).encode()))) * 1000
            except Exception:
                m["date"] = 0
        sz = re.search(r"RFC822\.SIZE (\d+)", t)
        m["size"] = int(sz.group(1)) if sz else 0
        m["attach"] = bool(re.search(r'(?i)"attachment"|"filename"|"name" "', t)) and "BODYSTRUCTURE" in t
        m["names"] = []
        if m["attach"]:
            for n_ in re.findall(r'(?i)"(?:filename|name)"\s+"([^"]+)"', t):
                try:
                    n_ = str(email.header.make_header(email.header.decode_header(n_)))
                except Exception:
                    pass
                if n_ not in m["names"]:
                    m["names"].append(n_)
    return out


def _dec_text(raw, cte, ctype=""):
    cte = (cte or "").lower()
    try:
        if "quoted" in cte:
            raw = quopri.decodestring(raw)
        elif "base64" in cte:
            b = re.sub(rb"[^A-Za-z0-9+/=]", b"", raw)
            b = b[: len(b) // 4 * 4]
            raw = base64.b64decode(b)
    except Exception:
        pass
    return raw.decode("utf-8", "replace")


def _snippet(raw, top_cte="", top_type=""):
    if not raw:
        return ""
    t = raw
    cte, ctype = top_cte, top_type
    if top_type.lower().startswith("multipart") or t.lstrip().startswith(b"--"):       # multipart: the first text part (the preamble 'This is a multipart message' and the part headers are skipped)
        for _lvl in range(4):
            bm = re.search(rb"(?m)^--[^\r\n]+\r?\n", t)
            if not bm:
                break
            t = t[bm.end():]
            head, _, body = t.partition(b"\r\n\r\n")
            if not body:
                head, _, body = t.partition(b"\n\n")
            hp = head.decode("latin-1", "replace")
            mm = re.search(r"(?i)content-transfer-encoding:\s*([\w-]+)", hp)
            cte = mm.group(1) if mm else ""
            mm = re.search(r"(?i)content-type:\s*([\w/+-]+)", hp)
            ctype = mm.group(1) if mm else "text/plain"
            t = body
            if not ctype.lower().startswith("multipart"):
                t = re.split(rb"(?m)^--", t)[0]                            # only this part, not the next one
                break
            cte = ""
    s = _dec_text(t, cte, ctype)
    if "<" in s and re.search(r"(?i)<(html|body|div|p|br|table)\b", s):
        s = re.sub(r"(?is)<(style|script|head).*?</\1>", " ", s)
        s = re.sub(r"(?s)<[^>]*>", " ", s)
    s = unescape(s)
    s = re.sub(r"(?m)^--[\w=_.\-+]+.*$", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:140]


def _hdrs(raw):
    try:
        m = email.message_from_bytes(raw, policy=email.policy.default)
    except Exception:
        return []
    out = []
    for k, v in m.items():
        try:
            out.append({"name": k, "value": str(v)})
        except Exception:
            out.append({"name": k, "value": ""})
    return out


def enc(folder, uid):
    return base64.urlsafe_b64encode(folder.encode("utf-8")).decode().rstrip("=") + "~" + str(uid)


def dec(tid):
    f, _, u = str(tid).rpartition("~")
    return base64.urlsafe_b64decode(f + "=" * (-len(f) % 4)).decode("utf-8"), int(u)


# ------------------------------------------------------------------ folders
_SPECIAL = {"\\Sent": "SENT", "\\Drafts": "DRAFT", "\\Trash": "TRASH", "\\Junk": "SPAM", "\\All": "ALL", "\\Archive": "ARCHIVE"}
_GUESS = {"SENT": ("sent", "sent items", "sent mail", "sent messages", "inbox.sent"), "DRAFT": ("drafts", "draft", "inbox.drafts"),
          "TRASH": ("trash", "deleted", "deleted items", "deleted messages", "bin", "inbox.trash"),
          "SPAM": ("junk", "spam", "junk e-mail", "junk email", "bulk mail", "inbox.junk"), "ARCHIVE": ("archive", "archives", "inbox.archive"),
          "ALL": ("all mail",)}


def folders(S, c=None, force=False):
    k = _key(S)
    with _LOCK_F:
        hit = _FOLDERS.get(k)
        if hit and not force and time.time() - hit[0] < 60:
            return hit[1], hit[2]

    def go(c):
        typ, data = c.list()
        names, roles = [], {}
        for ln in data or []:
            if not ln:
                continue
            t = ln.decode("utf-8", "replace") if isinstance(ln, bytes) else str(ln)
            m = re.match(r'\((?P<fl>[^)]*)\)\s+(?:"(?P<d>(?:[^"\\]|\\.)*)"|NIL)\s+(?P<n>.+)$', t)
            if not m:
                continue
            fl, d, n = m.group("fl"), m.group("d") or "/", m.group("n").strip()
            if n.startswith('"') and n.endswith('"'):
                n = n[1:-1].replace('\\"', '"').replace("\\\\", "\\")
            if "\\Noselect" in fl or "\\NonExistent" in fl:
                continue
            n = _utf7_dec(n)
            names.append((n, d))
            for sf, role in _SPECIAL.items():
                if sf.lower() in fl.lower():
                    roles.setdefault(role, n)
        low = {n.lower(): n for n, _ in names}
        for role, gs in _GUESS.items():
            if role not in roles:
                for g in gs:
                    if g in low:
                        roles[role] = low[g]
                        break
        inbox = next((n for n, _ in names if n.upper() == "INBOX"), "INBOX")
        roles["INBOX"] = inbox
        return roles, names
    if c is not None:
        roles, names = go(c)
    else:
        roles, names = _run(S, go)
    with _LOCK_F:
        _FOLDERS[k] = (time.time(), roles, names)
    return roles, names


def _label_to_folder(S, lab, roles):
    if lab in roles:
        return roles[lab]
    if lab in ("STARRED", "UNREAD", "IMPORTANT"):
        return roles["INBOX"]
    if lab == "ALL":
        return roles.get("ALL") or roles["INBOX"]
    return lab


def _folder_to_label(name, roles):
    for r, n in roles.items():
        if n == name and r in ("INBOX", "SENT", "DRAFT", "TRASH", "SPAM"):
            return r
    return name


def _select(c, folder, ro=False):
    typ, d = c.select('"%s"' % _utf7_enc(folder).replace("\\", "\\\\").replace('"', '\\"'), readonly=ro)
    if typ != "OK":
        raise RuntimeError("the folder %s could not be opened" % folder)
    c._sel = folder
    return d


# ------------------------------------------------------------------ search
def _criteria(q, label):
    """Gmail style search text -> IMAP SEARCH criteria (list of tokens, strings with spaces are sent as quoted)."""
    out = []
    toks = re.findall(r'(-?\w+:"[^"]*"|-?\w+:\S+|"[^"]*"|\S+)', q or "")
    for t in toks:
        neg = t.startswith("-")
        t2 = t[1:] if neg else t
        m = re.match(r'(\w+):(.*)$', t2)
        if m:
            k, v = m.group(1).lower(), m.group(2).strip('"')
            if k == "category" or k == "label" or k == "in":
                continue
            if k == "is":
                crit = {"unread": ["UNSEEN"], "read": ["SEEN"], "starred": ["FLAGGED"]}.get(v.lower())
                if crit:
                    out += (["NOT"] if neg else []) + crit
                continue
            if k in ("from", "to", "cc", "bcc", "subject"):
                out += (["NOT"] if neg else []) + [k.upper(), v]
                continue
            if k in ("has", "filename", "after", "before", "newer_than", "older_than"):
                continue
            v = t2.strip('"')
            out += (["NOT"] if neg else []) + ["TEXT", v]
        else:
            w_ = t2.strip('"')
            if not t.startswith('"') and w_.lower() in ("stand", "erf", "plot") and len([x for x in toks if x.lower() not in ("stand", "erf", "plot")]) >= 1:
                continue                                                     # filler words are left out when something more specific is typed
            if not t.startswith('"') and w_.lower() in ("extension", "extensions", "ext", "uitbreiding") and not neg:
                out += ["OR", "TEXT", "ext", "OR", "TEXT", "extension", "TEXT", "uitbreiding"]
                continue
            out += (["NOT"] if neg else []) + ["TEXT", w_]
    if label == "STARRED":
        out = ["FLAGGED"] + out
    return out


def _search(c, crit, charset=True):
    args = ["ALL"] if not crit else crit
    if any(ord(ch) > 127 for a in args for ch in a):
        typ, d = c.uid("SEARCH", "CHARSET", "UTF-8", *[a if a.isupper() and " " not in a else '"%s"' % a.replace('"', "") for a in args])
        if typ == "OK":
            return [int(x) for x in (d[0] or b"").split()]
    parts = []
    for a in args:
        if re.fullmatch(r"[A-Z]+", a):
            parts.append(a)
        else:
            parts.append('"%s"' % a.replace("\\", "\\\\").replace('"', '\\"'))
    typ, d = c.uid("SEARCH", None, *parts)
    if typ != "OK":
        raise RuntimeError("the mail server could not search")
    return [int(x) for x in (d[0] or b"").split()]


# ------------------------------------------------------------------ message building
FETCH_META = "(UID FLAGS INTERNALDATE RFC822.SIZE BODYSTRUCTURE BODY.PEEK[HEADER.FIELDS (FROM TO SUBJECT DATE MESSAGE-ID REFERENCES IN-REPLY-TO CONTENT-TYPE CONTENT-TRANSFER-ENCODING)] BODY.PEEK[TEXT]<0.700>)"



def _lmap(S):
    try:
        d = S.get("imap_label_map")
        if d is None:
            d = {}
            S["imap_label_map"] = d
        return d
    except Exception:
        return {}


def _xkey(S, folder, uid):
    return "%s|%s|%s" % (str(S.get("mail_address", "")).lower(), folder, uid)


def _labels(folder, flags, roles, extra=()):
    labs = [_folder_to_label(folder, roles)] + [x for x in extra if x != _folder_to_label(folder, roles)]
    if "\\Seen" not in flags and "\\seen" not in {f.lower() for f in flags}:
        labs.append("UNREAD")
    if "\\flagged" in {f.lower() for f in flags}:
        labs.append("STARRED")
    return labs


def _meta_msg(S, folder, m, roles):
    heads = m["lits"][0] if m["lits"] else b""
    hl = _hdrs(heads)
    hd = {h["name"].lower(): h["value"] for h in hl}
    snip = _snippet(m["lits"][1] if len(m["lits"]) > 1 else b"", hd.get("content-transfer-encoding", ""), hd.get("content-type", ""))
    tid = enc(folder, m["uid"])
    date = m["date"]
    if not date and hd.get("date"):
        try:
            date = int(email.utils.parsedate_to_datetime(hd["date"]).timestamp() * 1000)
        except Exception:
            date = 0
    payload = {"mimeType": "multipart/mixed" if m["attach"] else "text/plain",
               "headers": [h for h in hl if h["name"].lower() in ("from", "to", "subject", "date", "message-id", "references", "in-reply-to")]}
    if m["attach"]:
        payload["parts"] = [{"filename": n_} for n_ in (m.get("names") or [])] or [{"filename": "attachment"}]
    return {"id": tid, "threadId": tid, "labelIds": _labels(folder, m["flags"], roles, _lmap(S).get(_xkey(S, folder, m["uid"]), ())), "snippet": snip, "internalDate": str(date), "payload": payload}


# ------------------------------------------------------------------ conversations
# A mail server has no conversations: every message is on its own. A reply (and the read copy of it kept in the Inbox) belongs with the email it answers,
# so the messages are joined through Message-ID / References / In-Reply-To, the way Gmail does, and shown as ONE conversation.
_ID_RX = re.compile(r"<[^<>\s]+>")


def _hv(msg, name):
    for h in (msg.get("payload") or {}).get("headers", []) or []:
        if str(h.get("name", "")).lower() == name:
            return str(h.get("value", ""))
    return ""


def _msg_ids(msg):
    """(its own Message-ID, the set of Message-IDs it answers or follows)."""
    own = _ID_RX.findall(_hv(msg, "message-id"))
    refs = set(_ID_RX.findall(_hv(msg, "references") + " " + _hv(msg, "in-reply-to")))
    return (own[0] if own else ""), refs


_RE_PFX = re.compile(r"(?i)^\s*(?:(?:re|fw|fwd|aw|antw|sv|vs)\s*(?:\[\d+\])?\s*:\s*)+")


def _norm_subj(s):
    return re.sub(r"\s+", " ", _RE_PFX.sub("", str(s or ""))).strip().lower()


def _addrs_of(*vals, me=""):
    out = set()
    for v in vals:
        for _n, a in email.utils.getaddresses([str(v or "")]):
            a = a.strip().lower()
            if a and a != me:
                out.add(a)
    return out


def _group_threads(ths, me=""):
    """Join the one-message threads that belong to one conversation: [[thread, ...], ...] (each group in the order given)."""
    n = len(ths)
    par = list(range(n))

    def find(i):
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            par[rb] = ra
    owner, seen = {}, {}
    ids = [_msg_ids(t["messages"][0]) for t in ths]
    for i, (mid, _r) in enumerate(ids):
        if mid:
            owner[mid] = i
    for i, (mid, refs) in enumerate(ids):
        for r in refs:
            if r in owner:
                union(i, owner[r])
            if r in seen:
                union(i, seen[r])                          # two answers to the same email
            else:
                seen[r] = i
    # the other side's reply may answer an id this server gave the mail after sending (the Sent copy has another): same subject, the same people, close in time
    info = []
    for t in ths:
        m0 = t["messages"][0]
        subj = _hv(m0, "subject")
        info.append((_norm_subj(subj), bool(_RE_PFX.match(subj or "")), _addrs_of(_hv(m0, "from"), _hv(m0, "to"), me=me), int(m0.get("internalDate") or 0)))
    bysub = {}
    for i, (sj, _re, ad, dt) in enumerate(info):
        if sj:
            bysub.setdefault(sj, []).append(i)
    for sj, ix in bysub.items():
        for a in range(len(ix)):
            for b in range(a + 1, len(ix)):
                i, j = ix[a], ix[b]
                if find(i) == find(j) or not (info[i][1] or info[j][1]):
                    continue
                if info[i][2] & info[j][2] and abs(info[i][3] - info[j][3]) < 45 * 86400 * 1000:
                    union(i, j)
    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(ths[i])
    return list(groups.values())


def _merge_group(S, grp):
    """One thread for a group: the newest message names it, all the messages are in it (oldest first)."""
    if len(grp) == 1:
        return grp[0]
    ms = sorted((t["messages"][0] for t in grp), key=lambda m: (int(m.get("internalDate") or 0), m["id"]))
    rep = ms[-1]
    return {"id": rep["id"], "historyId": ",".join(_marker_of(m) for m in ms), "snippet": rep["snippet"], "messages": ms}


def _members(S, c, folder, uid, roles):
    """[(folder, uid)] of every message of the conversation of that message: found by searching the Inbox (the folder it is in) and the Sent folder for
    its Message-ID and the ones it answers, twice over so a long chain is complete."""
    out = {(folder, uid)}
    sent = roles.get("SENT")
    folds = [folder] + ([sent] if sent and sent != folder else [])
    ids, done = set(), set()
    _select(c, folder, True)
    typ, d = c.uid("FETCH", str(uid), "(UID BODY.PEEK[HEADER.FIELDS (MESSAGE-ID REFERENCES IN-REPLY-TO FROM TO SUBJECT)])")   # one look at the mail serves both the ids and the people/subject below
    h0 = next(iter(_parse_fetch(d)), None)
    raw0 = (h0["lits"][0] if h0 and h0["lits"] else b"").decode("utf-8", "replace")
    for hn_ in ("message-id", "references", "in-reply-to"):
        for mm_ in re.finditer(r"(?im)^%s:\s*(.*(?:\r?\n[ \t].*)*)" % hn_, raw0):
            ids |= set(_ID_RX.findall(mm_.group(1)))
    for _round in range(2):
        todo = [i for i in ids if i not in done][:10]
        if not todo:
            break
        done.update(todo)
        crit = []
        for i in todo:                                                       # ONE search for all the ids (the server scans the folder once, not once per id)
            for hn_ in ("Message-ID", "References", "In-Reply-To"):
                crit = ["OR", "HEADER", hn_, i] + crit if crit else ["HEADER", hn_, i]
        for f in folds:
            try:
                _select(c, f, True)
                found = set(_search(c, crit))
                new = [u for u in found if (f, u) not in out]
                for u in new[:40]:
                    out.add((f, u))
                if new:
                    for m in (_fetch_ids(c, new[:40]) or {}).values():
                        ids |= m
            except Exception:
                continue
        if len(out) > 60:
            break
    # mail without a matching id (the other side answered the id the server gave it): same subject and the same people
    try:
        me = str(S.get("mail_address", "")).lower()
        sm = re.search(r"(?im)^subject:\s*(.*(?:\r?\n[ \t].*)*)", raw0)
        subj0 = _norm_subj(email.header.make_header(email.header.decode_header(re.sub(r"\s+", " ", sm.group(1)))) if sm else "")
        peers = _addrs_of(*re.findall(r"(?im)^(?:from|to):\s*(.*)$", raw0), me=me)
        if subj0 and peers:
            for f in folds:
                _select(c, f, True)
                cand = [u for u in _search(c, ["SUBJECT", subj0[:60]]) if (f, u) not in out][-60:]
                if not cand:
                    continue
                typ, d = c.uid("FETCH", ",".join(str(u) for u in cand), "(UID BODY.PEEK[HEADER.FIELDS (FROM TO SUBJECT)])")
                for m_ in _parse_fetch(d):
                    r_ = (m_["lits"][0] if m_["lits"] else b"").decode("utf-8", "replace")
                    s_ = re.search(r"(?im)^subject:\s*(.*(?:\r?\n[ \t].*)*)", r_)
                    try:
                        sj_ = _norm_subj(email.header.make_header(email.header.decode_header(re.sub(r"\s+", " ", s_.group(1)))) if s_ else "")
                    except Exception:
                        sj_ = ""
                    if sj_ == subj0 and _addrs_of(*re.findall(r"(?im)^(?:from|to):\s*(.*)$", r_), me=me) & peers and m_["uid"]:
                        out.add((f, m_["uid"]))
    except Exception:
        pass
    return sorted(out)[:80]


def _fetch_ids(c, us):
    """{uid: {its Message-ID and the ones it answers}} for messages of the selected folder."""
    res = {}
    try:
        typ, d = c.uid("FETCH", ",".join(str(u) for u in us), "(UID BODY.PEEK[HEADER.FIELDS (MESSAGE-ID REFERENCES IN-REPLY-TO)])")
        for m in _parse_fetch(d):
            if m["uid"]:
                res[m["uid"]] = set(_ID_RX.findall((m["lits"][0] if m["lits"] else b"").decode("utf-8", "replace")))
    except Exception:
        pass
    return res


def _expand(S, tid):
    """The thread ids of every message of the conversation a thread id stands for (what the list remembers; the id itself when it stands alone)."""
    hit = _META.get((_key(S), tid))
    if isinstance(hit, tuple):
        hit = hit[1]
    try:
        ids = [m["id"] for m in hit["messages"]] if hit else []
    except Exception:
        ids = []
    return ids if len(ids) > 1 else [tid]



def _thread_of(msg):
    return {"id": msg["id"], "historyId": _marker_of(msg), "snippet": msg["snippet"], "messages": [msg]}


def _marker_of(msg):
    return "%s:%s" % (msg["id"], ",".join(sorted(msg["labelIds"])))


def _fetch_meta(S, c, folder, uids, roles):
    out = {}
    uids = list(uids)
    for i in range(0, len(uids), 50):
        chunk = uids[i:i + 50]
        typ, d = c.uid("FETCH", ",".join(str(u) for u in chunk), FETCH_META)
        if typ != "OK":
            continue
        for m in _parse_fetch(d):
            if m["uid"]:
                msg = _meta_msg(S, folder, m, roles)
                th = _thread_of(msg)
                out[m["uid"]] = th
                _META[(_key(S), msg["id"])] = th
    if len(_META) > 3000:
        for k in list(_META)[:1000]:
            _META.pop(k, None)
    return out


def _full_many(S, folder, uids, c, roles):
    out = []
    for i in range(0, len(uids), 10):
        typ, d = c.uid("FETCH", ",".join(str(u) for u in uids[i:i + 10]), "(UID FLAGS INTERNALDATE BODY.PEEK[])")
        if typ != "OK":
            continue
        for m in _parse_fetch(d):
            if m["lits"] and m["uid"]:
                try:
                    out.append(_full_build(S, folder, m["uid"], m, roles))
                except Exception:
                    pass
    return out


def _full_msg(S, folder, uid, c, roles):
    typ, d = c.uid("FETCH", str(uid), "(UID FLAGS INTERNALDATE BODY.PEEK[])")
    ms = [m for m in _parse_fetch(d) if m["lits"]]
    if typ != "OK" or not ms:
        raise RuntimeError("that email is no longer on the mail server")
    return _full_build(S, folder, uid, ms[0], roles)


def _full_build(S, folder, uid, m, roles):
    raw = m["lits"][0]
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    tid = enc(folder, uid)
    _raw_keep((_key(S), tid), msg, len(raw))                  # opening the email has downloaded its pictures too: they are not fetched a second time
    pay = _payload(msg, "")
    hdr = {h["name"].lower(): h["value"] for h in pay["headers"]}
    date = m["date"]
    if not date and hdr.get("date"):
        try:
            date = int(email.utils.parsedate_to_datetime(hdr["date"]).timestamp() * 1000)
        except Exception:
            date = 0
    plain = ""
    try:
        b = msg.get_body(preferencelist=("plain",))
        plain = b.get_content() if b else ""
    except Exception:
        pass
    snip = re.sub(r"\s+", " ", plain).strip()[:140]
    return {"id": tid, "threadId": tid, "labelIds": _labels(folder, m["flags"], roles, _lmap(S).get(_xkey(S, folder, uid), ())), "snippet": snip, "internalDate": str(date), "payload": pay}


def _b64u(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _payload(part, path):
    mime = part.get_content_type()
    hdrs = []
    for k, v in part.items():
        try:
            hdrs.append({"name": k, "value": str(v)})
        except Exception:
            pass
    out = {"mimeType": mime, "headers": hdrs, "filename": "", "body": {"size": 0}}
    if part.is_multipart():
        out["parts"] = [_payload(p, (path + "." if path else "") + str(i)) for i, p in enumerate(part.iter_parts())]
        return out
    name = part.get_filename() or ""
    disp = str(part.get_content_disposition() or "")
    if mime in ("text/plain", "text/html") and not name and disp != "attachment":
        try:
            txt = part.get_content()
        except Exception:
            txt = (part.get_payload(decode=True) or b"").decode("utf-8", "replace")
        b = txt.encode("utf-8", "replace")
        out["body"] = {"size": len(b), "data": _b64u(b)}
        return out
    data = part.get_payload(decode=True) or b""
    out["filename"] = name or ("attachment" if disp == "attachment" else "")
    out["body"] = {"size": len(data), "attachmentId": path or "0"}
    return out


def _part_bytes(msg, path):
    p = msg
    for i in [int(x) for x in path.split(".") if x != ""] if path not in ("", "0") else []:
        p = list(p.iter_parts())[i]
    return p.get_payload(decode=True) or b""


# ------------------------------------------------------------------ the calls
def _split(path):
    p, _, qs = path.partition("?")
    return p, dict(urllib.parse.parse_qsl(qs))


def _profile(S, c, roles):
    d = _select(c, roles["INBOX"], True)
    typ, st = c.status('"%s"' % roles["INBOX"], "(UIDNEXT UIDVALIDITY UNSEEN MESSAGES)")
    t = _s(st[0]) if st and st[0] else ""
    g = lambda k: int((re.search(k + r" (\d+)", t) or [0, 0])[1])
    return {"emailAddress": str(S.get("mail_address") or ""), "historyId": "%d.%d.%d" % (g("UIDVALIDITY"), g("UIDNEXT"), g("UNSEEN")),
            "messagesTotal": g("MESSAGES"), "unseen": g("UNSEEN"), "uidnext": g("UIDNEXT")}


def call(S, method, path, params=None, body=None, timeout=60):
    p, qs = _split(path)
    params = dict(params or {})
    for k, v in qs.items():
        params.setdefault(k, v)
    method = method.upper()
    if p == "profile":
        def go(c):
            roles, _ = folders(S, c)
            r = _profile(S, c, roles)
            return {k: r[k] for k in ("emailAddress", "historyId", "messagesTotal")}
        return _run(S, go)
    if p == "history":
        return _run(S, lambda c: _history(S, c, params))
    if p == "labels" and method == "GET":
        return _run(S, lambda c: _labels_list(S, c))
    if p == "labels" and method == "POST":
        return _run(S, lambda c: _label_create(S, c, body or {}))
    if p.startswith("labels/"):
        lid = p[len("labels/"):]
        return _run(S, lambda c: _label_op(S, c, method, urllib.parse.unquote(lid), body or {}))
    if p == "threads" and method == "GET":
        return _run(S, lambda c: _list(S, c, params))
    if p.startswith("threads/"):
        rest = p[len("threads/"):]
        tid, _, act = rest.partition("/")
        if method == "GET":
            return _run(S, lambda c: _thread_get(S, c, tid, params))
        if act == "trash":
            return _run(S, lambda c: _modify(S, c, _expand(S, tid), [], [], True))
        if act == "modify":
            b = body or {}
            return _run(S, lambda c: _modify(S, c, _expand(S, tid), b.get("addLabelIds") or [], b.get("removeLabelIds") or [], False))
    if p.startswith("messages/") and method == "GET" and "/attachments/" not in p:
        mid = p[len("messages/"):]
        th = _run(S, lambda c: _thread_get(S, c, mid, {"format": "metadata"}))
        m = dict(th["messages"][0])
        return m
    if p == "messages" and method == "GET":
        return _run(S, lambda c: _messages(S, c, params))
    if p == "messages/batchModify":
        b = body or {}
        return _run(S, lambda c: _modify(S, c, b.get("ids") or [], b.get("addLabelIds") or [], b.get("removeLabelIds") or [], False))
    raise RuntimeError("this is not available for a non-Gmail account yet (%s)" % p)


def batch(S, paths, timeout=60):
    out = [None] * len(paths)

    def one(i):
        try:
            out[i] = call(S, "GET", paths[i])
        except Exception:
            out[i] = None
    if len(paths) < 2:
        for i in range(len(paths)):
            one(i)
        return out
    q = list(range(len(paths)))                                       # the connections are pooled (up to four), so several emails come at once
    ql = threading.Lock()

    def worker():
        while True:
            with ql:
                if not q:
                    return
                i = q.pop(0)
            one(i)
    ws = [threading.Thread(target=worker, daemon=True) for _ in range(min(4, len(paths)))]
    for w in ws:
        w.start()
    for w in ws:
        w.join()
    return out


def bytes_(S, path, timeout=120):
    p, _ = _split(path)
    m = re.match(r"messages/([^/]+)/attachments/(.*)$", p)
    if not m:
        raise RuntimeError("this attachment cannot be read")
    mid, aid = m.group(1), m.group(2)

    ck = (_key(S), mid)
    msg = _raw_get(ck)
    if msg is None:
        with _RAWL:
            lk = _RAWLOCKS.setdefault(ck, threading.Lock())
        with lk:                                              # the pictures are asked for all at once: the email is downloaded once, the others wait for it
            msg = _raw_get(ck)
            if msg is None:
                def go(c):
                    folder, uid = dec(mid)
                    _select(c, folder, True)
                    typ, d = c.uid("FETCH", str(uid), "(BODY.PEEK[])")
                    ms = [x for x in _parse_fetch(d) if x["lits"]]
                    if not ms:
                        raise RuntimeError("that email is no longer on the mail server")
                    return ms[0]["lits"][0]
                raw = _run(S, go)
                msg = email.message_from_bytes(raw, policy=email.policy.default)
                _raw_keep(ck, msg, len(raw))
    return _part_bytes(msg, aid)                              # from memory: no connection and no download


_RAWMSG = {}                     # (account, message) -> (email, bytes): pictures and attachments of an email that is already here
_RAWLOCKS = {}
_RAWL = threading.Lock()
_RAW_MAX = 120 * 1024 * 1024


def _raw_get(ck):
    hit = _RAWMSG.get(ck)
    return hit[0] if hit else None


def _raw_keep(ck, msg, size):
    with _RAWL:
        _RAWMSG.pop(ck, None)
        _RAWMSG[ck] = (msg, size)
        total = sum(v[1] for v in _RAWMSG.values())
        while total > _RAW_MAX and len(_RAWMSG) > 1:
            total -= _RAWMSG.pop(next(iter(_RAWMSG)))[1]


_NS = {}


def _namespace(S, c, names):
    """(prefix, delimiter) for new folders: servers like Courier and Cyrus only allow them below 'INBOX.', Gmail-style servers at the top."""
    k = _key(S)
    if k in _NS:
        return _NS[k]
    pre, d = "", "/"
    try:
        typ, data = c.namespace()
        t = " ".join(_s(x) for x in data or [] if x)
        m = re.match(r'\s*\(\("([^"]*)"\s+(?:"([^"]*)"|NIL)', t)
        if m:
            pre, d = m.group(1), (m.group(2) or "/")
    except Exception:
        m = None
    if not pre:
        dl = next((dd for n, dd in names if n != "INBOX"), "/")
        d = d if d != "/" or dl == "/" else dl
        if names and dl and all(n == "INBOX" or n.startswith("INBOX" + dl) for n, _ in names):
            pre, d = "INBOX" + dl, dl
    _NS[k] = (pre, d)
    return pre, d


def _display(S, c, n, d, names):
    pre, dl = _namespace(S, c, names)
    shown = n[len(pre):] if pre and n.startswith(pre) else n
    return shown.replace(d, "/") if d and d != "/" else shown


def _cols(S):
    try:
        d = S.get("imap_label_colors")
        if d is None:
            d = {}
            S["imap_label_colors"] = d
        return d
    except Exception:
        return {}


def _ckey(S, lid):
    return "%s|%s" % (str(S.get("mail_address", "")).lower(), lid)


def _labels_list(S, c):
    roles, names = folders(S, c, force=True)
    sysnames = {v for k, v in roles.items()}
    labs = [{"id": "INBOX", "name": "INBOX", "type": "system"}, {"id": "STARRED", "name": "STARRED", "type": "system"},
            {"id": "SENT", "name": "SENT", "type": "system"}, {"id": "DRAFT", "name": "DRAFT", "type": "system"},
            {"id": "SPAM", "name": "SPAM", "type": "system"}, {"id": "TRASH", "name": "TRASH", "type": "system"}]
    for n, d in names:
        if n in sysnames or n.upper() == "INBOX":
            continue
        lb = {"id": n, "name": _display(S, c, n, d, names), "type": "user"}
        hx = _cols(S).get(_ckey(S, n))
        if hx:
            lb["color"] = {"backgroundColor": hx[0], "textColor": hx[1]}
        labs.append(lb)
    return {"labels": labs}


def _label_op(S, c, method, lid, body):
    roles, names = folders(S, c)
    folder = _label_to_folder(S, lid, roles)
    if method == "GET":
        try:
            typ, st = c.status('"%s"' % _utf7_enc(folder), "(MESSAGES UNSEEN)")
        except Exception:
            return {"id": lid, "threadsUnread": 0, "threadsTotal": 0}
        t = _s(st[0]) if st and st[0] else ""
        g = lambda k: int((re.search(k + r" (\d+)", t) or [0, 0])[1])
        return {"id": lid, "threadsUnread": g("UNSEEN"), "threadsTotal": g("MESSAGES"), "messagesUnread": g("UNSEEN"), "messagesTotal": g("MESSAGES")}
    if method == "PUT":
        col = body.get("color")
        if col:
            _cols(S)[_ckey(S, lid)] = (col.get("backgroundColor", ""), col.get("textColor", "#000000"))
        new = (body.get("name") or "").strip()
        if new and new != lid:
            d = next((d for n, d in names if n == lid), "/")
            pre, _dl = _namespace(S, c, names)
            new = pre + new.replace("/", d)
            typ, r = c.rename('"%s"' % _utf7_enc(lid), '"%s"' % _utf7_enc(new))
            if typ != "OK":
                raise RuntimeError("the mail server did not allow renaming the folder")
            cc = _cols(S)
            if _ckey(S, lid) in cc:
                cc[_ckey(S, new)] = cc.pop(_ckey(S, lid))
            folders(S, c, force=True)
        return {"id": new or lid, "name": new or lid}
    if method == "DELETE":
        typ, r = c.delete('"%s"' % _utf7_enc(lid))
        if typ != "OK":
            raise RuntimeError("the mail server did not allow deleting the folder")
        folders(S, c, force=True)
        return {}
    return {}


def _label_create(S, c, body):
    """A new folder; 'Cosmo/Areas/North' makes the whole chain (the groups above it are created first, because many servers refuse a folder whose parent is missing)."""
    roles, names = folders(S, c)
    pre, d = _namespace(S, c, names)
    d = next((dd for n, dd in names if dd and n != "INBOX"), d) or "/"
    shown = (body.get("name") or "").strip().strip("/")
    if not shown:
        raise RuntimeError("the label needs a name")
    parts = [x.strip() for x in shown.split("/") if x.strip()]
    have = {n for n, _ in names}
    cur, last = pre.rstrip(d) if pre.endswith(d) else pre.rstrip("."), ""
    full = ""
    for i, part in enumerate(parts):
        full = (cur + d + part) if cur else part
        if pre and not cur:
            full = pre + part
        if full not in have:
            typ, r = c.create('"%s"' % _utf7_enc(full))
            if typ != "OK":
                why = _s(r[0]) if r and r[0] else ""
                raise RuntimeError("the mail server did not allow creating the folder %s (%s)" % ("/".join(parts[:i + 1]), why or "refused"))
            try:
                c.subscribe('"%s"' % _utf7_enc(full))
            except Exception:
                pass
            have.add(full)
        cur = full
    col = body.get("color")
    if col:
        _cols(S)[_ckey(S, full)] = (col.get("backgroundColor", ""), col.get("textColor", "#000000"))
    folders(S, c, force=True)
    return {"id": full, "name": "/".join(parts), "type": "user"}


def _list(S, c, params):
    roles, _ = folders(S, c)
    labs = params.get("labelIds") or []
    if isinstance(labs, str):
        labs = [labs]
    q = params.get("q") or ""
    lab = next((x for x in labs if not x.startswith("CATEGORY_") and x != "UNREAD"), "ALL" if not q else "INBOX")
    if any(x.startswith("CATEGORY_") and x != "CATEGORY_PERSONAL" for x in labs):
        return {"threads": [], "resultSizeEstimate": 0}
    folder = _label_to_folder(S, lab, roles)
    if folder != roles.get("INBOX") and folder not in [n for n, _ in folders(S, c)[1]]:
        return {"threads": [], "resultSizeEstimate": 0}                      # a group that only exists because labels sit inside it
    crit = _criteria(q, lab)
    if "UNREAD" in labs:
        crit = ["UNSEEN"] + crit
    folds = [folder]
    if q and not labs:                                                       # a search looks in every folder except the Trash and Spam
        folds = [n for n, _ in folders(S, c)[1] if n not in (roles.get("TRASH"), roles.get("SPAM"), roles.get("DRAFT"))][:12]
    start = int(params.get("pageToken") or 0)
    allu = []
    total_ = None
    fast_ = len(folds) == 1 and not crit and "UNREAD" not in labs and lab in ("INBOX", "SENT", "DRAFT", "TRASH", "SPAM")
    for f in folds:
        d_ = _select(c, f, True)
        if fast_:
            try:
                n_ = int(d_[0])
            except Exception:
                n_ = 0
            if n_ > 300:
                # a big folder: only the newest messages are asked for (by their position), not a list of every message in it
                lo_ = max(1, n_ - (start + PAGE + 10) + 1)
                typ_, dd_ = c.uid("SEARCH", None, "%d:%d" % (lo_, n_))
                if typ_ == "OK":
                    total_ = n_
                    for u in [int(x) for x in (dd_[0] or b"").split()]:
                        allu.append((f, u))
                    continue
        for u in _search(c, crit):
            allu.append((f, u))
    allu.sort(key=lambda x: x[1], reverse=True) if len(folds) == 1 else None
    page = allu[start:start + PAGE]
    tagged = []
    if lab not in ("INBOX", "SENT", "DRAFT", "TRASH", "SPAM", "ALL", "STARRED") and "UNREAD" not in labs:
        me = str(S.get("mail_address", "")).lower() + "|"
        seen = set(allu)
        byt = {}
        for k, ls in _lmap(S).items():
            if k.startswith(me) and lab in ls:
                try:
                    _a, f_, u_ = k.rsplit("|", 2)
                    if (f_, int(u_)) not in seen:
                        byt.setdefault(f_, []).append(int(u_))
                except Exception:
                    pass
        for f_, us_ in byt.items():
            try:
                _select(c, f_, True)
                ok_ = set(_search(c, crit))
                tagged += [(f_, u_) for u_ in us_ if u_ in ok_]
            except Exception:
                pass
        if tagged and start == 0:
            page = page + tagged
        allu = allu + tagged
    out = []
    byf = {}
    for f, u in page:
        byf.setdefault(f, []).append(u)
    got = {}
    for f, us in byf.items():
        _select(c, f, True)
        for u, th in _fetch_meta(S, c, f, us, roles).items():
            got[(f, u)] = th
    dates = {}
    ordered = [got[k] for k in page if k in got]
    where = {}                                                              # message thread id -> the conversation it belongs to
    for grp in _group_threads(ordered, str(S.get("mail_address", "")).lower()):                                     # a reply and the email it answers are ONE conversation
        th_ = _merge_group(S, grp)
        if len(grp) > 1:
            _META[(_key(S), th_["id"])] = th_
        for t_ in grp:
            where[t_["id"]] = th_
    shown = set()
    for k in page:
        th0 = got.get(k)
        if not th0:
            continue
        th = where.get(th0["id"], th0)
        if th["id"] in shown:                                               # shown once, where its first message stood
            continue
        shown.add(th["id"])
        out.append({"id": th["id"], "snippet": th["snippet"], "historyId": th["historyId"]})
        try:
            dates[th["id"]] = int(th["messages"][-1].get("internalDate") or 0)
        except Exception:
            dates[th["id"]] = 0
    if tagged:
        out.sort(key=lambda x: dates.get(x["id"], 0), reverse=True)
    tot_ = total_ if total_ else len(allu)
    nxt = str(start + PAGE) if start + PAGE < tot_ else ""
    res = {"threads": out, "resultSizeEstimate": tot_}
    if nxt:
        res["nextPageToken"] = nxt
    return res


def _messages(S, c, params):
    roles, _ = folders(S, c)
    labs = params.get("labelIds") or []
    lab = next((x for x in labs if x not in ("UNREAD",)), "INBOX")
    crit = ["UNSEEN"] if "UNREAD" in labs else []
    folder = _label_to_folder(S, lab, roles)
    _select(c, folder, True)
    uids = sorted(_search(c, crit), reverse=True)[:500]
    return {"messages": [{"id": enc(folder, u), "threadId": enc(folder, u)} for u in uids]}


def _thread_get(S, c, tid, params):
    roles, _ = folders(S, c)
    folder, uid = dec(tid)
    if (params.get("format") or "metadata") == "full":
        msgs = []
        byf_ = {}
        for f_, u_ in _members(S, c, folder, uid, roles):
            byf_.setdefault(f_, []).append(u_)
        for f_, us_ in byf_.items():                                         # all the messages of a folder in one request
            try:
                _select(c, f_, True)
                msgs += _full_many(S, f_, us_, c, roles)
            except Exception:
                if f_ == folder:
                    try:
                        msgs.append(_full_msg(S, folder, uid, c, roles))
                    except Exception:
                        raise
        uniq = {}
        for m_ in msgs:                                                      # the reply is kept in Sent AND in the Inbox: one message of the conversation
            mid_ = _msg_ids(m_)[0] or ("-", _hv(m_, "from"), _hv(m_, "date"), _hv(m_, "subject"))            # an older mail without an id: the same sender, time and subject is the same mail
            if mid_ not in uniq or m_["id"] == tid:
                uniq[mid_] = m_
        msgs = sorted(uniq.values(), key=lambda m: (int(m.get("internalDate") or 0), m["id"]))
        last = msgs[-1]
        return {"id": tid, "historyId": ",".join(_marker_of(m) for m in msgs), "snippet": last["snippet"], "messages": msgs}
    hit = _META.get((_key(S), tid))
    if hit:
        return hit[1] if isinstance(hit, tuple) else hit
    _select(c, folder, True)
    r = _fetch_meta(S, c, folder, [uid], roles)
    if uid not in r:
        raise RuntimeError("that email is no longer on the mail server")
    return r[uid]


def _history(S, c, params):
    roles, _ = folders(S, c)
    start = str(params.get("startHistoryId") or "")
    cur = _profile(S, c, roles)
    try:
        vv, un, _x = start.split(".")
        un = int(un)
    except Exception:
        raise RuntimeError("history marker too old")
    res = {"historyId": cur["historyId"], "history": []}
    if un >= cur["uidnext"]:
        return res
    uids = _search_range(c, roles["INBOX"], un)
    th = _fetch_meta(S, c, roles["INBOX"], uids[-100:], roles)
    res["history"] = [{"messagesAdded": [{"message": {"id": t["id"], "threadId": t["id"], "labelIds": t["messages"][0]["labelIds"]}}]} for t in th.values()]
    return res


def _search_range(c, folder, un):
    _select(c, folder, True)
    typ, d = c.uid("SEARCH", None, "UID", "%d:*" % un)
    us = [int(x) for x in (d[0] or b"").split()]
    return sorted(u for u in us if u >= un)


def _modify(S, c, tids, add, remove, trash):
    roles, _ = folders(S, c)
    byf = {}
    for t in tids:
        f, u = dec(t)
        byf.setdefault(f, []).append(u)
    add, remove = list(add), list(remove)
    caps = " ".join(getattr(c, "capabilities", ()) or ()).upper()
    for f, us in byf.items():
        _select(c, f)
        uset = ",".join(str(u) for u in us)
        for u in us:
            _META.pop((_key(S), enc(f, u)), None)                            # what the list remembers about it is out of date now
        if "UNREAD" in remove:
            c.uid("STORE", uset, "+FLAGS.SILENT", "(\\Seen)")
        if "UNREAD" in add:
            c.uid("STORE", uset, "-FLAGS.SILENT", "(\\Seen)")
        if "STARRED" in add:
            c.uid("STORE", uset, "+FLAGS.SILENT", "(\\Flagged)")
        if "STARRED" in remove:
            c.uid("STORE", uset, "-FLAGS.SILENT", "(\\Flagged)")
        dest = None
        sysx = ("UNREAD", "STARRED", "INBOX", "TRASH", "SPAM", "IMPORTANT", "SENT", "DRAFT")
        user_add = [x for x in add if x not in sysx and not x.startswith("CATEGORY_") and x != f]
        user_rm = [x for x in remove if x not in sysx and not x.startswith("CATEGORY_")]
        lm = _lmap(S)
        mids = _msgids(c, us) if (user_add or user_rm) else {}
        if trash or "TRASH" in add:
            dest = roles.get("TRASH") or "Trash"
        elif "SPAM" in add:
            dest = roles.get("SPAM") or "Junk"
        elif user_add:
            # a label is a folder here: the email is copied into it (it stays where it is, like a Gmail label); "move to" (INBOX removed) moves it
            first_move = "INBOX" in remove and f == roles["INBOX"]
            for j, x in enumerate(user_add):
                if j == 0 and first_move:
                    dest = x                                                 # "move to": the email really goes into that folder
                    _ensure(c, x)
                else:
                    for u in us:                                             # a label: the email stays where it is and is tagged (shown when the label is opened)
                        k = _xkey(S, f, u)
                        cur = list(lm.get(k, []))
                        if x not in cur:
                            cur.append(x)
                        lm[k] = cur
        elif "INBOX" in remove and f == roles["INBOX"]:
            # Done: an email that carries a label (a tag) goes into that label's folder; only one without any label is archived
            have_ = {n for n, _ in folders(S, c)[1]}
            groups = {}
            for u in us:
                tags = [x for x in lm.get(_xkey(S, f, u), []) if x in have_ and x != f]
                groups.setdefault(tags[0] if tags else None, []).append(u)
            for tag, uu in groups.items():
                _move(c, ",".join(str(x) for x in uu), tag or roles.get("ARCHIVE") or roles.get("ALL") or "Archive", caps)
                for u in uu:
                    lm.pop(_xkey(S, f, u), None)
            dest = None
        elif "INBOX" in add and f != roles["INBOX"]:
            dest = roles["INBOX"]
        for x in user_rm:
            if x == f:
                if not dest:
                    dest = roles["INBOX"]                                    # taken out of the label it is being viewed in: it goes back to the inbox
            else:
                try:
                    _drop_copies(c, x, [mids.get(u) for u in us])            # a copy an older version made in that folder
                except Exception:
                    pass
                for u in us:
                    k = _xkey(S, f, u)
                    if x in lm.get(k, []):
                        lm[k] = [y for y in lm[k] if y != x]
        if dest and dest != f:
            _move(c, uset, dest, caps)
            for u in us:                                                     # the labels it had follow it to its new place when it moved into a label
                lm.pop(_xkey(S, f, u), None)
    return {}


def _msgids(c, us):
    out = {}
    try:
        typ, d = c.uid("FETCH", ",".join(str(u) for u in us), "(UID BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])")
        for m in _parse_fetch(d):
            mm = re.search(r"(?i)message-id:\s*(<[^>]+>)", (m["lits"][0] if m["lits"] else b"").decode("utf-8", "replace"))
            if m["uid"] and mm:
                out[m["uid"]] = mm.group(1)
    except Exception:
        pass
    return out


def _ensure(c, folder):
    q = '"%s"' % _utf7_enc(folder)
    try:
        c.create(q)
    except Exception:
        pass



def _drop_copies(c, folder, mids):
    """Take the label off: the copy of the email in that label's folder is deleted (found by its Message-ID); the original is not touched."""
    mids = [m for m in mids if m]
    if not mids:
        return
    sel = getattr(c, "_sel", None)
    try:
        _select(c, folder)
        for mid in mids:
            for u in _search(c, ["HEADER", "Message-ID", mid]):
                c.uid("STORE", str(u), "+FLAGS.SILENT", "(\\Deleted)")
                c.uid("EXPUNGE", str(u)) if "UIDPLUS" in " ".join(getattr(c, "capabilities", ()) or ()).upper() else c.expunge()
    finally:
        if sel:
            try:
                _select(c, sel)
            except Exception:
                pass


def _move(c, uset, dest, caps):
    q = '"%s"' % _utf7_enc(dest)
    if "MOVE" in caps:
        typ, r = c.uid("MOVE", uset, q)
        if typ == "OK":
            return
    typ, r = c.uid("COPY", uset, q)
    if typ != "OK":
        try:
            c.create(q)
            typ, r = c.uid("COPY", uset, q)
        except Exception:
            pass
    if typ != "OK":
        raise RuntimeError("the mail server could not move the email to %s" % dest)
    c.uid("STORE", uset, "+FLAGS.SILENT", "(\\Deleted)")
    if "UIDPLUS" in caps:
        c.uid("EXPUNGE", uset)
    else:
        c.expunge()


def append_sent(S, msg, also_inbox=False):
    """Keep a copy of what was sent in the Sent folder (most mail servers do not do it by themselves). A reply also gets a read copy in the Inbox,
    so the exchange with that person stays together in the Inbox instead of the conversation seeming to move to Sent."""
    def go(c):
        roles, _ = folders(S, c)
        f = roles.get("SENT") or "Sent"
        c.append('"%s"' % _utf7_enc(f), "(\\Seen)", imaplib.Time2Internaldate(time.time()), msg.as_bytes())
        if also_inbox:
            c.append('"%s"' % _utf7_enc(roles.get("INBOX") or "INBOX"), "(\\Seen)", imaplib.Time2Internaldate(time.time()), msg.as_bytes())
    try:
        _run(S, go)
    except Exception:
        pass


def test_login(host, port, sec, user, password):
    """('ok'|'auth'|'down', detail) for the add-account dialog."""
    try:
        ctx = ssl.create_default_context()
        if sec == "SSL":
            c = imaplib.IMAP4_SSL(host, int(port), ssl_context=ctx, timeout=12)
        else:
            c = imaplib.IMAP4(host, int(port), timeout=12)
            if sec == "STARTTLS":
                c.starttls(ssl_context=ctx)
        try:
            c.login(user, password)
        finally:
            try:
                c.logout()
            except Exception:
                pass
        return "ok", ""
    except imaplib.IMAP4.error as e:
        return "auth", str(e)[:160]
    except socket.timeout:
        return "down", "no answer (timed out)"
    except ssl.SSLError as e:
        return "down", "secure connection failed: %s" % (getattr(e, "reason", None) or e)
    except OSError as e:
        return "down", "%s: %s" % (type(e).__name__, e)
