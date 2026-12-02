"""Back up and restore a mail account (Gmail or any IMAP account): every email as a normal .eml file, plus the labels, folders, colours, read/starred
flags and the tags (labels on an IMAP account are kept on this computer, so they are saved too).

Folder layout (one folder per account):
    manifest.json   labels / folders, colours, when, counts          index.json   one entry per email (labels, flags, date, file)
    messages/...    the emails, as .eml files (open them with any mail program)
A second backup only fetches what is new, so it is quick."""
import base64
import email
import email.policy
import imaplib
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import mail_imap
import mail_oauth


class Cancelled(Exception):
    pass


def _safe(s):
    return re.sub(r"[^A-Za-z0-9._@-]+", "_", str(s or "account")).strip("._") or "account"


def acct_dir(root, address):
    return os.path.join(root, _safe(address))


def _jload(p, default):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _jsave(p, obj):
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(tmp, p)


def info(root, address):
    """What the backup folder holds for this account: {'when': epoch, 'count': n, 'size': bytes} or None."""
    m = _jload(os.path.join(acct_dir(root, address), "manifest.json"), None)
    return m if isinstance(m, dict) and m.get("when") else None


def _retry(fn, cancel, tries=40):
    """Gmail's 'slow down' and the program's own 'busy' are waited out, not shown as errors."""
    last = None
    for i in range(tries):
        if cancel():
            raise Cancelled()
        try:
            return fn()
        except RuntimeError as e:
            last = e
            t = str(e).lower()
            if any(k in t for k in ("busy", "catching up", "per-minute", "limit", "could not reach", "dropped", "timed out")):
                time.sleep(min(20, 2 + i))
                continue
            raise
    raise last


def _write_eml(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def _b64d(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


# ============================================================= Gmail
def _gmail_ids(S, params, cancel, note):
    out, tok = [], None
    while True:
        p = dict(params, maxResults=500, includeSpamTrash="true")
        if tok:
            p["pageToken"] = tok
        r = _retry(lambda: mail_oauth.gmail_call(S, "GET", "messages", p), cancel)
        out += [m["id"] for m in r.get("messages", [])]
        note(len(out))
        tok = r.get("nextPageToken")
        if not tok:
            return out


def backup_gmail(S, d, progress, cancel):
    mail_oauth.background(True)
    os.makedirs(os.path.join(d, "messages"), exist_ok=True)
    labels = _retry(lambda: mail_oauth.gmail_call(S, "GET", "labels"), cancel).get("labels", [])
    progress("Listing every email in the account...", 0, 0)
    allids = _gmail_ids(S, {}, cancel, lambda n: progress("Listing every email in the account (%d so far)..." % n, 0, 0))
    lab_of = {i: [] for i in allids}
    for k, lb in enumerate(labels):
        ids = _gmail_ids(S, {"labelIds": lb["id"]}, cancel, lambda n: None)
        for i in ids:
            lab_of.setdefault(i, []).append(lb["id"])
        progress("Reading the labels (%d of %d)..." % (k + 1, len(labels)), k + 1, len(labels))
    ip = os.path.join(d, "index.json")
    index = _jload(ip, {})
    todo = [i for i in allids if i not in index or not os.path.isfile(os.path.join(d, index[i]["file"]))]
    for i in allids:                                         # labels may have changed on emails already saved
        if i in index:
            index[i]["labels"] = lab_of.get(i, [])
    total, done, lock, errs = len(todo), [0], threading.Lock(), []

    def one(i):
        if cancel():
            return
        try:
            j = _retry(lambda: mail_oauth.gmail_call(S, "GET", "messages/%s" % i, {"format": "raw"}, timeout=120), cancel)
            raw = _b64d(j.get("raw", ""))
            rel = "messages/%s/%s.eml" % (i[:2], i)
            _write_eml(os.path.join(d, rel), raw)
            with lock:
                index[i] = {"id": i, "threadId": j.get("threadId", ""), "labels": sorted(set(lab_of.get(i, [])) | set(j.get("labelIds", []))), "file": rel,
                            "date": int(j.get("internalDate") or 0), "size": len(raw)}
        except Cancelled:
            return
        except Exception as e:
            with lock:
                errs.append("%s: %s" % (i, e))
        with lock:
            done[0] += 1
            n = done[0]
        progress("Saving emails (%d of %d)..." % (n, total), n, total)
        if n % 200 == 0:
            with lock:
                _jsave(ip, index)
    with ThreadPoolExecutor(max_workers=4) as ex:
        list(ex.map(one, todo))
    _jsave(ip, index)
    if cancel():
        raise Cancelled()
    man = {"kind": "gmail", "address": S.get("mail_address"), "when": time.time(), "count": len(index),
           "size": sum(v.get("size", 0) for v in index.values()), "labels": labels, "errors": errs[:50], "new": total - len(errs)}
    _jsave(os.path.join(d, "manifest.json"), man)
    return man


def restore_gmail(S, d, progress, cancel, skip_existing=True):
    mail_oauth.background(True)
    man = _jload(os.path.join(d, "manifest.json"), {})
    index = _jload(os.path.join(d, "index.json"), {})
    if not index:
        raise RuntimeError("There is no backup of this account in that folder.")
    have = {lb["name"]: lb["id"] for lb in _retry(lambda: mail_oauth.gmail_call(S, "GET", "labels"), cancel).get("labels", [])}
    idmap = {}
    for lb in sorted([x for x in man.get("labels", []) if x.get("type") != "system"], key=lambda x: x["name"].count("/")):
        if lb["name"] in have:
            idmap[lb["id"]] = have[lb["name"]]
            continue
        body = {"name": lb["name"], "labelListVisibility": lb.get("labelListVisibility", "labelShow"),
                "messageListVisibility": lb.get("messageListVisibility", "show")}
        if lb.get("color"):
            body["color"] = lb["color"]
        try:
            n = _retry(lambda: mail_oauth.gmail_call(S, "POST", "labels", None, body), cancel)
        except RuntimeError:
            body.pop("color", None)
            n = _retry(lambda: mail_oauth.gmail_call(S, "POST", "labels", None, body), cancel)
        idmap[lb["id"]] = n["id"]
        have[lb["name"]] = n["id"]
    ents = sorted(index.values(), key=lambda e: e.get("date", 0))
    total, done, lock, stats = len(ents), [0], threading.Lock(), {"added": 0, "skipped": 0, "failed": [], "big": []}
    rp = os.path.join(d, "restored_%s.json" % re.sub(r"\W+", "", str(S.get("mail_address"))))
    seen = set(_jload(rp, []))                                 # emails already put back by an earlier, interrupted restore

    def one(e):
        if cancel():
            return
        i = e["id"]
        try:
            if i not in seen:
                with open(os.path.join(d, e["file"]), "rb") as f:
                    raw = f.read()
                if len(raw) > 3_400_000:
                    with lock:
                        stats["big"].append(e["file"])         # Gmail's simple upload takes about 5 MB of JSON; these stay as .eml files
                else:
                    skip = False
                    if skip_existing:
                        mid = (email.message_from_bytes(raw, policy=email.policy.default)["Message-ID"] or "").strip()
                        if mid:
                            q = "rfc822msgid:" + mid.strip("<>")
                            r = _retry(lambda: mail_oauth.gmail_call(S, "GET", "messages", {"q": q, "maxResults": 1, "includeSpamTrash": "true"}), cancel)
                            skip = bool(r.get("messages"))
                    if skip:
                        with lock:
                            stats["skipped"] += 1
                    else:
                        labs = [idmap.get(x, x) for x in e.get("labels", [])]
                        labs = [x for x in labs if x != "DRAFT"]
                        body = {"raw": base64.urlsafe_b64encode(raw).decode(), "labelIds": labs}
                        _retry(lambda: mail_oauth.gmail_call(S, "POST", "messages/import", {"internalDateSource": "dateHeader", "neverMarkSpam": "true"}, body, timeout=180), cancel)
                        with lock:
                            stats["added"] += 1
                with lock:
                    seen.add(i)
        except Cancelled:
            return
        except Exception as ex:
            with lock:
                stats["failed"].append("%s: %s" % (e.get("file"), ex))
        with lock:
            done[0] += 1
            n = done[0]
        progress("Putting emails back (%d of %d)..." % (n, total), n, total)
        if n % 100 == 0:
            with lock:
                _jsave(rp, sorted(seen))
    with ThreadPoolExecutor(max_workers=3) as ex:
        list(ex.map(one, ents))
    _jsave(rp, sorted(seen))
    if cancel():
        raise Cancelled()
    return stats


# ============================================================= IMAP
def _uidvalidity(c):
    try:
        typ, d = c.response("UIDVALIDITY")
        return int(d[0]) if d and d[0] else 0
    except Exception:
        return 0


def backup_imap(S, d, progress, cancel):
    mail_oauth.background(True)
    os.makedirs(os.path.join(d, "messages"), exist_ok=True)
    roles, names = mail_imap.folders(S, None, force=True)
    fold = [n for n, _ in names]
    ip = os.path.join(d, "index.json")
    index = _jload(ip, {})
    lm = mail_imap._lmap(S)
    addr = str(S.get("mail_address", "")).lower()
    errs, total_new = [], 0
    for fi, f in enumerate(fold):
        if cancel():
            raise Cancelled()
        progress("Reading folder %s (%d of %d)..." % (f, fi + 1, len(fold)), fi + 1, len(fold))

        def listing(c, f=f):
            mail_imap._select(c, f, True)
            typ, dd = c.uid("SEARCH", None, "ALL")
            uids = [int(x) for x in (dd[0] or b"").split()] if typ == "OK" else []
            flags = {}
            for k in range(0, len(uids), 400):
                part = uids[k:k + 400]
                typ, fd = c.uid("FETCH", ",".join(str(u) for u in part), "(UID FLAGS)")
                for m in mail_imap._parse_fetch(fd):
                    flags[m["uid"]] = sorted(m["flags"])
            return _uidvalidity(c), uids, flags
        try:
            val, uids, flags = mail_imap._run(S, listing)
        except Exception as e:
            errs.append("%s: %s" % (f, e))
            continue
        pre = "%d|" % fi
        for k in [k for k, v in index.items() if v["folder"] == f and v.get("val") != val]:
            index.pop(k, None)                                  # the server renumbered this folder: fetch it again
        need = [u for u in uids if ("%s%d" % (pre, u)) not in index or not os.path.isfile(os.path.join(d, index["%s%d" % (pre, u)]["file"]))]
        for u in uids:
            k = "%s%d" % (pre, u)
            if k in index:
                index[k]["flags"] = flags.get(u, [])
                index[k]["tags"] = list(lm.get("%s|%s|%d" % (addr, f, u), []))
        for k in range(0, len(need), 20):
            part = need[k:k + 20]

            def grab(c, part=part, f=f):
                mail_imap._select(c, f, True)
                typ, fd = c.uid("FETCH", ",".join(str(u) for u in part), "(UID BODY.PEEK[] FLAGS INTERNALDATE)")
                return mail_imap._parse_fetch(fd)
            try:
                got = _retry(lambda: mail_imap._run(S, grab), cancel)
            except Cancelled:
                raise
            except Exception as e:
                errs.append("%s: %s" % (f, e))
                continue
            for m in got:
                if not m["lits"]:
                    continue
                rel = "messages/%d/%d.eml" % (fi, m["uid"])
                _write_eml(os.path.join(d, rel), m["lits"][0])
                index["%s%d" % (pre, m["uid"])] = {"folder": f, "uid": m["uid"], "val": val, "file": rel, "flags": sorted(m["flags"]), "date": m["date"],
                                                   "size": len(m["lits"][0]), "tags": list(lm.get("%s|%s|%d" % (addr, f, m["uid"]), []))}
                total_new += 1
            progress("Saving emails from %s (%d of %d)..." % (f, min(k + 20, len(need)), len(need)), fi + 1, len(fold))
        _jsave(ip, index)
    if cancel():
        raise Cancelled()
    man = {"kind": "imap", "address": S.get("mail_address"), "when": time.time(), "count": len(index),
           "size": sum(v.get("size", 0) for v in index.values()), "folders": fold, "roles": roles,
           "colors": {k: v for k, v in mail_imap._cols(S).items() if k.startswith(addr + "|")}, "errors": errs[:50], "new": total_new}
    _jsave(os.path.join(d, "manifest.json"), man)
    return man


def _appenduid(data):
    try:
        m = re.search(rb"APPENDUID\s+\d+\s+(\d+)", b" ".join(x for x in data if isinstance(x, (bytes, bytearray))))
        return int(m.group(1)) if m else 0
    except Exception:
        return 0


def restore_imap(S, d, progress, cancel, skip_existing=True):
    mail_oauth.background(True)
    man = _jload(os.path.join(d, "manifest.json"), {})
    index = _jload(os.path.join(d, "index.json"), {})
    if not index:
        raise RuntimeError("There is no backup of this account in that folder.")
    addr = str(S.get("mail_address", "")).lower()
    lm = mail_imap._lmap(S)
    for k, v in (man.get("colors") or {}).items():
        mail_imap._cols(S).setdefault(k, v)
    ents = sorted(index.values(), key=lambda e: (e["folder"], e.get("date", 0)))
    stats = {"added": 0, "skipped": 0, "failed": [], "big": []}
    rp = os.path.join(d, "restored_%s.json" % re.sub(r"\W+", "", addr))
    seen = set(_jload(rp, []))
    made = set()
    for n, e in enumerate(ents, 1):
        if cancel():
            raise Cancelled()
        key = "%s|%d" % (e["folder"], e["uid"])
        progress("Putting emails back (%d of %d)..." % (n, len(ents)), n, len(ents))
        if key in seen:
            continue
        try:
            with open(os.path.join(d, e["file"]), "rb") as f:
                raw = f.read()
            mid = (email.message_from_bytes(raw, policy=email.policy.default)["Message-ID"] or "").strip()

            def put(c, e=e, raw=raw, mid=mid):
                f = e["folder"]
                q = '"%s"' % mail_imap._utf7_enc(f)
                if f not in made:
                    mail_imap._ensure(c, f)
                    made.add(f)
                try:
                    mail_imap._select(c, f, True)
                except Exception:
                    return 0, "skip"
                if skip_existing and mid:
                    typ, dd = c.uid("SEARCH", None, "HEADER", "Message-ID", mid)
                    if typ == "OK" and (dd[0] or b"").strip():
                        return 0, "have"
                fl = " ".join(x for x in e.get("flags", []) if x in ("\\Seen", "\\Answered", "\\Flagged", "\\Draft"))
                dt = imaplib.Time2Internaldate((e.get("date") or time.time() * 1000) / 1000.0)
                typ, data = c.append(q, "(%s)" % fl, dt, raw)
                if typ != "OK":
                    raise RuntimeError("the server refused the email")
                uid = _appenduid(data)
                if not uid and mid:
                    mail_imap._select(c, f, True)
                    t2, d2 = c.uid("SEARCH", None, "HEADER", "Message-ID", mid)
                    ids = (d2[0] or b"").split() if t2 == "OK" else []
                    uid = int(ids[-1]) if ids else 0
                return uid, "added"
            uid, what = _retry(lambda: mail_imap._run(S, put), cancel)
            if what == "added":
                stats["added"] += 1
                if uid and e.get("tags"):
                    lm["%s|%s|%d" % (addr, e["folder"], uid)] = list(e["tags"])
            elif what == "have":
                stats["skipped"] += 1
                if e.get("tags") and mid:                          # already there: still give it back its tags
                    pass
            seen.add(key)
        except Cancelled:
            raise
        except Exception as ex:
            stats["failed"].append("%s: %s" % (e.get("file"), ex))
        if n % 100 == 0:
            _jsave(rp, sorted(seen))
    _jsave(rp, sorted(seen))
    return stats


# ============================================================= either kind
def backup(S, root, progress, cancel):
    """Back up the account S (a MailAcct) into root/<address>. Returns the manifest."""
    d = acct_dir(root, S.get("mail_address"))
    os.makedirs(d, exist_ok=True)
    try:
        return backup_imap(S, d, progress, cancel) if S.get("imap_host") else backup_gmail(S, d, progress, cancel)
    finally:
        mail_oauth.background(False)


def restore(S, root, progress, cancel, skip_existing=True, address=None):
    d = acct_dir(root, address or S.get("mail_address"))
    try:
        return restore_imap(S, d, progress, cancel, skip_existing) if S.get("imap_host") else restore_gmail(S, d, progress, cancel, skip_existing)
    finally:
        mail_oauth.background(False)


def due(root, address, every_days):
    m = info(root, address)
    return (not m) or (time.time() - float(m.get("when") or 0) >= every_days * 86400 - 3600)
