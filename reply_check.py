"""Read the answers to the marketing emails. Looks only for mail FROM people on the contact list and never changes the mailbox
(nothing is deleted, moved or marked as read)."""
import base64
import email
import email.policy
import email.utils
import html
import re
from datetime import datetime, timedelta

FREE_MAIL = ("gmail.com", "outlook.com", "hotmail.com", "yahoo.com", "icloud.com", "mweb.co.za", "telkomsa.net", "webmail.co.za", "vodamail.co.za")
QUOTE_STARTS = re.compile(r"(?im)^\s*(>|On .{0,200}wrote:|Op .{0,200}(geskryf|skryf)|-{2,}\s*Original|From:\s|Van:\s|_{5,}|Sent from my|Get Outlook)")
AUTO = re.compile(r"(?i)out of (the )?office|automatic reply|auto.?reply|autoreply|delivery (status|has failed)|undeliver")
NO = re.compile(r"(?i)\b(unsubscribe|remove (me|us)|take (me|us) off|not interested|stop (e-?mailing|sending)|(do not|don't) (e-?mail|contact|send))\b")
NO_START = re.compile(r"(?i)^(no|nee|stop)([\s,.!]+(thanks?|thank you|dankie)\b.*)?[\s.!]*$|^(no thanks?|no thank you|nee dankie|please remove)\b")
YES = re.compile(r"(?i)^(yes|ja|sure|ok|okay|that'?s fine|that is fine|please do|go ahead|send (it|them))\b")


def new_text(body):
    """What the person typed, without the earlier email quoted under it."""
    m = QUOTE_STARTS.search(body)
    return re.sub(r"\s+", " ", body[:m.start()] if m else body).strip()


def judge(text):
    """'No', 'Yes' or 'Replied' (someone has to read it). Only plain answers are taken as yes or no."""
    t = text.strip()
    if NO.search(t) or NO_START.search(t):
        return "No"
    first = re.split(r"(?i)\b(regards|kind regards|groete|thanks?,)", t)[0].strip() or t
    if NO_START.search(first):
        return "No"
    if YES.search(first) and len(first.split()) <= 10 and not re.search(r"(?i)\?|\b(but|not|no|maar|nie)\b", first):
        return "Yes"
    return "Replied"


def _body(msg):
    part = msg.get_body(("plain", "html"))
    if part is None:
        return ""
    try:
        t = part.get_content()
    except Exception:
        return ""
    if part.get_content_type() == "text/html":
        t = re.sub(r"(?is)<(style|script|head|blockquote)\b.*?</\1>", " ", t)
        t = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?i)<br\s*/?>|</(p|div|tr)>", "\n", t)))
    return t


def parse(raw):
    """{'from','at','text','result'} for one message, or None for automatic replies."""
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    subject = str(msg.get("Subject") or "")
    if AUTO.search(subject) or str(msg.get("Auto-Submitted") or "no").lower() != "no":
        return None
    try:
        at = email.utils.parsedate_to_datetime(str(msg["Date"])).astimezone().replace(tzinfo=None)
    except Exception:
        at = datetime.now()
    text = new_text(_body(msg))
    return {"from": email.utils.parseaddr(str(msg.get("From") or ""))[1].lower(), "at": at.isoformat(timespec="seconds"),
            "text": text[:300], "result": "No" if NO.search(subject) else judge(text)}


def whose(sender, contacts):
    """The contact this sender is: the same address, or the only contact of the same company domain."""
    if sender in contacts:
        return sender
    dom = sender.split("@")[-1]
    same = [c for c in contacts if c.split("@")[-1] == dom]
    return same[0] if len(same) == 1 and dom not in FREE_MAIL else ""


def _imap(S, contacts, since):
    import mail_imap
    c = mail_imap.connect(S.get("imap_host"), S.get("imap_port") or 993, S.get("imap_security") or "SSL",
                          S.get("imap_user") or S.get("mail_address"), S.get("imap_pass") or "")
    try:                                                    # its own connection, opened read-only
        if c.select("INBOX", readonly=True)[0] != "OK":
            raise RuntimeError("the Inbox could not be opened")
        day = "%02d-%s-%d" % (since.day, "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[since.month - 1], since.year)
        uids = c.uid("SEARCH", None, "SINCE", day)[1][0].split()
        for i in range(0, len(uids), 200):
            data = c.uid("FETCH", b",".join(uids[i:i + 200]).decode(), "(BODY.PEEK[HEADER.FIELDS (FROM)])")[1]
            for item in data:
                if not isinstance(item, tuple):
                    continue
                sender = email.utils.parseaddr(email.message_from_bytes(item[1], policy=email.policy.default).get("From", ""))[1].lower()
                m = re.search(rb"UID (\d+)", item[0])
                if m and whose(sender, contacts):
                    full = c.uid("FETCH", m.group(1).decode(), "(BODY.PEEK[]<0.200000>)")[1]
                    yield next((x[1] for x in full if isinstance(x, tuple)), b"")
    finally:
        try:
            c.logout()
        except Exception:
            pass


def _gmail(S, contacts, since):
    import mail_oauth
    keys = sorted({c if c.split("@")[1] in FREE_MAIL else c.split("@")[1] for c in contacts})
    days = max(1, (datetime.now() - since).days + 1)
    for i in range(0, len(keys), 20):
        q = "from:(%s) newer_than:%dd" % (" OR ".join(keys[i:i + 20]), days)
        for m in mail_oauth.gmail_get(S, "messages", {"q": q, "maxResults": 200}).get("messages", []):
            raw = mail_oauth.gmail_get(S, "messages/" + m["id"], {"format": "raw"}).get("raw", "")
            yield base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))


def fetch(S, contacts, since=None):
    """[parsed reply] from the addresses in contacts, oldest first."""
    contacts = {c.lower() for c in contacts}
    if not contacts:
        return []
    since = since or datetime.now() - timedelta(days=60)
    if S.get("imap_host"):
        raws = _imap(S, contacts, since)
    elif str(S.get("mail_provider") or "") == "gmail":
        raws = _gmail(S, contacts, since)
    else:
        raise RuntimeError("replies can be read from Gmail and from accounts with an incoming (IMAP) server")
    out = []
    for raw in raws:
        r = parse(raw)
        if r:
            r["contact"] = whose(r["from"], contacts)
            if r["contact"]:
                out.append(r)
    return sorted(out, key=lambda r: r["at"])
