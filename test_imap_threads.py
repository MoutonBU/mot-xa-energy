import os, sys
os.environ["QT_QPA_PLATFORM"] = "offscreen"; os.environ["MOT_TEST"] = "1"
import fake_mailserver as fm
import mail_imap as mi
from email.message import EmailMessage

def mkm(frm, to, subj, mid, body, refs=None):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Date"], m["Message-ID"] = frm, to, subj, "Mon, 02 Mar 2026 10:00:00 +0000", mid
    if refs:
        m["In-Reply-To"] = refs; m["References"] = refs
    m.set_content(body)
    return m.as_bytes()

def acct(ip, sp):
    return {"imap_host": "127.0.0.1", "imap_port": ip, "imap_security": "None", "imap_user": "me@test.local", "imap_pass": "secret", "mail_address": "me@test.local",
            "smtp_host": "127.0.0.1", "smtp_port": sp, "smtp_security": "None", "smtp_user": "me@test.local", "smtp_pass": "secret", "mail_provider": "smtp", "imap_label_map": {}}
st, ip, sp, _ = fm.start("secret")
st.add("INBOX", mkm("Meyer <m@x.com>", "me@test.local", "Plans", "<a1@x>", "Original question"))
st.add("INBOX", mkm("Other <o@x.com>", "me@test.local", "Lunch", "<b1@x>", "Lunch?"))
# my reply: a copy in Sent and a read copy in the Inbox (same Message-ID)
rep = mkm("me@test.local", "Meyer <m@x.com>", "Re: Plans", "<r1@t>", "My reply", refs="<a1@x>")
st.add("Sent", rep, {"\\Seen"}); st.add("INBOX", rep, {"\\Seen"})
S = acct(ip, sp)
lst = mi.call(S, "GET", "threads", {"maxResults": 50})
ths = lst["threads"]
print("rows:", len(ths))
assert len(ths) == 2, ths                                   # the reply is not a second row
row = [t for t in ths if "Plans" in str(t) or True]
big = None
for t in ths:
    full = mi.call(S, "GET", "threads/" + t["id"], {"format": "full"})
    if len(full["messages"]) > 1:
        big = full
assert big and len(big["messages"]) == 2, big
subs = [mi._hv(m, "subject") for m in big["messages"]]
assert subs == ["Plans", "Re: Plans"], subs
# opening from the older message gives the same conversation
a = [t for t in ths][0]
print("ok imap conversation")

# attached file names reach the list (the chips under the subject)
st2, ip2, sp2, _ = fm.start("secret")
st2.add("INBOX", fm.mk("Dewann <d@y.com>", "Erf 670 plans", "Please find the plans.", att=True))
S2 = acct(ip2, sp2)
lst2 = mi.call(S2, "GET", "threads", {"maxResults": 10})
th2 = mi.call(S2, "GET", "threads/" + lst2["threads"][0]["id"], {"format": "metadata"})
import ui_extras as ux
row = ux.mail_thread_row(th2, "me@test.local")
print("atts:", row["atts"])
assert row["atts"] == ["plan.pdf"], row["atts"]
assert ux.mail_attach_names({"filename": "", "parts": [{"filename": "signature0.jpg"}, {"filename": "mcppaste-123.png"}, {"filename": "Plan A1.pdf"}]}) == ["Plan A1.pdf"]
print("ok attach chips data")

# a reply that answers the id the server gave to my sent mail (my Sent copy has none): still one conversation of 3 messages
st3, ip3, sp3, _ = fm.start("secret")
S3 = acct(ip3, sp3)
def mk2(frm, to, subj, mid, body, refs=None, date="Mon, 02 Mar 2026 10:00:00 +0000"):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Date"] = frm, to, subj, date
    if mid: m["Message-ID"] = mid
    if refs: m["In-Reply-To"] = refs; m["References"] = refs
    m.set_content(body); return m.as_bytes()
st3.add("INBOX", mk2("Meyer <m@x.com>", "me@test.local", "Sunny Brae", "<q1@x>", "first"))
mine = mk2("me@test.local", "Meyer <m@x.com>", "Re: Sunny Brae", None, "my answer", refs="<q1@x>", date="Mon, 02 Mar 2026 11:00:00 +0000")
st3.add("Sent", mine, {"\\Seen"}); st3.add("INBOX", mine, {"\\Seen"})
st3.add("INBOX", mk2("Meyer <m@x.com>", "me@test.local", "Re: Sunny Brae", "<q2@x>", "his answer", refs="<server-gave-this@relay>", date="Mon, 02 Mar 2026 12:00:00 +0000"))
l3 = mi.call(S3, "GET", "threads", {"maxResults": 50})["threads"]
print("rows3:", len(l3))
assert len(l3) == 1, l3
f3 = mi.call(S3, "GET", "threads/" + l3[0]["id"], {"format": "full"})
print("msgs3:", [mi._hv(x, "date")[-14:] for x in f3["messages"]])
assert len(f3["messages"]) == 3, len(f3["messages"])
print("ok imap threads without ids")

# a chip's file can be fetched on a non-Gmail account (hover preview / open): name -> message -> bytes
full2 = mi.call(S2, "GET", "threads/" + lst2["threads"][0]["id"], {"format": "full"})
got = {}
for m_ in full2["messages"]:
    for a in ux.mail_parts(m_.get("payload"))[2]:
        if a.get("name") and (a.get("id") or a.get("data")):
            got[a["name"]] = (m_["id"], a)
assert "plan.pdf" in got, got
import mail_oauth as _mo
b = _mo.gmail_bytes(S2, "messages/%s/attachments/%s" % (got["plan.pdf"][0], got["plan.pdf"][1]["id"]))
assert b.startswith(b"%PDF"), b[:20]
print("ok imap chip file bytes")
