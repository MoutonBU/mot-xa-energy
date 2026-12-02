import os, sys, tempfile, shutil, base64, json
os.environ["QT_QPA_PLATFORM"] = "offscreen"; os.environ["MOT_TEST"] = "1"
import fake_mailserver as fm
import mail_imap as mi, mail_oauth as mo, mail_backup as mb

def acct(ip, sp):
    return {"imap_host": "127.0.0.1", "imap_port": ip, "imap_security": "None", "imap_user": "me@test.local", "imap_pass": "secret", "mail_address": "me@test.local",
            "smtp_host": "127.0.0.1", "smtp_port": sp, "smtp_security": "None", "smtp_user": "me@test.local", "smtp_pass": "secret", "mail_provider": "smtp"}
root = tempfile.mkdtemp()
st, ip, sp, _ = fm.start("secret")
st.add("INBOX", fm.mk("Dewann <d@y.com>", "Erf 670 plans", "Please find the plans.", att=True))
st.add("INBOX", fm.mk("Bob <b@z.com>", "Lunch", "Lunch on friday?"), {"\\Seen", "\\Flagged"})
S = acct(ip, sp)
S["imap_label_map"] = {}
INB = mi.folders(S)[0]["INBOX"]
uid1 = sorted(int(u) for u in st.boxes[INB])[0] if hasattr(st, "boxes") else 1
S["imap_label_map"]["me@test.local|%s|%d" % (INB, uid1)] = ["Clients"]
prog = []
man = mb.backup(S, root, lambda t, a, b: prog.append(t), lambda: False)
print("backup:", man["count"], man["new"], man["errors"])
assert man["count"] >= 2 and not man["errors"], man
man2 = mb.backup(S, root, lambda t, a, b: None, lambda: False)
assert man2["new"] == 0, man2                      # second run fetches nothing
d = mb.acct_dir(root, "me@test.local")
assert len([f for dp, _, fs in os.walk(d + "/messages") for f in fs if f.endswith(".eml")]) == man["count"]
# restore into a brand new, empty server
st2, ip2, sp2, _ = fm.start("secret")
S2 = acct(ip2, sp2); S2["imap_label_map"] = {}
r = mb.restore(S2, root, lambda t, a, b: None, lambda: False)
print("restore:", r)
assert r["added"] == man["count"] and not r["failed"], r
r2 = mb.restore(S2, root, lambda t, a, b: None, lambda: False)       # again: nothing doubled
assert r2["added"] == 0, r2
c = mi._run(S2, lambda c: (mi._select(c, INB, True), c.uid("SEARCH", None, "ALL"))[1])
assert len(c[1][0].split()) == man["count"], c
assert any(v == ["Clients"] for v in S2["imap_label_map"].values()), S2["imap_label_map"]
fl = mi._run(S2, lambda c: (mi._select(c, INB, True), mi._parse_fetch(c.uid("FETCH", "1:*", "(FLAGS)")[1]))[1])
assert any("\\Flagged" in m["flags"] for m in fl), fl
print("ok imap backup+restore")

# Gmail with a fake API
class Fake:
    def __init__(self):
        self.msgs = {}; self.labels = [{"id": "INBOX", "name": "INBOX", "type": "system"}, {"id": "Label_1", "name": "Clients", "type": "user", "color": {"backgroundColor": "#16a766", "textColor": "#ffffff"}}]; self.n = 0
    def call(self, S, method, path, params=None, body=None, timeout=60):
        params = params or {}
        if path == "labels" and method == "GET": return {"labels": self.labels}
        if path == "labels" and method == "POST":
            l = dict(body); l["id"] = "Label_%d" % (len(self.labels) + 5); l["type"] = "user"; self.labels.append(l); return l
        if path == "messages" and method == "GET":
            q = params.get("q", "")
            ids = [i for i, m in self.msgs.items() if (not params.get("labelIds") or params["labelIds"] in m["labelIds"])]
            if q.startswith("rfc822msgid:"):
                ids = [i for i in ids if q.split(":", 1)[1].encode() in self.msgs[i]["raw"]]
            return {"messages": [{"id": i} for i in ids]}
        if path.startswith("messages/import"):
            self.n += 1; i = "m%03d" % self.n
            self.msgs[i] = {"raw": base64.urlsafe_b64decode(body["raw"] + "=="), "labelIds": body["labelIds"]}; return {"id": i}
        if path.startswith("messages/"):
            m = self.msgs[path.split("/")[1]]
            return {"id": path.split("/")[1], "threadId": "t", "labelIds": m["labelIds"], "internalDate": "1700000000000", "raw": base64.urlsafe_b64encode(m["raw"]).decode()}
        raise RuntimeError(path)
A, B = Fake(), Fake()
B.labels = [l for l in B.labels if l["type"] == "system"]
raws = [b"Message-ID: <a1@x>\r\nFrom: a@b.c\r\nSubject: One\r\n\r\nhello", b"Message-ID: <a2@x>\r\nFrom: a@b.c\r\nSubject: Two\r\n\r\nhi"]
A.msgs["g1"] = {"raw": raws[0], "labelIds": ["INBOX", "Label_1", "UNREAD"]}; A.msgs["g2"] = {"raw": raws[1], "labelIds": ["Label_1"]}
mo.gmail_call = A.call
G = {"mail_address": "me@gmail.com"}
root2 = tempfile.mkdtemp()
man = mb.backup(G, root2, lambda *a: None, lambda: False)
assert man["count"] == 2 and not man["errors"], man
mo.gmail_call = B.call
r = mb.restore(G, root2, lambda *a: None, lambda: False)
assert r["added"] == 2 and not r["failed"], r
newid = [l["id"] for l in B.labels if l["name"] == "Clients"][0]
assert all(newid in m["labelIds"] for m in B.msgs.values()) and "UNREAD" in B.msgs["m001"]["labelIds"] + B.msgs["m002"]["labelIds"], B.msgs
r = mb.restore(G, root2, lambda *a: None, lambda: False)
assert r["added"] == 0, r
print("ok gmail backup+restore")
shutil.rmtree(root, ignore_errors=True); shutil.rmtree(root2, ignore_errors=True)
