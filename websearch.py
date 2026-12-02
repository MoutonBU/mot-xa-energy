"""Let the offline AI use the internet: a web search (DuckDuckGo, then Bing as a back-up) and the text of the best pages.
Only the search words leave the computer; nothing from your emails or drawings is sent."""
import base64
import html as _html
import re
import urllib.parse
import urllib.request

_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
       "Accept-Language": "en-ZA,en;q=0.9"}


def _get(url, timeout=15, limit=600_000):
    req = urllib.request.Request(url, headers=_UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read(limit)
        ct = r.headers.get("Content-Type", "")
        m = re.search(r"charset=([\w-]+)", ct)
        return raw.decode(m.group(1) if m else "utf-8", "replace"), r.status, ct


def _clean(s):
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def _ddg(q):
    h, st, _ = _get("https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": q, "kl": "za-en"}))
    out = []
    for m in re.finditer(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>(.*?)(?=<a[^>]+class="result__a"|$)', h, re.S):
        url = _html.unescape(m.group(1))
        u = re.search(r"uddg=([^&]+)", url)
        if u:
            url = urllib.parse.unquote(u.group(1))
        sn = re.search(r'class="result__snippet"[^>]*>(.*?)</a>', m.group(3), re.S)
        if url.startswith("http"):
            out.append({"title": _clean(m.group(2)), "url": url, "snippet": _clean(sn.group(1)) if sn else ""})
    return out


def _bing_url(u):
    u = _html.unescape(u)
    m = re.search(r"[?&]u=a1([A-Za-z0-9_\-]+)", u)
    if m:
        try:
            return base64.urlsafe_b64decode(m.group(1) + "=" * (-len(m.group(1)) % 4)).decode("utf-8", "replace")
        except Exception:
            return u
    return u


def _bing(q):
    h, st, _ = _get("https://www.bing.com/search?" + urllib.parse.urlencode({"q": q, "setlang": "en"}))
    out = []
    for blk in h.split('<li class="b_algo"')[1:]:
        m = re.search(r'<h2[^>]*>\s*<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', blk, re.S)
        if not m:
            continue
        sn = re.search(r'<p[^>]*>(.*?)</p>', blk, re.S)
        url = _bing_url(m.group(1))
        if url.startswith("http"):
            out.append({"title": _clean(m.group(2)), "url": url, "snippet": _clean(sn.group(1)) if sn else ""})
    return out


def search(q, n=6):
    """[{'title','url','snippet'}] for the words q; tries DuckDuckGo, then Bing. Raises RuntimeError when the internet cannot be reached."""
    err = None
    for fn in (_ddg, _bing):
        try:
            r = fn(q)
            if r:
                return r[:n]
        except Exception as e:
            err = e
    if err:
        raise RuntimeError("could not search the internet (%s)" % err)
    return []


def page_text(url, maxc=3500):
    """The readable text of a web page (or the first pages of a PDF), cut to maxc characters."""
    try:
        h, st, ct = _get(url, timeout=15)
    except Exception:
        return ""
    if "pdf" in ct.lower() or url.lower().split("?")[0].endswith(".pdf"):
        return ""
    h = re.sub(r"(?is)<(script|style|noscript|nav|footer|header|aside|form|svg)\b.*?</\1>", " ", h)
    main = re.search(r"(?is)<(article|main)\b.*?</\1>", h)
    t = _clean(main.group(0) if main else h)
    return t[:maxc]


def gather(q, pages=3, per_page=3000):
    """Search, then read the best pages: [{'title','url','text'}]."""
    res = search(q, 8)
    out = []
    for r in res:
        if len(out) >= pages:
            break
        if re.search(r"(youtube|facebook|instagram|tiktok|pinterest|x\.com|twitter)\.", r["url"]):
            continue
        t = page_text(r["url"], per_page)
        out.append({"title": r["title"], "url": r["url"], "text": t if len(t) > 300 else (r["snippet"] or t)})
    return out
