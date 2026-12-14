"""Find more estate agents and developers for the Marketing tool: search the web for an area, open each firm's own website and read
the email address it publishes. No sign-in or key is needed. Only the search words leave the computer."""
import html as _html
import re
import time
import urllib.parse

import websearch

QUERIES = {"Estate agent": ("estate agents in {a}", "property agency {a} contact email"),
           "Developer": ("property developers in {a}", "property development company {a} contact email")}
# portals, social media and job sites: their addresses are not the firm we are looking for
SKIP_SITES = ("property24.", "privateproperty.", "facebook.", "instagram.", "linkedin.", "youtube.", "tiktok.", "twitter.", "x.com", "pinterest.", "wikipedia.",
              "gumtree.", "tripadvisor.", "indeed.", "pnet.", "careers24.", "google.", "bing.", "yellosa.", "yellowpages.", "brabys.", "snupit.", "cylex.", "glassdoor.")
SKIP_NAMES = ("noreply", "no-reply", "donotreply", "privacy", "popia", "paia", "career", "vacanc", "webmaster", "abuse", "unsubscribe", "yourname", "name", "example", "email")
FREE_MAIL = ("gmail.com", "outlook.com", "hotmail.com", "yahoo.com", "icloud.com", "mweb.co.za", "telkomsa.net", "webmail.co.za", "vodamail.co.za")
FIRST_NAMES = ("info", "sales", "enquiries", "enquiry", "admin", "office", "hello", "contact", "rentals")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")


def _uncloak(code):
    """Cloudflare hides addresses on many sites as a hex string; the first byte is the key."""
    try:
        b = bytes.fromhex(code)
        return bytes(x ^ b[0] for x in b[1:]).decode("utf-8", "replace")
    except (ValueError, IndexError):
        return ""


def emails_in(page):
    text = urllib.parse.unquote(_html.unescape(page))
    found = EMAIL.findall(text) + [_uncloak(c) for c in re.findall(r'(?:data-cfemail="|/cdn-cgi/l/email-protection#)([0-9a-fA-F]+)', page)]
    out = []
    for e in found:
        e = e.strip(".").lower()
        if "@" not in e or e in out:
            continue
        name, dom = e.split("@", 1)
        if dom.rsplit(".", 1)[-1] in ("png", "jpg", "jpeg", "gif", "webp", "svg", "js", "css") or any(x in dom for x in ("example.", "sentry", "wixpress", "domain.com")):
            continue
        if name in ("name", "email") or any(name.startswith(x) for x in SKIP_NAMES if x not in ("name", "email")):
            continue
        out.append(e)
    return out


def site_of(url):
    h = (urllib.parse.urlsplit(url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def best_email(emails, site):
    """The firm's own general address. Another company's address on the page (the web designer's) is never taken."""
    own = [e for e in emails if e.split("@")[1] == site or site.endswith("." + e.split("@")[1]) or e.split("@")[1].endswith("." + site)]
    pool = own or [e for e in emails if e.split("@")[1] in FREE_MAIL]
    if not pool:
        return ""
    rank = lambda e: next((i for i, n in enumerate(FIRST_NAMES) if e.startswith(n)), len(FIRST_NAMES))
    return min(pool, key=rank)


def company_name(title, site):
    parts = [p.strip() for p in re.split(r"\s+[|\-–—:]\s+|\s*\|\s*", title or "") if p.strip()]
    squash = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    core = squash(site.split(".")[0])
    for p in parts:
        if squash(p) and (squash(p) in core or core in squash(p)):
            return p[:60]
    generic = re.compile(r"(?i)^(home|contact( us)?|welcome|estate agents? in .*|property for sale.*|property developers? in .*)$")
    return next((p[:60] for p in parts if not generic.match(p)), site.split(".")[0].replace("-", " ").title())


def phone_in(page):
    """The first phone number the page offers to dial."""
    for h in re.findall(r'href="tel:([^"]+)"', page, re.I):
        n = urllib.parse.unquote(_html.unescape(h)).strip()
        if len(re.sub(r"\D", "", n)) >= 9:
            return n
    return ""


def read_contact(url):
    """(email, phone) from the page, or from the site's contact page."""
    site = site_of(url)
    try:
        page = websearch._get(url, timeout=12)[0]
    except Exception:
        return "", ""
    hit, phone = best_email(emails_in(page), site), phone_in(page)
    if hit:
        return hit, phone
    links = [urllib.parse.urljoin(url, _html.unescape(h)) for h in re.findall(r'href="([^"#]*contact[^"#]*)"', page, re.I)]
    links = [u for u in links if u.startswith("http") and site_of(u) == site and not re.search(r"\.(css|js|png|jpe?g|svg)(\?|$)", u, re.I)]
    for u in list(dict.fromkeys(links + [urllib.parse.urljoin(url, "/contact"), urllib.parse.urljoin(url, "/contact-us")]))[:3]:
        try:
            other = websearch._get(u, timeout=12)[0]
        except Exception:
            continue
        hit, phone = best_email(emails_in(other), site), phone_in(other) or phone
        if hit:
            return hit, phone
    return "", ""


def find(areas, kind, have=(), on_found=None, on_status=None, stop=None):
    """[{'company','email','type','area','url'}] new addresses for the comma-separated areas. Raises RuntimeError when the search cannot run."""
    have = {e.lower() for e in have}
    seen, out, err, searched, failed = set(), [], None, False, 0
    for area in [a.strip() for a in areas.split(",") if a.strip()]:
        for q in QUERIES[kind]:
            if stop is not None and stop.is_set():
                return out
            if on_status:
                on_status("Searching: " + q.format(a=area))
            try:
                results = websearch.search(q.format(a=area), 12)
                searched, failed = True, 0
            except RuntimeError as e:
                err, failed = e, failed + 1
                if failed >= 6:                         # the search engines are refusing for now: stop, keep what there is
                    if out:
                        return out
                    raise
                time.sleep(20)
                continue
            time.sleep(2)                               # a long run that hurries gets blocked
            for r in results:
                if stop is not None and stop.is_set():
                    return out
                url, site = r["url"], site_of(r["url"])
                if url in seen or any(s in site + "/" if s != "x.com" else site == s for s in SKIP_SITES):
                    continue
                seen.add(url)
                if on_status:
                    on_status("Reading " + site)
                email, phone = read_contact(url)
                if not email or email in have:
                    continue
                have.add(email)
                row = {"company": company_name(r["title"], site), "email": email, "type": kind, "area": area, "url": url, "phone": phone}
                out.append(row)
                if on_found:
                    on_found(row)
    if not searched and err:
        raise err
    return out
