"""Fast downloads: one file is fetched through many connections at once (32 by default), each taking its own part, and put together on disk.
A stopped download carries on where it ended. Used for the speech models and the offline AI."""
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

UA = {"User-Agent": "MCP-Practice-Suite"}
CONNECTIONS = 32


def _open(url, start=None, end=None, timeout=60):
    h = dict(UA)
    if start is not None:
        h["Range"] = "bytes=%d-%d" % (start, end if end is not None else "")
        if end is None:
            h["Range"] = "bytes=%d-" % start
    return urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def resolve(url):
    """The address the file really comes from. Hugging Face sends every request on to its download network first; doing that once, not for each of the
    hundreds of parts, saves a round trip per part (a lot on a line with a long delay)."""
    op = urllib.request.build_opener(_NoRedirect)
    for _ in range(6):
        try:
            r = op.open(urllib.request.Request(url, headers=dict(UA, Range="bytes=0-0")), timeout=30)
            r.close()
            return url
        except urllib.error.HTTPError as e:
            loc = e.headers.get("Location") if e.code in (301, 302, 303, 307, 308) else None
            if not loc:
                return url
            url = urllib.parse.urljoin(url, loc)
        except Exception:
            return url
    return url


def probe(url):
    """(size in bytes, True when the server accepts ranges)."""
    try:
        r = _open(url, 0, 0)
        cr = r.headers.get("Content-Range") or ""
        r.close()
        if r.status == 206 and "/" in cr and cr.split("/")[-1].isdigit():
            return int(cr.split("/")[-1]), True
    except Exception:
        pass
    r = _open(url)
    n = int(r.headers.get("Content-Length") or 0)
    r.close()
    return n, False


def download(url, dest, progress=None, connections=CONNECTIONS, size=0, cancel=None):
    """progress(done_bytes, total_bytes, bytes_per_second). Raises on failure. cancel: a threading.Event that stops it."""
    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
    url = resolve(url)
    total, ranged = probe(url)
    total = total or size
    part, state = dest + ".part", dest + ".state"
    if not total or not ranged or total < 4 * 1024 * 1024:
        return _single(url, dest, total, progress, cancel)
    seg = max(1 << 20, min(32 << 20, total // (connections * 2)))
    n = (total + seg - 1) // seg
    done = set()
    if os.path.isfile(part) and os.path.isfile(state):
        try:
            d = json.load(open(state))
            if d.get("total") == total and d.get("seg") == seg:
                done = set(d.get("done", []))
        except Exception:
            done = set()
    if not done or not os.path.isfile(part):
        open(part, "wb").close()          # no pre-sizing: on Windows that writes every byte of a 18 GB file as zeros first, and nothing seems to happen
        done = set()
    if progress:
        progress(sum(min(seg, total - i * seg) for i in done), total, 0.0)          # the bar and the text show at once
    lock = threading.Lock()
    todo = [i for i in range(n) if i not in done]
    got = [sum(min(seg, total - i * seg) for i in done)]
    t0, got0 = time.time(), got[0]
    err = []
    last_save = [time.time()]
    cur = [url]
    win = []                                                     # (time, bytes) of the last few seconds, for the live speed

    def save():
        try:
            json.dump({"total": total, "seg": seg, "done": sorted(done)}, open(state, "w"))
        except Exception:
            pass

    def worker():
        f = open(part, "r+b")
        try:
            while not err and not (cancel and cancel.is_set()):
                with lock:
                    if not todo:
                        return
                    i = todo.pop(0)
                a, b = i * seg, min(total, (i + 1) * seg) - 1
                for attempt in range(6):
                    mine = 0
                    try:
                        r = _open(cur[0], a, b, 90)
                        if r.status != 206:
                            raise RuntimeError("the server did not accept a part request")
                        pos = a
                        while True:
                            chunk = r.read(1 << 20)
                            if not chunk:
                                break
                            f.seek(pos)
                            f.write(chunk)
                            pos += len(chunk)
                            mine += len(chunk)
                            with lock:
                                got[0] += len(chunk)
                            if progress:
                                now = time.time()
                                with lock:
                                    win.append((now, got[0]))
                                    while win and now - win[0][0] > 4:
                                        win.pop(0)
                                    sp = (got[0] - win[0][1]) / max(0.3, now - win[0][0]) if len(win) > 1 else 0.0
                                progress(got[0], total, sp)
                        if pos != b + 1:
                            raise RuntimeError("a part came in short")
                        with lock:
                            done.add(i)
                            if time.time() - last_save[0] > 3:
                                last_save[0] = time.time()
                                save()
                        break
                    except Exception as e:
                        with lock:
                            got[0] -= mine                       # this part starts again, so what it had counted is taken back
                        if attempt == 5:
                            err.append(e)
                            return
                        if attempt >= 1:
                            cur[0] = resolve(url)                # the signed address may have run out: ask for a fresh one
                        time.sleep(1 + attempt)
        finally:
            f.close()

    ws = [threading.Thread(target=worker, daemon=True) for _ in range(max(1, min(connections, len(todo))))]
    for w in ws:
        w.start()
    for w in ws:
        w.join()
    save()
    if cancel and cancel.is_set():
        raise RuntimeError("stopped")
    if err or len(done) != n:
        raise RuntimeError("the download did not complete (%s). Press Download again to carry on." % (err[0] if err else "parts missing"))
    if os.path.getsize(part) != total:
        raise RuntimeError("the file on disk is the wrong size; press Download again")
    os.replace(part, dest)
    try:
        os.remove(state)
    except Exception:
        pass
    return dest


def _single(url, dest, total, progress, cancel):
    part = dest + ".part"
    r = _open(url, timeout=90)
    total = total or int(r.headers.get("Content-Length") or 0)
    have, t0 = 0, time.time()
    with open(part, "wb") as f:
        while True:
            if cancel and cancel.is_set():
                raise RuntimeError("stopped")
            b = r.read(1 << 20)
            if not b:
                break
            f.write(b)
            have += len(b)
            if progress:
                progress(have, total or have, have / max(0.5, time.time() - t0))
    os.replace(part, dest)
    return dest
