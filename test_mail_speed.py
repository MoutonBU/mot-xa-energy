import os, time, threading
import fake_mailserver as F, mail_imap as mi
st, ip, sp, srv = F.start()
S = {"imap_host": "127.0.0.1", "imap_port": ip, "imap_security": "NONE", "imap_user": "me@test.local", "imap_pass": "secret", "mail_address": "me@test.local"}
st.add("INBOX", F.mk("a@x.com", "one", "hello", att=True))
# push: the event fires within a fraction of a second of new mail
ev = threading.Event()
mi.watch(S, ev)
time.sleep(1.0)
t0 = time.time()
st.add("INBOX", F.mk("b@x.com", "two", "world"))
assert ev.wait(3), "no push"
print("push after %.2fs" % (time.time() - t0))
assert time.time() - t0 < 1.0
# again after the watcher restarted its IDLE
ev.clear(); time.sleep(0.5)
st.add("INBOX", F.mk("c@x.com", "three", "again"))
assert ev.wait(3), "no second push"
mi.unwatch(S)
# attachments: the whole email is fetched once
n = [0]
orig = mi._parse_fetch
def cnt(d):
    n[0] += 1
    return orig(d)
mi._parse_fetch = cnt
th = mi.call(S, "GET", "threads?q=in:inbox")
tid = None
for t_ in th["threads"]:
    f_ = mi.call(S, "GET", "threads/%s" % t_["id"], {"format": "full"})["messages"][0]
    if any(h["name"]=="Subject" and h["value"]=="one" for h in f_["payload"]["headers"]):
        tid = t_["id"]
print("thread", tid)
full = mi.call(S, "GET", "threads/%s" % tid, {"format": "full"})["messages"][0]
ids = []
def walk(p):
    if p.get("body", {}).get("attachmentId"): ids.append(p["body"]["attachmentId"])
    for c in p.get("parts", []) or []: walk(c)
walk(full["payload"])
n[0] = 0
for a in ids * 3:
    d = mi.bytes_(S, "messages/%s/attachments/%s" % (tid, a))
    assert d
print("attachment fetches:", n[0], "for", len(ids) * 3, "reads")
assert ids and n[0] <= 1
# batch is parallel and keeps order
r = mi.batch(S, ["threads/%s?format=full" % tid] * 4)
assert all(x and x["id"] == tid for x in r)
print("OK")
